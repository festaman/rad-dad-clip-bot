import base64
import json
import queue
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import websocket

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import AitumBacktrack, ClipQueue, Detector, Obs, ObsError, Rule, VoiceLatch, authentication, phrase_present
from app import DEFAULTS, Engine


class Decisions(unittest.TestCase):
    def test_repeated_delayed_button_keeps_the_first_deadline(self):
        clips = ClipQueue()
        self.assertTrue(clips.schedule("POTG button", 100, delay=20, unique=True))
        self.assertFalse(clips.schedule("POTG button", 105, delay=20, unique=True))
        self.assertEqual(clips.pop_due(119.9), [])
        self.assertEqual(clips.pop_due(120), ["POTG button"])
        self.assertTrue(clips.schedule("POTG button", 121, delay=20, unique=True))

    def test_voice_is_immediate_even_with_delayed_play_of_game_pending(self):
        clips = ClipQueue()
        clips.schedule("Play of the Game", now=100, delay=20)
        clips.schedule("Voice", now=105)
        self.assertEqual(clips.pop_due(105), ["Voice"])
        self.assertEqual(clips.pop_due(119), [])
        self.assertEqual(clips.pop_due(120), ["Play of the Game"])

    def test_simultaneous_triggers_share_a_save(self):
        clips = ClipQueue()
        clips.schedule("Triple kill", 10)
        clips.schedule("Killstreak", 10)
        self.assertCountEqual(clips.pop_due(10), ["Triple kill", "Killstreak"])
        self.assertEqual(clips.pop_due(10), [])

    def test_voice_repeat_has_short_cooldown_but_next_command_still_works(self):
        clips = ClipQueue()
        self.assertTrue(clips.schedule("Voice", 0))
        self.assertFalse(clips.schedule("Voice", .2))
        self.assertTrue(clips.schedule("Voice", 3))

    def test_punctuation_case_and_word_boundaries(self):
        self.assertTrue(phrase_present("Computer, CLIP that!"))
        self.assertTrue(phrase_present("hey computer clip that please"))
        self.assertFalse(phrase_present("computer clip that's"))
        self.assertFalse(phrase_present("computer unclip that"))
        self.assertFalse(phrase_present("clip that"))

    def test_partial_and_final_speech_only_save_once(self):
        latch = VoiceLatch("computer clip that")
        self.assertFalse(latch.feed("computer clip"))
        self.assertTrue(latch.feed("computer clip that"))
        self.assertFalse(latch.feed("computer clip that"))
        self.assertFalse(latch.feed("computer clip that", final=True))
        self.assertTrue(latch.feed("computer clip that", final=True))


class ScreenDecisions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        random = np.random.default_rng(42)
        self.background = random.integers(0, 70, (360, 640, 3), dtype=np.uint8)
        self.graphic = self.background.copy()
        cv2.rectangle(self.graphic, (200, 80), (430, 130), (160, 40, 10), -1)
        cv2.putText(self.graphic, "VICTORY", (205, 114), cv2.FONT_HERSHEY_SIMPLEX,
                    1, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.imwrite(str(self.directory / "victory.png"), self.graphic[80:131, 200:431])
        self.rule = Rule("Victory", "Game", "victory.png", [200, 80, 231, 51], [640, 360], cooldown=5)

    def tearDown(self):
        self.temp.cleanup()

    def test_gameplay_false_positive_rejection_and_matching_graphic(self):
        detector = Detector(self.rule, self.directory)
        for stamp in range(5):
            self.assertFalse(detector.update(self.background, stamp))
        self.assertFalse(detector.update(self.graphic, 6))
        self.assertTrue(detector.update(self.graphic, 6.5))

    def test_persistent_banner_does_not_produce_repeated_files(self):
        detector = Detector(self.rule, self.directory)
        fired = sum(detector.update(self.graphic, stamp/2) for stamp in range(100))
        self.assertEqual(fired, 1)

    def test_disappearance_rearms_banner_after_cooldown(self):
        detector = Detector(self.rule, self.directory)
        detector.update(self.graphic, 0)
        self.assertTrue(detector.update(self.graphic, .5))
        detector.update(self.background, 6)
        detector.update(self.background, 7.2)
        self.assertFalse(detector.update(self.graphic, 8))
        self.assertTrue(detector.update(self.graphic, 8.5))

    def test_short_disappearance_does_not_rearm(self):
        detector = Detector(self.rule, self.directory)
        detector.update(self.graphic, 0)
        detector.update(self.graphic, .5)
        detector.update(self.background, 6)
        detector.update(self.background, 6.5)
        self.assertFalse(detector.update(self.graphic, 6.7))
        self.assertFalse(detector.update(self.graphic, 7))

    def test_small_hud_shift_is_tolerated(self):
        shifted = np.roll(self.graphic, 3, axis=1)
        detector = Detector(self.rule, self.directory)
        detector.update(shifted, 0)
        self.assertTrue(detector.update(shifted, .5))

    def test_changed_aspect_ratio_requires_retraining(self):
        detector = Detector(self.rule, self.directory)
        with self.assertRaisesRegex(ValueError, "shape changed"):
            detector.update(np.zeros((640, 360, 3), np.uint8), 0)

    def test_uniform_graphic_is_rejected(self):
        cv2.imwrite(str(self.directory / "victory.png"), np.zeros((51, 231), np.uint8))
        with self.assertRaisesRegex(ValueError, "too uniform"):
            Detector(self.rule, self.directory)

    def test_delay_cannot_exceed_replay_length(self):
        self.rule.delay = 30
        with self.assertRaisesRegex(ValueError, "less than"):
            self.rule.validate()


def receive_exact(connection, count):
    result = b""
    while len(result) < count:
        part = connection.recv(count - len(result))
        if not part:
            raise EOFError
        result += part
    return result


def read_ws(connection):
    first, second = receive_exact(connection, 2)
    length = second & 127
    if length == 126:
        length = struct.unpack("!H", receive_exact(connection, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", receive_exact(connection, 8))[0]
    key = receive_exact(connection, 4) if second & 128 else b""
    payload = receive_exact(connection, length)
    if key:
        payload = bytes(byte ^ key[index % 4] for index, byte in enumerate(payload))
    if first & 15 == 8:
        raise EOFError
    return json.loads(payload)


def send_ws(connection, message):
    payload = json.dumps(message).encode()
    header = bytes([0x81, len(payload)]) if len(payload) < 126 else bytes([0x81, 126]) + struct.pack("!H", len(payload))
    connection.sendall(header + payload)


class ObsSimulator(socketserver.BaseRequestHandler):
    """A real local WebSocket, with OBS-style messages, not a real OBS process."""
    def handle(self):
        import hashlib
        connection = self.request
        connection.settimeout(3)
        try:
            headers = b""
            while not headers.endswith(b"\r\n\r\n"):
                headers += receive_exact(connection, 1)
            key_line = next(line for line in headers.decode().splitlines() if line.lower().startswith("sec-websocket-key:"))
            key = key_line.split(":", 1)[1].strip()
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            connection.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
            send_ws(connection, {"op": 0, "d": {"rpcVersion": 1,
                                               "authentication": {"salt": "salt", "challenge": "challenge"}}})
            identify = read_ws(connection)
            subscriptions = identify["d"].get("eventSubscriptions", 0)
            if identify["d"].get("authentication") != authentication("test-password", "salt", "challenge"):
                return
            send_ws(connection, {"op": 2, "d": {"negotiatedRpcVersion": 1}})
            while True:
                request = read_ws(connection)["d"]
                kind = request["requestType"]
                response = {"requestId": request["requestId"], "requestType": kind,
                            "requestStatus": {"result": True, "code": 100}}
                if kind == "GetReplayBufferStatus":
                    response["responseData"] = {"outputActive": True}
                elif kind == "SaveReplayBuffer":
                    send_ws(connection, {"op": 5, "d": {"eventType": "ReplayBufferSaved",
                                                        "eventData": {"savedReplayPath": "C:/Clips/test.mkv"}}})
                elif kind == "Fail":
                    response["requestStatus"] = {"result": False, "code": 601, "comment": "Unknown source"}
                elif kind == "CallVendorRequest":
                    vendor_request = request["requestData"]
                    vendor = vendor_request["vendorName"]
                    operation = vendor_request["requestType"]
                    values = {"success": True, "backtrack": True}
                    response["responseData"] = {"vendorName": vendor, "requestType": operation,
                                                "responseData": values}
                    if operation == "save_backtrack" and subscriptions & 512:
                        send_ws(connection, {"op": 5, "d": {"eventType": "VendorEvent", "eventIntent": 512,
                            "eventData": {"vendorName": vendor, "eventType": "backtrack_saved",
                                          "eventData": vendor_request["requestData"]}}})
                send_ws(connection, {"op": 7, "d": response})
        except (EOFError, OSError, ValueError):
            return


class Transport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), ObsSimulator)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def connection(self, password="test-password"):
        obs = Obs(port=self.server.server_address[1], password=password)
        self.addCleanup(obs.close)
        return obs

    def test_authenticated_real_websocket_connection_and_request(self):
        obs = self.connection()
        obs.connect()
        self.assertTrue(obs.request("GetReplayBufferStatus")["outputActive"])

    def test_wrong_password_is_rejected_and_socket_closed(self):
        obs = self.connection("wrong")
        with self.assertRaises((ObsError, websocket.WebSocketConnectionClosedException)):
            obs.connect()
        self.assertIsNone(obs.ws)

    def test_save_event_before_ack_is_preserved(self):
        obs = self.connection()
        obs.connect()
        obs.request("SaveReplayBuffer")
        events = obs.drain_events()
        self.assertEqual(events[0]["eventData"]["savedReplayPath"], "C:/Clips/test.mkv")
        self.assertEqual(obs.drain_events(), [])

    def test_obs_error_is_reported_instead_of_claiming_success(self):
        obs = self.connection()
        obs.connect()
        with self.assertRaisesRegex(ObsError, "Unknown source"):
            obs.request("Fail")

    def test_aitum_vendor_reply_and_early_event_over_real_websocket(self):
        obs = self.connection()
        obs.connect()
        vertical = AitumBacktrack(obs)
        self.assertTrue(vertical.active())
        vertical.save()
        events = obs.drain_events()
        self.assertEqual(len(events), 1)
        self.assertTrue(vertical.confirms(events[0]))


class SimulatedObs:
    def __init__(self, *args, **kwargs):
        self.pending = []
        self.active = True
        self.seconds = 30
        self.requests = []

    def connect(self):
        pass

    def replay_seconds(self):
        return self.seconds

    def close(self):
        pass

    def request(self, kind, data=None):
        self.requests.append(kind)
        if kind == "GetReplayBufferStatus":
            return {"outputActive": self.active}
        if kind in ("GetInputList", "GetSceneList"):
            return {}
        if kind == "SaveReplayBuffer":
            self.pending.append({"eventType": "ReplayBufferSaved", "eventData": {"savedReplayPath": "C:/Clips/voice.mkv"}})
        return {}

    def drain_events(self):
        result, self.pending = self.pending, []
        return result


def vertical_event(width=1080, height=1920, vendor="aitum-vertical-canvas", kind="backtrack_saved"):
    return {"eventType": "VendorEvent", "eventData": {"vendorName": vendor, "eventType": kind,
            "eventData": {"width": width, "height": height}}}


class SimulatedDualObs(SimulatedObs):
    def __init__(self):
        super().__init__()
        self.backtrack = True
        self.vendor_success = True
        self.ack_only = False
        self.horizontal_failure = False
        self.vendor_calls = []

    def request(self, kind, data=None):
        if kind == "SaveReplayBuffer" and self.horizontal_failure:
            raise ObsError("Horizontal recording drive is full")
        if kind != "CallVendorRequest":
            return super().request(kind, data)
        self.vendor_calls.append(data)
        operation = data["requestType"]
        if operation == "start_backtrack":
            self.backtrack = True
        if operation == "save_backtrack" and self.vendor_success and not self.ack_only:
            dimensions = data["requestData"]
            self.pending.append(vertical_event(dimensions["width"], dimensions["height"]))
        return {"vendorName": data["vendorName"], "requestType": operation,
                "responseData": {"success": self.vendor_success, "backtrack": self.backtrack}}


class Vertical(unittest.TestCase):
    def test_selects_the_requested_vertical_canvas(self):
        obs = SimulatedDualObs()
        vertical = AitumBacktrack(obs, 720, 1280)
        self.assertTrue(vertical.active())
        self.assertEqual(obs.vendor_calls[0]["requestData"], {"width": 720, "height": 1280})
        vertical.save()
        self.assertNotIn("filename", obs.vendor_calls[-1]["requestData"])

    def test_nested_vendor_failure_is_reported(self):
        obs = SimulatedDualObs()
        obs.vendor_success = False
        with self.assertRaisesRegex(ObsError, "no matching"):
            AitumBacktrack(obs).active()

    def test_filters_other_vendors_canvases_and_save_started_events(self):
        vertical = AitumBacktrack(SimulatedDualObs())
        self.assertTrue(vertical.confirms(vertical_event()))
        self.assertFalse(vertical.confirms(vertical_event(width=720, height=1280)))
        self.assertFalse(vertical.confirms(vertical_event(vendor="another-plugin")))
        self.assertFalse(vertical.confirms(vertical_event(kind="backtrack_saving")))
        self.assertFalse(vertical.confirms({"eventType": "ReplayBufferSaved"}))

    def test_stopped_backtrack_is_started_and_verified(self):
        events = queue.Queue()
        engine = Engine(dict(DEFAULTS, voice=False), "", None, events)
        engine.obs = SimulatedDualObs()
        engine.obs.backtrack = False
        engine.setup_vertical()
        self.assertIsNotNone(engine.vertical)
        self.assertTrue(engine.obs.backtrack)
        self.assertIn("start_backtrack", [item["requestType"] for item in engine.obs.vendor_calls])

    def test_disabled_auto_start_does_not_start_vertical(self):
        events = queue.Queue()
        engine = Engine(dict(DEFAULTS, voice=False, start_replay=False), "", None, events)
        engine.obs = SimulatedDualObs()
        engine.obs.backtrack = False
        engine.setup_vertical()
        self.assertIsNone(engine.vertical)
        self.assertNotIn("start_backtrack", [item["requestType"] for item in engine.obs.vendor_calls])

    def test_one_trigger_confirms_both_outputs_with_a_shared_clip_id(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            events = queue.Queue()
            engine = Engine(dict(DEFAULTS), "", None, events)
            engine.obs = SimulatedDualObs()
            engine.vertical = AitumBacktrack(engine.obs)
            engine.request_clip_saves(["Voice command"])
            engine.confirm_events()
            self.assertIsNone(engine.awaiting)
            self.assertIsNone(engine.vertical_awaiting)
            rows = [json.loads(line) for line in (Path(directory)/"clips.jsonl").read_text().splitlines()]
            self.assertEqual([row["orientation"] for row in rows], ["horizontal", "vertical"])
            self.assertEqual(rows[0]["clip_id"], rows[1]["clip_id"])
            self.assertIsNone(rows[1]["file"])  # Aitum's saved event does not provide a filename.
            notifications = list(events.queue)
            self.assertIn(("saved", "C:/Clips/voice.mkv"), notifications)
            self.assertIn(("vertical_saved", "1080×1920"), notifications)

    def test_vertical_ack_alone_does_not_claim_a_saved_clip(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            events = queue.Queue()
            engine = Engine(dict(DEFAULTS), "", None, events)
            engine.obs = SimulatedDualObs()
            engine.obs.ack_only = True
            engine.vertical = AitumBacktrack(engine.obs)
            engine.request_clip_saves(["Voice command"])
            engine.confirm_events()
            self.assertIsNone(engine.awaiting)
            self.assertIsNotNone(engine.vertical_awaiting)
            self.assertFalse(any(kind == "vertical_saved" for kind, _ in list(events.queue)))
            engine.vertical_awaiting["requested"] -= 21
            engine.confirm_events()
            self.assertIsNone(engine.vertical_awaiting)
            self.assertTrue(any("Aitum did not confirm" in str(value) for _, value in list(events.queue)))

    def test_vertical_failure_preserves_horizontal_save(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            events = queue.Queue()
            engine = Engine(dict(DEFAULTS), "", None, events)
            engine.obs = SimulatedDualObs()
            engine.obs.vendor_success = False
            engine.vertical = AitumBacktrack(engine.obs)
            engine.request_clip_saves(["Screen: multikill"])
            engine.confirm_events()
            self.assertIn(("saved", "C:/Clips/voice.mkv"), list(events.queue))
            self.assertFalse(any(kind == "vertical_saved" for kind, _ in list(events.queue)))

    def test_horizontal_failure_still_allows_vertical_save(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            events = queue.Queue()
            engine = Engine(dict(DEFAULTS), "", None, events)
            engine.obs = SimulatedDualObs()
            engine.obs.horizontal_failure = True
            engine.vertical = AitumBacktrack(engine.obs)
            engine.request_clip_saves(["Voice command"])
            engine.confirm_events()
            self.assertIn(("vertical_saved", "1080×1920"), list(events.queue))
            self.assertFalse(any(kind == "saved" for kind, _ in list(events.queue)))

    def test_vertical_disabled_sends_no_vendor_requests(self):
        engine = Engine(dict(DEFAULTS, vertical=False), "", None, queue.Queue())
        engine.obs = SimulatedDualObs()
        engine.setup_vertical()
        engine.request_clip_saves(["Voice command"])
        self.assertEqual(engine.obs.vendor_calls, [])


class Worker(unittest.TestCase):
    def test_hotkey_edit_applies_without_reconnecting_and_still_saves(self):
        from hotkey import Hotkey
        from test_hotkey import FakeUser32
        api = FakeUser32()
        fake = SimulatedObs()
        events = queue.Queue()
        def listener(trigger, log, **kwargs):
            return Hotkey(trigger, log, api, **kwargs)
        def wait_for(predicate):
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                item = events.get(timeout=1)
                if predicate(item):
                    return item
            self.fail("Expected worker event did not arrive")
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)), \
                patch("app.Obs", return_value=fake), patch("app.Hotkey", side_effect=listener):
            engine = Engine(dict(DEFAULTS, voice=False, vertical=False, rules=[]), "", None, events)
            engine.start()
            try:
                wait_for(lambda item: item == ("connected", True))
                custom = {"clip": "Ctrl+Shift+K", "potg": "Alt+F8", "victory": "F14"}
                engine.commands.put(("hotkeys", (True, custom)))
                wait_for(lambda item: item == ("hotkey_status", ("clip", "Ctrl+Shift+K", "Ready")))
                self.assertTrue(engine.is_alive())
                self.assertEqual(engine.config["hotkeys"], dict(custom, teach="F13"))
                self.assertEqual(len(api.unregistered), 4)
                engine.commands.put(("clip", "After hotkey edit"))
                wait_for(lambda item: item[0] == "saved")
                engine.commands.put(("hotkeys", (False, custom)))
                wait_for(lambda item: item == ("hotkey_status", ("clip", "Ctrl+Shift+K", "Disabled")))
                self.assertIsNone(engine.hotkey)
                self.assertTrue(engine.is_alive())
            finally:
                engine.stop_event.set()
                engine.join(timeout=2)

    def test_button_commands_keep_victory_immediate_and_potg_delayed(self):
        engine = Engine(dict(DEFAULTS), "", None, queue.Queue())
        engine.hotkey_trigger("potg")
        engine.hotkey_trigger("victory")
        engine.hotkey_trigger("clip")
        self.assertEqual(engine.commands.get_nowait(),
                         ("delayed_clip", ("Stream Deck: Play of the Game", 25)))
        self.assertEqual(engine.commands.get_nowait(), ("clip", "Stream Deck: Victory Royale"))
        self.assertEqual(engine.commands.get_nowait(), ("clip", "Stream Deck: Clip 30"))

    def test_potg_button_respects_the_configured_delay(self):
        engine = Engine(dict(DEFAULTS, potg_delay=17), "", None, queue.Queue())
        engine.hotkey_trigger("potg")
        self.assertEqual(engine.commands.get_nowait(),
                         ("delayed_clip", ("Stream Deck: Play of the Game", 17)))

    def test_invalid_button_delay_does_not_disable_immediate_clipping(self):
        for invalid in (30, -1, "bad", float("nan")):
            engine = Engine(dict(DEFAULTS, potg_delay=invalid), "", None, queue.Queue())
            engine.hotkey_trigger("potg")
            self.assertTrue(engine.commands.empty())
            engine.hotkey_trigger("victory")
            self.assertEqual(engine.commands.get_nowait(), ("clip", "Stream Deck: Victory Royale"))

    def test_victory_and_delayed_potg_each_save_both_layouts(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)):
            events = queue.Queue()
            fake = SimulatedDualObs()
            config = dict(DEFAULTS, voice=False, hotkey=False, potg_delay=1)
            engine = Engine(config, "", None, events)
            engine.hotkey_trigger("potg")
            engine.hotkey_trigger("victory")
            seen = []
            with patch("app.Obs", return_value=fake):
                engine.start()
                deadline = time.monotonic() + 4
                try:
                    while time.monotonic() < deadline:
                        event = events.get(timeout=2)
                        if event[0] in ("saved", "vertical_saved"):
                            seen.append(event)
                            if len(seen) == 4:
                                break
                finally:
                    engine.stop_event.set()
                    engine.join(timeout=2)
            self.assertEqual([kind for kind, _ in seen], ["saved", "vertical_saved", "saved", "vertical_saved"])
            rows = [json.loads(line) for line in (Path(directory)/"clips.jsonl").read_text().splitlines()]
            self.assertEqual([row["reasons"] for row in rows],
                             [["Stream Deck: Victory Royale"]]*2 + [["Stream Deck: Play of the Game"]]*2)
            self.assertNotEqual(rows[0]["clip_id"], rows[2]["clip_id"])

    def test_end_to_end_trigger_to_confirmed_file_and_journal(self):
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)), patch("app.Obs", SimulatedObs):
            config = dict(DEFAULTS, voice=False, rules=[], vertical=False)
            events = queue.Queue()
            engine = Engine(config, "", None, events)
            engine.commands.put(("clip", "Voice command"))
            engine.start()
            observed = []
            deadline = time.monotonic() + 3
            try:
                while time.monotonic() < deadline:
                    event = events.get(timeout=1)
                    observed.append(event)
                    if event[0] == "saved":
                        break
            finally:
                engine.stop_event.set()
                engine.join(timeout=2)
            self.assertFalse(engine.is_alive())
            self.assertIn(("saved", "C:/Clips/voice.mkv"), observed)
            row = json.loads((Path(directory) / "clips.jsonl").read_text().strip())
            self.assertEqual(row["reasons"], ["Voice command"])
            self.assertEqual(row["file"], "C:/Clips/voice.mkv")

    def test_no_confirmation_means_no_saved_notification(self):
        events = queue.Queue()
        engine = Engine(dict(DEFAULTS), "", None, events)
        engine.obs = SimulatedObs()
        engine.awaiting = {"reasons": ["Voice command"], "requested": time.monotonic()}
        engine.confirm_events()
        self.assertTrue(events.empty())
        self.assertIsNotNone(engine.awaiting)

    def test_expired_confirmation_is_reported_as_uncertain(self):
        events = queue.Queue()
        engine = Engine(dict(DEFAULTS), "", None, events)
        engine.obs = SimulatedObs()
        engine.awaiting = {"reasons": ["Voice command"], "requested": time.monotonic() - 21}
        engine.confirm_events()
        self.assertIsNone(engine.awaiting)
        self.assertIn("did not confirm", events.get_nowait()[1])

    def test_longer_buffer_connects_saves_and_journals_its_configured_length(self):
        fake = SimulatedObs()
        fake.seconds = 60
        events = queue.Queue()
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)), patch("app.Obs", return_value=fake):
            engine = Engine(dict(DEFAULTS, voice=False, hotkey=False, rules=[], vertical=False), "", None, events)
            engine.commands.put(("clip", "Voice command"))
            engine.start()
            messages = []
            deadline = time.monotonic() + 3
            try:
                while time.monotonic() < deadline:
                    item = events.get(timeout=1)
                    messages.append(item)
                    if item[0] == "saved":
                        break
            finally:
                engine.stop_event.set()
                engine.join(timeout=2)
            self.assertIn(("connected", True), messages)
            self.assertIn(("saved", "C:/Clips/voice.mkv"), messages)
            self.assertEqual(engine.replay_length, 60)
            row = json.loads((Path(directory) / "clips.jsonl").read_text())
            self.assertEqual(row["target_duration_seconds"], 60)


if __name__ == "__main__":
    unittest.main()

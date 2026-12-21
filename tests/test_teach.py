import tempfile
from pathlib import Path
import copy
import queue
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from app import DEFAULTS, Engine
from core import ObsError
from hotkey import DEFAULT_HOTKEYS, normalize_hotkeys


class TeachHotkey(unittest.TestCase):
    def engine(self):
        return Engine(copy.deepcopy(DEFAULTS), "synthetic", None, queue.Queue())

    def test_teach_queues_one_frame_request_and_never_a_clip(self):
        engine = self.engine(); engine.config["source"] = "Game Capture"
        engine.hotkey_trigger("teach")
        engine.hotkey_trigger("teach")
        self.assertEqual(engine.commands.get_nowait(), ("snapshot", "Game Capture"))
        self.assertTrue(engine.commands.empty())
        self.assertEqual(engine.scheduler.jobs, [])
        self.assertTrue(engine.snapshot_pending)
        engine.release_snapshot()
        engine.hotkey_trigger("teach")
        self.assertEqual(engine.commands.get_nowait(), ("snapshot", "Game Capture"))

    def test_legacy_three_custom_keys_survive_and_teach_avoids_their_keys(self):
        old = {"clip": "F13", "potg": "F14", "victory": "Ctrl+Shift+F8"}
        keys = normalize_hotkeys(old)
        self.assertEqual({a: keys[a] for a in old}, old)
        self.assertEqual(keys["teach"], "F15")
        self.assertNotIn("teach", old)
        with self.assertRaisesRegex(ValueError, "different shortcuts"):
            normalize_hotkeys(dict(old, teach="F13"))

    def test_selected_source_frame_and_current_scene_fallback_are_captured(self):
        for selected in ["Game Capture", ""]:
            engine = self.engine()
            engine.config.update(source=selected, voice=False, hotkey=False, vertical=False)
            frame = np.full((20, 30, 3), 80, dtype=np.uint8)
            class Obs:
                def __init__(self, *args): self.sources = []
                def connect(self): pass
                def close(self): pass
                def replay_seconds(self): return 30
                def drain_events(self): return []
                def request(self, kind, data=None):
                    if kind == "GetReplayBufferStatus": return {"outputActive": True}
                    if kind == "GetCurrentProgramScene": return {"currentProgramSceneName": "Live Scene"}
                    return {}
                def screenshot(self, source):
                    self.sources.append(source)
                    return frame
            with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)), patch("app.Obs", Obs):
                from trainings import TrainingStore
                engine.trainings = TrainingStore(directory)
                engine.hotkey_trigger("teach")
                engine.start()
                try:
                    deadline = time.monotonic()+2
                    found = None
                    while time.monotonic()<deadline:
                        kind, value = engine.events.get(timeout=2)
                        if kind == "draft_saved":
                            found = value; break
                    self.assertIsNotNone(found)
                    self.assertEqual(found['state'], 'draft')
                    self.assertEqual(found['source'], selected or "Live Scene")
                    np.testing.assert_array_equal(engine.trainings.image(found)[0], frame)
                    self.assertEqual(engine.obs.sources, [selected or "Live Scene"])
                    deadline = time.monotonic()+1
                    while engine.snapshot_pending and time.monotonic()<deadline:
                        time.sleep(.01)
                    self.assertFalse(engine.snapshot_pending)
                    self.assertEqual(engine.scheduler.jobs, [])
                    engine.hotkey_trigger('teach')
                    while time.monotonic() < deadline + 2:
                        kind, value = engine.events.get(timeout=2)
                        if kind == 'draft_saved':
                            self.assertNotEqual(value['id'], found['id'])
                            break
                    else:
                        self.fail('A second capture must not require closing an editor')
                    self.assertEqual(len(engine.trainings.entries()), 2)
                finally:
                    engine.stop_event.set();engine.join(timeout=2)

    def test_screenshot_failure_releases_guard_and_keeps_worker_running(self):
        engine = self.engine(); engine.config.update(voice=False, hotkey=False, vertical=False)
        failed = threading.Event()
        class Obs:
            def __init__(self, *args): pass
            def connect(self): pass
            def close(self): pass
            def replay_seconds(self): return 30
            def drain_events(self): return []
            def request(self, kind, data=None):
                if kind == "GetReplayBufferStatus": return {"outputActive": True}
                if kind == "GetCurrentProgramScene": return {"currentProgramSceneName": "Live"}
                return {}
            def screenshot(self, source):
                failed.set()
                raise ObsError("Synthetic screenshot failure")
        with tempfile.TemporaryDirectory() as directory, patch("app.DATA", Path(directory)), patch("app.Obs", Obs):
            engine.hotkey_trigger("teach");engine.start()
            try:
                self.assertTrue(failed.wait(2))
                deadline = time.monotonic()+1
                while engine.snapshot_pending and time.monotonic()<deadline:
                    time.sleep(.01)
                self.assertFalse(engine.snapshot_pending)
                self.assertTrue(engine.is_alive())
                self.assertTrue(engine.request_snapshot("Retry source"))
            finally:
                engine.stop_event.set();engine.join(timeout=2)


if __name__ == "__main__":
    unittest.main()

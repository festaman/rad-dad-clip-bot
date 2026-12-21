"""OBS control and clip decisions. No game hooks, stream credentials, or cloud APIs."""
from __future__ import annotations

import base64
import hashlib
import heapq
import json
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


def authentication(password: str, salt: str, challenge: str) -> str:
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


class ObsError(RuntimeError):
    pass


class Obs:
    """One worker owns this connection; events can arrive before request replies."""

    def __init__(self, host="127.0.0.1", port=4455, password="", factory=None):
        self.host, self.port, self.password = host, port, password
        self.factory, self.ws = factory, None
        self.events = deque()

    def connect(self):
        if self.factory is None:
            import websocket
            self.factory = websocket.create_connection
        self.ws = self.factory(f"ws://{self.host}:{self.port}", timeout=4, http_no_proxy=[self.host])
        try:
            hello = self._receive()
            if hello.get("op") != 0:
                raise ObsError("OBS did not send a WebSocket v5 greeting.")
            # Outputs (1 << 6) and Vendors (1 << 9) include Aitum Backtrack confirmations.
            data = {"rpcVersion": 1, "eventSubscriptions": 64 | 512}
            challenge = hello["d"].get("authentication")
            if challenge:
                data["authentication"] = authentication(self.password, challenge["salt"], challenge["challenge"])
            self._send({"op": 1, "d": data})
            if self._receive().get("op") != 2:
                raise ObsError("OBS authentication failed. Check the WebSocket password.")
        except Exception:
            self.close()
            raise

    def _receive(self):
        raw = self.ws.recv()
        if not raw:
            raise ObsError("OBS disconnected. Reconnect before saving another clip.")
        return json.loads(raw)

    def _send(self, message):
        self.ws.send(json.dumps(message))

    def request(self, kind, data=None):
        identity = uuid.uuid4().hex
        self._send({"op": 6, "d": {"requestType": kind, "requestId": identity,
                                     "requestData": data or {}}})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            message = self._receive()
            if message.get("op") == 5:
                self.events.append(message["d"])
            elif message.get("op") == 7 and message["d"].get("requestId") == identity:
                response = message["d"]
                status = response["requestStatus"]
                if not status["result"]:
                    raise ObsError(f"{kind}: {status.get('comment') or status.get('code')}")
                return response.get("responseData", {})
        raise ObsError(f"OBS timed out answering {kind}.")

    def drain_events(self):
        import websocket
        self.ws.settimeout(0.015)
        try:
            for _ in range(32):
                try:
                    message = self._receive()
                except websocket.WebSocketTimeoutException:
                    break
                if message.get("op") == 5:
                    self.events.append(message["d"])
        finally:
            self.ws.settimeout(4)
        events = list(self.events)
        self.events.clear()
        return events

    def screenshot(self, source):
        result = self.request("GetSourceScreenshot", {"sourceName": source, "imageFormat": "png",
                                                      "imageWidth": 1280})
        blob = base64.b64decode(result["imageData"].split(",", 1)[-1])
        image = cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ObsError("OBS returned an unreadable screenshot.")
        return image

    def replay_seconds(self):
        mode = self.request("GetProfileParameter", {"parameterCategory": "Output",
                                                    "parameterName": "Mode"})
        section = "AdvOut" if mode.get("parameterValue") == "Advanced" else "SimpleOutput"
        value = self.request("GetProfileParameter", {"parameterCategory": section,
                                                     "parameterName": "RecRBTime"})
        return int(value["parameterValue"])

    def close(self):
        if self.ws:
            self.ws.close()
        self.ws = None


class AitumBacktrack:
    """Aitum's public vendor API. A save acknowledgment is not a saved-file event."""

    vendor = "aitum-vertical-canvas"

    def __init__(self, obs, width=1080, height=1920):
        self.obs, self.width, self.height = obs, int(width), int(height)

    def request(self, kind):
        outer = self.obs.request("CallVendorRequest", {
            "vendorName": self.vendor, "requestType": kind,
            "requestData": {"width": self.width, "height": self.height}})
        response = outer.get("responseData", {})
        if response.get("success") is not True:
            raise ObsError(f"Aitum {kind}: no matching {self.width}×{self.height} canvas or request failed.")
        return response

    def active(self):
        return self.request("status").get("backtrack") is True

    def start(self):
        self.request("start_backtrack")

    def save(self):
        # Omit filename to preserve the user's Aitum filename format.
        self.request("save_backtrack")

    def confirms(self, event):
        if event.get("eventType") != "VendorEvent":
            return False
        vendor = event.get("eventData", {})
        data = vendor.get("eventData", {})
        return (vendor.get("vendorName") == self.vendor
                and vendor.get("eventType") == "backtrack_saved"
                and data.get("width") == self.width and data.get("height") == self.height)


@dataclass(order=True)
class ClipJob:
    due: float
    reason: str = field(compare=False)


class ClipQueue:
    """Each trigger keeps its own deadline; a delayed banner cannot delay a voice clip."""

    def __init__(self):
        self.jobs = []
        self.last = {}

    def schedule(self, reason, now, delay=0, cooldown=2, unique=False):
        if unique and any(job.reason == reason for job in self.jobs):
            return False
        if now - self.last.get(reason, float("-inf")) < cooldown:
            return False
        self.last[reason] = now
        heapq.heappush(self.jobs, ClipJob(now + max(0, delay), reason))
        return True

    def pop_due(self, now):
        reasons = []
        while self.jobs and self.jobs[0].due <= now:
            reasons.append(heapq.heappop(self.jobs).reason)
        return reasons


@dataclass
class Rule:
    name: str
    source: str
    template: str
    roi: list[int]
    frame_size: list[int]
    threshold: float = .92
    hits: int = 2
    cooldown: float = 20
    delay: float = 0
    search_roi: list[int] | None = None

    def validate(self):
        if not self.name.strip() or not self.source.strip():
            raise ValueError("A trigger needs a name and an OBS source.")
        if len(self.roi) != 4 or len(self.frame_size) != 2:
            raise ValueError("Invalid screen region.")
        x, y, w, h = self.roi
        fw, fh = self.frame_size
        if min(w, h) < 8 or min(x, y) < 0 or x + w > fw or y + h > fh:
            raise ValueError("Select a rectangle at least 8 pixels wide and tall inside the picture.")
        if self.search_roi is not None:
            if not isinstance(self.search_roi, (list, tuple)) or len(self.search_roi) != 4 or any(
                    not isinstance(value, int) or isinstance(value, bool) for value in self.search_roi):
                raise ValueError("The watch area needs four whole-pixel coordinates.")
            sx, sy, sw, sh = self.search_roi
            if min(sx, sy) < 0 or min(sw, sh) < 8 or sx + sw > fw or sy + sh > fh:
                raise ValueError("Draw a watch area at least 8 pixels wide and tall inside the picture.")
            if sw < w or sh < h:
                raise ValueError("The watch area must be at least as wide and tall as the notification graphic.")
        if not .5 <= self.threshold <= .999 or not 1 <= self.hits <= 10:
            raise ValueError("Use a match threshold from 0.5 to 0.999 and 1–10 matching frames.")
        if not 0 <= self.delay < 30 or not 1 <= self.cooldown <= 600:
            raise ValueError("Delay must be less than the 30-second replay; cooldown must be 1–600 seconds.")


class Detector:
    def __init__(self, rule: Rule, directory: Path):
        rule.validate()
        self.rule = rule
        self.template = cv2.imread(str(directory / rule.template), cv2.IMREAD_GRAYSCALE)
        if self.template is None:
            raise ValueError(f"Missing trigger image: {rule.template}")
        if float(self.template.std()) < 8:
            raise ValueError("Select lettering or a distinct icon; this rectangle is too uniform.")
        if (self.template.shape[1], self.template.shape[0]) != tuple(rule.roi[2:]):
            raise ValueError("The saved trigger image does not match its rectangle. Teach it again.")
        self.reset()

    def reset(self):
        self.streak = 0
        self.latched = False
        self.absent_since = None
        self.last_fired = float("-inf")
        self.score = 0.

    def update(self, frame, now):
        fw, fh = self.rule.frame_size
        actual_h, actual_w = frame.shape[:2]
        if abs((actual_w / actual_h) / (fw / fh) - 1) > .015:
            raise ValueError(f"{self.rule.name}: picture shape changed. Teach this trigger again.")
        if (actual_w, actual_h) != (fw, fh):
            frame = cv2.resize(frame, (fw, fh), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if self.rule.search_roi is None:
            # Preserve the original near-template search for old and default rules.
            x, y, w, h = self.rule.roi
            margin = 4
            region = gray[max(0, y-margin):min(fh, y+h+margin), max(0, x-margin):min(fw, x+w+margin)]
        else:
            x, y, w, h = self.rule.search_roi
            # Explicit watch areas have hard edges: matches must fit entirely inside.
            region = gray[y:y+h, x:x+w]
        if float(region.std()) < 2:
            self.score = 0.
        else:
            scores = cv2.matchTemplate(region, self.template, cv2.TM_CCOEFF_NORMED)
            self.score = float(np.nan_to_num(scores, nan=0., posinf=0., neginf=0.).max())
        if self.score >= self.rule.threshold:
            self.absent_since = None
            self.streak += 1
            if not self.latched and self.streak >= self.rule.hits:
                self.latched = True
                if now - self.last_fired >= self.rule.cooldown:
                    self.last_fired = now
                    return True
        else:
            self.streak = 0
            if self.absent_since is None:
                self.absent_since = now
            if now - self.absent_since >= 1:
                self.latched = False
        return False


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", "")))


def phrase_present(text, phrase="computer clip that"):
    words, target = normalize(text), normalize(phrase)
    return bool(target) and f" {target} " in f" {words} "


class VoiceLatch:
    """A partial result and its final result represent one utterance, not two clips."""

    def __init__(self, phrase):
        self.phrase = phrase
        self.fired = False

    def feed(self, text, final=False):
        trigger = not self.fired and phrase_present(text, self.phrase)
        if trigger:
            self.fired = True
        if final:
            self.fired = False
        return trigger


def save_json(path: Path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)

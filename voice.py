"""Local microphone recognition. Only the selected input is opened; audio is not saved."""
import json
import queue
import threading
import time
from pathlib import Path

from core import VoiceLatch, normalize


class Voice(threading.Thread):
    def __init__(self, device, phrase, model_path: Path, trigger, log):
        super().__init__(daemon=True)
        self.device, self.phrase, self.model_path = device, phrase, model_path
        self.trigger, self.log = trigger, log
        self.stop_event = threading.Event()

    def run(self):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
            if not (self.model_path / "am").is_dir():
                raise ValueError("Voice model is not ready. Wait for its download or reopen the bot with internet access.")
            SetLogLevel(-1)
            self.log("Loading local voice recognition…")
            model = Model(str(self.model_path))
            info = sd.query_devices(self.device, "input")
            rate = int(info["default_samplerate"])
            recognizer = KaldiRecognizer(model, rate, json.dumps([normalize(self.phrase), "[unk]"]))
            latch = VoiceLatch(self.phrase)
            chunks = queue.Queue(maxsize=30)
            overflow = threading.Event()

            def audio_callback(indata, frames, timing, status):
                if status:
                    overflow.set()
                try:
                    chunks.put_nowait((time.monotonic(), bytes(indata)))
                except queue.Full:
                    overflow.set()

            with sd.RawInputStream(device=self.device, samplerate=rate, dtype="int16",
                                   channels=1, blocksize=max(512, rate // 10), callback=audio_callback):
                self.log(f'Listening to {info["name"]}: “{self.phrase}”.')
                while not self.stop_event.is_set():
                    if overflow.is_set():
                        self.log("Microphone is falling behind; stale audio was dropped. Voice may miss a command.")
                        overflow.clear()
                    try:
                        captured, chunk = chunks.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if time.monotonic() - captured > 1:
                        recognizer.Reset()
                        latch = VoiceLatch(self.phrase)
                        continue
                    final = bool(recognizer.AcceptWaveform(chunk))
                    result = json.loads(recognizer.Result() if final else recognizer.PartialResult())
                    text = result.get("text" if final else "partial", "")
                    if latch.feed(text, final):
                        self.trigger()
        except Exception as error:
            self.log(f"VOICE OFF: {error}")

    def stop(self):
        self.stop_event.set()

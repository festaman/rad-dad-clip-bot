"""Rad Dad Clip Bot: Windows / OBS companion with teachable screen triggers."""
from __future__ import annotations

import copy
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import cv2
from PIL import Image, ImageTk

from core import AitumBacktrack, ClipQueue, Detector, Obs, ObsError, Rule, normalize, save_json
from hotkey import ACTION_TITLES, DEFAULT_HOTKEYS, Hotkey, normalize_hotkeys
from hotkey_capture import CaptureWindow
from voice import Voice
from app_paths import ROOT, STATE, DATA, MODEL, VERSION, FROZEN, UPDATE_CACHE
from credentials import PasswordStore

DEFAULTS = {"host": "127.0.0.1", "port": 4455, "source": "", "phrase": "computer clip that",
            "device_name": "", "voice": True, "start_replay": True, "rules": [],
            "vertical": True, "vertical_width": 1080, "vertical_height": 1920, "hotkey": True,
            "potg_delay": 25, "hotkeys": dict(DEFAULT_HOTKEYS), "settings_version": 8,
            "remember_password": True, "auto_connect": True, "auto_update": True}


def migrate_settings(saved, warnings=None):
    """Carry existing settings forward and lengthen the former default POTG timer."""
    if not isinstance(saved, dict):
        raise ValueError("Settings must be an object.")
    config = copy.deepcopy(DEFAULTS)
    config.update({key: copy.deepcopy(value) for key, value in saved.items() if key in DEFAULTS})
    try:
        old_version = int(saved.get("settings_version", 0))
    except (TypeError, ValueError):
        old_version = 0
    if old_version < 5:
        if config["potg_delay"] == 20:
            config["potg_delay"] = 25
        for rule in config["rules"]:
            if not isinstance(rule, dict):
                continue
            name = normalize(str(rule.get("name", "")))
            if rule.get("delay") == 20 and any(
                    phrase in name for phrase in ("play of the game", "play of game", "best play", "potg")):
                rule["delay"] = 25
    try:
        config["hotkeys"] = normalize_hotkeys(config["hotkeys"])
    except (TypeError, ValueError):
        config["hotkeys"] = dict(DEFAULT_HOTKEYS)
        if warnings is not None:
            warnings.append("Invalid saved hotkeys were reset to the default shortcuts.")
    config["settings_version"] = 8
    return config


class Engine(threading.Thread):
    def __init__(self, config, password, microphone, events):
        super().__init__(daemon=True)
        self.config = copy.deepcopy(config)
        self.password, self.microphone, self.events = password, microphone, events
        self.commands = queue.Queue()
        self.stop_event = threading.Event()
        self.voice = None
        self.hotkey = None
        self.obs = None
        self.detectors = []
        self.scheduler = ClipQueue()
        self.awaiting = None
        self.vertical = None
        self.vertical_awaiting = None
        self.replay_length = None
        self.snapshot_lock = threading.Lock()
        self.snapshot_pending = False

    def emit(self, kind, value=None):
        self.events.put((kind, value))

    def log(self, text):
        self.emit("log", text)

    def load_rules(self, rules):
        detectors = []
        for values in rules:
            try:
                detectors.append(Detector(Rule(**values), DATA))
            except Exception as error:
                self.log(f"SCREEN TRIGGER OFF: {values.get('name', '?')}: {error}")
        self.detectors = detectors
        self.log(f"{len(detectors)} screen trigger(s) ready.")

    def queue_clip(self, reason, delay=0, unique=False):
        now = time.monotonic()
        if self.scheduler.schedule(reason, now, delay, unique=unique):
            self.log(f"Clip requested: {reason}" + (f"; saving in {delay:g}s." if delay else "."))
            return True
        if unique:
            self.log(f"Already queued: {reason}. Keeping its original save time.")
        return False

    def hotkey_trigger(self, action, origin="Stream Deck"):
        if action == "potg":
            try:
                delay = float(self.config.get("potg_delay", 25))
                if not 1 <= delay < 30:
                    raise ValueError("Use a Play of the Game delay from 1 to less than 30 seconds.")
            except (TypeError, ValueError) as error:
                self.log(f"PLAY OF THE GAME BUTTON OFF: {error}")
                return
            self.commands.put(("delayed_clip", (f"{origin}: Play of the Game", delay)))
        elif action == "victory":
            self.commands.put(("clip", f"{origin}: Victory Royale"))
        elif action == "clip":
            self.commands.put(("clip", f"{origin}: Clip 30"))
        elif action == "teach":
            self.request_snapshot(self.config.get("source", ""))

    def request_snapshot(self, source=""):
        with self.snapshot_lock:
            if self.snapshot_pending:
                self.log("A teaching capture is already open or pending. Finish or close it before capturing another frame.")
                return False
            self.snapshot_pending = True
        self.commands.put(("snapshot", source))
        return True

    def release_snapshot(self):
        with self.snapshot_lock:
            self.snapshot_pending = False

    def configure_hotkeys(self, enabled, bindings):
        bindings = normalize_hotkeys(bindings)
        self.config.update(hotkey=enabled, hotkeys=bindings)
        if enabled:
            if self.hotkey and self.hotkey.is_alive():
                self.hotkey.reconfigure(bindings)
            else:
                self.hotkey = Hotkey(self.hotkey_trigger, self.log, bindings=bindings,
                                     status=lambda action, label, state: self.emit(
                                         "hotkey_status", (action, label, state)))
                self.hotkey.start()
        else:
            if self.hotkey:
                self.hotkey.stop()
                self.hotkey.join(timeout=1)
                if self.hotkey.is_alive():
                    raise RuntimeError("The hotkey listener is still stopping. Disconnect before retrying.")
                self.hotkey = None
            for action, label in bindings.items():
                self.emit("hotkey_status", (action, label, "Disabled"))

    def journal(self, pending, orientation, path=None):
        record = {"saved_at": datetime.now(timezone.utc).isoformat(), "file": path,
                  "reasons": pending["reasons"],
                  "target_duration_seconds": self.replay_length if orientation == "horizontal" else None,
                  "orientation": orientation, "clip_id": pending.get("clip_id")}
        if orientation == "vertical":
            record.update(width=self.vertical.width, height=self.vertical.height)
        try:
            with (DATA / "clips.jsonl").open("a", encoding="utf-8") as output:
                output.write(json.dumps(record) + "\n")
        except OSError as error:
            self.log(f"Clip saved, but its log entry could not be written: {error}")

    def setup_vertical(self):
        if not self.config.get("vertical", False):
            return
        adapter = AitumBacktrack(self.obs, self.config.get("vertical_width", 1080),
                                self.config.get("vertical_height", 1920))
        try:
            if not adapter.active():
                if not self.config["start_replay"]:
                    raise ObsError("Start Backtrack in Aitum Vertical, then reconnect.")
                adapter.start()
                deadline = time.monotonic() + 4
                while not self.stop_event.is_set():
                    if adapter.active():
                        break
                    if time.monotonic() >= deadline:
                        raise ObsError("Backtrack did not start. Check Aitum's Backtrack settings.")
                    self.stop_event.wait(.1)
                if self.stop_event.is_set():
                    return
                self.log("Vertical Backtrack started. Allow its configured duration to build a full vertical clip.")
            self.vertical = adapter
            self.log(f"VERTICAL READY: Aitum {adapter.width}×{adapter.height}. "
                     "Set Backtrack duration in Aitum to match OBS; its API does not report the configured duration.")
        except ObsError as error:
            self.log(f"VERTICAL OFF: {error} Horizontal clipping remains available.")

    def request_clip_saves(self, reasons):
        clip_id = uuid.uuid4().hex
        try:
            if not self.obs.request("GetReplayBufferStatus")["outputActive"]:
                raise ObsError("Replay Buffer is stopped. Start it in OBS before requesting another clip.")
            self.awaiting = {"reasons": reasons, "requested": time.monotonic(), "clip_id": clip_id}
            self.obs.request("SaveReplayBuffer")
            self.log("Horizontal save requested; waiting for OBS confirmation…")
        except ObsError as error:
            self.awaiting = None
            self.log(f"HORIZONTAL CLIP MISSED: {error}")
        if self.vertical:
            try:
                if not self.vertical.active():
                    raise ObsError("Backtrack is stopped. Start it in Aitum before requesting another clip.")
                self.vertical_awaiting = {"reasons": reasons, "requested": time.monotonic(), "clip_id": clip_id}
                self.vertical.save()
                self.log("Vertical save requested; waiting for Aitum confirmation…")
            except ObsError as error:
                self.vertical_awaiting = None
                self.log(f"VERTICAL CLIP MISSED: {error}")
        elif self.config.get("vertical", False):
            self.log("VERTICAL CLIP MISSED: Aitum was unavailable at connection. Check its settings and reconnect.")

    def confirm_events(self):
        for event in self.obs.drain_events():
            if event.get("eventType") == "ReplayBufferSaved" and self.awaiting:
                path = event["eventData"]["savedReplayPath"]
                self.log(f"SAVED HORIZONTAL: {path}")
                self.emit("saved", path)
                self.journal(self.awaiting, "horizontal", path)
                self.awaiting = None
            if self.vertical and self.vertical_awaiting and self.vertical.confirms(event):
                self.log("SAVED VERTICAL: Aitum confirmed Backtrack. The file is in your Aitum Backtrack folder.")
                self.journal(self.vertical_awaiting, "vertical")
                self.emit("vertical_saved", f"{self.vertical.width}×{self.vertical.height}")
                self.vertical_awaiting = None
        if self.awaiting and time.monotonic() - self.awaiting["requested"] > 20:
            self.log("Horizontal save was requested, but OBS did not confirm a file. Check the OBS recording folder before retrying.")
            self.awaiting = None
        if self.vertical_awaiting and time.monotonic() - self.vertical_awaiting["requested"] > 20:
            self.log("Vertical save was requested, but Aitum did not confirm a file. Check its Backtrack folder before retrying.")
            self.vertical_awaiting = None

    def run(self):
        try:
            self.obs = Obs(self.config["host"], self.config["port"], self.password)
            self.obs.connect()
            self.log("Connected to OBS.")
            status = self.obs.request("GetReplayBufferStatus")
            started_here = False
            if not status["outputActive"]:
                if not self.config["start_replay"]:
                    raise ObsError("Start Replay Buffer in OBS, then reconnect.")
                self.obs.request("StartReplayBuffer")
                started_here = True
                self.log("Replay buffer started. Allow its configured duration to build a full clip.")
            try:
                seconds = self.obs.replay_seconds()
            except (ObsError, KeyError, TypeError, ValueError):
                seconds = None
            if seconds is None:
                self.log("Could not read the replay length. Clips follow the buffer durations set in OBS and Aitum.")
            else:
                self.replay_length = seconds
                self.log(f"Horizontal replay length: {seconds}s. Match the vertical duration in Aitum settings.")
            self.setup_vertical()
            inputs = self.obs.request("GetInputList").get("inputs", [])
            scenes = self.obs.request("GetSceneList").get("scenes", [])
            names = sorted({item["inputName"] for item in inputs} | {item["sceneName"] for item in scenes})
            self.emit("sources", names)
            self.load_rules(self.config["rules"])
            self.configure_hotkeys(self.config.get("hotkey", True), self.config.get("hotkeys"))
            self.emit("connected", True)
            if self.config["voice"]:
                self.voice = Voice(self.microphone, self.config["phrase"], MODEL,
                                   lambda: self.commands.put(("clip", "Voice command")), self.log)
                self.voice.start()
            next_scan = 0.
            next_scores = 0.
            disabled = set()
            began = time.monotonic() if started_here else None
            while not self.stop_event.is_set():
                for _ in range(20):
                    try:
                        kind, value = self.commands.get_nowait()
                    except queue.Empty:
                        break
                    if kind == "clip":
                        self.queue_clip(value)
                    elif kind == "delayed_clip":
                        reason, delay = value
                        self.queue_clip(reason, delay, unique=True)
                    elif kind == "reload":
                        self.load_rules(value)
                        disabled.clear()
                    elif kind == "hotkeys":
                        try:
                            self.configure_hotkeys(*value)
                        except (TypeError, ValueError, RuntimeError) as error:
                            self.log(f"HOTKEY UPDATE FAILED: {error}")
                    elif kind == "snapshot":
                        try:
                            source = value.strip() or self.obs.request("GetCurrentProgramScene")["currentProgramSceneName"]
                            frame = self.obs.screenshot(source)
                            self.emit("snapshot", (frame, source))
                            self.log(f"Teaching frame captured from OBS source: {source}.")
                        except (ObsError, KeyError, TypeError, ValueError) as error:
                            self.release_snapshot()
                            self.log(f"TEACH CAPTURE FAILED: {error}. Clipping remains available; try capturing again.")
                self.confirm_events()
                now = time.monotonic()
                if not self.awaiting and not self.vertical_awaiting:
                    reasons = self.scheduler.pop_due(now)
                    if reasons:
                        if began is not None and (self.replay_length is None or now - began < self.replay_length):
                            self.log("Buffer is still warming; this clip may be shorter than its configured duration.")
                        self.request_clip_saves(reasons)
                if self.detectors and now >= next_scan:
                    frames = {}
                    scores = []
                    for detector in self.detectors:
                        rule = detector.rule
                        if rule.name in disabled:
                            continue
                        try:
                            if rule.source not in frames:
                                active = self.obs.request("GetSourceActive", {"sourceName": rule.source})["videoActive"]
                                frames[rule.source] = self.obs.screenshot(rule.source) if active else None
                            frame = frames[rule.source]
                            if frame is None:
                                detector.reset()
                                continue
                            if detector.update(frame, time.monotonic()):
                                self.queue_clip(f"Screen: {rule.name}", rule.delay)
                            scores.append(f"{rule.name}: {detector.score:.2f}")
                        except (ValueError, ObsError) as error:
                            self.log(f"SCREEN TRIGGER OFF: {error}")
                            disabled.add(rule.name)
                    if now >= next_scores:
                        self.emit("scores", " | ".join(scores))
                        next_scores = now + 1
                    next_scan = time.monotonic() + .33
                self.stop_event.wait(.025)
        except Exception as error:
            self.log(f"BOT STOPPED: {error}")
        finally:
            if self.hotkey:
                self.hotkey.stop()
                self.hotkey.join(timeout=1)
            if self.voice:
                self.voice.stop()
                self.voice.join(timeout=2)
            if self.awaiting or self.vertical_awaiting:
                self.log("A save was pending when the bot stopped. Check the OBS recording and Aitum Backtrack folders.")
            if self.scheduler.jobs:
                self.log(f"Cancelled {len(self.scheduler.jobs)} pending automatic clip(s).")
            if self.obs:
                self.obs.close()
            self.emit("connected", False)
            self.log("Bot disconnected. Replay Buffer and Backtrack can continue running in OBS.")


class TeachWindow(tk.Toplevel):
    def __init__(self, parent, frame, source, on_save):
        super().__init__(parent)
        self.title("Teach a screen trigger")
        self.frame, self.source, self.on_save = frame, source, on_save
        h, w = frame.shape[:2]
        scale = min(1., 1050 / w, 650 / h)
        self.scale = scale
        shown = cv2.resize(frame, (round(w*scale), round(h*scale)))
        self.photo = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(shown, cv2.COLOR_BGR2RGB)))
        ttk.Label(self, text="Drag a tight box around distinct lettering or an icon. Avoid moving background.").pack(pady=8)
        self.canvas = tk.Canvas(self, width=shown.shape[1], height=shown.shape[0], highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.start = None
        self.rectangle = None
        self.canvas.bind("<ButtonPress-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.drag)
        settings = ttk.Frame(self, padding=10)
        settings.pack(fill="x")
        self.name = tk.StringVar(value="COD multikill")
        self.threshold = tk.StringVar(value="0.92")
        self.delay = tk.StringVar(value="0")
        for column, (label, variable, width) in enumerate([
            ("Trigger name", self.name, 28), ("Match threshold", self.threshold, 8),
            ("Save delay (seconds)", self.delay, 8)]):
            group = ttk.Frame(settings)
            group.grid(row=0, column=column, padx=6, sticky="w")
            ttk.Label(group, text=label).pack(anchor="w")
            ttk.Entry(group, textvariable=variable, width=width).pack()
        ttk.Button(settings, text="Save trigger", command=self.save).grid(row=0, column=3, padx=12)
        ttk.Label(self, text="Multikill / victory: delay 0. Best Play / Play of the Game: start at 25 seconds; test the full replay.").pack(pady=(0, 10))
        self.transient(parent)

    def begin(self, event):
        self.start = (event.x, event.y)
        if self.rectangle is not None:
            self.canvas.delete(self.rectangle)
        self.rectangle = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                       outline="#ff238b", width=3)

    def drag(self, event):
        if self.start:
            self.canvas.coords(self.rectangle, *self.start, event.x, event.y)

    def save(self):
        if self.rectangle is None:
            messagebox.showinfo("Select graphic", "Drag a rectangle around the graphic first.", parent=self)
            return
        try:
            x1, y1, x2, y2 = self.canvas.coords(self.rectangle)
            height, width = self.frame.shape[:2]
            x1, x2 = sorted((max(0, min(width, round(x1/self.scale))), max(0, min(width, round(x2/self.scale)))))
            y1, y2 = sorted((max(0, min(height, round(y1/self.scale))), max(0, min(height, round(y2/self.scale)))))
            relative = f"templates/{uuid.uuid4().hex}.png"
            rule = Rule(self.name.get().strip(), self.source, relative, [x1, y1, x2-x1, y2-y1],
                        [width, height], threshold=float(self.threshold.get()), delay=float(self.delay.get()))
            rule.validate()
            image = self.frame[y1:y2, x1:x2]
            if float(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).std()) < 8:
                raise ValueError("This region is too uniform. Include distinct lettering or an icon.")
            if not cv2.imwrite(str(DATA / relative), image):
                raise OSError("Could not save the trigger image.")
            try:
                self.on_save(rule)
            except Exception:
                (DATA / relative).unlink(missing_ok=True)
                raise
            self.destroy()
        except Exception as error:
            messagebox.showerror("Cannot save trigger", str(error), parent=self)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Rad Dad Clip Bot {VERSION}")
        self.geometry("1000x960")
        self.minsize(820, 620)
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "templates").mkdir(exist_ok=True)
        self.config = copy.deepcopy(DEFAULTS)
        settings_warnings = []
        if (DATA / "settings.json").exists():
            try:
                self.config = migrate_settings(json.loads((DATA / "settings.json").read_text(encoding="utf-8")),
                                               settings_warnings)
            except (OSError, TypeError, ValueError):
                messagebox.showwarning("Settings", "Saved settings could not be read. Defaults were loaded.")
        logo = ROOT / "assets" / "profile_logo.png"
        if logo.exists():
            try:
                self.window_logo = ImageTk.PhotoImage(Image.open(logo).resize((64, 64)))
                self.iconphoto(True, self.window_logo)
            except (OSError, tk.TclError):
                pass
        self.events = queue.Queue()
        self.engine = None
        self.connected = False
        self.closing = False
        self.auto_retry = self.config["auto_connect"] and (DATA / "settings.json").exists()
        self.retry_at = 0
        self.retry_delay = 10
        self.password_store = PasswordStore(DATA / "credentials")
        self.pending_update = None
        self.update_busy = False
        self.update_cancel = threading.Event()
        self.model_busy = False
        self.teach_window = None
        self.capture_window = None
        self.microphones = {"Default input": None}
        self.build_ui()
        self.load_password()
        self.password_endpoint = (self.host.get(), self.port.get())
        self.host.trace_add("write", self.endpoint_changed)
        self.port.trace_add("write", self.endpoint_changed)
        for warning in settings_warnings:
            self.log(warning)
        self.refresh_microphones()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)
        self.after(1000, self.auto_connect_tick)
        self.after(1500, self.prepare_voice_model)
        if FROZEN and self.config["auto_update"]:
            self.after(3000, self.check_updates)

    def build_ui(self):
        # A scrollable form keeps the extra hotkey fields usable on 1080p/laptop screens.
        canvas = tk.Canvas(self, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        outer = ttk.Frame(canvas, padding=18)
        window = canvas.create_window((0, 0), window=outer, anchor="nw")
        outer.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        self.form_canvas = canvas
        self.bind("<MouseWheel>", self.scroll_form, add="+")
        ttk.Label(outer, text="RAD DAD  /  CLIP BOT", font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(outer, text='Say “Computer, clip that” → save your OBS / Aitum replay buffers.').pack(anchor="w", pady=(3, 14))
        connection = ttk.LabelFrame(outer, text="OBS connection", padding=10)
        connection.pack(fill="x")
        self.host = tk.StringVar(value=self.config["host"])
        self.port = tk.StringVar(value=str(self.config["port"]))
        self.password = tk.StringVar()
        for column, (label, variable, width) in enumerate([
            ("Host", self.host, 19), ("Port", self.port, 7), ("OBS WebSocket password", self.password, 28)]):
            ttk.Label(connection, text=label).grid(row=0, column=column, padx=5, sticky="w")
            ttk.Entry(connection, textvariable=variable, width=width,
                      show="•" if variable is self.password else "").grid(row=1, column=column, padx=5, sticky="w")
        self.start_button = ttk.Button(connection, text="Connect & start bot", command=self.start_bot)
        self.start_button.grid(row=1, column=3, padx=10)
        self.stop_button = ttk.Button(connection, text="Disconnect", command=self.stop_bot, state="disabled")
        self.stop_button.grid(row=1, column=4)
        self.start_replay = tk.BooleanVar(value=self.config["start_replay"])
        ttk.Checkbutton(connection, text="Start Replay Buffer / Backtrack if stopped", variable=self.start_replay).grid(
            row=2, column=0, columnspan=5, pady=(8, 0), sticky="w")
        self.vertical_enabled = tk.BooleanVar(value=self.config["vertical"])
        ttk.Checkbutton(connection, text="Also clip Aitum Vertical (Backtrack)", variable=self.vertical_enabled).grid(
            row=3, column=0, columnspan=2, pady=(8, 0), sticky="w")
        dimensions = ttk.Frame(connection)
        dimensions.grid(row=3, column=2, columnspan=3, pady=(8, 0), sticky="w")
        ttk.Label(dimensions, text="Vertical canvas").pack(side="left")
        self.vertical_width = tk.StringVar(value=str(self.config["vertical_width"]))
        self.vertical_height = tk.StringVar(value=str(self.config["vertical_height"]))
        ttk.Entry(dimensions, textvariable=self.vertical_width, width=6).pack(side="left", padx=(8, 3))
        ttk.Label(dimensions, text="×").pack(side="left")
        ttk.Entry(dimensions, textvariable=self.vertical_height, width=6).pack(side="left", padx=3)
        delay_settings = ttk.Frame(connection)
        delay_settings.grid(row=4, column=0, columnspan=5, pady=(8, 0), sticky="w")
        ttk.Label(delay_settings, text="Play of the Game button delay").pack(side="left")
        self.potg_delay = tk.StringVar(value=str(self.config["potg_delay"]))
        ttk.Entry(delay_settings, textvariable=self.potg_delay, width=6).pack(side="left", padx=8)
        ttk.Label(delay_settings, text="seconds — press at the Best Play / POTG title (25s default)").pack(side="left")
        self.remember_password = tk.BooleanVar(value=self.config["remember_password"])
        self.auto_connect = tk.BooleanVar(value=self.config["auto_connect"])
        self.auto_update = tk.BooleanVar(value=self.config["auto_update"])
        ttk.Checkbutton(connection, text="Remember password (encrypted for this Windows account)",
                        variable=self.remember_password).grid(row=5, column=0, columnspan=5, sticky="w", pady=(8, 0))
        ttk.Checkbutton(connection, text="Automatically connect when opened; retry if OBS is not ready",
                        variable=self.auto_connect).grid(row=6, column=0, columnspan=5, sticky="w")
        ttk.Checkbutton(connection, text="Download updates automatically; install after I close the bot",
                        variable=self.auto_update).grid(row=7, column=0, columnspan=5, sticky="w")
        maintenance = ttk.Frame(connection)
        maintenance.grid(row=8, column=0, columnspan=5, sticky="w", pady=(6, 0))
        ttk.Button(maintenance, text="Save connection", command=self.save_settings).pack(side="left")
        ttk.Button(maintenance, text="Forget password", command=self.forget_password).pack(side="left", padx=6)
        ttk.Button(maintenance, text="Check for updates", command=self.check_updates).pack(side="left")
        ttk.Button(maintenance, text="Import old settings…", command=self.import_settings).pack(side="left", padx=6)
        shortcuts = ttk.LabelFrame(outer, text="Stream Deck / keyboard hotkeys", padding=10)
        shortcuts.pack(fill="x", pady=(10, 0))
        self.hotkey_enabled = tk.BooleanVar(value=self.config["hotkey"])
        ttk.Checkbutton(shortcuts, text="Enable global hotkeys while the bot is connected",
                        variable=self.hotkey_enabled).grid(row=0, column=0, columnspan=4, sticky="w")
        self.hotkey_vars, self.hotkey_status = {}, {}
        for row, action in enumerate(("potg", "victory", "clip", "teach"), start=1):
            ttk.Label(shortcuts, text=ACTION_TITLES[action]).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
            variable = tk.StringVar(value=self.config["hotkeys"][action])
            self.hotkey_vars[action] = variable
            ttk.Entry(shortcuts, textvariable=variable, width=26).grid(row=row, column=1, sticky="ew", pady=3)
            ttk.Button(shortcuts, text="Capture…", command=lambda name=action: self.capture_hotkey(name)).grid(
                row=row, column=2, padx=8, pady=3)
            state = tk.StringVar(value="Connect to activate")
            self.hotkey_status[action] = state
            ttk.Label(shortcuts, textvariable=state, wraplength=350).grid(row=row, column=3, sticky="w")
        shortcuts.columnconfigure(3, weight=1)
        shortcut_controls = ttk.Frame(shortcuts)
        shortcut_controls.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        ttk.Button(shortcut_controls, text="Apply hotkeys", command=self.apply_hotkeys).pack(side="left")
        ttk.Button(shortcut_controls, text="Reset to defaults", command=self.reset_hotkeys).pack(side="left", padx=8)
        self.hotkey_notice = tk.StringVar(value="Capture or type a shortcut, then Apply hotkeys. Set the same combination on its Stream Deck button.")
        ttk.Label(shortcuts, textvariable=self.hotkey_notice, wraplength=860).grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))
        voice = ttk.LabelFrame(outer, text="Voice command", padding=10)
        voice.pack(fill="x", pady=10)
        self.voice_enabled = tk.BooleanVar(value=self.config["voice"])
        ttk.Checkbutton(voice, text="Enable microphone", variable=self.voice_enabled).grid(row=0, column=0, sticky="w")
        self.device = tk.StringVar(value=self.config["device_name"] or "Default input")
        self.device_combo = ttk.Combobox(voice, textvariable=self.device, state="readonly", width=48)
        self.device_combo.grid(row=0, column=1, padx=8, sticky="w")
        ttk.Button(voice, text="Refresh inputs", command=self.refresh_microphones).grid(row=0, column=2)
        ttk.Label(voice, text="Spoken command").grid(row=1, column=0, pady=(8, 0), sticky="w")
        self.phrase = tk.StringVar(value=self.config["phrase"])
        ttk.Entry(voice, textvariable=self.phrase, width=48).grid(row=1, column=1, padx=8, pady=(8, 0), sticky="w")
        screen = ttk.LabelFrame(outer, text="Automatic screen triggers", padding=10)
        screen.pack(fill="x")
        ttk.Label(screen, text="Watch OBS source / scene (blank uses the current program scene)").grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.source = tk.StringVar(value=self.config["source"])
        self.source_combo = ttk.Combobox(screen, textvariable=self.source, width=48)
        self.source_combo.grid(row=1, column=0, sticky="w", pady=5)
        self.teach_button = ttk.Button(screen, text="Capture picture & teach trigger", command=self.snapshot, state="disabled")
        self.teach_button.grid(row=1, column=1, padx=8)
        self.trigger_list = tk.Listbox(screen, height=4, exportselection=False)
        self.trigger_list.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Button(screen, text="Remove selected", command=self.remove_rule).grid(row=2, column=2, padx=8)
        screen.columnconfigure(0, weight=1)
        self.refresh_rules()
        ttk.Label(screen, text="No game graphics are pre-trained. Teach each banner once using a live frame or a replay shown in OBS.",
                  wraplength=850).grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        controls = ttk.Frame(outer)
        controls.pack(fill="x", pady=10)
        self.clip_button = ttk.Button(controls, text="Clip now", command=self.clip, state="disabled")
        self.clip_button.pack(side="left")
        self.potg_button = ttk.Button(controls, text="Play of the Game (delayed)",
                                     command=lambda: self.special_clip("potg"), state="disabled")
        self.potg_button.pack(side="left", padx=8)
        self.victory_button = ttk.Button(controls, text="Victory Royale now",
                                        command=lambda: self.special_clip("victory"), state="disabled")
        self.victory_button.pack(side="left")
        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Open horizontal folder", command=self.open_folder).pack(side="left")
        ttk.Button(actions, text="Open setup guide", command=self.open_setup).pack(side="left", padx=8)
        ttk.Button(actions, text="Save settings", command=self.save_settings).pack(side="right")
        self.status = tk.StringVar(value="Disconnected")
        ttk.Label(outer, textvariable=self.status, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.scores = tk.StringVar(value="Screen matches will appear here.")
        ttk.Label(outer, textvariable=self.scores, wraplength=880).pack(anchor="w", pady=(3, 6))
        self.logs = tk.Text(outer, height=8, wrap="word", state="disabled", font=("Consolas", 10))
        self.logs.pack(fill="both", expand=True)
        self.last_file = None

    def scroll_form(self, event):
        if event.widget.winfo_toplevel() is self and not isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Combobox)):
            if event.delta:
                step = -1 if event.delta > 0 else 1
                self.form_canvas.yview_scroll(step * max(1, abs(int(event.delta / 120))), "units")

    def hotkey_values(self):
        return normalize_hotkeys({action: variable.get() for action, variable in self.hotkey_vars.items()})

    def send_hotkeys(self, bindings):
        for action, text in bindings.items():
            self.hotkey_vars[action].set(text)
            self.hotkey_status[action].set("Applying…" if self.connected else "Saved — connect to activate")
        if self.engine and self.engine.is_alive() and self.connected:
            self.engine.commands.put(("hotkeys", (self.hotkey_enabled.get(), bindings)))
        self.hotkey_notice.set("Saved. Match each Stream Deck button's System → Hotkey to the combination shown here.")

    def apply_hotkeys(self):
        try:
            bindings = self.hotkey_values()
            candidate = copy.deepcopy(self.config)
            candidate.update(hotkeys=bindings, hotkey=self.hotkey_enabled.get())
            save_json(DATA / "settings.json", candidate)
            self.config = candidate
            self.send_hotkeys(bindings)
            self.log("Hotkeys saved. Active shortcuts update while connected; check each row for Ready.")
            return True
        except Exception as error:
            messagebox.showerror("Hotkeys", str(error), parent=self)
            return False

    def reset_hotkeys(self):
        for action, text in DEFAULT_HOTKEYS.items():
            self.hotkey_vars[action].set(text)
        self.hotkey_notice.set("Default shortcuts restored in the fields. Click Apply hotkeys to save and activate them.")

    def capture_hotkey(self, action):
        if self.capture_window and self.capture_window.winfo_exists():
            self.capture_window.lift()
            return
        if self.engine and self.engine.is_alive() and not self.connected:
            messagebox.showinfo("Hotkeys", "Wait for the connection or disconnection to finish, then capture a shortcut.", parent=self)
            return

        def chosen(text):
            values = {name: variable.get() for name, variable in self.hotkey_vars.items()}
            values[action] = text
            normalize_hotkeys(values)
            self.hotkey_vars[action].set(text)
            self.hotkey_notice.set("Shortcut captured. Click Apply hotkeys, then set the same combination on its Stream Deck button.")

        listener = self.engine.hotkey if self.engine and self.engine.is_alive() else None
        try:
            self.capture_window = CaptureWindow(self, ACTION_TITLES[action], chosen, listener)
        except (OSError, tk.TclError) as error:
            messagebox.showerror("Capture hotkey", str(error), parent=self)

    def log(self, text):
        self.logs.configure(state="normal")
        self.logs.insert("end", f"{datetime.now():%H:%M:%S}  {text}\n")
        if int(self.logs.index("end-1c").split(".")[0]) > 500:
            self.logs.delete("1.0", "101.0")
        self.logs.see("end")
        self.logs.configure(state="disabled")

    def refresh_microphones(self):
        if not hasattr(self, "device_combo"):
            return
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            self.microphones = {"Default input": None}
            for index, item in enumerate(devices):
                if item["max_input_channels"]:
                    api = sd.query_hostapis(item["hostapi"])["name"]
                    self.microphones[f'{index}: {item["name"]} ({api})'] = index
            self.device_combo["values"] = list(self.microphones)
            if self.device.get() not in self.microphones:
                self.device.set("Default input")
        except Exception as error:
            self.log(f"Microphone listing unavailable: {error}. Screen/manual clipping still works.")

    def save_settings(self):
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535:
                raise ValueError("Port must be 1–65535.")
            host = self.host.get().strip()
            if not host or any(char in host for char in "/:@ "):
                raise ValueError("Enter an IPv4 address or hostname, such as 127.0.0.1.")
            phrase = normalize(self.phrase.get())
            if not phrase:
                raise ValueError("Enter a spoken command.")
            width, height = int(self.vertical_width.get()), int(self.vertical_height.get())
            if self.vertical_enabled.get() and not (8 <= width < height <= 8192):
                raise ValueError("Enter your Aitum portrait canvas dimensions, such as 1080 × 1920.")
            delay = float(self.potg_delay.get())
            if not 1 <= delay < 30:
                raise ValueError("Use a Play of the Game button delay from 1 to less than 30 seconds.")
            bindings = self.hotkey_values()
            candidate = copy.deepcopy(self.config)
            candidate.update(host=host, port=port, source=self.source.get().strip(), phrase=phrase,
                             voice=self.voice_enabled.get(), device_name=self.device.get(),
                             start_replay=self.start_replay.get(), vertical=self.vertical_enabled.get(),
                             vertical_width=width, vertical_height=height, hotkey=self.hotkey_enabled.get(),
                             hotkeys=bindings, potg_delay=delay,
                             remember_password=self.remember_password.get(), auto_connect=self.auto_connect.get(),
                             auto_update=self.auto_update.get())
            if candidate["remember_password"]:
                self.password_store.write(host, port, self.password.get())
            else:
                self.password_store.forget(host, port)
            save_json(DATA / "settings.json", candidate)
            self.config = candidate
            self.auto_retry = candidate["auto_connect"]
            self.send_hotkeys(bindings)
            self.log("Settings saved. Hotkeys apply while connected. Reconnect for connection, POTG delay or voice changes.")
            return True
        except Exception as error:
            messagebox.showerror("Settings", str(error), parent=self)
            return False

    def start_bot(self):
        if self.engine and self.engine.is_alive():
            return
        if not self.save_settings():
            return
        self.auto_retry = self.auto_connect.get()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("Connecting…")
        self.connected = False
        self.engine = Engine(self.config, self.password.get(), self.microphones.get(self.device.get()), self.events)
        self.engine.start()

    def stop_bot(self):
        self.auto_retry = False
        if self.engine:
            self.engine.stop_event.set()
        self.status.set("Disconnecting…")
        self.connected = False

    def endpoint_changed(self, *_):
        endpoint = (self.host.get(), self.port.get())
        if endpoint != self.password_endpoint:
            self.password_endpoint = endpoint
            self.password.set("")
            self.load_password()

    def load_password(self):
        if not self.config["remember_password"]:
            return
        try:
            saved = self.password_store.read(self.host.get(), self.port.get())
            if saved is not None:
                self.password.set(saved)
        except (OSError, ValueError):
            self.log("Saved OBS password could not be read. Enter it again and Save connection.")

    def forget_password(self):
        try:
            self.password_store.forget(self.host.get(), self.port.get())
            self.password.set("")
            self.remember_password.set(False)
            self.auto_connect.set(False)
            self.auto_retry = False
            self.save_settings()
            self.log("Saved password removed for this OBS server. The active connection is unchanged.")
        except (OSError, ValueError) as error:
            messagebox.showerror("Forget password", str(error), parent=self)

    def auto_connect_tick(self):
        if self.closing:
            return
        if (self.auto_retry and self.auto_connect.get() and not (self.engine and self.engine.is_alive())
                and time.monotonic() >= self.retry_at):
            self.log("Automatically connecting to OBS…")
            self.start_bot()
            self.retry_at = time.monotonic() + self.retry_delay
            self.retry_delay = min(60, self.retry_delay * 2)
        self.after(2000, self.auto_connect_tick)

    def prepare_voice_model(self):
        if self.closing or self.model_busy or not self.voice_enabled.get() or (MODEL / "am").is_dir():
            return
        self.model_busy = True
        def work():
            try:
                from bootstrap import ensure_model
                ensure_model(STATE, lambda text: self.events.put(("log", text)))
                self.events.put(("model_ready", None))
            except Exception:
                self.events.put(("log", "Voice model download failed. Check your connection and reopen the bot to retry. Manual clips still work."))
            finally:
                self.model_busy = False
        threading.Thread(target=work, daemon=True).start()

    def check_updates(self):
        if not FROZEN:
            self.log("Automatic updates are available in the Windows installer edition.")
            return
        if self.update_busy or self.closing:
            return
        self.update_busy = True
        self.log("Checking GitHub for updates…")
        def work():
            try:
                from updates import check, download
                available = check(VERSION)
                if available:
                    self.events.put(("log", f"Downloading version {available['version']} in the background…"))
                    path = download(available, UPDATE_CACHE, self.update_cancel.is_set)
                    self.events.put(("update_ready", str(path)))
                else:
                    self.events.put(("log", "You have the latest available installer version."))
            except Exception:
                self.events.put(("log", "Update check/download could not finish. Your installed bot is still available. Try Check for updates later."))
            finally:
                self.update_busy = False
        threading.Thread(target=work, daemon=True).start()

    def import_settings(self):
        if self.engine and self.engine.is_alive():
            messagebox.showinfo("Import settings", "Disconnect the bot before importing.", parent=self)
            return
        chosen = filedialog.askopenfilename(title="Choose data/settings.json from your old bot folder",
                                           filetypes=[("Bot settings", "*.json")], parent=self)
        if not chosen:
            return
        try:
            source = Path(chosen).resolve()
            config = migrate_settings(json.loads(source.read_text(encoding="utf-8")))
            images = []
            imported = "import-" + uuid.uuid4().hex
            for index, rule in enumerate(config["rules"]):
                Rule(**rule).validate()
                relative = Path(rule["template"])
                image = (source.parent / relative).resolve()
                if relative.is_absolute() or not image.is_relative_to(source.parent) or image.suffix.lower() != ".png":
                    raise ValueError("A trigger has an invalid template path.")
                relative = Path("templates") / imported / f"{index}.png"
                rule["template"] = relative.as_posix()
                images.append((image, DATA / relative))
                if not image.is_file():
                    raise ValueError("A trigger image is missing from the old data folder.")
            if not messagebox.askyesno("Import settings", "Import connection settings, hotkeys and taught triggers? Current settings will be backed up. Reopen the bot afterward.", parent=self):
                return
            current = DATA / "settings.json"
            if current.exists():
                shutil.copy2(current, DATA / f"settings-before-import-{time.time_ns()}.json")
            for source_image, destination in images:
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source_image != destination.resolve():
                    shutil.copy2(source_image, destination)
            save_json(current, config)
            self.auto_retry = False
            messagebox.showinfo("Imported", "Settings imported. Close and reopen the bot, then enter the OBS password once and click Save connection.", parent=self)
        except Exception as error:
            messagebox.showerror("Import failed", str(error), parent=self)

    def snapshot(self):
        if self.engine and self.engine.is_alive():
            self.engine.request_snapshot(self.source.get())

    def show_teach_window(self, frame, source):
        engine = self.engine
        if self.teach_window and self.teach_window.winfo_exists():
            self.teach_window.lift()
            if engine:
                engine.release_snapshot()
            return
        try:
            self.deiconify()
            window = TeachWindow(self, frame, source, self.add_rule)
            self.teach_window = window
            def closed(event):
                if event.widget is window:
                    self.teach_window = None
                    if engine:
                        engine.release_snapshot()
            window.bind("<Destroy>", closed, add="+")
            window.lift()
            window.focus_force()
        except Exception:
            if engine:
                engine.release_snapshot()
            raise

    def clip(self):
        if self.engine and self.engine.is_alive():
            self.engine.commands.put(("clip", "Manual button"))

    def special_clip(self, action):
        if self.engine and self.engine.is_alive():
            self.engine.hotkey_trigger(action, origin="Bot window")

    def open_setup(self):
        import webbrowser
        webbrowser.open((ROOT / "START_HERE.html").as_uri())

    def add_rule(self, rule):
        if any(item["name"].casefold() == rule.name.casefold() for item in self.config["rules"]):
            raise ValueError("Choose a different name; that trigger already exists.")
        candidate = copy.deepcopy(self.config)
        candidate["rules"].append(asdict(rule))
        save_json(DATA / "settings.json", candidate)
        self.config = candidate
        self.refresh_rules()
        if self.engine and self.engine.is_alive():
            self.engine.commands.put(("reload", self.config["rules"]))
        self.log(f"Taught screen trigger: {rule.name}.")

    def remove_rule(self):
        selection = self.trigger_list.curselection()
        if not selection:
            return
        candidate = copy.deepcopy(self.config)
        item = candidate["rules"].pop(selection[0])
        try:
            save_json(DATA / "settings.json", candidate)
        except OSError as error:
            messagebox.showerror("Cannot remove trigger", str(error), parent=self)
            return
        self.config = candidate
        self.refresh_rules()
        if self.engine and self.engine.is_alive():
            self.engine.commands.put(("reload", self.config["rules"]))
        self.log(f'Removed trigger: {item["name"]}.')

    def refresh_rules(self):
        self.trigger_list.delete(0, "end")
        for rule in self.config["rules"]:
            self.trigger_list.insert("end", f'{rule["name"]}  |  delay {rule["delay"]:g}s  |  {rule["source"]}')

    def open_folder(self):
        if not self.last_file:
            messagebox.showinfo("Clip folder", "Clips go to the recording path in OBS → Settings → Output. "
                                "After the first confirmed save, this button opens that folder.", parent=self)
            return
        if hasattr(os, "startfile") and Path(self.last_file).parent.is_dir():
            os.startfile(str(Path(self.last_file).parent))
        else:
            messagebox.showinfo("Clip folder", str(Path(self.last_file).parent), parent=self)

    def poll(self):
        for _ in range(100):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.log(value)
            elif kind == "sources":
                self.source_combo["values"] = [""] + value
            elif kind == "connected":
                self.connected = bool(value)
                if value:
                    self.retry_delay = 10
                self.status.set("Running — voice and screen status appear in the log" if value else "Disconnected")
                self.start_button.configure(state="disabled" if value else "normal")
                self.stop_button.configure(state="normal" if value else "disabled")
                for button in [self.clip_button, self.potg_button, self.victory_button, self.teach_button]:
                    button.configure(state="normal" if value else "disabled")
                if not value:
                    for state in self.hotkey_status.values():
                        state.set("Disconnected")
            elif kind == "hotkey_status":
                action, label, state = value
                self.hotkey_status[action].set(f"{state}: {label}")
            elif kind == "snapshot":
                frame, source = value
                self.show_teach_window(frame, source)
            elif kind == "scores":
                self.scores.set(value or "Screen sources are currently off program.")
            elif kind == "saved":
                self.last_file = value
                self.bell()
            elif kind == "vertical_saved":
                self.status.set(f"Vertical {value} saved — check Aitum Backtrack folder")
                self.bell()
            elif kind == "update_ready":
                self.pending_update = value
                self.log("Update ready. It will install when you close the bot, then reopen automatically.")
            elif kind == "model_ready":
                self.log("Voice model is ready.")
                if self.engine and self.engine.is_alive() and self.connected and self.engine.config["voice"]:
                    if not self.engine.voice or not self.engine.voice.is_alive():
                        self.engine.voice = Voice(self.engine.microphone, self.engine.config["phrase"], MODEL,
                            lambda: self.engine.commands.put(("clip", "Voice command")), self.engine.log)
                        self.engine.voice.start()
        self.after(100, self.poll)

    def close(self):
        if self.capture_window and self.capture_window.winfo_exists():
            self.capture_window.cancel()
            return
        pending = self.engine and self.engine.is_alive() and (
            self.engine.awaiting or self.engine.vertical_awaiting or self.engine.scheduler.jobs)
        if pending and not messagebox.askyesno("Pending clips", "A clip is pending. Close the bot and cancel pending clips?", parent=self):
            return
        if self.engine:
            self.engine.stop_event.set()
        self.closing = True
        self.auto_retry = False
        self.update_cancel.set()
        self.finish_close()

    def finish_close(self):
        if self.engine and self.engine.is_alive():
            self.after(100, self.finish_close)
            return
        if self.pending_update and FROZEN and self.auto_update.get():
            try:
                subprocess.Popen([sys.executable, "--apply-update", str(os.getpid()), self.pending_update],
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                messagebox.showwarning("Update postponed", "Could not start the update. It will be offered next time.", parent=self)
        self.destroy()


if __name__ == "__main__":
    App().mainloop()

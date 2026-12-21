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
from trainings import TrainingStore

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
    def __init__(self, config, password, microphone, events, training_store=None):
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
        self.trainings = training_store or TrainingStore(DATA)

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
                self.log("A training capture is pending. Try again once the draft is saved.")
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
                            draft = self.trainings.capture(frame, source)
                            self.emit("draft_saved", draft)
                            self.log(f"Training draft saved: {draft['name']} — edit it later in Screen triggers.")
                        except Exception as error:
                            self.log(f"TEACH CAPTURE FAILED: {error}. Clipping remains available; try capturing again.")
                        finally:
                            self.release_snapshot()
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
    def __init__(self, parent, frame, source, on_save, entry=None, legacy_bounds=None):
        super().__init__(parent)
        self.title("Edit screen trigger training")
        self.entry = entry or {}
        self.legacy_bounds = legacy_bounds
        self.frame, self.source, self.on_save = frame, source, on_save
        h, w = frame.shape[:2]
        scale = min(1., min(1050, self.winfo_screenwidth()-80) / w,
                    max(120, min(520, self.winfo_screenheight()-385)) / h)
        self.scale = scale
        shown = cv2.resize(frame, (round(w*scale), round(h*scale)))
        self.photo = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(shown, cv2.COLOR_BGR2RGB)))
        ttk.Label(self, text="1. Box a stable KILL / DOUBLE KILL label or medal (leave changing names out).  2. Box its watch area.",
                  wraplength=900).pack(padx=12, pady=8)
        choices = ttk.Frame(self, padding=(12, 0, 12, 8))
        choices.pack(fill="x")
        self.selection_mode = tk.StringVar(value="graphic")
        ttk.Radiobutton(choices, text="1. Notification graphic (orange)", value="graphic",
                        variable=self.selection_mode).pack(side="left", padx=(0, 16))
        ttk.Radiobutton(choices, text="2. Watch area (blue)", value="watch",
                        variable=self.selection_mode).pack(side="left")
        ttk.Button(choices, text="Reset watch area", command=self.reset_watch_area).pack(side="right")
        self.canvas = tk.Canvas(self, width=shown.shape[1], height=shown.shape[0], highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.start = None
        self.rectangle = None
        self.search_rectangle = None
        self.drag_rectangle = None
        self.canvas.bind("<ButtonPress-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.finish_selection)
        self.selection_info = tk.StringVar(value="Draw the orange graphic box first. Watch area defaults to near that graphic.")
        ttk.Label(self, textvariable=self.selection_info, wraplength=900).pack(padx=12, pady=7)
        settings = ttk.Frame(self, padding=10)
        settings.pack(fill="x")
        initial = self.entry.get("rule") or self.entry.get("options", {})
        self.name = tk.StringVar(value=initial.get("name", self.entry.get("name", "COD multikill")))
        self.threshold = tk.StringVar(value=str(initial.get("threshold", .92)))
        self.delay = tk.StringVar(value=str(initial.get("delay", 0)))
        self.hits = tk.StringVar(value=str(initial.get("hits", 2)))
        self.cooldown = tk.StringVar(value=str(initial.get("cooldown", 20)))
        for column, (label, variable, width) in enumerate([
            ("Trigger name", self.name, 28), ("Match threshold", self.threshold, 8),
            ("Save delay (seconds)", self.delay, 8)]):
            group = ttk.Frame(settings)
            group.grid(row=0, column=column, padx=6, sticky="w")
            ttk.Label(group, text=label).pack(anchor="w")
            ttk.Entry(group, textvariable=variable, width=width).pack()
        for column, (label, variable) in enumerate([("Matching frames", self.hits), ("Cooldown (seconds)", self.cooldown)]):
            group = ttk.Frame(settings)
            group.grid(row=1, column=column, padx=6, pady=(8, 0), sticky="w")
            ttk.Label(group, text=label).pack(anchor="w")
            ttk.Entry(group, textvariable=variable, width=12).pack(anchor="w")
        buttons = ttk.Frame(settings)
        buttons.grid(row=0, column=3, rowspan=2, padx=12)
        self.was_active = self.entry.get("state") == "active"
        ttk.Button(buttons, text="Save changes" if self.was_active else "Save draft",
                   command=lambda: self.save(self.was_active)).pack(fill="x", pady=3)
        ttk.Button(buttons, text="Save as draft" if self.was_active else "Save & activate",
                   command=lambda: self.save(not self.was_active)).pack(fill="x", pady=3)
        if legacy_bounds is not None:
            ttk.Label(self, text="Older trigger: only its original crop is available. Edit settings / watch area here; capture a new draft for a different graphic.",
                      wraplength=900).pack(padx=12, pady=4)
        if self.entry.get("rule"):
            rule = self.entry["rule"]
            x, y, w, h = rule["roi"]
            self.rectangle = self.canvas.create_rectangle(x*scale, y*scale, (x+w)*scale, (y+h)*scale,
                                                          outline="#ff982e", width=3)
            if rule.get("search_roi") is not None:
                x, y, w, h = rule["search_roi"]
                self.search_rectangle = self.canvas.create_rectangle(x*scale, y*scale, (x+w)*scale, (y+h)*scale,
                                                                    outline="#63c9ff", width=3, dash=(6,3))
            self.update_selection_info()
        ttk.Label(self, text="Multikill / victory: delay 0. Best Play / Play of the Game: start at 25 seconds; test the full replay.").pack(pady=(0, 10))
        self.transient(parent)

    def bounded_point(self, event):
        height, width = self.frame.shape[:2]
        return max(0, min(round(width*self.scale), event.x)), max(0, min(round(height*self.scale), event.y))

    def begin(self, event):
        self.start = self.bounded_point(event)
        watch = self.selection_mode.get() == "watch"
        attribute = "search_rectangle" if watch else "rectangle"
        previous = getattr(self, attribute)
        if previous is not None:
            self.canvas.delete(previous)
        rectangle = self.canvas.create_rectangle(*self.start, *self.start,
            outline="#63c9ff" if watch else "#ff982e", width=3, dash=(6, 3) if watch else ())
        setattr(self, attribute, rectangle)
        self.drag_rectangle = rectangle

    def drag(self, event):
        if self.start and self.drag_rectangle is not None:
            self.canvas.coords(self.drag_rectangle, *self.start, *self.bounded_point(event))

    def canvas_roi(self, rectangle):
        x1, y1, x2, y2 = self.canvas.coords(rectangle)
        height, width = self.frame.shape[:2]
        x1, x2 = sorted((max(0, min(width, round(x1/self.scale))), max(0, min(width, round(x2/self.scale)))))
        y1, y2 = sorted((max(0, min(height, round(y1/self.scale))), max(0, min(height, round(y2/self.scale)))))
        return [x1, y1, x2-x1, y2-y1]

    def finish_selection(self, event):
        self.drag(event)
        self.start, self.drag_rectangle = None, None
        self.update_selection_info()

    def update_selection_info(self):
        graphic = "not selected" if self.rectangle is None else str(self.canvas_roi(self.rectangle))
        watch = "near the graphic (default)" if self.search_rectangle is None else str(self.canvas_roi(self.search_rectangle))
        self.selection_info.set(f"Graphic: {graphic}  |  Watch area: {watch}  ·  [left, top, width, height]")

    def reset_watch_area(self):
        if self.search_rectangle is not None:
            self.canvas.delete(self.search_rectangle)
        self.search_rectangle = None
        self.start, self.drag_rectangle = None, None
        self.update_selection_info()

    def save(self, activate=False):
        relative = None
        try:
            options = dict(name=self.name.get().strip(), threshold=float(self.threshold.get()),
                           delay=float(self.delay.get()), hits=int(self.hits.get()), cooldown=float(self.cooldown.get()))
            Rule(options['name'], self.source, 'pending.png', [0,0,8,8], [8,8],
                 **{key:value for key,value in options.items() if key != 'name'}).validate()
            if self.rectangle is None:
                if activate:
                    raise ValueError("Draw the orange notification graphic before activating this draft.")
                self.on_save(None, False, options)
                self.destroy()
                return
            x1, y1, w, h = self.canvas_roi(self.rectangle)
            if self.legacy_bounds is not None:
                lx, ly, lw, lh = self.legacy_bounds
                if x1 < lx or y1 < ly or x1+w > lx+lw or y1+h > ly+lh:
                    raise ValueError("This older trigger only has its original crop. Capture a new draft to select a different graphic.")
            height, width = self.frame.shape[:2]
            search_roi = self.canvas_roi(self.search_rectangle) if self.search_rectangle is not None else None
            relative = f"templates/{uuid.uuid4().hex}.png"
            rule = Rule(options['name'], self.source, relative, [x1,y1,w,h], [width,height],
                        search_roi=search_roi, **{key:value for key,value in options.items() if key != 'name'})
            rule.validate()
            image = self.frame[y1:y1+h, x1:x1+w]
            if float(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).std()) < 8:
                raise ValueError("This region is too uniform. Include distinct lettering or an icon.")
            (DATA / 'templates').mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(DATA / relative), image):
                raise OSError("Could not save the trigger image.")
            self.on_save(rule, activate, options)
            relative = None  # Ownership transfers only after a successful durable save.
            self.destroy()
        except Exception as error:
            if relative is not None:
                (DATA / relative).unlink(missing_ok=True)
            messagebox.showerror("Cannot save training", str(error), parent=self)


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
        self.trainings = TrainingStore(DATA)
        self.trainings.initialize(self.config["rules"])
        self.config["rules"] = self.trainings.active_rules()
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
        from ui import DashboardUI
        self.ui = DashboardUI(self)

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
        if "ui" in self.__dict__:
            self.ui.log(text)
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
        self.engine = Engine(self.config, self.password.get(), self.microphones.get(self.device.get()), self.events, training_store=self.trainings)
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
            self.trainings.import_active(config['rules'])
            self.auto_retry = False
            messagebox.showinfo("Imported", "Settings imported. Close and reopen the bot, then enter the OBS password once and click Save connection.", parent=self)
        except Exception as error:
            messagebox.showerror("Import failed", str(error), parent=self)

    def snapshot(self):
        if self.engine and self.engine.is_alive():
            self.engine.request_snapshot(self.source.get())

    def show_teach_window(self, frame, source):
        # Keep callers compatible, but a capture now becomes a quiet saved draft.
        entry = self.trainings.capture(frame, source)
        self.refresh_rules()
        self.log(f"Training draft saved: {entry['name']}.")
        return entry

    def selected_training(self):
        state = 'draft' if self.training_tabs.index('current') == 0 else 'active'
        widget = self.draft_list if state == 'draft' else self.trigger_list
        selection = widget.curselection()
        if not selection:
            return None
        identities = self.training_ids[state]
        if selection[0] >= len(identities):
            return None
        return self.trainings.get(identities[selection[0]])

    def edit_training(self):
        if self.teach_window and self.teach_window.winfo_exists():
            self.teach_window.lift()
            return
        try:
            entry = self.selected_training()
            if not entry:
                return
            frame, legacy_bounds = self.trainings.image(entry)
            def saved(rule, active, options):
                self.trainings.save(entry['id'], entry['revision'], rule, active, options)
                self.training_changed('Training saved as ' + ('active' if active else 'draft') + ': ' + options['name'])
            window = TeachWindow(self, frame, entry['source'], saved, entry=entry, legacy_bounds=legacy_bounds)
            self.teach_window = window
            window.bind('<Destroy>', lambda event: setattr(self, 'teach_window', None) if event.widget is window else None, add='+')
            window.lift()
        except Exception as error:
            messagebox.showerror('Edit training', str(error), parent=self)

    def training_changed(self, message):
        self.config['rules'] = self.trainings.active_rules()
        self.refresh_rules()
        try:
            save_json(DATA / 'settings.json', self.config)
        except OSError as error:
            self.log(f'Training library is saved, but the settings mirror could not be updated: {error}')
        if self.engine and self.engine.is_alive():
            self.engine.commands.put(('reload', self.config['rules']))
        self.log(message)

    def activate_training(self, active=True):
        try:
            entry = self.selected_training()
            if entry is None:
                return
            self.trainings.set_active(entry['id'], entry['revision'], active)
            self.training_changed(('Activated: ' if active else 'Moved to drafts: ') + entry['name'])
        except Exception as error:
            messagebox.showerror('Training status', str(error), parent=self)

    def clip(self):
        if self.engine and self.engine.is_alive():
            self.engine.commands.put(("clip", "Manual button"))

    def special_clip(self, action):
        if self.engine and self.engine.is_alive():
            self.engine.hotkey_trigger(action, origin="Bot window")

    def open_setup(self):
        import webbrowser
        webbrowser.open((ROOT / "START_HERE.html").as_uri())

    def remove_rule(self):
        try:
            entry = self.selected_training()
            if entry is None:
                return
            self.trainings.remove(entry['id'], entry['revision'])
            self.training_changed('Removed training: ' + entry['name'])
        except Exception as error:
            messagebox.showerror('Remove training', str(error), parent=self)

    def refresh_rules(self):
        self.training_ids = {'draft': [], 'active': []}
        self.trigger_list.delete(0, 'end')
        self.draft_list.delete(0, 'end')
        for entry in self.trainings.entries():
            state = entry['state']
            self.training_ids[state].append(entry['id'])
            widget = self.draft_list if state == 'draft' else self.trigger_list
            rule = entry.get('rule')
            if rule:
                area = rule.get('search_roi')
                watch = f'watch {area}' if area is not None else 'watch near graphic'
                detail = f"delay {rule['delay']:g}s | {watch}"
            else:
                detail = 'captured frame — needs a graphic selection'
            widget.insert('end', f"{entry['name']} | {detail} | {entry['source']}")
        self.training_tabs.tab(0, text=f"Drafts ({len(self.training_ids['draft'])})")
        self.training_tabs.tab(1, text=f"Active ({len(self.training_ids['active'])})")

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
            if "ui" in self.__dict__:
                self.ui.event(kind, value)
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
            elif kind == "draft_saved":
                self.refresh_rules()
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
            self.engine.awaiting or self.engine.vertical_awaiting or self.engine.scheduler.jobs or self.engine.snapshot_pending)
        if pending and not messagebox.askyesno("Pending capture", "A clip or training capture is pending. Close the bot and cancel pending work?", parent=self):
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

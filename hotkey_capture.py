"""Focused shortcut capture. No background keyboard recording or global key hook."""
import threading
import tkinter as tk
from tkinter import ttk

from hotkey import WindowsKeyboard


class CaptureWindow(tk.Toplevel):
    def __init__(self, parent, title, on_choose, listener=None, keyboard=None):
        # Check platform/API availability before creating a popup or pausing a listener.
        self.keyboard = keyboard if keyboard is not None else WindowsKeyboard()
        super().__init__(parent)
        self.title(f"Capture hotkey — {title}")
        self.resizable(False, False)
        self.transient(parent)
        self.listener, self.on_choose = listener, on_choose
        self.candidate = None
        self.ready = self.closing = False
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(body, text="Press the new shortcut, release the keys, then click Use shortcut.",
                  wraplength=480).pack(anchor="w", pady=(8, 12))
        self.preview = tk.StringVar(value="Preparing capture…")
        ttk.Label(body, textvariable=self.preview, font=("Segoe UI", 19, "bold"),
                  width=30).pack(anchor="w", pady=8)
        self.message = tk.StringVar(value="Pausing the bot's shortcuts so this does not make a clip.")
        ttk.Label(body, textvariable=self.message, wraplength=480).pack(anchor="w", pady=(4, 14))
        controls = ttk.Frame(body)
        controls.pack(fill="x")
        self.use_button = ttk.Button(controls, text="Use shortcut", command=self.use, state="disabled")
        self.use_button.pack(side="right")
        ttk.Button(controls, text="Cancel", command=self.cancel).pack(side="right", padx=8)
        ttk.Label(body, text="Esc cancels. You will apply the chosen shortcut in the main window.",
                  wraplength=480).pack(anchor="w", pady=(12, 0))
        # Run before button/entry class bindings, including when a child has focus.
        self.capture_tag = f"RadDadCapture{id(self)}"
        self.bind_class(self.capture_tag, "<KeyPress>", self.keypress)

        def tag(widget):
            widget.bindtags((self.capture_tag,) + widget.bindtags())
            for child in widget.winfo_children():
                tag(child)
        tag(self)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        # Only pause after the widgets/bindings have been created successfully.
        self.pause_done = listener.pause() if listener else threading.Event()
        if not listener:
            self.pause_done.set()
        try:
            self.grab_set()
            self.focus_force()
            self.after(25, self.check_pause)
        except tk.TclError:
            if listener:
                listener.resume()
            self.destroy()
            raise

    def check_pause(self):
        if self.closing:
            return
        if self.pause_done.is_set() or (self.listener and not self.listener.is_alive()):
            self.ready = True
            self.preview.set("Press a shortcut")
            self.message.set("Use Ctrl/Alt with a key, or a function key. F12 and Windows-key shortcuts are unavailable.")
        else:
            self.after(25, self.check_pause)

    def keypress(self, event):
        if event.keysym == "Escape":
            self.cancel()
            return "break"
        if not self.ready or self.closing:
            return "break"
        try:
            shortcut = self.keyboard.shortcut(int(event.keycode))
            if shortcut is not None:
                self.candidate = shortcut
                self.preview.set(shortcut.text)
                self.message.set("Release the keys, then click Use shortcut.")
                self.use_button.configure(state="normal")
        except ValueError as error:
            self.candidate = None
            self.preview.set("Choose another shortcut")
            self.message.set(str(error))
            self.use_button.configure(state="disabled")
        return "break"

    def use(self):
        if self.closing or self.candidate is None:
            return
        if self.keyboard.held(self.candidate):
            self.message.set("Release all shortcut keys before using this combination.")
            return
        try:
            self.on_choose(self.candidate.text)
        except (TypeError, ValueError) as error:
            self.message.set(str(error))
            return
        self.finish()

    def cancel(self):
        if not self.closing:
            self.finish()

    def finish(self):
        self.closing = True
        self.ready = False
        self.use_button.configure(state="disabled")
        if self.keyboard.held(self.candidate):
            self.message.set("Release the keys to finish capture.")
            self.after(25, self.finish)
            return
        if self.listener:
            self.listener.resume()
        self.unbind_class(self.capture_tag, "<KeyPress>")
        self.grab_release()
        self.destroy()

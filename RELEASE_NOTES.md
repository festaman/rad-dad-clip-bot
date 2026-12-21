Added **Teach screen trigger**, a configurable hotkey that captures the current OBS frame and opens the teaching window without saving a clip.

- New default: **F13**. In Stream Deck, use **System → Hotkey → dropdown → F-keys → F13**. If an older custom shortcut already uses F13, the bot chooses the next available F14–F24 key; match the shortcut displayed in the bot.
- Connect to OBS, select the game source, then press Teach while the banner is visible. Draw a box around stable lettering, name the trigger, choose its delay and save. With no source selected, capture uses the current program scene.
- Repeated presses are ignored while capture or teaching is open. A screenshot failure releases the capture lock and leaves the clipping worker running.
- Existing Clip, POTG and Victory shortcuts, templates and timing are preserved. Teach has the same editable field, Capture control and registration status as the clip shortcuts.

F13 reduces overlap with normal keyboard controls, but check your own game/overlay bindings. This release does not audit or change custom bindings in MW2 or Fortnite. Existing Ctrl+Alt+F10/F11 clip defaults can still activate COD mute functions unless those game bindings are cleared or the bot shortcuts are changed.

Install **RadDadClipBot-Setup-0.7.1.exe** over your existing copy, or use the bot's update check. Settings remain separate from program files. The installer is unsigned. Automated Windows/Linux tests and packaged installer checks do not replace a live OBS/Aitum/Stream Deck test on your PC.

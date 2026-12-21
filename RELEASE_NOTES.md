Teach now captures quietly into **Drafts**, so you can keep playing and edit the training later.

- Press the Teach hotkey / Stream Deck button (F13 by default), or **Screen triggers → Capture training draft**. The full OBS frame, source and capture time are saved locally. No editor opens or steals focus, and capturing does not save a video clip.
- In **Screen triggers → Drafts**, select a capture and click **Edit selected**. Name it, draw the orange notification graphic and blue watch area, and adjust threshold, delay, matching frames and cooldown. **Save draft** keeps it inactive; **Save & activate** starts using it.
- Drafts can be named and saved before selecting a graphic. Activation requires a valid graphic; drafts never enter the detector.
- **Active** triggers can be edited after saving. **Save changes** keeps them active; **Move to drafts** pauses them. Saved frames and boxes remain available offline, across restarts and upgrades.
- Existing triggers migrate as active. Older versions only saved the cropped graphic, so their editor shows that crop in its original position. Settings and watch areas are editable; capture a fresh draft to choose a different graphic outside the old crop.
- Stable IDs and revision checks prevent an older editor from overwriting a newer edit or status change. Concurrent background captures and editing preserve all records. Failed index saves preserve previous work. Removed entries are archived locally with their images retained.

Trainings live in the app's data folder (`trainings.json`, `training_frames`, and `templates`); back up that whole folder to retain drafts and full frames. Old-ZIP settings import keeps drafts, moves current active entries to drafts, and imports the old rules as active.

Update with **Connection → Check for updates**, wait for **Update ready**, then close the bot. The unsigned Windows installer is **RadDadClipBot-Setup-0.9.0.exe**. Existing hotkeys, OBS password storage and video clip timing are unchanged. Live OBS/Aitum and game-HUD behavior still need testing on your PC.

# Version 0.9.0

- Teach saves a full OBS frame straight to a draft without opening an editor or stealing focus.
- Added Drafts and Active tabs, editable saved trainings, activation and moving active rules back to drafts.
- Store full frames, source, capture time and stable IDs; persist edits and states across restarts.
- Added name, threshold, delay, matching-frame and cooldown editing plus restored graphic/watch boxes.
- Migrate older triggers as active and allow their saved crops/settings to be edited; require a new capture for graphic selections beyond old crops.
- Added atomic metadata updates, capture rollback, thread locking, stale-editor protection and recoverable removed-record archives.
- Added persistence, failure, concurrency, migration and activation tests; expanded the native packaged UI lifecycle smoke check.

# Version 0.8.1

- Added a separate blue watch-area rectangle alongside the orange notification graphic in the teaching window.
- Match taught graphics anywhere fully inside the chosen watch area; ignore matching graphics outside it.
- Save watch areas per trigger, show them in the trigger list, validate their dimensions, and provide Reset watch area.
- Preserve existing triggers' near-template search when no explicit area is set.
- Added tests for moving notifications, outside/edge rejection, resolution scaling, settings round trips and invalid areas; extended the real native teaching UI smoke check to draw, reset and save both rectangles.

# Version 0.8.0

- Applied the approved charcoal/orange dashboard and head-logo branding to the native app.
- Added sidebar navigation for Dashboard, Connection, Stream Deck, Screen Triggers and Activity.
- Added large clip actions, actual worker-driven status cards and recent activity.
- Added a Stream Deck XL bottom-left mapping guide covering POTG, WIN, CLIP and TEACH, keeping editable fields and capture controls.
- Added log copying and separate scrollable settings pages while preserving existing settings, hotkeys and clipping behavior.
- Added honest-status regression tests and a full native UI smoke check, also run from the packaged EXE during installer validation.

# Version 0.7.1

- Added a configurable Teach screen trigger hotkey, default F13, to capture an OBS frame and open the teaching window.
- Preserved all existing clip shortcuts; migration chooses the next free extended function key if F13 is already assigned.
- Added duplicate-capture protection and nonfatal screenshot failure handling.
- Added capture, failure recovery and legacy hotkey migration regression tests.

# Version 0.7.0

- Added a bundled Windows EXE with no console and a per-user installer, Start menu/desktop shortcuts, optional sign-in startup and an uninstaller.
- Kept settings, taught templates, model and update cache outside installed program files.
- Added remembered OBS passwords encrypted with Windows DPAPI, scoped to the OBS host/port, and a Forget password control.
- Added auto-connect/retry with backoff; Disconnect pauses retries.
- Added automatic GitHub installer downloads with checksum validation, applied only after closing and stopping the worker.
- Added background first-run speech-model setup and import of old ZIP settings/templates.
- Preserved existing Stream Deck hotkeys and clipping behavior. Added console-free START.vbs for source users.
- Added Windows/Linux regression tests plus actual packaged EXE/installer/upgrade smoke checks in CI.

# Version 0.6

- Added a hotkey field and Capture popup for each of Clip, Play of the Game and Victory Royale.
- Saves custom shortcuts, applies them while connected, and displays each registration's status.
- Added Reset to defaults; kept the three existing default combinations unchanged.
- Pauses the bot's hotkeys while capturing; Esc cancels, and held keys must be released before resuming.
- Rejects duplicates and unsupported combinations before replacing saved settings; reports shortcuts reserved by another app.
- Added a scrollable settings window.
- Removed the old hard requirement for exactly 30-second OBS buffers. The bot now follows the duration configured in OBS; Aitum's duration is still set separately.
- Updated the Clip icon text to CLIP. Existing asset filename clip30.png remains compatible.
- Added hotkey/capture/settings/worker regression checks; 85 automated tests pass.

# Version 0.5

- Increased the default Play of the Game button delay from 20 to 25 seconds.
- Migrates old default POTG button and named Best Play/POTG screen-rule timings.
- Added a private-runtime launcher that works from an existing newer Python and can add compatible 64-bit 3.12 via Python install manager.
- Checks runtime/package failures before launching; preserves old environments, settings and models.
- Added dedicated POTG/Victory buttons in the app and an Open setup guide button.
- Added illustrated setup instructions, three matching Stream Deck icons and the approved head-logo asset.
- Added installer and settings regression tests; 63 total automated checks pass.
- Replay/Backtrack durations remain 30 seconds; POTG uses a fixed timer and requires live replay-length validation.

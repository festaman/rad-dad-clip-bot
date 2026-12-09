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

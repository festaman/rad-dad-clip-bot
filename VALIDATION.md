# Validation — Rad Dad Clip Bot 0.9.0

Run `python -m unittest discover -s tests -v`. The suite includes 122 tests (two skips on headless Linux; one on Windows). Added coverage verifies real Windows DPAPI round trips and deletion, endpoint-scoped credentials, absence of plaintext passwords in settings, update selection and digest validation, incomplete/cancelled downloads, and reconnect backoff/stop behavior. The existing clipping/OBS/Aitum/voice-decision/hotkey tests remain.

The Windows CI build uses PyInstaller windowed mode, checks the executable GUI subsystem, runs the packaged imports/Tk smoke test, installs the real installer, reinstalls it as an upgrade, and uninstalls while checking that separate user settings survive.

Actual OBS/Aitum encoding, live mic/voice accuracy, physical Stream Deck injection and first-run model downloads still need a test on your PC. Windows installer and per-user password encryption are tested on the Windows runner; a Linux host cannot reproduce Windows desktop hardware behavior. The installer is unsigned.

Teach coverage verifies selected-source and program-scene frame capture, repeated-press suppression, no accidental clip request, screenshot failure recovery, and preserving legacy custom shortcuts when adding Teach. F13 is chosen to reduce normal-key overlap; live game and overlay custom bindings are not inspected by this test suite.

The complete native Tk app is exercised on Windows and in a local isolated display: all five pages, the smaller window layout, correct initial/disconnected states, readiness logs, separate save confirmations, hotkey persistence, clipboard and the teaching popup. The same smoke check runs from both the built and installed EXE.

Watch-area tests cover positions throughout the selected area, identical graphics outside it, partial overlap at an area boundary, old triggers without the field, JSON/settings migration, same-aspect resizing and malformed areas. The native UI check draws orange and blue rectangles, resets the watch area, handles a reverse drag and saves the actual rule/template through the app.

Draft lifecycle coverage verifies exact full-frame persistence, inactive raw and trained drafts, activation requirements, editing active settings while keeping IDs/frames, pausing/restarting, legacy one-time migration and crop reconstruction, stale editor rejection, capture/edit concurrency, rollback after save failures, corrupt-index preservation, duplicate-name/source rejection, archived removals and import behavior. The real Tk/packaged smoke check exercises quiet capture (no editor), partial draft saves, two-box editing, activation, editing an active training, moving to drafts and editing a migrated crop-only entry.

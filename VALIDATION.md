# Validation — Rad Dad Clip Bot 0.6

85 automated tests passed on the Linux/Python 3.12 build host.

Coverage includes:
- Real localhost WebSocket v5 transport/authentication and early/out-of-order save events.
- Horizontal and Aitum vendor replies, activity checks, canvas/event filtering, independent failures, confirmations and shared clip IDs.
- Immediate voice/victory/general clips alongside delayed POTG timers, repeated-button de-duplication and configurable delay.
- Image-template matching with synthetic gameplay frames, rearming, cooldowns, scale/aspect checks and false-positive examples.
- Fake Windows RegisterHotKey/UnregisterHotKey/message APIs for three buttons and conflicts.
- Custom modifier/key combinations, duplicate/reserved-key rejection, physical-key-state capture and held-key release guards.
- Capture cancellation/invalid input, pausing and resuming registrations on their owning thread, and discarding queued capture hotkeys.
- Saving and restoring custom shortcuts; failed saves leave active settings untouched.
- Applying/ disabling hotkeys through the running OBS worker without disconnecting.
- Connecting and saving with a 60-second buffer and logging its configured horizontal duration.
- Real creation and use of a private Python environment.
- Existing/newer/32-bit Python selection; correct install-manager fallback; negative Windows exit-code rejection.
- Stopping after runtime creation, installer or dependency failures; preserving old runtime/data/models.
- Migrating old default 20-second POTG timings to 25 while preserving other custom values.
- Migrating old settings to version 6 while preserving templates, timings and connection/microphone choices.

The Windows BAT launchers were reviewed and packaged with CRLF endings. They have not been executed on Windows here.

An attempted isolated Tk desktop smoke check could not start its local display server on the build host. The GUI event/cancel/use/save logic is covered by the headless tests; the actual capture window still requires a live Windows test.

Native sounddevice input, real mic audio, voice accuracy, Focusrite channels, Windows audio driver, GPU load, physical Windows key capture/registration, an actual OBS/Aitum instance, physical Stream Deck injection and game HUD detection have not been validated on this Linux host. Capture behavior tests use fake native key state rather than a Windows desktop.

The setup guide's live checklist is therefore required on the OBS PC. No pre-trained COD/Fortnite banners or elimination-counter OCR are bundled.

Run:
    python -m unittest discover -s tests

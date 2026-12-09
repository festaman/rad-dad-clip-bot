# Rad Dad Clip Bot

<img src="assets/profile_logo.png" width="128" alt="Rad Dad Clip Bot logo">

**Local highlight clipping for OBS Studio, Aitum Vertical, voice commands and Stream Deck.**

[Download v0.6.0 preview](https://github.com/festaman/rad-dad-clip-bot/releases/tag/v0.6.0) · [Setup instructions](OBS_AND_STREAM_DECK_SETUP.md) · [Report a bug](https://github.com/festaman/rad-dad-clip-bot/issues)

**Preview status:** 85 automated checks passed with simulated OBS/Windows interfaces. Physical Windows hotkey capture, microphone input, OBS/Aitum and Stream Deck behavior still require a live test on your setup. Start with a test clip before streaming.

## Requirements

- A Windows PC with OBS Studio's WebSocket v5 server enabled.
- Standard 64-bit Python 3.12. The included launcher can use Python install manager to add it alongside a newer Python.
- Aitum Vertical with Backtrack enabled for vertical clips. Horizontal-only clipping also works.
- A microphone for voice commands; an Elgato Stream Deck is optional.
- Internet access for first setup to download dependencies and the local English speech model.

## Download and install

1. Open the release link above and download **Rad_Dad_Clip_Bot_v0.6.0.zip** from Assets.
2. Extract the entire ZIP into a writable folder, then run **SETUP_AND_START.bat**.
3. Follow the steps below or open **START_HERE.html** from the extracted folder.

The download is Python source with Windows launchers, not a precompiled EXE. Speech recognition and banner matching run locally.

A Windows companion for OBS Studio and Aitum Vertical. Say **Computer, clip that** or use a Stream Deck button to save both replay buffers. Start with 30 seconds; longer configured buffers are also supported.

**Open START_HERE.html for the illustrated setup guide.** It includes the exact OBS settings, Aitum settings, button shortcuts and a first-test checklist.

## Start here

1. Extract the complete folder into a writable folder such as Documents/RadDadClipBot.
2. Set OBS Replay Buffer and Aitum Backtrack to **30 seconds** each for the first test, and choose their save folders. To change clip length, change both durations, restart both buffers, and reconnect. Let the new duration fill before testing.
3. Enable the authenticated OBS WebSocket server under Tools. Use port 4455 unless you changed it.
4. Run **SETUP_AND_START.bat** once. Keep your newer Python installed. Setup finds compatible 64-bit Python 3.12; if needed and the Python install manager is available, it adds 3.12 alongside your existing version.
5. Enter the OBS password, choose the actual Focusrite/Solo microphone input, and enter your Aitum canvas dimensions. Default: 1080 × 1920.
6. Connect. Look for VERTICAL READY and three HOTKEY READY messages. Let the buffers fill for 30 seconds, then test a clip.
7. Later, launch with **START.bat**. **CHECK_SETUP.bat** checks the private Python, packages and voice model.

First setup downloads packages and an approximately 40 MB English speech model. Normal operation is local. The OBS password stays in memory rather than in settings.

## Stream Deck buttons

Use one **System → Hotkey** action per button. The bot supplies the delay.

| Button | Hotkey | Behavior |
| --- | --- | --- |
| Play of the Game / Best Play | Ctrl + Alt + F11 | Press when the title appears; wait **25 seconds**, then save both buffers |
| Victory Royale | Ctrl + Alt + F9 | Save both buffers immediately |
| Clip / Multikill / Killstreak | Ctrl + Alt + F10 | Save both buffers immediately |

Matching PNG icons are in assets/streamdeck. The bot must be connected and running on the OBS/Stream Deck PC. Reserve these shortcuts for the bot; direct OBS/Aitum save hotkeys should use different combinations.

### Change or capture a shortcut

The **Stream Deck / keyboard hotkeys** panel shows the shortcut for each action and its registration status.

1. Click **Capture…** beside the action. The bot pauses only its global hotkeys while this window is open.
2. Press the new combination, release the keys, and click **Use shortcut**. **Esc** cancels and retains the previous shortcut.
3. Click **Apply hotkeys**. The mapping is saved and applies while connected. Look for **Ready** on each row. You can also type a combination such as `Ctrl+Shift+K` into a field.
4. Set that Stream Deck button's **System → Hotkey** to the same combination. Changing a bot field does not edit the Stream Deck app.

Duplicate shortcuts and unsupported combinations are rejected before replacing saved settings. If another app reserves a shortcut, the affected row shows **Unavailable**; choose another combination and apply again. Other successfully registered keys keep working.

**Reset to defaults** fills in the original three shortcuts; click **Apply hotkeys** to save them. Existing Stream Deck profiles continue to work with the unchanged defaults. Capture supports Ctrl/Alt/Shift combinations with letters, numbers, function keys and supported navigation keys. Ordinary letters/numbers need Ctrl or Alt; F12 and Windows-key combinations are unavailable. Capture is focused to its popup rather than listening to other applications.

## Play of the Game timing

The default delay is **25 seconds**. With a 30-second buffer, it saves roughly **5 seconds before the press through 25 seconds after**. With a 60-second buffer, it saves about 35 seconds before and 25 seconds after. Increasing buffer length does not increase the delay.

This is a fixed timer, not replay-end recognition. Test your actual game/mode. A 30-second buffer cannot always contain a long intro, a long replay and five seconds afterward. The delay is adjustable from 1 to less than 30 seconds in the app; reconnect after changing it. Use a full recording when the complete sequence will not fit a 30-second clip.

Repeated POTG presses while the timer is pending keep the first deadline. Voice, Victory Royale and Clip still request immediate saves. An already-in-flight save can delay a later request until confirmation or timeout.

## Automatic game indicators

No COD/Fortnite banners are pre-trained. Connect, select the live OBS Game Capture source, click **Capture picture & teach trigger**, and box distinctive text or an icon.

- COD multikill/killstreak medals: teach each desired medal with delay 0.
- COD Best Play / Play of the Game: teach its opening title; start with delay 25, then test the full replay.
- Fortnite Victory Royale: teach the stable victory banner with delay 0.
- Fortnite multikill counting is not included. It needs a separate reliable elimination-counter detector.

This uses local template matching, not semantic video understanding or OCR. Start at threshold 0.92 and test both matching events and ordinary gameplay. Changes in resolution, HUD scale, source or layout can require re-teaching.

## Where clips go and how success is confirmed

Horizontal files use OBS's recording path, format and audio settings. Vertical files use Aitum Backtrack's folder, format, audio settings and your existing vertical canvas.

The bot waits for OBS ReplayBufferSaved and Aitum backtrack_saved events before reporting SAVED HORIZONTAL / SAVED VERTICAL. A request acknowledgment alone is not called a saved clip. Results are independent; a vertical failure does not erase a successful horizontal save.

The local data/clips.jsonl journal pairs the two outputs by clip_id. Aitum's saved event does not provide a filename, so its journal file field is null and the log directs you to the Backtrack folder. Multiple Aitum canvases with identical dimensions cannot be distinguished by this integration.

The bot leaves both buffers running when disconnected. Allow the configured duration for warmup; keyframes and memory limits can make duration approximate. Aitum does not expose its configured duration, so its journal target_duration_seconds is null. Horizontal journal entries use the OBS-reported duration when available.

## Upgrading

Close the old bot before updating. Extract the ZIP, then copy its application contents into your existing bot folder, replacing application files. Keep your **data**, **models** and **.bot_runtime** folders. Start with **START.bat**; run **SETUP_AND_START.bat** if setup is needed. Dependencies have not changed in 0.6.

Existing settings, taught templates, microphone selection and POTG timing are preserved. Version 0.6 adds the same default hotkeys if no mapping was saved. Custom hotkeys persist across future launches.

The former default POTG delay of 20 seconds becomes 25. Saved Best Play/POTG screen rules named accordingly with the old 20-second delay also become 25. Other custom delays are preserved. Set a different value and reconnect if desired.

## Validation and limits

85 automated checks passed on the build host, including a real localhost OBS WebSocket simulator, dual-output confirmation handling, simulated Windows hotkey registration/capture, live mapping updates, settings persistence and real private-environment creation. Physical Windows/OBS/Aitum/microphone/Stream Deck verification remains required. See VALIDATION.md.

The Linux build host lacks native PortAudio, so its actual audio import/recording could not be validated there. The Windows sounddevice distribution supplies PortAudio; actual microphone input selection and voice recognition still need a live test.

This is a runnable Python source package with Windows launchers, not a precompiled EXE. It does not upload or publish clips.

## Primary references

- [OBS remote control and authenticated WebSocket](https://obsproject.com/kb/remote-control-guide)
- [OBS Replay Buffer guide](https://obsproject.com/forum/resources/how-to-setup-instant-replay-in-obs-studio.613/)
- [OBS WebSocket protocol](https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md)
- [Aitum Vertical source and vendor API](https://github.com/Aitum/obs-vertical-canvas/blob/main/vertical-canvas.cpp)
- [Stream Deck Hotkey setup](https://www.elgato.com/us/en/explorer/products/stream-deck/how-to-set-up-stream-deck-hotkeys/)
- [Python install manager](https://docs.python.org/3/using/windows.html)
- [Vosk speech models and licensing](https://alphacephei.com/vosk/models)
- [sounddevice installation](https://python-sounddevice.readthedocs.io/en/0.5.3/installation.html)

Third-party packages and models keep their own licenses and are downloaded during setup.

## Development and contributing

Use Python 3.12, install `requirements.txt`, then run:

```console
python -m unittest discover -s tests -v
python tools/build_release.py
```

The release builder writes a Windows ZIP and its SHA-256 checksum into `dist/`. It uses an explicit file list and includes the application, guides, tests and artwork. Runtime environments, settings, recordings and downloaded speech models are not part of a release.

Bug reports should include your Windows/OBS/Aitum versions, the relevant bot log lines and reproduction steps. Remove passwords and personal file paths before sharing logs. Teach screenshots and recordings stay on your computer unless you choose to share them.

## License

This project is available under the [MIT License](LICENSE). Third-party dependencies retain their own licenses. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

# Rad Dad Clip Bot


The new interface has five sidebar pages: **Dashboard**, **Connection**, **Stream Deck**, **Screen triggers** and **Activity**. Use Dashboard for clipping, Connection for OBS/voice/update settings, Stream Deck for all four shortcuts, and Screen triggers for teaching. The XL mapping guide uses the bottom-left four keys: POTG, WIN, CLIP, TEACH. It is a guide; set matching hotkey actions in the Stream Deck app.

<img src="assets/profile_logo.png" width="128" alt="Rad Dad Clip Bot logo">

**Local highlight clipping for OBS Studio, Aitum Vertical, voice commands and Stream Deck.**

[Download v0.9.0 preview](https://github.com/festaman/rad-dad-clip-bot/releases/tag/v0.9.0) · [Setup instructions](OBS_AND_STREAM_DECK_SETUP.md) · [Report a bug](https://github.com/festaman/rad-dad-clip-bot/issues)

**Preview status:** Automated regression checks include settings migration, Windows password encryption, update integrity and reconnection. Physical Windows hotkey capture, microphone input, OBS/Aitum and Stream Deck behavior still require a live test on your setup. Start with a test clip before streaming.

## Install on Windows

1. Open [the v0.9.0 release](https://github.com/festaman/rad-dad-clip-bot/releases/tag/v0.9.0) and download **RadDadClipBot-Setup-0.9.0.exe**.
2. Run the installer. Open **Rad Dad Clip Bot** from your desktop or Start menu. No Command Prompt or separate Python install is needed.
3. Enter your OBS host, port and WebSocket password. Leave **Remember password** and **Automatically connect** enabled, then click **Save preferences**.
4. Configure OBS Replay Buffer and Aitum Backtrack as described below. The bot retries automatically if OBS is not ready yet. Disconnect pauses reconnecting until you connect again or reopen the app.

The installer uses `%LOCALAPPDATA%\Programs\RadDadClipBot`. Settings, templates, encrypted passwords, models and downloads are separate in `%LOCALAPPDATA%\RadDadClipBot`. Uninstall removes the app and shortcuts; it keeps your personal settings and model.

Passwords are encrypted by Windows DPAPI for the current Windows account and scoped to the OBS host/port. They are never written to settings JSON. **Forget password** removes the current server's saved password. An empty password is supported for servers that do not require authentication.

**Automatic updates:** when enabled, the installed app checks official GitHub releases on startup and downloads a newer installer in the background. It verifies the release asset's SHA-256 digest, waits for you to close the app and for its worker to stop, installs, and reopens. Updates never close the bot during clipping. Offline/check failures do not prevent clipping. **Check for updates** retries manually. Preview installations also accept newer numbered preview releases.

**First launch:** the local English voice model downloads in the background (about 40 MB). Manual clipping works during download. Later voice recognition is local.

**Moving from the old ZIP:** click **Import old settings…**, choose `data/settings.json` inside your old bot folder, and reopen the new app. Existing hotkeys, templates, microphone selection and POTG timing are imported. Enter and save the OBS password once.

## Requirements

- Windows 10/11 x64 with OBS Studio WebSocket v5 enabled.
- Aitum Vertical with Backtrack enabled for vertical clips; horizontal-only also works.
- A microphone for voice commands; Stream Deck is optional.
- Internet for the initial speech-model download and optional updates.

## Source ZIP alternative

Developers can use **Rad_Dad_Clip_Bot_v0.9.0.zip** instead. It needs standard 64-bit Python 3.12. Run **SETUP_AND_START.bat** once. Later, **START.vbs** opens the bot without a console; the BAT launchers remain for setup/diagnostics. Automatic installer updates are available in the installed EXE edition.

A Windows companion for OBS Studio and Aitum Vertical. Say **Computer, clip that** or use a Stream Deck button to save both replay buffers. Start with 30 seconds; longer configured buffers are also supported.

**Open START_HERE.html for the illustrated setup guide.** It includes the exact OBS settings, Aitum settings, button shortcuts and a first-test checklist.

## OBS and source setup

1. For the source ZIP only, extract the complete folder into a writable folder such as Documents/RadDadClipBot. Installer users can skip extraction.
2. Set OBS Replay Buffer and Aitum Backtrack to **30 seconds** each for the first test, and choose their save folders. To change clip length, change both durations, restart both buffers, and reconnect. Let the new duration fill before testing.
3. Enable the authenticated OBS WebSocket server under Tools. Use port 4455 unless you changed it.
4. Run **SETUP_AND_START.bat** once. Keep your newer Python installed. Setup finds compatible 64-bit Python 3.12; if needed and the Python install manager is available, it adds 3.12 alongside your existing version.
5. Enter the OBS password, choose the actual Focusrite/Solo microphone input, and enter your Aitum canvas dimensions. Default: 1080 × 1920.
6. Connect. Look for VERTICAL READY and four HOTKEY READY messages. Let the buffers fill for 30 seconds, then test a clip.
7. Later, launch with **START.bat**. **CHECK_SETUP.bat** checks the private Python, packages and voice model.

First setup downloads packages and an approximately 40 MB English speech model. Normal operation is local. The OBS password can be remembered using Windows encryption; it is never written to settings JSON.

## Stream Deck buttons

Use one **System → Hotkey** action per button. The bot supplies the delay.

| Button | Hotkey | Behavior |
| --- | --- | --- |
| Play of the Game / Best Play | Ctrl + Alt + F11 | Press when the title appears; wait **25 seconds**, then save both buffers |
| Victory Royale | Ctrl + Alt + F9 | Save both buffers immediately |
| Clip / Multikill / Killstreak | Ctrl + Alt + F10 | Save both buffers immediately |
| Teach screen trigger | F13 | Quietly save a full OBS frame as a draft |

Matching PNG icons are in assets/streamdeck. The bot must be connected and running on the OBS/Stream Deck PC. Reserve these shortcuts for the bot; direct OBS/Aitum save hotkeys should use different combinations.

### Change or capture a shortcut

The **Stream Deck** page shows the shortcut for each action and its registration status.

1. Click **Capture…** beside the action. The bot pauses only its global hotkeys while this window is open.
2. Press the new combination, release the keys, and click **Use shortcut**. **Esc** cancels and retains the previous shortcut.
3. Click **Apply hotkeys**. The mapping is saved and applies while connected. Look for **Ready** on each row. You can also type a combination such as `Ctrl+Shift+K` into a field.
4. Set that Stream Deck button's **System → Hotkey** to the same combination. Changing a bot field does not edit the Stream Deck app.

Duplicate shortcuts and unsupported combinations are rejected before replacing saved settings. If another app reserves a shortcut, the affected row shows **Unavailable**; choose another combination and apply again. Other successfully registered keys keep working.

**Reset to defaults** fills in the three clip shortcuts plus Teach F13; click **Apply hotkeys** to save them. Existing Stream Deck profiles continue to work with the unchanged defaults. Capture supports Ctrl/Alt/Shift combinations with letters, numbers, function keys and supported navigation keys. Ordinary letters/numbers need Ctrl or Alt; F12 and Windows-key combinations are unavailable. Capture is focused to its popup rather than listening to other applications.

## Play of the Game timing

The default delay is **25 seconds**. With a 30-second buffer, it saves roughly **5 seconds before the press through 25 seconds after**. With a 60-second buffer, it saves about 35 seconds before and 25 seconds after. Increasing buffer length does not increase the delay.

This is a fixed timer, not replay-end recognition. Test your actual game/mode. A 30-second buffer cannot always contain a long intro, a long replay and five seconds afterward. The delay is adjustable from 1 to less than 30 seconds in the app; reconnect after changing it. Use a full recording when the complete sequence will not fit a 30-second clip.

Repeated POTG presses while the timer is pending keep the first deadline. Voice, Victory Royale and Clip still request immediate saves. An already-in-flight save can delay a later request until confirmation or timeout.

## Draft training and automatic game indicators

Press **Teach / F13** or **Screen triggers → Capture training draft** while the notification is visible. The bot saves a full local OBS frame as a draft without opening an editor, changing focus or saving a video clip. Each completed press creates another saved draft. If a capture is still pending, wait for its saved confirmation before pressing again.

Later, open **Screen triggers → Drafts**, select a capture and click **Edit selected**. Draw the orange box around stable lettering or a medal; choose **Watch area (blue)** and draw where it can appear. Matching graphics must fit fully inside that blue area. Set name, threshold, delay, matching frames and cooldown. **Save draft** leaves it inactive; **Save & activate** makes it an automatic trigger. You can name and save a draft before selecting its graphic, but activation needs a valid graphic.

In **Active**, select a trigger and **Edit selected** to change its boxes or settings. **Save changes** keeps it active. **Move to drafts** pauses detection while retaining the training. Editing works without OBS when the saved frame is available. Closing an editor without saving leaves the existing training unchanged.

Older triggers migrate as active. They only have their original crop; the editor shows it in its old location with an explicit notice. Change settings or watch areas there, or capture a new draft for a different graphic outside the original crop. Stable IDs and revisions prevent stale editor windows from overwriting subsequent changes.

No COD/Fortnite banners are pre-trained. Use stable KILL / DOUBLE KILL labels, medals, Best Play titles or Victory Royale banners; leave changing player names and scores outside the graphic. Suggested delay: 0 for kill/victory notifications; start at 25 for Best Play, then test the entire replay. This is image-template matching, not kill-feed interpretation or an elimination counter. Match thresholds, matching-frame requirements and cooldowns still apply.

Training data is stored in `data/trainings.json`, full frames in `data/training_frames`, and crops in `data/templates`. Back up the whole data folder. The installed app keeps it under `%LOCALAPPDATA%\RadDadClipBot`. Old-ZIP settings import retains drafts, moves previous active entries to drafts, and imports old rules as active. Removed entries are archived in `data/training_archive`; images remain local.

## Where clips go and how success is confirmed

Horizontal files use OBS's recording path, format and audio settings. Vertical files use Aitum Backtrack's folder, format, audio settings and your existing vertical canvas.

The bot waits for OBS ReplayBufferSaved and Aitum backtrack_saved events before reporting SAVED HORIZONTAL / SAVED VERTICAL. A request acknowledgment alone is not called a saved clip. Results are independent; a vertical failure does not erase a successful horizontal save.

The local data/clips.jsonl journal pairs the two outputs by clip_id. Aitum's saved event does not provide a filename, so its journal file field is null and the log directs you to the Backtrack folder. Multiple Aitum canvases with identical dimensions cannot be distinguished by this integration.

The bot leaves both buffers running when disconnected. Allow the configured duration for warmup; keyframes and memory limits can make duration approximate. Aitum does not expose its configured duration, so its journal target_duration_seconds is null. Horizontal journal entries use the OBS-reported duration when available.

## Upgrading

Installed copies update automatically after close when enabled, or run a newer installer over the existing copy. User state stays in its separate folder. For source ZIP users, close the bot, replace application files and keep `data`, `models` and `.bot_runtime`. The three clip defaults and dependencies are unchanged. Teach defaults to F13, and 0.8 introduced the new dashboard.

## Validation and limits

Automated regression coverage includes a real localhost OBS WebSocket simulator, dual-output confirmation handling, simulated Windows hotkey registration/capture, live mapping updates, settings persistence and real private-environment creation. Physical Windows/OBS/Aitum/microphone/Stream Deck verification remains required. See VALIDATION.md.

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

# OBS and Stream Deck setup — Rad Dad Clip Bot 0.9.0

This guide covers the installed Windows app, including saved training drafts and editing active triggers. The illustrated guide is **START_HERE.html**; the Dashboard's **Open setup guide** button opens the copy bundled with your installation.

## Install or update the Windows app

Run **RadDadClipBot-Setup-0.9.0.exe**, then launch the desktop or Start menu shortcut. Python and Command Prompt setup are not needed for the installer edition.

Already installed? Open **Connection → Check for updates**. Wait for **Update ready**, then close the bot; the installer applies the update and reopens it. Automatic update checks run at launch when enabled. Settings, hotkeys and saved training data are kept separately from the program.

## 1. OBS horizontal clips

1. Open Settings → Output. Enable Replay Buffer and start with Maximum Replay Time **30 seconds**. Longer durations also work; set Aitum's duration separately to match.
2. Choose a Recording Path. Replay clips use your recording encoder, format and audio tracks.
3. Keep your current working stream settings. Ensure both game audio and your microphone reach the recording tracks you want.
4. Stop/restart Replay Buffer after changing its duration. If your OBS version requires a Save Replay Buffer hotkey, assign one that differs from this bot's shortcuts.
5. Tools → WebSocket Server Settings: enable the server and authentication, and note the password/port. Port 4455 is the usual default.

## 2. Aitum vertical clips

1. In Aitum Vertical settings, open Backtrack, enable it, set duration to **30 seconds**, and choose the vertical save folder.
2. Restart Backtrack after changing its duration.
3. In the bot, enable Also clip Aitum Vertical and enter the actual canvas dimensions, usually 1080 × 1920.
4. Your existing vertical composition is captured as-is; check Aitum's audio/recording settings.

## 3. Connect and choose your preferences

1. Open the **Connection** page. Use Server address **127.0.0.1** for OBS on this PC, Port **4455** unless changed, and enter the OBS WebSocket password.
2. Leave **Remember password** and **Connect automatically** enabled if desired. The installed app encrypts remembered passwords for your Windows account.
3. In Replay capture, enable **Also clip Aitum Vertical (Backtrack)** and enter your actual portrait width and height, usually 1080 × 1920. Set the POTG delay to 25 seconds for the first test.
4. Under Voice command, choose the actual microphone input and enable the microphone. The default spoken command is **Computer, clip that**. The first-run speech model downloads in the background.
5. Click **Save preferences**, then **Connect to OBS** in the top bar. Check Activity for VERTICAL READY and HOTKEY READY for each enabled shortcut. Voice readiness is reported separately.
6. Save and reconnect after changing capture, watched-source or voice settings. Editing active training rules or applying hotkeys takes effect while connected.

### Source ZIP only — optional developer setup

If you deliberately chose the source ZIP, extract it into a writable folder and run SETUP_AND_START.bat once. Setup selects compatible standard 64-bit Python 3.12 and can add it alongside a newer Python through the Python install manager. If needed, run `py install 3.12` and rerun setup. Later, START.vbs opens without a console; START.bat and CHECK_SETUP.bat remain available for diagnostics. These steps are not needed for the Windows installer.

## 4. Make the Stream Deck buttons

In the Stream Deck app, find **System** in the action list. Drag **Hotkey** onto an empty key. Select that key and click the Hotkey field to enter its shortcut.

| Button title | Shortcut to enter | When to press | Result | Icon |
| --- | --- | --- | --- | --- |
| POTG / BEST PLAY | Ctrl + Alt + F11 | When the replay title appears | Wait 25 seconds; save both buffers | assets/streamdeck/potg.png |
| VICTORY ROYALE | Ctrl + Alt + F9 | At the win banner | Save both buffers immediately | assets/streamdeck/victory.png |
| CLIP | Ctrl + Alt + F10 | After a multikill, streak or other good moment | Save both buffers immediately | assets/streamdeck/clip30.png |
| TEACH | F13 | While a target banner is visible | Quietly save a full OBS frame as a draft | Set title TEACH |

Repeat the System → Hotkey action for the other keys. Use the included PNG as each key's image through the key icon's file/image control. The artwork already includes its title, so you may leave the title field blank for a clean display.

All timing is in the bot. Use the plain Hotkey action. Keep Stream Deck shortcuts enabled in the bot, and run the bot and Stream Deck on the OBS PC. Save other direct OBS/Aitum hotkeys on different combinations to avoid duplicate clips.

### Choose different hotkeys

In the bot's **Stream Deck** page, click **Capture…** for the action, press the new combination, release it, and click **Use shortcut**. Press Esc to cancel. Then click **Apply hotkeys**. You can type a shortcut into the field instead.

Hotkeys pause during capture and resume afterward. Saved mappings apply while connected, and each row shows Ready or Unavailable. Duplicate combinations are rejected. F12 and Windows-key combinations are unavailable; use Ctrl/Alt/Shift with a supported key, or a function key.

Set the corresponding Stream Deck **System → Hotkey** to match the bot's field. The bot cannot rewrite an imported Stream Deck profile when you change its settings. Reset to defaults followed by Apply hotkeys restores the original combinations above.

## 5. First test

1. Wait the configured duration after starting each rolling buffer (30 seconds for the initial test).
2. Press Ctrl + Alt + F10 on the physical keyboard. Verify SAVED HORIZONTAL and SAVED VERTICAL and play both files.
3. Say **Computer, clip that** into the selected mic and verify a second pair of clips.
4. Press the three clipping buttons on Stream Deck with the game in the foreground. Confirm that Victory and Clip are immediate, while POTG waits.
5. Play a complete Best Play replay, press POTG at its title, then review the saved beginning, ending and reaction.
6. Press Teach / F13 while a notification is visible. Confirm a new entry in **Screen triggers → Drafts** and that no editor opens or clip is saved. Edit the draft, save it, activate it, then reopen it to verify its boxes and settings.

## 6. Play of the Game timing

The new default is **25 seconds**, five seconds longer than the old version. With 30-second buffers, this captures roughly five seconds before the button press and 25 seconds after it. It supplies a five-second ending tail for a replay that ends about 20 seconds after the press.

This is a fixed timer. It does not watch for the replay's ending. Tune the delay in the app and reconnect after changing it. Accepted range: 1 to less than 30 seconds. A long title/intro + replay + five-second tail may exceed the 30-second capture window; retain a full recording for those sequences.

Repeated POTG presses keep the original deadline. Other immediate triggers can still run while the POTG timer is pending, although a save awaiting confirmation can queue another request.

For TEACH, open the Stream Deck Hotkey dropdown and choose F-keys → F13. Match the bot’s displayed key if it differs. F13 reduces normal-key overlap; check custom game/overlay bindings. The existing F10/F11 clip shortcuts can still trigger COD mute bindings unless those are cleared or remapped.

## 7. Capture drafts, edit and activate

Connect and choose your OBS game source. Press Teach / F13 or **Capture training draft** while a banner is visible. The full frame is saved as a draft without opening an editor during gameplay. Drafts are inactive and survive restarts.

Later, open **Screen triggers → Drafts**, select it and **Edit selected**. Box stable lettering or a medal in orange, then choose Watch area and draw the blue notification panel. Save draft to review later, or Save & activate to enable detection. Set delay 0 for kill/victory notifications; start at 25 for Best Play and test the full replay.

Saved active entries can also be edited: select them in Active, edit boxes/settings and Save changes. Move to drafts pauses them. Full saved captures support editing offline. Older triggers keep only their old crop: edit settings/watch areas, or capture a new draft to select a different graphic.

Threshold, matching frames and cooldown are editable too. Defaults remain .92, 2 frames and 20 seconds. No game graphics are pre-trained; changing kill-feed names and elimination counting are not interpreted. Changes in HUD scale/layout may require a new capture.

## 8. Find the files

Horizontal: the OBS Recording Path.
Vertical: the Aitum Backtrack folder.

OBS and Aitum own their encoders, layouts and audio settings. The bot reports confirmed saves independently. The vertical save event does not supply a filename, so check Aitum's chosen folder.

## 9. If something does not work

- Python/runtime error: rerun setup. A missing or broken environment stops before the app runs.
- VOICE OFF: check the model download, Windows mic permissions and input selection. Use the mic endpoint rather than desktop/loopback audio.
- HOTKEY OFF / Unavailable: another app may reserve that shortcut. Capture a different combination, Apply hotkeys, and change the Stream Deck button to match. Test on your physical keyboard first.
- VERTICAL OFF: check Aitum is loaded, Backtrack is enabled and the canvas dimensions match.
- Short/wrong-audio clips: verify both durations and recording tracks, restart buffers, wait for warmup and play a fresh test.
- Save uncertain/no confirmation: inspect both folders before triggering again; a file can exist even if its confirmation was lost.

The automated checks do not replace these live Windows/OBS/Aitum/microphone tests.

Watch areas are saved per trigger. Matching graphics outside the blue area are ignored. Reset watch area returns to searching near the orange graphic, which is also the behavior preserved for old triggers. Use Edit selected to change an existing training. Use stable KILL / DOUBLE KILL text or medals; changing kill-feed names are not interpreted or counted.

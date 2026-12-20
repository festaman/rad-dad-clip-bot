Download **RadDadClipBot-Setup-0.7.0.exe** below and run it once. It installs the app for your Windows account and creates Start menu and optional desktop shortcuts. Python and the audio/vision dependencies are bundled. No Command Prompt is needed.

- Program: `%LOCALAPPDATA%\Programs\RadDadClipBot`
- Settings, templates, voice model and update cache: `%LOCALAPPDATA%\RadDadClipBot`
- Enter the OBS WebSocket password once, leave **Remember password** and **Automatically connect** enabled, and click **Save connection**. Passwords are encrypted with Windows DPAPI for your Windows account and OBS host/port; they are not written into settings JSON.
- The bot retries with a backoff if OBS is not ready. Clicking Disconnect stops automatic retries for the current session.
- Automatic updates check official GitHub releases, download a newer installer and verify its published SHA-256 digest. Installation waits until you close the bot and its clipping worker has stopped, then reopens the updated app. Offline/update failures leave the installed app available. You can turn automatic updates off.
- First launch downloads the local English speech model in the background. Manual clipping works during download.
- Coming from the ZIP version? Use **Import old settings…** to select `data/settings.json` inside the old folder. Reopen the app after importing and enter/save your OBS password once. Import preserves your hotkeys, taught triggers and timing.
- Stream Deck defaults remain Ctrl+Alt+F11 (POTG), Ctrl+Alt+F9 (Victory), Ctrl+Alt+F10 (Clip). Clear conflicting COD mute keybinds or choose custom shortcuts in both applications.

This is a preview Windows release. Automated checks cover DPAPI encryption on Windows, update integrity, reconnect scheduling, the packaged GUI runtime, installation, upgrades and keeping user settings during uninstall. Physical OBS/Aitum, microphone and Stream Deck use still need testing on your PC. The installer is not code-signed.

The source ZIP remains available for developers. Existing OBS/Aitum replay-buffer and recording setup requirements still apply.

Added a separate **watch area** for each taught screen trigger, useful for kill notifications that move within a notification panel.

1. Open **Screen triggers → Capture picture & teach trigger**, or press your Teach hotkey while the notification is visible.
2. Select **Notification graphic (orange)** and draw a tight box around stable lettering or a medal. Leave changing player names and scores out.
3. Select **Watch area (blue)** and draw the area of the OBS source where that graphic may appear.
4. Name the trigger, choose its delay (normally 0 for kill notifications) and save.

The matcher searches for the orange graphic anywhere entirely inside the blue box. Identical graphics outside it are ignored. **Reset watch area** restores the original near-graphic search. The watch area is saved per trigger and displayed in the trigger list. To change an existing trigger, remove it and teach it again.

Existing triggers keep their original near-graphic search and small movement tolerance. This is template matching for taught notifications; game banners are not pre-trained and this does not interpret changing kill-feed text or count eliminations. Existing match thresholds, consecutive-frame checks and cooldowns still apply.

Update through **Connection → Check for updates**, wait for **Update ready**, then close the bot to install **0.8.1**. Or install **RadDadClipBot-Setup-0.8.1.exe** over the current copy. Settings, hotkeys and templates are preserved. The installer is unsigned; live OBS/Aitum and game HUD behavior still need testing on your PC.

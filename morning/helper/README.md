# Morning Check-in helper

A small tray app for the work computer that reminds you to use Morning Check-in.

- **Morning:** the first time you use the computer after 06:30 on a weekday, it pops up "Morning check-in" with **Open check-in**, **In 1 h**, **In 2 h** and **Not today**.
- **Evening:** at 17:00 it pops up "Time to check out" the same way.
- If you move the check-in to later inside the app, the helper reminds you at that time. Once the app says you've checked in or out, it stops asking.
- Right-click the tray icon to open the app, postpone, or mark things done.

Install: Windows, double-click `setup_windows.bat` (it installs Python by itself if needed). Mac: right-click `setup_mac.command` → Open.
It updates itself once a day. If it ever stops working, double-click `update.bat`.
Reminder times: tray menu → Settings (`~/.morning-checkin/config.json`: `morning_from`, `checkout_at`, `weekdays_only`). Restart the helper after editing.

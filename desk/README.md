# Neck Lab desk helper

A small program for your work computer. It:

- notices when you arrive (first mouse or keyboard activity of the day) and suggests the 3-minute warm-up
- reminds you to take a break after 40 minutes of unbroken work, and to switch between sitting and standing every 30 minutes
- counts real breaks by itself: 2 minutes or more without touching the mouse or keyboard
- optionally watches your posture through a webcam on top of the monitor: shoulders raised, right shoulder higher, head forward, head tilted
- keeps a daily summary that the Neck Lab app picks up when you open it on this computer

Every reminder has **Done**, **Snooze** and **Skip**. Unanswered reminders close after 10 minutes and count as ignored.

## Install

**Windows:** install Python from python.org (tick "Add python.exe to PATH"), then double-click `setup_windows.bat`.
**Mac:** install Python from python.org, then right-click `setup_mac.command` → Open.

The icon appears in the system tray. Right-click it to say whether you're sitting or standing, log the warm-up, take a break now, pause reminders, turn the webcam on, or quit.

## Updates

The helper updates itself. A minute after it starts, and then once a day, it checks this folder on GitHub, downloads only the files that changed, and restarts. Tray menu → **Check for updates** does it right away. Your settings and day logs in `~/.neck-lab` are never touched. To turn it off, set `"auto_update": false` in the settings file.

If the helper ever stops working, double-click `update.bat` (Windows). It downloads the newest version and reinstalls it.

## Webcam

Turn on **Webcam posture tracking** in the tray menu. The first time it asks you to sit tall and relaxed for 8 seconds while looking at the screen: that's your calibration. Redo it with **Calibrate webcam** if you move the camera.

- Pictures are analysed on this computer with Google's MediaPipe and never saved or sent anywhere. Only the numbers are kept.
- The camera is used only while you're active at the computer.
- What it measures well: shoulders lifting toward the ears, one shoulder higher than the other, the head coming closer to the screen, the head tilting, and whether you're there at all.
- What it doesn't measure: exact angles like the photo analysis, or sitting versus standing on a desk where the monitor moves with you. Use the tray menu (or the position reminder's Switched button) for that.
- Light, clothing and camera angle affect it, so compare days with each other, not with a textbook value.

## Settings

Tray menu → **Open settings file** (`~/.neck-lab/config.json`). Change minutes, the workday hours, or change `app_url` (it opens https://sammejao.github.io/neck-lab/ by default). Restart the helper after editing.

## Sync to your phone

In the settings file, fill in `github_repo` (for example `yourname/neck-lab-data`) and `github_token` (the same token you pasted in the app). The helper then copies the day summaries to your data repo every 30 minutes, so they show up on your phone too. Restart the helper after editing.

## Data

Daily logs are in `~/.neck-lab/days/`. The app reads summaries from `http://127.0.0.1:47321/days`, which only this computer can reach. Open the app in Chrome or Edge on this computer to pick them up.

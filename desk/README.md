# Neck Lab desk helper

A small program for your work computer. It:

- notices when you arrive (first mouse or keyboard activity of the day) and suggests the 3-minute warm-up
- reminds you to take a break after 40 minutes of unbroken work, and to switch between sitting and standing every 30 minutes
- counts real breaks by itself: 2 minutes or more away from the mouse, the keyboard and the webcam
- tracks through a webcam on top of the monitor how your shoulders and head move as a work block goes on, and whether you sit or stand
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

The webcam starts by itself when you start using the computer. Once a minute it takes a short look (about 5 seconds with start-up), and in between it is free for video calls. During a call that uses the camera it simply skips. Turn it off with **Webcam posture tracking** in the tray menu.

There is no reference pose to record. Use **Check webcam view** once to see the picture with live numbers for 20 seconds, and aim the camera so your face, both shoulders and preferably your elbows are in it.

- **What changes while you work** is the main result. Each work block is compared with its own start (minutes 1-6 after you sit down or switch position).
- **Alignment** is checked against level shoulders and a screen 50-100 cm away, which is general desk guidance.
- Measured: how high each shoulder sits below the ears, the shoulder line, how far each elbow is out to the side (when it's in the picture), head tilt, nod and turn, and the distance to the screen.
- **Sitting or standing** is noticed when the desk goes up or down: the room behind you slides in the picture. If the screen stays put, it uses your head height instead. It assumes you start the day sitting, and it needs something other than a plain wall behind you. The tray menu still works as a correction.
- **Breaks**: if the webcam sees your face you're still at the desk, so reading without touching the mouse isn't counted as a break.
- Pictures are analysed on this computer with Google's MediaPipe and never saved or sent anywhere. Only the numbers are kept. The first start downloads the models (about 35 MB).
- It stops looking a few minutes after you leave.

What it can't tell you:

- Whether a muscle is relaxed. It sees that a shoulder is high, not that it is tense.
- How far your neck is bent forward or how your upper back curves. Film from the side with your phone for that.
- Exact distances. Centimetres assume an average face and a typical webcam, so trust the change more than the value. If you know your webcam's vertical field of view, set `camera_vfov`.
- Anything, if the camera moves or sits crooked: a tilted camera looks like uneven shoulders.

## Settings

Tray menu → **Open settings file** (`~/.neck-lab/config.json`). Change minutes, the workday hours, or change `app_url` (it opens https://sammejao.github.io/neck-lab/ by default). Restart the helper after editing.

## Sync to your phone

In the settings file, fill in `github_repo` (for example `yourname/neck-lab-data`) and `github_token` (the same token you pasted in the app). The helper then copies the day summaries to your data repo every 30 minutes, so they show up on your phone too. Restart the helper after editing.

## Data

Daily logs are in `~/.neck-lab/days/`. The app reads summaries from `http://127.0.0.1:47321/days`, which only this computer can reach. Open the app in Chrome or Edge on this computer to pick them up.

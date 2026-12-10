# Neck Lab, standalone version

The same app as the Claude version, as an installable web app (PWA) that works offline.

## On every device (phone and computer)

1. Open your Neck Lab address. Install it: iPhone Safari Share → Add to Home Screen; Android Chrome menu → Install app; Chrome/Edge on a computer: install icon in the address bar.
2. Insights → **Sync between devices**: your data repo (owner/neck-lab-data) and access token. On a new device, do this before the intake: your answers, plan and logs come over.
3. Insights → **Claude analysis**: your Anthropic API key. It stays on that device.

## Data

- Saved on the device and, with sync on, as JSON files in your private GitHub repo (newest change wins).
- Export and Import on the Insights tab still work as a backup.

## Updating

Claude pushes new versions to the app repo; GitHub Pages publishes them. The app picks up a new version the next time it opens online.

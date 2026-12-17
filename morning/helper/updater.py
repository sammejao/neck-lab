"""Keeps the Morning Check-in helper up to date from the public repository.

It compares each file in the repo's morning/helper/ folder with the copy next to this
file (by git blob hash, so it only downloads what changed), replaces changed
files, installs new requirements if requirements.txt changed, and tells the
caller to restart. Your settings and day logs live in ~/.morning-checkin and are
never touched.
"""
import hashlib, json, os, subprocess, sys, tempfile, urllib.request

REPO = "sammejao/neck-lab"
BRANCH = "main"
FOLDER = "morning/helper"
HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "morning-checkin-helper-updater", "Accept": "application/vnd.github+json"}
# Only these kinds of files are ever written.
ALLOWED = (".py", ".txt", ".md", ".bat", ".command")


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def local_sha(name):
    try:
        with open(os.path.join(HERE, name), "rb") as f:
            return blob_sha(f.read())
    except FileNotFoundError:
        return None


def remote_files():
    """[(name, sha, download_url)] for the files in the repo's morning/helper folder."""
    items = json.loads(_get(f"https://api.github.com/repos/{REPO}/contents/{FOLDER}?ref={BRANCH}"))
    return [(i["name"], i["sha"], i["download_url"]) for i in items
            if i.get("type") == "file" and i["name"].endswith(ALLOWED) and "/" not in i["name"]]


def check():
    """Names of files that differ from the repo. Raises on network errors."""
    return [n for n, sha, _ in remote_files() if local_sha(n) != sha]


def update():
    """Download changed files. Returns the list of changed names ([] if up to date)."""
    files = remote_files()
    todo = [(n, sha, url) for n, sha, url in files if local_sha(n) != sha]
    if not todo:
        return []
    # Download everything first and verify it, so a dropped connection never leaves half an update.
    got = {}
    for n, sha, url in todo:
        data = _get(url)
        if blob_sha(data) != sha:
            raise RuntimeError(f"{n}: download didn't match the repository")
        got[n] = data
    req_changed = "requirements.txt" in got
    for n, data in got.items():
        fd, tmp = tempfile.mkstemp(dir=HERE, prefix=".upd-")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(HERE, n))
    if req_changed:
        py = sys.executable
        if py.lower().endswith("pythonw.exe"):          # pip needs the console python next to it
            py = py[:-len("pythonw.exe")] + "python.exe"
        flags = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW
        subprocess.run([py, "-m", "pip", "install", "--quiet", "-r", os.path.join(HERE, "requirements.txt")],
                       creationflags=flags, timeout=900)
    return sorted(got)


def restart():
    """Start a fresh copy of the helper. The caller must quit right after."""
    env = dict(os.environ, CHECKIN_RESTART_WAIT="4")   # let the old copy free the local port first
    script = os.path.join(HERE, "checkin_helper.py")
    if sys.platform == "win32":
        subprocess.Popen([sys.executable, script], cwd=HERE, env=env,
                         creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        subprocess.Popen([sys.executable, script], cwd=HERE, env=env, start_new_session=True)


if __name__ == "__main__":
    changed = update()
    print("Updated: " + ", ".join(changed) if changed else "Already up to date.")

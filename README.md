# DevSnap

Hey! **DevSnap** is a macOS workspace snapshot and quick-restore tool that I built to save my active folders, open browser tabs/links, and recent commands into `snapshots.json` so I can come back to them easily later.

When I first started making this, it was mostly a command-line script (`devsnap.py`), and then I also built a sci-fi style HUD dashboard (`dashboard.py`) so I could capture, restore, open links/folders, and delete snapshots using buttons instead of typing commands every time.

---

## Why I Built This

Whenever I am coding, testing, or switching between projects, I usually have a bunch of folders, browser tabs, and terminal commands open. Reopening everything one by one takes time and breaks focus, so I wanted a simple tool that saves a snapshot of my workspace and lets me bring it back whenever I need it.

---

## Files in This Project

- `devsnap.py` — Main CLI entry point where you can run `snap`, `list`, and `restore` from the terminal.
- `snapshot_ops.py` — Handles grabbing workspace info on macOS (like Finder folders and Chrome tabs) and restoring saved workspaces.
- `storage.py` — Helps read and write snapshot data into `snapshots.json`.
- `dashboard.py` — Starts a local web server, finds an open port, opens the browser automatically, and shows the sci-fi HUD dashboard with buttons for everything.
- `snapshots.json` — Local JSON file where all saved snapshots are stored.
- `README.md` — This file explaining how everything works.

---

## Dashboard (`dashboard.py`) — Every Button & Control Explained

I made `dashboard.py` so that once you launch it, you don't really need to touch the terminal again. Here is what every button and section on the dashboard does:

### Top Bar Controls
- **⚡ CAPTURE SNAP** (`doSnap(btn)`)
  - When you click this, it disables the button for a second so you don't accidentally click twice, shows a small status message at the bottom right, and sends a `POST /api/snap` request.
  - It grabs your current folders, open browser links, and recent commands, saves them as a new snapshot in `snapshots.json`, and reloads the page so your new snapshot card shows up at the top.
- **↻ SYNC** (`location.reload()`)
  - Reloads the dashboard page to make sure you are seeing the latest data from `snapshots.json`.
- **Search / Filter Input (`SCAN NODES / LINKS / PATHS...`)** (`applyFilter()`)
  - As you type in this box, it filters the snapshot cards live on the page by checking the snapshot ID, date/time, folder paths, URLs, and saved commands.

### Top Stats Cards
Right below the header, there are 4 counter boxes calculated from `snapshots.json`:
- **ACTIVE SNAP NODES** — How many total snapshots are currently saved.
- **LOCKED DIRECTORIES** — Total folder paths saved across all snapshots.
- **SAVED WEB TABS** — Total URLs/links saved across all snapshots.
- **CAPTURED SIGNALS** — Total shell commands/signals saved across all snapshots.

### Buttons Inside Each Snapshot Card
Every saved snapshot shows up as a card (like `SNAP-231500`) with its timestamp and buttons:
- **⚡ RESTORE WORKSPACE** (`doRestore(snapId, btn)`)
  - Sends a `POST /api/restore` request with that snapshot's ID.
  - It finds that snapshot in `snapshots.json` and opens all its saved URLs in your browser and saved folders in Finder, then shows a toast message telling you how many links and folders were restored.
- **✕ PURGE** (`doDelete(snapId)`)
  - Sends a `POST /api/delete` request with that snapshot's ID, removes that snapshot from `snapshots.json`, and refreshes the dashboard.
- **OPEN** (`openItem(folderPath)`)
  - Sits next to each saved folder path inside a card. Clicking it sends `POST /api/open` and opens that specific folder in Finder.
- **LAUNCH** (`openItem(url)`)
  - Sits next to each saved URL inside a card. Clicking it sends `POST /api/open` and opens that link in your browser.

### Empty State & Notifications
- **⚡ CAPTURE FIRST SNAP NOW** — If `snapshots.json` is empty and there are no snapshots yet, this big button shows up in the middle so you can take your first snapshot right away.
- **Bottom-Right Toast Messages** (`showToast(msg, isErr)`) — Whenever you capture, restore, open, or delete something, a small notification pops up in the bottom-right corner and disappears after ~2.6 seconds.

---

## How the Functions in `dashboard.py` Work

If you open `dashboard.py`, here is what the main Python functions do behind the scenes:

1. **`load_local_module(filename, module_name)`**
   - Checks if `storage.py` or `snapshot_ops.py` exists in the same folder and tries to load it safely so `dashboard.py` can use them if they are there, without crashing if one is missing.
2. **`read_snapshots_store()`**
   - Reads `snapshots.json` and returns a Python list of snapshots. If the file doesn't exist yet or has invalid JSON, it safely returns an empty list `[]`.
3. **`write_snapshots_store(snapshots)`**
   - Saves the updated list of snapshots back into `snapshots.json` formatted nicely with indentation.
4. **`open_target(target)`**
   - Checks if a target is a web URL (`http://` or `https://`) and opens it using `webbrowser.open()`, or if it's a folder path, expands `~` and opens it with macOS `open` (or `startfile` / `xdg-open` on other OSes).
5. **`capture_macos_workspace()`**
   - Uses `osascript` (AppleScript) on macOS to check open **Finder** windows and open **Google Chrome** tabs, reads recent commands from `~/.zsh_history`, and packs everything into a snapshot dictionary with an `id`, `created_at` timestamp, `folders`, `urls`, and `commands`.
6. **`trigger_snap()`**
   - Tries calling a snapshot function from `snapshot_ops.py` first, and if not available, uses `capture_macos_workspace()`. Then it appends the new snapshot to `snapshots.json` and returns a JSON response to the dashboard.
7. **`trigger_restore(snap_id)`**
   - Finds the snapshot by `snap_id` (or grabs the latest one if not matched) and restores its links and folders either via `snapshot_ops.py` or by calling `open_target()` on each item.
8. **`trigger_delete(snap_id)`**
   - Filters out the snapshot with `snap_id` and saves the updated list back to `snapshots.json`.
9. **`find_free_port(preferred)`**
   - Tries port `8765` first, and if that port is already busy, asks the OS for any free available port so the server always starts cleanly.
10. **`render_html(snapshots)`**
    - Builds the HTML/CSS/JS page dynamically from the saved snapshots and escapes text with `html.escape()` so special characters don't break the page.
11. **`main()`**
    - Starts `ThreadingHTTPServer` in a background daemon thread, opens `http://127.0.0.1:<port>` in your default browser automatically after `0.35` seconds, and shuts down cleanly if you press `Ctrl+C`.

---

## Local Server Routes (`HudHandler`)

When `dashboard.py` is running, it handles these local routes:

- `GET /` — Loads and renders the full Sci-Fi HUD dashboard page.
- `GET /api/snapshots` — Returns the raw JSON list of saved snapshots.
- `POST /api/snap` — Captures a new snapshot and saves it to `snapshots.json`.
- `POST /api/restore` — Restores folders and URLs for a given snapshot `id`.
- `POST /api/delete` — Deletes a snapshot by `id`.
- `POST /api/open` — Opens a single folder path or URL passed in `target`.

---

## How to Run It

### 1. Start the Dashboard (Recommended)
Run this in your terminal:

```bash
python3 dashboard.py




If you prefer using the terminal directly:
Bash
python3 devsnap.py snap
python3 devsnap.py list
python3 devsnap.py restore
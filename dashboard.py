import datetime
import html
import importlib.util
import json
import os
import platform
import socket
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST = "127.0.0.1"
PREFERRED_PORT = 8765
BASE_DIR = Path(__file__).resolve().parent
SNAP_FILE = BASE_DIR / "snapshots.json"


def load_local_module(filename: str, module_name: str):
    path = BASE_DIR / filename
    if not path.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    except Exception:
        return None
    return None


STORAGE_MOD = load_local_module("storage.py", "devsnap_storage")
OPS_MOD = load_local_module("snapshot_ops.py", "devsnap_ops")


def read_snapshots_store() -> list[dict]:
    if SNAP_FILE.exists():
        try:
            data = json.loads(SNAP_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("snapshots"), list):
                return data["snapshots"]
        except Exception:
            pass
    return []


def write_snapshots_store(snapshots: list[dict]) -> None:
    SNAP_FILE.write_text(json.dumps(snapshots, indent=2, ensure_ascii=False), encoding="utf-8")


def open_target(target: str) -> None:
    t = str(target).strip()
    if not t:
        return
    expanded = os.path.expanduser(t)
    if t.startswith(("http://", "https://")):
        webbrowser.open(t)
        return
    if platform.system() == "Darwin":
        subprocess.Popen(["open", expanded], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif platform.system() == "Windows":
        os.startfile(expanded)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", expanded], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def capture_macos_workspace() -> dict:
    folders: list[str] = [str(BASE_DIR)]
    urls: list[str] = []
    commands: list[str] = []

    if platform.system() == "Darwin":
        try:
            finder_script = '''
            tell application "Finder"
                if (count of Finder windows) > 0 then
                    set folderList to {}
                    repeat with w in Finder windows
                        try
                            set end of folderList to POSIX path of (target of w as alias)
                        end try
                    end repeat
                    return folderList
                end if
            end tell
            return ""
            '''
            out = subprocess.check_output(["osascript", "-e", finder_script], text=True, stderr=subprocess.DEVNULL).strip()
            for item in out.split(", "):
                p = item.strip()
                if p and p not in folders:
                    folders.append(p)
        except Exception:
            pass

        try:
            chrome_script = '''
            if application "Google Chrome" is running then
                tell application "Google Chrome"
                    set tabList to {}
                    repeat with w in windows
                        repeat with t in tabs of w
                            set end of tabList to URL of t
                        end repeat
                    end repeat
                    return tabList
                end tell
            end if
            return ""
            '''
            out = subprocess.check_output(["osascript", "-e", chrome_script], text=True, stderr=subprocess.DEVNULL).strip()
            for item in out.split(", "):
                u = item.strip()
                if u.startswith(("http://", "https://")) and u not in urls:
                    urls.append(u)
        except Exception:
            pass

    if not urls:
        urls = ["https://github.com/ShadowSecMohit-X/devsnap-"]

    zsh_hist = Path.home() / ".zsh_history"
    if zsh_hist.exists():
        try:
            lines = zsh_hist.read_text(encoding="utf-8", errors="ignore").splitlines()[-15:]
            for line in lines:
                cmd = line.split(";", 1)[-1].strip() if ";" in line else line.strip()
                if cmd and cmd not in commands:
                    commands.append(cmd)
        except Exception:
            pass

    if not commands:
        commands = ["dashboard-ui :: snap-captured", "dashboard-ui :: workspace-synced"]

    now = datetime.datetime.now()
    snap_id = f"SNAP-{now.strftime('%H%M%S')}"
    return {
        "id": snap_id,
        "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "folders": folders[:12],
        "urls": urls[:20],
        "commands": commands[-10:],
    }


def trigger_snap() -> dict:
    snap: dict | None = None
    if OPS_MOD is not None:
        for fn_name in ("take_snapshot", "capture_snapshot", "create_snapshot", "snap_workspace"):
            fn = getattr(OPS_MOD, fn_name, None)
            if callable(fn):
                try:
                    res = fn()
                    if isinstance(res, dict):
                        snap = res
                        break
                except Exception:
                    pass

    if snap is None:
        snap = capture_macos_workspace()

    snaps = read_snapshots_store()
    snaps.append(snap)
    write_snapshots_store(snaps)

    if STORAGE_MOD is not None:
        for fn_name in ("save_snapshots", "save_snapshot", "write_snapshots"):
            fn = getattr(STORAGE_MOD, fn_name, None)
            if callable(fn):
                try:
                    if fn_name == "save_snapshot":
                        fn(snap)
                    else:
                        fn(snaps)
                    break
                except Exception:
                    pass

    return {"ok": True, "message": f"Captured {snap.get('id', 'snapshot')} directly via HUD", "snapshot": snap}


def trigger_restore(snap_id: str) -> dict:
    snaps = read_snapshots_store()
    target_snap = next((s for s in snaps if str(s.get("id")) == snap_id), None)
    if target_snap is None and snaps:
        target_snap = snaps[-1]

    if not target_snap:
        return {"ok": False, "message": "No snapshot found to restore"}

    restored_from_module = False
    if OPS_MOD is not None:
        for fn_name in ("restore_snapshot", "apply_snapshot", "load_snapshot"):
            fn = getattr(OPS_MOD, fn_name, None)
            if callable(fn):
                try:
                    fn(target_snap)
                    restored_from_module = True
                    break
                except Exception:
                    pass

    if not restored_from_module:
        for u in target_snap.get("urls") or []:
            open_target(str(u))
        for f in target_snap.get("folders") or []:
            open_target(str(f))

    return {
        "ok": True,
        "message": f"Restored {target_snap.get('id', 'workspace')} ({len(target_snap.get('urls') or [])} links, {len(target_snap.get('folders') or [])} folders)",
    }


def trigger_delete(snap_id: str) -> dict:
    snaps = read_snapshots_store()
    new_snaps = [s for s in snaps if str(s.get("id")) != snap_id]
    write_snapshots_store(new_snaps)
    return {"ok": True, "message": f"Purged {snap_id} from matrix"}


def find_free_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, preferred))
            return preferred
        except OSError:
            s.bind((HOST, 0))
            return s.getsockname()[1]


def render_html(snapshots: list[dict]) -> str:
    total_snaps = len(snapshots)
    total_folders = sum(len(s.get("folders") or []) for s in snapshots)
    total_urls = sum(len(s.get("urls") or []) for s in snapshots)
    total_cmds = sum(len(s.get("commands") or []) for s in snapshots)

    cards = []
    for i, snap in enumerate(reversed(snapshots)):
        snap_id_raw = str(snap.get("id") or f"SNAP-{total_snaps - i}")
        snap_id = html.escape(snap_id_raw)
        created = html.escape(str(snap.get("created_at") or "SYNCED"))
        folders = snap.get("folders") or []
        urls = snap.get("urls") or []
        commands = snap.get("commands") or []

        folder_rows = "".join(
            f"""
            <div class="item-row">
              <span class="mono">{html.escape(str(f))}</span>
              <button class="mini-btn" onclick="openItem('{html.escape(str(f), quote=True)}')">OPEN</button>
            </div>
            """
            for f in folders
        ) or '<div class="empty">NO FOLDERS IN NODE</div>'

        url_rows = "".join(
            f"""
            <div class="item-row">
              <span class="mono link-txt">{html.escape(str(u))}</span>
              <button class="mini-btn" onclick="openItem('{html.escape(str(u), quote=True)}')">LAUNCH</button>
            </div>
            """
            for u in urls
        ) or '<div class="empty">NO ACTIVE TABS IN NODE</div>'

        cmd_rows = "".join(
            f'<div class="item-row"><span class="mono cmd-txt">&gt;_ {html.escape(str(c))}</span></div>'
            for c in commands
        ) or '<div class="empty">NO LOGGED SIGNALS</div>'

        search_blob = html.escape(
            (snap_id_raw + " " + created + " " + " ".join(map(str, folders)) + " " + " ".join(map(str, urls)) + " " + " ".join(map(str, commands))).lower(),
            quote=True,
        )

        cards.append(
            f"""
            <article class="hud-card snap-node" data-search="{search_blob}">
              <div class="node-header">
                <div class="node-meta">
                  <span class="pulse-dot"></span>
                  <strong class="node-id">{snap_id}</strong>
                  <span class="node-time">{created}</span>
                </div>
                <div class="node-actions">
                  <button class="cyber-btn primary" onclick="doRestore('{html.escape(snap_id_raw, quote=True)}', this)">⚡ RESTORE WORKSPACE</button>
                  <button class="cyber-btn danger" onclick="doDelete('{html.escape(snap_id_raw, quote=True)}')">✕ PURGE</button>
                </div>
              </div>
              <div class="cols-3">
                <div class="col-box">
                  <div class="col-title">DIRECTORIES [{len(folders)}]</div>
                  <div class="list-stack">{folder_rows}</div>
                </div>
                <div class="col-box">
                  <div class="col-title">NEURAL LINKS / TABS [{len(urls)}]</div>
                  <div class="list-stack">{url_rows}</div>
                </div>
                <div class="col-box">
                  <div class="col-title">CAPTURED SIGNALS [{len(commands)}]</div>
                  <div class="list-stack">{cmd_rows}</div>
                </div>
              </div>
            </article>
            """
        )

    cards_markup = "".join(cards) if cards else """
      <div class="hud-card empty-state">
        <div class="sci-title">AWAITING FIRST WORKSPACE CAPTURE</div>
        <p>Kisi terminal ki zaroorat nahi hai — upar <strong>CAPTURE SNAP</strong> button dabaiye aur aapka workspace turant lock ho jayega.</p>
        <button class="cyber-btn primary big" onclick="doSnap(this)">⚡ CAPTURE FIRST SNAP NOW</button>
      </div>
    """

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>DEVSNAP // SCI-FI COMMAND DECK</title>
  <style>
    :root {{
      --bg: #04070d;
      --hud: rgba(9, 16, 30, 0.88);
      --hud-2: rgba(14, 25, 46, 0.92);
      --cyan: #00f0ff;
      --violet: #9d4edd;
      --emerald: #00ff9d;
      --crimson: #ff3366;
      --text: #eaf6ff;
      --dim: #7b93b2;
      --line: rgba(0, 240, 255, 0.24);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: "Orbitron", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
      background:
        radial-gradient(circle at 15% 10%, rgba(0, 240, 255, 0.12), transparent 35%),
        radial-gradient(circle at 85% 20%, rgba(157, 78, 221, 0.14), transparent 40%),
        linear-gradient(rgba(0, 240, 255, 0.03) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 240, 255, 0.03) 1px, transparent 1px),
        var(--bg);
      background-size: auto, auto, 32px 32px, 32px 32px, auto;
      color: var(--text);
      padding: 24px;
    }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    .topbar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      background: var(--hud);
      border: 1px solid var(--line);
      border-left: 4px solid var(--cyan);
      border-radius: 14px;
      padding: 18px 22px;
      box-shadow: 0 0 30px rgba(0, 240, 255, 0.08);
      margin-bottom: 20px;
    }}
    .brand-tag {{
      font-size: 11px;
      letter-spacing: 0.22em;
      color: var(--cyan);
      text-transform: uppercase;
    }}
    h1 {{
      margin: 4px 0 0;
      font-size: 24px;
      letter-spacing: 0.08em;
      text-shadow: 0 0 14px rgba(0, 240, 255, 0.35);
    }}
    .controls-bar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    .search-box {{
      background: var(--hud-2);
      border: 1px solid var(--line);
      color: var(--text);
      padding: 10px 14px;
      border-radius: 10px;
      font-family: inherit;
      font-size: 12px;
      min-width: 230px;
      outline: none;
    }}
    .search-box:focus {{ border-color: var(--cyan); box-shadow: 0 0 12px rgba(0, 240, 255, 0.25); }}
    .cyber-btn {{
      background: var(--hud-2);
      color: var(--text);
      border: 1px solid var(--line);
      padding: 10px 16px;
      border-radius: 10px;
      font-family: inherit;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.06em;
      cursor: pointer;
      transition: transform 0.12s ease, box-shadow 0.2s ease, border-color 0.2s ease;
    }}
    .cyber-btn:hover {{ transform: translateY(-1px); border-color: var(--cyan); box-shadow: 0 0 16px rgba(0, 240, 255, 0.25); }}
    .cyber-btn:disabled {{ opacity: 0.55; cursor: wait; }}
    .cyber-btn.primary {{
      background: linear-gradient(135deg, rgba(0, 240, 255, 0.22), rgba(157, 78, 221, 0.24));
      border-color: var(--cyan);
      color: #ffffff;
    }}
    .cyber-btn.danger {{ border-color: rgba(255, 51, 102, 0.45); color: #ff80a0; }}
    .cyber-btn.danger:hover {{ border-color: var(--crimson); box-shadow: 0 0 14px rgba(255, 51, 102, 0.28); }}
    .cyber-btn.big {{ padding: 14px 24px; font-size: 13px; margin-top: 12px; }}

    .telemetry {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .metric {{
      background: var(--hud);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 16px 18px;
      position: relative;
      overflow: hidden;
    }}
    .metric::after {{
      content: "";
      position: absolute;
      top: 0; left: 0; right: 0;
      height: 2px;
      background: linear-gradient(90deg, var(--cyan), var(--violet));
    }}
    .metric .val {{ font-size: 28px; font-weight: 800; color: var(--cyan); }}
    .metric .lbl {{ font-size: 11px; color: var(--dim); letter-spacing: 0.14em; margin-top: 4px; }}

    .hud-card {{
      background: var(--hud);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 18px 20px;
      margin-bottom: 16px;
      box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45);
    }}
    .node-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding-bottom: 14px;
      border-bottom: 1px solid rgba(0, 240, 255, 0.14);
      margin-bottom: 16px;
    }}
    .node-meta {{ display: flex; align-items: center; gap: 10px; }}
    .pulse-dot {{
      width: 9px; height: 9px; border-radius: 50%;
      background: var(--emerald);
      box-shadow: 0 0 10px var(--emerald);
    }}
    .node-id {{ font-size: 15px; color: var(--cyan); letter-spacing: 0.08em; }}
    .node-time {{ font-size: 12px; color: var(--dim); }}
    .node-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}

    .cols-3 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }}
    .col-box {{
      background: var(--hud-2);
      border: 1px solid rgba(0, 240, 255, 0.12);
      border-radius: 10px;
      padding: 12px;
    }}
    .col-title {{
      font-size: 11px;
      letter-spacing: 0.14em;
      color: var(--violet);
      margin-bottom: 10px;
      font-weight: 700;
    }}
    .list-stack {{ display: grid; gap: 7px; }}
    .item-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      background: rgba(4, 7, 13, 0.72);
      border: 1px solid rgba(255, 255, 255, 0.06);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 12px;
    }}
    .mono {{ word-break: break-all; color: var(--text); }}
    .link-txt {{ color: var(--cyan); }}
    .cmd-txt {{ color: var(--emerald); }}
    .empty {{ font-size: 11px; color: var(--dim); padding: 8px; }}
    .mini-btn {{
      background: rgba(0, 240, 255, 0.12);
      color: var(--cyan);
      border: 1px solid rgba(0, 240, 255, 0.35);
      border-radius: 6px;
      padding: 4px 8px;
      font-family: inherit;
      font-size: 10px;
      font-weight: 700;
      cursor: pointer;
      flex-shrink: 0;
    }}
    .mini-btn:hover {{ background: rgba(0, 240, 255, 0.25); }}

    .empty-state {{ text-align: center; padding: 44px 20px; }}
    .sci-title {{ font-size: 16px; color: var(--cyan); letter-spacing: 0.12em; margin-bottom: 8px; }}
    .empty-state p {{ color: var(--dim); font-size: 13px; max-width: 520px; margin: 0 auto 10px; }}

    .toast {{
      position: fixed;
      right: 22px;
      bottom: 22px;
      background: var(--hud-2);
      border: 1px solid var(--emerald);
      color: var(--emerald);
      padding: 12px 18px;
      border-radius: 10px;
      font-size: 12px;
      box-shadow: 0 0 24px rgba(0, 255, 157, 0.22);
      opacity: 0;
      transform: translateY(10px);
      transition: opacity 0.2s ease, transform 0.2s ease;
      pointer-events: none;
      z-index: 999;
    }}
    .toast.show {{ opacity: 1; transform: translateY(0); }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div>
        <div class="brand-tag">DEVSNAP // ZERO-TERMINAL HUD</div>
        <h1>WORKSPACE COMMAND DECK</h1>
      </div>
      <div class="controls-bar">
        <input id="filterInput" class="search-box" type="search" placeholder="SCAN NODES / LINKS / PATHS..." oninput="applyFilter()" />
        <button class="cyber-btn primary" onclick="doSnap(this)">⚡ CAPTURE SNAP</button>
        <button class="cyber-btn" onclick="location.reload()">↻ SYNC</button>
      </div>
    </header>

    <section class="telemetry">
      <div class="metric"><div class="val">{total_snaps}</div><div class="lbl">ACTIVE SNAP NODES</div></div>
      <div class="metric"><div class="val">{total_folders}</div><div class="lbl">LOCKED DIRECTORIES</div></div>
      <div class="metric"><div class="val">{total_urls}</div><div class="lbl">SAVED WEB TABS</div></div>
      <div class="metric"><div class="val">{total_cmds}</div><div class="lbl">CAPTURED SIGNALS</div></div>
    </section>

    <main id="nodesContainer">
      {cards_markup}
    </main>
  </div>

  <div id="hudToast" class="toast"></div>

  <script>
    function showToast(msg, isErr = false) {{
      const el = document.getElementById("hudToast");
      el.textContent = msg;
      el.style.borderColor = isErr ? "#ff3366" : "#00ff9d";
      el.style.color = isErr ? "#ff80a0" : "#00ff9d";
      el.classList.add("show");
      clearTimeout(window.__toastTimer);
      window.__toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
    }}

    function applyFilter() {{
      const q = document.getElementById("filterInput").value.trim().toLowerCase();
      document.querySelectorAll(".snap-node").forEach(node => {{
        const hay = node.getAttribute("data-search") || "";
        node.style.display = hay.includes(q) ? "" : "none";
      }});
    }}

    async function postAction(endpoint, payload = {{}}) {{
      const res = await fetch(endpoint, {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify(payload)
      }});
      return await res.json();
    }}

    async function doSnap(btn) {{
      btn.disabled = true;
      showToast("CAPTURING WORKSPACE STATE...");
      try {{
        const data = await postAction("/api/snap");
        showToast(data.message || "SNAP LOCKED", !data.ok);
        setTimeout(() => location.reload(), 550);
      }} catch (e) {{
        showToast("CAPTURE ERROR", true);
        btn.disabled = false;
      }}
    }}

    async function doRestore(snapId, btn) {{
      btn.disabled = true;
      showToast("RESTORING " + snapId + "...");
      try {{
        const data = await postAction("/api/restore", {{ id: snapId }});
        showToast(data.message || "WORKSPACE RESTORED", !data.ok);
      }} catch (e) {{
        showToast("RESTORE ERROR", true);
      }} finally {{
        btn.disabled = false;
      }}
    }}

    async function doDelete(snapId) {{
      try {{
        const data = await postAction("/api/delete", {{ id: snapId }});
        showToast(data.message || "NODE PURGED", !data.ok);
        setTimeout(() => location.reload(), 400);
      }} catch (e) {{
        showToast("PURGE ERROR", true);
      }}
    }}

    async function openItem(target) {{
      try {{
        await postAction("/api/open", {{ target }});
        showToast("OPENED: " + target);
      }} catch (e) {{
        showToast("FAILED TO OPEN", true);
      }}
    }}
  </script>
</body>
</html>"""


class HudHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload: dict, status: int = 200):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        snaps = read_snapshots_store()
        if parsed.path == "/api/snapshots":
            self._send_json({"snapshots": snaps})
            return

        html_bytes = render_html(snaps).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html_bytes)))
        self.end_headers()
        self.wfile.write(html_bytes)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            data = {}

        if parsed.path == "/api/snap":
            self._send_json(trigger_snap())
        elif parsed.path == "/api/restore":
            self._send_json(trigger_restore(str(data.get("id") or "")))
        elif parsed.path == "/api/delete":
            self._send_json(trigger_delete(str(data.get("id") or "")))
        elif parsed.path == "/api/open":
            open_target(str(data.get("target") or ""))
            self._send_json({"ok": True})
        else:
            self._send_json({"ok": False, "message": "Unknown endpoint"}, 404)

    def log_message(self, format, *args):
        return


def main():
    port = find_free_port(PREFERRED_PORT)
    url = f"http://{HOST}:{port}"
    server = ThreadingHTTPServer((HOST, port), HudHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    threading.Timer(0.35, lambda: webbrowser.open(url)).start()
    print(f"DEVSNAP Sci-Fi HUD active at {url}")
    print("Close this window or press Ctrl+C to shut down.")

    try:
        while thread.is_alive():
            thread.join(timeout=1.0)
    except KeyboardInterrupt:
        print("\nShutting down HUD...")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
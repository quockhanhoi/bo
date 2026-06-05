"""
app.py — Entry point cho Render.com
Flask web dashboard + bot Facebook chạy song song.
"""
from __future__ import annotations
import json, os, sys, threading, time, traceback, importlib
from datetime import datetime
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory

HERE = Path(__file__).resolve().parent
# Code _core, _messaging, modules nằm ngay thư mục gốc
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _core._session import dataGetHome
from _messaging._send import api as SendAPI
from _messaging._listening import listeningEvent

# ---------------------------------------------------------------------------
# Globals
# ---------------------------------------------------------------------------
LOG_BUFFER: list[dict] = []
CHAT_MESSAGES: dict[str, list[dict]] = {}
THREADS_META:  dict[str, dict] = {}
BOT_STATUS = {"running": False, "uid": None, "start_time": None}
DISABLED_CMDS: set[str] = set()

CONFIG_PATH   = HERE / "config.json"
MODULES_DIR   = HERE / "modules"
DISABLED_PATH = HERE / "disabled_cmds.json"

ALL_COMMANDS = ["ping","help","id","echo","search","unsend","pin","love","ff","lq"]

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
def log(tag: str, msg: str, level: str = "info") -> None:
    line = {"ts": datetime.now().strftime("%H:%M:%S"), "tag": tag, "msg": msg, "level": level}
    print(f"[{line['ts']}] [{tag}] {msg}", flush=True)
    LOG_BUFFER.append(line)
    if len(LOG_BUFFER) > 300:
        LOG_BUFFER.pop(0)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DEFAULT_CONFIG = {"cookies": "", "prefix": "/", "admins": []}

def load_config() -> dict:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False))
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    return cfg

def save_config(cfg: dict) -> None:
    with CONFIG_PATH.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

def load_disabled():
    global DISABLED_CMDS
    if DISABLED_PATH.exists():
        DISABLED_CMDS = set(json.loads(DISABLED_PATH.read_text()))

def save_disabled():
    DISABLED_PATH.write_text(json.dumps(list(DISABLED_CMDS)))

load_disabled()

# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------
class SimpleBot:
    def __init__(self, dataFB, prefix="/", admins=None):
        self.dataFB   = dataFB
        self.prefix   = prefix
        self.admins   = set(map(str, admins or []))
        self.sender   = SendAPI()
        self.listener = listeningEvent(dataFB)
        self._last_mid: str | None = None
        self._last_bot_msg: dict[str, str] = {}
        self._load_handlers()

    def _load_handlers(self):
        self._handlers = {}
        for name in ALL_COMMANDS:
            try:
                mod = importlib.import_module(f"modules.{name}")
                self._handlers[name] = mod.handle
            except Exception as e:
                log("bot", f"Không load được module {name}: {e}", "warn")

    def run(self):
        log("bot", f"Đăng nhập UID = {self.dataFB.get('FacebookID')}")
        BOT_STATUS.update({"running": True, "uid": self.dataFB.get("FacebookID"), "start_time": time.time()})
        self.listener.get_last_seq_id()
        t = threading.Thread(target=self.listener.connect_mqtt, daemon=True)
        t.start()
        log("bot", "Listener khởi động thành công ✓")
        while BOT_STATUS["running"]:
            self._poll()
            time.sleep(0.3)

    def stop(self):
        BOT_STATUS["running"] = False
        log("bot", "Bot đã dừng.")

    def _poll(self):
        snap = self.listener.bodyResults
        mid  = snap.get("messageID")
        body = snap.get("body")
        if not mid or mid == self._last_mid:
            return
        self._last_mid = mid
        sender_id = str(snap.get("userID") or "")
        thread_id = str(snap.get("replyToID") or "")
        bot_id    = str(self.dataFB.get("FacebookID"))

        msg_obj = {
            "id": mid, "sender": sender_id,
            "body": body or "",
            "ts": snap.get("timestamp", int(time.time()*1000)),
            "from_bot": sender_id == bot_id,
        }
        if thread_id:
            CHAT_MESSAGES.setdefault(thread_id, []).append(msg_obj)
            if len(CHAT_MESSAGES[thread_id]) > 200:
                CHAT_MESSAGES[thread_id].pop(0)
            THREADS_META[thread_id] = {
                "id": thread_id,
                "last_msg": body or "",
                "last_ts": msg_obj["ts"],
                "name": THREADS_META.get(thread_id, {}).get("name", f"Thread {thread_id[-6:]}"),
            }

        if not body or sender_id == bot_id:
            return
        if not body.startswith(self.prefix):
            return
        parts = body[len(self.prefix):].strip().split(maxsplit=1)
        if not parts:
            return
        cmd = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""
        if cmd in DISABLED_CMDS:
            return
        handler = self._handlers.get(cmd)
        if handler is None:
            return
        log("cmd", f"/{cmd} từ {sender_id}")
        try:
            handler(self, snap, arg)
        except Exception as e:
            log("err", f"Lỗi /{cmd}: {e}", "error")
            traceback.print_exc()

    def send_message(self, thread_id: str, content: str) -> bool:
        try:
            result = self.sender.send(self.dataFB, content, thread_id)
            ok = isinstance(result, dict) and result.get("success") == 1
            if ok:
                mid = result.get("payload", {}).get("messageID", "")
                CHAT_MESSAGES.setdefault(thread_id, []).append({
                    "id": mid, "sender": str(self.dataFB.get("FacebookID")),
                    "body": content, "ts": int(time.time()*1000), "from_bot": True,
                })
                log("send", f"→ {thread_id}: {content!r}")
            return ok
        except Exception as e:
            log("err", f"Lỗi gửi tin: {e}", "error")
            return False

    def _reply(self, snap, content):
        thread_id = snap["replyToID"]
        type_chat = "user" if snap.get("type") == "user" else None
        result = self.sender.send(
            self.dataFB, content, thread_id,
            typeChat=type_chat, replyMessage=True, messageID=snap.get("messageID"),
        )
        if isinstance(result, dict) and result.get("success") == 1:
            try:
                self._last_bot_msg[str(thread_id)] = result["payload"]["messageID"]
            except: pass
            log("send", f"→ {thread_id}: {content!r}")
        else:
            log("send", f"FAIL → {thread_id}: {result}", "warn")


_bot: SimpleBot | None = None

def start_bot():
    global _bot
    if BOT_STATUS["running"]:
        return False, "Bot đang chạy rồi."
    cfg = load_config()
    if not cfg.get("cookies") or len(cfg["cookies"]) < 20:
        return False, "Chưa có cookie. Vào tab Cấu Hình để nhập."
    try:
        log("boot", "Đang lấy session từ cookie…")
        dataFB = dataGetHome(cfg["cookies"])
        if not dataFB.get("FacebookID"):
            return False, "Cookie không hợp lệ hoặc đã hết hạn."
        _bot = SimpleBot(dataFB, prefix=cfg["prefix"], admins=cfg["admins"])
        threading.Thread(target=_bot.run, daemon=True).start()
        return True, f"Bot khởi động! UID: {dataFB.get('FacebookID')}"
    except Exception as e:
        log("err", str(e), "error")
        return False, f"Lỗi: {e}"

def stop_bot():
    global _bot
    if not BOT_STATUS["running"]:
        return False, "Bot không chạy."
    if _bot: _bot.stop()
    _bot = None
    return True, "Bot đã dừng."

# ---------------------------------------------------------------------------
# Flask
# ---------------------------------------------------------------------------
app = Flask(__name__, static_folder="web/static")

@app.route("/")
def index():
    return send_from_directory("web", "index.html")

@app.route("/api/status")
def api_status():
    uptime = int(time.time() - BOT_STATUS["start_time"]) if BOT_STATUS["start_time"] and BOT_STATUS["running"] else 0
    return jsonify({"running": BOT_STATUS["running"], "uid": BOT_STATUS["uid"], "uptime": uptime})

@app.route("/api/logs")
def api_logs():
    n = int(request.args.get("n", 100))
    return jsonify({"logs": LOG_BUFFER[-n:]})

@app.route("/api/start", methods=["POST"])
def api_start():
    ok, msg = start_bot()
    return jsonify({"ok": ok, "msg": msg})

@app.route("/api/stop", methods=["POST"])
def api_stop():
    ok, msg = stop_bot()
    return jsonify({"ok": ok, "msg": msg})

@app.route("/api/config", methods=["GET"])
def api_config_get():
    cfg = load_config()
    safe = dict(cfg)
    if safe.get("cookies") and len(safe["cookies"]) > 20:
        safe["cookies_hint"] = safe["cookies"][:12] + "…(đã lưu)"
    safe["cookies"] = ""
    return jsonify(safe)

@app.route("/api/config", methods=["POST"])
def api_config_save():
    data = request.get_json(force=True) or {}
    cfg  = load_config()
    if data.get("cookies"):
        cfg["cookies"] = data["cookies"]
    if "prefix" in data:
        cfg["prefix"] = data["prefix"] or "/"
    if "admins" in data:
        raw = data["admins"]
        cfg["admins"] = [x.strip() for x in raw.split(",") if x.strip()] if isinstance(raw, str) else raw
    save_config(cfg)
    log("web", "Config đã cập nhật.")
    return jsonify({"ok": True, "msg": "Đã lưu cấu hình!"})

@app.route("/api/commands")
def api_commands():
    cmds = []
    for name in ALL_COMMANDS:
        path = MODULES_DIR / f"{name}.py"
        cmds.append({"name": name, "enabled": name not in DISABLED_CMDS, "exists": path.exists()})
    return jsonify({"commands": cmds})

@app.route("/api/commands/<name>/toggle", methods=["POST"])
def api_toggle(name):
    if name not in ALL_COMMANDS:
        return jsonify({"ok": False, "msg": "Lệnh không tồn tại."})
    if name in DISABLED_CMDS:
        DISABLED_CMDS.discard(name)
        enabled = True
    else:
        DISABLED_CMDS.add(name)
        enabled = False
    save_disabled()
    return jsonify({"ok": True, "enabled": enabled, "msg": f"{'Bật' if enabled else 'Tắt'} lệnh /{name}"})

@app.route("/api/modules")
def api_modules():
    files = []
    for f in sorted(MODULES_DIR.glob("*.py")):
        if f.name.startswith("_"): continue
        files.append({"name": f.stem, "filename": f.name, "size": f.stat().st_size})
    return jsonify({"files": files})

@app.route("/api/modules/<name>", methods=["GET"])
def api_module_get(name):
    path = MODULES_DIR / f"{name}.py"
    if not path.exists():
        return jsonify({"ok": False, "msg": "File không tồn tại."})
    return jsonify({"ok": True, "content": path.read_text(encoding="utf-8")})

@app.route("/api/modules/<name>", methods=["POST"])
def api_module_save(name):
    if not name.isidentifier():
        return jsonify({"ok": False, "msg": "Tên module không hợp lệ."})
    data = request.get_json(force=True) or {}
    content = data.get("content", "")
    path = MODULES_DIR / f"{name}.py"
    path.write_text(content, encoding="utf-8")
    if _bot:
        try:
            mod = importlib.import_module(f"modules.{name}")
            importlib.reload(mod)
            _bot._handlers[name] = mod.handle
            if name not in ALL_COMMANDS:
                ALL_COMMANDS.append(name)
        except Exception as e:
            log("web", f"Lưu OK nhưng lỗi reload: {e}", "warn")
    log("web", f"Module {name}.py đã lưu.")
    return jsonify({"ok": True, "msg": f"Đã lưu module {name}.py"})

@app.route("/api/modules/<name>", methods=["DELETE"])
def api_module_delete(name):
    path = MODULES_DIR / f"{name}.py"
    if not path.exists():
        return jsonify({"ok": False, "msg": "File không tồn tại."})
    path.unlink()
    if _bot and name in _bot._handlers:
        del _bot._handlers[name]
    log("web", f"Module {name}.py đã xóa.")
    return jsonify({"ok": True, "msg": f"Đã xóa {name}.py"})

@app.route("/api/threads")
def api_threads():
    threads = sorted(THREADS_META.values(), key=lambda x: x.get("last_ts", 0), reverse=True)
    return jsonify({"threads": threads})

@app.route("/api/threads/<thread_id>/messages")
def api_messages(thread_id):
    return jsonify({"messages": CHAT_MESSAGES.get(thread_id, [])[-100:]})

@app.route("/api/threads/<thread_id>/send", methods=["POST"])
def api_send(thread_id):
    if not _bot or not BOT_STATUS["running"]:
        return jsonify({"ok": False, "msg": "Bot chưa chạy."})
    data = request.get_json(force=True) or {}
    content = data.get("content", "").strip()
    if not content:
        return jsonify({"ok": False, "msg": "Nội dung trống."})
    ok = _bot.send_message(thread_id, content)
    return jsonify({"ok": ok, "msg": "Đã gửi!" if ok else "Gửi thất bại."})

@app.route("/api/threads/<thread_id>/name", methods=["POST"])
def api_rename_thread(thread_id):
    data = request.get_json(force=True) or {}
    name = data.get("name", "").strip()
    if thread_id in THREADS_META:
        THREADS_META[thread_id]["name"] = name or f"Thread {thread_id[-6:]}"
    return jsonify({"ok": True})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    log("web", f"Dashboard: http://0.0.0.0:{port}")
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

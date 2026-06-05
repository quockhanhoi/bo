import os
import time
import platform

try:
    import psutil
except ImportError:
    psutil = None

BOT_START = time.time()


def _gb(x):
    return f"{x / (1024 ** 3):.2f}GB"


def _mb(x):
    return f"{x / (1024 ** 2):.2f}MB"


def _uptime():
    t = int(time.time() - BOT_START)
    h = t // 3600
    m = (t % 3600) // 60
    s = t % 60
    return f"{h:02}:{m:02}:{s:02}"


def _get_user(snap):
    uid = (
        snap.get("senderID")
        or snap.get("authorID")
        or snap.get("userID")
        or snap.get("fromID")
    )
    return f"User {uid}" if uid else "Unknown"


def _bot_storage():
    total = 0
    for root, _, files in os.walk("."):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except:
                pass
    return _gb(total)


def _get_cpu(process):
    try:
        # reset lần đầu để tránh 0.0%
        process.cpu_percent(interval=None)
        time.sleep(0.2)
        return f"{process.cpu_percent(interval=0.2):.2f}%"
    except:
        return "0%"


def handle(bot, snap: dict, arg: str) -> None:
    sent_ts = int(snap.get("timestamp") or 0)
    ping = max(0, int(time.time() * 1000) - sent_ts) if sent_ts else 0

    prefix = getattr(bot, "prefix", "/")

    # ================= RAM + CPU =================
    if psutil:
        ram = psutil.virtual_memory()

        total_ram = _gb(ram.total)
        used_ram = _gb(ram.used)
        free_ram = _gb(ram.available)

        process = psutil.Process(os.getpid())
        bot_ram = _mb(process.memory_info().rss)
        bot_cpu = _get_cpu(process)
    else:
        total_ram = used_ram = free_ram = "N/A"
        bot_ram = "N/A"
        bot_cpu = "N/A"

    # ================= DISK =================
    if psutil:
        disk = psutil.disk_usage("/")
        total_disk = _gb(disk.total)
        used_disk = _gb(disk.used)
        free_disk = _gb(disk.free)
    else:
        total_disk = used_disk = free_disk = "N/A"

    msg = (
        f"⏰ Bây giờ là: {time.strftime('%H:%M:%S')} | {time.strftime('%d/%m/%Y')}\n"
        f"⏳ Uptime: {_uptime()}\n"
        f"📝 Prefix: {prefix}\n"
        f"📋 OS: {platform.system()} {platform.release()} ({platform.machine()})\n"
        f"💾 CPU core: {os.cpu_count()} | Bot CPU: {bot_cpu}\n"
        f"📊 RAM server: {used_ram}/{total_ram}\n"
        f"🛢️ RAM free server: {free_ram}\n"
        f"🤖 RAM bot: {bot_ram}\n"
        f"🗄️ Storage server (/): {used_disk}/{total_disk}\n"
        f"📦 Storage bot: {_bot_storage()}\n"
        f"🛜 Ping: {ping}ms\n"
        f"👤 User: {_get_user(snap)}"
    )

    bot._reply(snap, msg)

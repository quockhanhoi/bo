import os
import time
import platform
import psutil

BOT_START = time.time()


def gb(size):
    return f"{size / (1024 ** 3):.2f}GB"


def get_dependency_count():
    try:
        with open("requirements.txt", "r", encoding="utf-8") as f:
            return len([
                x.strip()
                for x in f.readlines()
                if x.strip() and not x.startswith("#")
            ])
    except:
        return 0


def get_status_by_ping(ping):
    if ping < 200:
        return "Mượt"
    elif ping < 800:
        return "Bình Thường"
    return "Delay"


def get_uptime():
    uptime = int(time.time() - BOT_START)

    h = uptime // 3600
    m = (uptime % 3600) // 60
    s = uptime % 60

    return f"{h:02}:{m:02}:{s:02}"


def handle(bot, snap: dict, arg: str) -> None:
    sent_ts = int(snap.get("timestamp") or 0)

    if sent_ts:
        ping = max(0, int(time.time() * 1000) - sent_ts)
    else:
        ping = 0

    ram = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    total_ram = gb(ram.total)
    used_ram = gb(ram.used)
    free_ram = gb(ram.available)

    total_disk = gb(disk.total)
    used_disk = gb(disk.used)
    free_disk = gb(disk.free)

    try:
        user_name = (
            snap.get("senderName")
            or snap.get("authorName")
            or snap.get("name")
            or str(snap.get("senderID"))
        )
    except:
        user_name = "Unknown"

    try:
        prefix = bot.prefix
    except:
        prefix = "/"

    msg = (
        f"⏰ Bây giờ là: {time.strftime('%H:%M:%S')} | {time.strftime('%d/%m/%Y')}\n"
        f"⏳ Thời gian đã hoạt động: {get_uptime()}\n"
        f"📝 Dấu lệnh mặc định: {prefix}\n"
        f"🗂️ Số lượng package: {get_dependency_count()}\n"
        f"🔣 Tình trạng bot: {get_status_by_ping(ping)}\n"
        f"📋 Hệ điều hành: {platform.system()} {platform.release()} ({platform.machine()})\n"
        f"💾 CPU: {os.cpu_count()} core(s)\n"
        f"📊 RAM: {used_ram}/{total_ram} (đã dùng)\n"
        f"🛢️ RAM trống: {free_ram}\n"
        f"🗄️ Storage: {used_disk}/{total_disk} (đã dùng)\n"
        f"📑 Storage trống: {free_disk}\n"
        f"🛜 Ping: {ping}ms\n"
        f"👤 Yêu cầu bởi: {user_name}"
    )

    bot._reply(snap, msg)

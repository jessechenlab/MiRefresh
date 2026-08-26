# -*- coding: utf-8 -*-
"""
小米笔记本刷新率调节器（MiRefresh）
- 插电(AC): 自动切换到高刷新率（默认 120Hz）
- 离电(DC): 自动切换到低刷新率（默认 60Hz）
- 系统托盘图标显示状态，可随时退出
- 开机自启（可选）
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time
import threading
import configparser
import logging
import json
import urllib.request
from ctypes import byref, POINTER, sizeof

try:
    from PIL import Image
except ImportError:
    Image = None

# ==================== 常量 ====================
APP_NAME = "MiRefresh"
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
LOG_FILE = os.path.join(APP_DIR, "MiRefresh.log")
CONFIG_FILE = os.path.join(APP_DIR, "config.ini")
DEFAULT_AC_HZ = 120
DEFAULT_DC_HZ = 60
POLL_INTERVAL = 3          # 轮询间隔（秒）
VERSION = "1.1.0"          # 当前版本号
REPO = "jessechenlab/MiRefresh"  # GitHub 仓库（用于更新检查）
DEBOUNCE_ROUNDS = 2        # 电源状态需连续 N 轮轮询一致才切换（防抖）
DEVICE = None       # 主显示器设备名，启动时探测

# ==================== 日志 ====================
os.makedirs(APP_DIR, exist_ok=True)
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    encoding="utf-8",
)

# ==================== DEVMODE / WinAPI ====================
class DEVMODE(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wt.WCHAR * 32),
        ("dmSpecVersion", wt.WORD),
        ("dmDriverVersion", wt.WORD),
        ("dmSize", wt.WORD),
        ("dmDriverExtra", wt.WORD),
        ("dmFields", wt.DWORD),
        ("union1", ctypes.c_byte * 16),
        ("dmColor", wt.WORD),
        ("dmDuplex", wt.WORD),
        ("dmYResolution", wt.WORD),
        ("dmTTOption", wt.WORD),
        ("dmCollate", wt.WORD),
        ("dmFormName", wt.WCHAR * 32),
        ("dmLogPixels", wt.WORD),
        ("dmBitsPerPel", wt.DWORD),
        ("dmPelsWidth", wt.DWORD),
        ("dmPelsHeight", wt.DWORD),
        ("dmDisplayFlags", wt.DWORD),
        ("dmDisplayFrequency", wt.DWORD),
        ("dmICMMethod", wt.DWORD),
        ("dmICMIntent", wt.DWORD),
        ("dmMediaType", wt.DWORD),
        ("dmDitherType", wt.DWORD),
        ("dmReserved1", wt.DWORD),
        ("dmReserved2", wt.DWORD),
        ("dmPanningWidth", wt.DWORD),
        ("dmPanningHeight", wt.DWORD),
    ]

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


user32 = ctypes.windll.user32
EnumDisplayDevicesW = user32.EnumDisplayDevicesW
EnumDisplayDevicesW.restype = wt.BOOL
EnumDisplayDevicesW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.c_void_p, wt.DWORD]
EnumDisplaySettingsW = user32.EnumDisplaySettingsW
EnumDisplaySettingsW.restype = wt.BOOL
EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, wt.DWORD, POINTER(DEVMODE)]
ChangeDisplaySettingsExW = user32.ChangeDisplaySettingsExW
ChangeDisplaySettingsExW.restype = wt.LONG
ChangeDisplaySettingsExW.argtypes = [wt.LPCWSTR, POINTER(DEVMODE), ctypes.c_void_p, wt.DWORD, ctypes.c_void_p]
GetSystemPowerStatus = ctypes.windll.kernel32.GetSystemPowerStatus
GetSystemPowerStatus.restype = wt.BOOL
GetSystemPowerStatus.argtypes = [ctypes.c_void_p]

class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wt.DWORD),
        ("BatteryFullLifeTime", wt.DWORD),
    ]

ENUM_CURRENT_SETTINGS = -1
CDS_UPDATEREGISTRY = 0x00000001
CDS_GLOBAL = 0x00000008
DISP_CHANGE_SUCCESSFUL = 0
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x1
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x4


def find_primary_device():
    """找到主显示器的设备名（如 \\\\.\\DISPLAY1）"""
    class DISPLAY_DEVICE(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("DeviceName", wt.WCHAR * 32),
            ("DeviceString", wt.WCHAR * 128),
            ("StateFlags", wt.DWORD),
            ("DeviceID", wt.WCHAR * 128),
            ("DeviceKey", wt.WCHAR * 128),
        ]
    i = 0
    while True:
        dd = DISPLAY_DEVICE()
        dd.cb = sizeof(DISPLAY_DEVICE)
        if not EnumDisplayDevicesW(None, i, byref(dd), 0):
            break
        flags = dd.StateFlags
        if (flags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP) and (flags & DISPLAY_DEVICE_PRIMARY_DEVICE):
            return dd.DeviceName
        i += 1
    # 退而求其次：第一个接入桌面的显示器
    i = 0
    while True:
        dd = DISPLAY_DEVICE()
        dd.cb = sizeof(DISPLAY_DEVICE)
        if not EnumDisplayDevicesW(None, i, byref(dd), 0):
            break
        if dd.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            return dd.DeviceName
        i += 1
    return None


def get_current_hz(devname):
    dm = DEVMODE()
    dm.dmSize = sizeof(DEVMODE)
    if EnumDisplaySettingsW(devname, ENUM_CURRENT_SETTINGS, byref(dm)):
        return dm.dmDisplayFrequency
    return None


def get_resolution(devname):
    dm = DEVMODE()
    dm.dmSize = sizeof(DEVMODE)
    if EnumDisplaySettingsW(devname, ENUM_CURRENT_SETTINGS, byref(dm)):
        return (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmBitsPerPel)
    return None


def set_hz(devname, target_hz):
    """切换刷新率，成功返回 True"""
    dm = DEVMODE()
    dm.dmSize = sizeof(DEVMODE)
    if not EnumDisplaySettingsW(devname, ENUM_CURRENT_SETTINGS, byref(dm)):
        logging.error("获取当前显示模式失败")
        return False
    if dm.dmDisplayFrequency == target_hz:
        return True
    dm.dmDisplayFrequency = target_hz
    dm.dmSize = sizeof(DEVMODE)
    ret = ChangeDisplaySettingsExW(devname, byref(dm), None, CDS_UPDATEREGISTRY | CDS_GLOBAL, None)
    ok = (ret == DISP_CHANGE_SUCCESSFUL)
    if not ok:
        logging.warning("切换刷新率失败，返回码: %s", ret)
    return ok


def get_power_status():
    """返回 'AC' / 'DC' / 'UNKNOWN'"""
    sps = SYSTEM_POWER_STATUS()
    if GetSystemPowerStatus(byref(sps)):
        if sps.ACLineStatus == 1:
            return "AC"
        elif sps.ACLineStatus == 0:
            return "DC"
    return "UNKNOWN"


# ==================== 配置 ====================
def load_config():
    cfg = configparser.ConfigParser()
    ac_hz, dc_hz = DEFAULT_AC_HZ, DEFAULT_DC_HZ
    if os.path.exists(CONFIG_FILE):
        try:
            cfg.read(CONFIG_FILE, encoding="utf-8")
            if cfg.has_section("refresh"):
                ac_hz = cfg.getint("refresh", "ac_hz", fallback=DEFAULT_AC_HZ)
                dc_hz = cfg.getint("refresh", "dc_hz", fallback=DEFAULT_DC_HZ)
        except Exception as e:
            logging.warning("读取配置失败: %s", e)
    return ac_hz, dc_hz


# ==================== 全局状态 ====================
class State:
    current_hz = None
    last_power = None
    running = True
    ac_hz = DEFAULT_AC_HZ
    dc_hz = DEFAULT_DC_HZ
    devname = None
    last_action = ""
    icon = None
    confirm_power = None      # 防抖确认中的电源状态
    deferred_power = None     # 因全屏而延迟的切换目标
    update_available = None   # 检测到的新版本号
    update_notified = False   # 是否已通知过新版本


state = State()
state.ac_hz, state.dc_hz = load_config()


def on_power_changed(power):
    """兼容入口：按电源状态应用刷新率（直接执行）"""
    force_apply(power)


def is_fullscreen_window():
    """检测前台窗口是否处于全屏状态（游戏/视频/PPT 放映等）"""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.IsWindowVisible(hwnd):
            return False
        rect = RECT()
        user32.GetWindowRect(hwnd, byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        dm = DEVMODE()
        dm.dmSize = sizeof(DEVMODE)
        if not EnumDisplaySettingsW(state.devname, ENUM_CURRENT_SETTINGS, byref(dm)):
            return False
        sw, sh = dm.dmPelsWidth, dm.dmPelsHeight
        # 窗口覆盖屏幕 >= 97% 视为全屏
        return w >= sw * 0.97 and h >= sh * 0.97
    except Exception:
        return False


def do_switch(power, target, original_hz):
    """执行刷新率切换；失败或验证未通过时自动回滚到原刷新率"""
    logging.info("电源=%s 目标=%sHz 当前=%sHz -> 切换", power, target, original_hz)
    if set_hz(state.devname, target):
        time.sleep(0.5)
        after = get_current_hz(state.devname)
        if after == target:
            state.current_hz = after
            state.last_action = f"{power}: 已切换到 {after}Hz"
            logging.info("切换完成，当前=%sHz", after)
            update_tray_icon(after)
            return
        # 验证未通过 -> 回滚
        logging.warning("切换后验证未通过(当前=%sHz)，回滚到 %sHz", after, original_hz)
        set_hz(state.devname, original_hz)
        state.current_hz = get_current_hz(state.devname)
        state.last_action = f"{power}: 切换验证失败，已回滚"
        update_tray_icon(state.current_hz)
        return
    # 设置失败 -> 回滚
    logging.warning("切换失败，尝试回滚到 %sHz", original_hz)
    set_hz(state.devname, original_hz)
    state.current_hz = get_current_hz(state.devname)
    state.last_action = f"{power}: 切换失败，已回滚"
    update_tray_icon(state.current_hz)


def apply_power_switch(power):
    """按电源状态应用刷新率；全屏应用时延迟切换。
    返回 'ok' / 'fullscreen' / 'skip'"""
    target = state.ac_hz if power == "AC" else state.dc_hz
    cur = get_current_hz(state.devname)
    if cur is None:
        return "skip"
    state.current_hz = cur
    if cur == target:
        state.last_action = f"{power}: 当前已是 {cur}Hz"
        update_tray_icon(cur)
        return "ok"
    if is_fullscreen_window():
        state.last_action = f"{power}: 全屏应用中，延迟切换（目标 {target}Hz）"
        logging.info("全屏应用，延迟切换到 %sHz", target)
        return "fullscreen"
    do_switch(power, target, cur)
    return "ok"


def force_apply(power):
    """强制立即按电源状态应用刷新率（供手动触发/启动时使用）"""
    target = state.ac_hz if power == "AC" else state.dc_hz
    cur = get_current_hz(state.devname)
    if cur is None:
        return
    state.current_hz = cur
    if cur != target:
        do_switch(power, target, cur)
    else:
        state.last_action = f"{power}: 当前已是 {cur}Hz"
        update_tray_icon(cur)


def version_tuple(v):
    nums = [int(x) for x in str(v).split(".") if x.isdigit()]
    return tuple(nums) or (0,)


def check_update_async():
    """后台检查 GitHub 是否有新版本"""
    def _check():
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{REPO}/releases/latest",
                headers={"User-Agent": "MiRefresh/1.1"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.loads(r.read().decode("utf-8"))
                latest = data.get("tag_name", "") or ""
            if latest and version_tuple(latest) > version_tuple(VERSION):
                state.update_available = latest
                state.last_action = f"发现新版本 {latest}"
                logging.info("发现新版本 %s（当前 %s）", latest, VERSION)
        except Exception as e:
            logging.debug("版本检查失败: %s", e)
    threading.Thread(target=_check, daemon=True).start()


# ==================== 托盘 ====================
def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def icon_image(hz):
    """根据当前刷新率选择托盘图标：60Hz 用绿屏图，120Hz 用橙屏图"""
    if Image is None:
        return None
    try:
        fname = "tray_120.png" if hz is not None and hz >= 100 else "tray_60.png"
        return Image.open(resource_path(fname)).convert("RGBA")
    except Exception as e:
        logging.warning("加载托盘图标失败: %s", e)
        return None


def update_tray_icon(hz):
    """刷新托盘图标（主循环调用，动态反映当前刷新率状态）"""
    icon = state.icon
    if icon is None:
        return
    try:
        img = icon_image(hz)
        if img is not None:
            icon.icon = img
    except Exception as e:
        logging.warning("更新托盘图标失败: %s", e)


def tray_thread():
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception as e:
        logging.warning("托盘功能不可用: %s", e)
        return

    def make_icon(color):
        img = Image.new("RGB", (64, 64), color)
        d = ImageDraw.Draw(img)
        d.ellipse((8, 8, 56, 56), fill=(255, 255, 255))
        d.text((16, 22), "Hz", fill=(0, 0, 0))
        return img

    def status_text():
        try:
            hz = get_current_hz(state.devname)
            pw = get_power_status()
            return f"{APP_NAME}: {pw} {hz}Hz"
        except Exception:
            return APP_NAME

    def on_quit(icon, item):
        state.running = False
        icon.stop()

    def on_refresh_now(icon, item):
        pw = get_power_status()
        on_power_changed(pw)
        icon.notify(state.last_action, APP_NAME)

    def on_check_update(icon, item):
        state.update_notified = False
        check_update_async()
        icon.notify("正在检查更新...", APP_NAME)

    def on_set_hz(icon, item, target):
        if set_hz(state.devname, target):
            time.sleep(0.5)
            state.current_hz = get_current_hz(state.devname)
            state.last_action = f"已手动切换到 {state.current_hz}Hz"
            update_tray_icon(state.current_hz)
            icon.notify(state.last_action, APP_NAME)
        else:
            state.last_action = f"切换到 {target}Hz 失败"
            icon.notify(state.last_action, APP_NAME)

    def on_set_120(icon, item):
        on_set_hz(icon, item, 120)

    def on_set_60(icon, item):
        on_set_hz(icon, item, 60)

    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
    RUN_NAME = "MiRefresh"

    def is_autostart_enabled():
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, RUN_NAME)
                return True
        except OSError:
            return False

    def on_toggle_autostart(icon, item):
        import winreg
        enable = not is_autostart_enabled()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                if enable:
                    winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, sys.executable)
                else:
                    try:
                        winreg.DeleteValue(k, RUN_NAME)
                    except OSError:
                        pass
            icon.update_menu()
            icon.notify("已开启系统启动时自动运行" if enable else "已关闭系统启动时自动运行", APP_NAME)
        except Exception as e:
            logging.warning("切换开机自启失败: %s", e)
            icon.notify("设置失败", APP_NAME)

    menu = pystray.Menu(
        pystray.MenuItem("系统启动时运行", on_toggle_autostart,
                         checked=lambda item: is_autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda item: status_text(), None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("立即按当前电源重新应用", on_refresh_now),
        pystray.MenuItem("检查更新", on_check_update),
        pystray.MenuItem("手动切换到 120Hz", on_set_120,
                         checked=lambda item: state.current_hz == 120),
        pystray.MenuItem("手动切换到 60Hz", on_set_60,
                         checked=lambda item: state.current_hz == 60),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", on_quit),
    )
    tray_img = icon_image(state.current_hz)
    if tray_img is None:
        tray_img = make_icon((0, 120, 215))
    icon = pystray.Icon("MiRefresh", tray_img, APP_NAME, menu)
    state.icon = icon
    icon.run()



def set_dpi_aware():
    """声明 DPI 感知，避免高 DPI 缩放下菜单/文字被位图拉伸而模糊。
    需在任何窗口/UI 创建之前调用。"""
    try:
        # Windows 8.1+：PER_MONITOR_DPI_AWARE = 2
        shcore = ctypes.windll.shcore
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


# ==================== 主循环 ====================
def main():
    global DEVICE
    set_dpi_aware()
    state.devname = find_primary_device()
    if not state.devname:
        logging.error("未找到主显示器，程序退出")
        return
    logging.info("=== 启动 %s === 主显示器: %s AC目标=%sHz DC目标=%sHz",
                 APP_NAME, state.devname, state.ac_hz, state.dc_hz)

    # 先读取当前刷新率，供托盘图标初始选择
    state.current_hz = get_current_hz(state.devname)

    # 启动托盘线程
    t = threading.Thread(target=tray_thread, daemon=True)
    t.start()

    # 启动时后台检查是否有新版本
    check_update_async()

    state.last_power = get_power_status()
    logging.info("初始电源状态: %s", state.last_power)
    # 启动时立即按当前电源状态应用一次
    force_apply(state.last_power)

    while state.running:
        time.sleep(POLL_INTERVAL)
        try:
            pw = get_power_status()

            # 1) 防抖：电源状态需连续 DEBOUNCE_ROUNDS 轮一致才切换
            if pw != state.last_power:
                if state.confirm_power == pw:
                    # 连续一致 -> 确认应用
                    state.last_power = pw
                    state.confirm_power = None
                    result = apply_power_switch(pw)
                    state.deferred_power = pw if result == "fullscreen" else None
                else:
                    state.confirm_power = pw  # 开始防抖确认
            else:
                state.confirm_power = None  # 回到原状态，取消防抖

            # 2) 处理因全屏而延迟的切换
            if state.deferred_power and not is_fullscreen_window():
                dw = state.deferred_power
                state.deferred_power = None
                apply_power_switch(dw)

            # 3) 同步托盘图标（刷新率可能被外部修改）
            cur = get_current_hz(state.devname)
            if cur is not None and cur != state.current_hz:
                state.current_hz = cur
                update_tray_icon(cur)

            # 4) 新版本通知（仅一次）
            if state.update_available and not state.update_notified and state.icon:
                state.update_notified = True
                try:
                    state.icon.notify(f"发现新版本 {state.update_available}，可前往 GitHub 下载", APP_NAME)
                except Exception:
                    pass
        except Exception as e:
            logging.error("主循环异常: %s", e)


if __name__ == "__main__":
    main()

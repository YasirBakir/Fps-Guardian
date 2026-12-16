import os
import sys
import re
import time
import threading
import gc
import ctypes
import subprocess
import random
import winsound
import winreg
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox, Toplevel, Listbox, SINGLE, Scrollbar
import psutil
import tempfile
import urllib.request
import base64
import shutil
import webbrowser
import json
import struct
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import escape as xml_escape

# --- 🚀 AUTO-UPDATER VE SÜRÜM AYARLARI ---
CURRENT_VERSION = "1.3.0"

RELEASE_NOTES = """🚀 FPS GUARDIAN v1.3.0 - GAMER EDITION

✨ Yeni Özellikler:
• Mola sayacı artık tamamen ayarlanabilir: çalışma süresi, mola süresi ve otomatik tekrar.
• Ultimate Sistem Optimizasyonu, Chris Titus WinUtil mantığıyla genişletildi: telemetri, gizlilik, oyun, arayüz, arka plan, servisler, OneDrive ve gereksiz uygulamalar. Kategorileri tek tek seçebilirsin.
• Ultimate optimizasyon "GERİ AL" desteği: kayıt defteri, servis ve görev ayarları eski haline döner.
• Tek örnek koruması: program iki kez açılmaz.

⚡ İyileştirmeler & Optimizasyonlar:
• RAM temizleme: tüm işlemlerin çalışma kümeleri küçültülür, değiştirilmiş/standby bellek listeleri ve sistem dosya önbelleği boşaltılır, geçici dosya ve shader önbellekleri silinir.
• DNS temizleme: DNS, NetBIOS, ARP ve hedef önbellekleri temizlenir.
• Game Turbo: telemetri servisleri, telemetri görevleri ve telemetri kayıt defteri ayarları kapatılır, telemetri işlemleri sonlandırılır. Turbo kapanınca her şey eski haline geri yüklenir.
• Game Turbo kapanırken eski güç planına dönülür.

🐛 Giderilen Hatalar:
• "Windows ile başlat" düzeltildi: Görev Zamanlayıcı ile yönetici yetkili ve pil kısıtlaması olmadan başlar, Windows'un "devre dışı" işaretini temizler.
• Oto updater artık sadece daha yeni sürüm varsa soruyor.
• Uygulama kapanırken servislerin geri açılmaması hatası giderildi."""

VERSION_URL = "https://raw.githubusercontent.com/YasirBakir/Fps-Guardian/refs/heads/main/version.txt"
EXE_URL = "https://github.com/YasirBakir/Fps-Guardian/releases/latest/download/Fps_Guardian_setup.exe"


def version_tuple(text):
    parts = re.findall(r"\d+", str(text))
    return tuple(int(p) for p in parts[:4]) or (0,)


# --- OTOMATİK YÖNETİCİ İZNİ İSTEME ---
def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def get_gui_executable():
    """.pyw uygulamasını başlangıçta konsol penceresi açmadan başlatmak için pythonw seçer."""
    executable = sys.executable
    if not getattr(sys, "frozen", False) and os.path.basename(executable).lower() == "python.exe":
        candidate = os.path.join(os.path.dirname(executable), "pythonw.exe")
        if os.path.isfile(candidate):
            return candidate
    return executable


def run_as_admin():
    """Normal açılışta yönetici izni ister; otomatik başlangıçta UAC göstermez."""
    if "--startup" in sys.argv or is_admin():
        return
    try:
        if getattr(sys, "frozen", False):
            parameters = subprocess.list2cmdline(sys.argv[1:])
        else:
            parameters = subprocess.list2cmdline([os.path.abspath(__file__), *sys.argv[1:]])
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", get_gui_executable(), parameters, APP_DIR if "APP_DIR" in globals() else None, 1
        )
        if result > 32:
            sys.exit()
    except Exception:
        # Yönetici izni alınamazsa uygulama normal kullanıcı yetkileriyle açılabilir.
        pass


def run_hidden(command, timeout=4):
    """Windows komutunu konsol penceresi açmadan çalıştırır."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        command, capture_output=True, text=True, timeout=timeout,
        creationflags=creationflags, check=False, errors="replace"
    )


def find_nvidia_smi():
    candidates = [
        shutil.which("nvidia-smi"),
        r"C:\Windows\System32\nvidia-smi.exe",
        r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def read_lhm_sensors():
    """LibreHardwareMonitor WMI sensörlerini varsa okur. LHM çalışıyor olmalıdır."""
    ps_script = (
        "$ErrorActionPreference='Stop'; $s=@(); "
        "foreach($ns in @('root/LibreHardwareMonitor','root/OpenHardwareMonitor')) { "
        "try { $s=@(Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction Stop); if($s.Count -gt 0){break} } catch {} }; "
        "if($s.Count -gt 0){$s | Select-Object Name,Identifier,SensorType,Value | ConvertTo-Json -Compress}"
    )
    try:
        result = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script], timeout=5)
        if result.returncode != 0 or not result.stdout.strip():
            return []
        data = json.loads(result.stdout.strip())
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def read_acpi_cpu_temperature():
    """Standart ACPI termal bölgesini okur; CPU package sensörüyle aynı kesinlikte değildir."""
    ps_script = (
        "$ErrorActionPreference='Stop'; "
        "$t=Get-CimInstance -Namespace 'root/wmi' -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop; "
        "$t | Select-Object -ExpandProperty CurrentTemperature | ConvertTo-Json -Compress"
    )
    try:
        result = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script], timeout=5)
        if result.returncode != 0 or not result.stdout.strip():
            return None
        raw = json.loads(result.stdout.strip())
        values = raw if isinstance(raw, list) else [raw]
        temps = []
        for value in values:
            try:
                celsius = (float(value) / 10.0) - 273.15
                if -10 <= celsius <= 125:
                    temps.append(celsius)
            except (TypeError, ValueError):
                continue
        return max(temps) if temps else None
    except Exception:
        return None


def read_afterburner_shared_memory():
    """MSI Afterburner MAHMSharedMemory alanından etkin sensörleri okur."""
    values = {
        "cpu_temp": None, "gpu_temp": None, "gpu_usage": None,
        "vram_used_mb": None, "vram_total_mb": None,
        "cpu_usage": None,
    }
    if os.name != "nt":
        return values

    kernel32 = ctypes.windll.kernel32
    FILE_MAP_READ = 0x0004
    handle = None
    view = None
    try:
        kernel32.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.OpenFileMappingW.restype = ctypes.c_void_p
        kernel32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        kernel32.MapViewOfFile.restype = ctypes.c_void_p
        kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        handle = kernel32.OpenFileMappingW(FILE_MAP_READ, False, "MAHMSharedMemory")
        if not handle:
            return values
        # Size=0 maps the complete existing named mapping.
        view = kernel32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)
        if not view:
            return values

        header = ctypes.string_at(view, 32)
        signature, version, header_size, entry_count, entry_size, _timestamp, gpu_count, gpu_entry_size = struct.unpack("<8I", header)
        if signature != 0x4D41484D or not (32 <= header_size <= 4096):
            return values
        if not (0 < entry_count <= 4096 and 1324 <= entry_size <= 8192):
            return values
        required = header_size + entry_count * entry_size + gpu_count * gpu_entry_size
        if required > 4 * 1024 * 1024:
            return values

        blob = ctypes.string_at(view, header_size + entry_count * entry_size)
        candidates = []
        for index in range(entry_count):
            start = header_size + index * entry_size
            entry = blob[start:start + entry_size]
            if len(entry) < 1324:
                continue
            def read_name(offset):
                return entry[offset:offset + 260].split(b"\0", 1)[0].decode("ascii", "ignore").strip()
            source_name = read_name(0)
            units = read_name(260)
            try:
                data = struct.unpack_from("<f", entry, 1300)[0]
                source_id = struct.unpack_from("<I", entry, 1320)[0]
            except struct.error:
                continue
            if not (-100000 <= data <= 100000):
                continue
            name = source_name.lower()
            # Sensor IDs alone are not unique enough (some builds reuse them
            # for unrelated metrics), so temperature values are matched by name.
            if "cpu" in name and "temp" in name:
                if values["cpu_temp"] is None and -10 <= data <= 125:
                    values["cpu_temp"] = data
            elif "gpu" in name and "temp" in name:
                if values["gpu_temp"] is None and -10 <= data <= 150:
                    values["gpu_temp"] = data
            if "gpu" in name and ("usage" in name or "load" in name) and values["gpu_usage"] is None and 0 <= data <= 100:
                values["gpu_usage"] = data
            if "cpu" in name and "usage" in name and not any(x in name for x in ("core", "thread")) and values["cpu_usage"] is None and 0 <= data <= 100:
                values["cpu_usage"] = data
            if "gpu" in name and ("memory" in name or "vram" in name):
                if "used" in name and values["vram_used_mb"] is None and data >= 0:
                    values["vram_used_mb"] = data * (1024 if units.lower() == "gb" else 1)
                if ("total" in name or "capacity" in name) and values["vram_total_mb"] is None and data > 0:
                    values["vram_total_mb"] = data * (1024 if units.lower() == "gb" else 1)
        return values
    except Exception:
        return values
    finally:
        if view:
            try:
                kernel32.UnmapViewOfFile(view)
            except Exception:
                pass
        if handle:
            try:
                kernel32.CloseHandle(handle)
            except Exception:
                pass


def read_hardware_sensors():
    """CPU/GPU sıcaklığı, GPU kullanımı ve VRAM bilgisini mümkün olan kaynaklardan okur."""
    readings = {
        "cpu_temp": None, "cpu_temp_source": None,
        "gpu_temp": None, "gpu_usage": None,
        "vram_used_mb": None, "vram_total_mb": None,
        "gpu_source": None,
    }

    # NVIDIA sürücüsü varsa GPU verilerini doğrudan NVIDIA CLI üzerinden al.
    nvidia_smi = find_nvidia_smi()
    if nvidia_smi:
        try:
            result = run_hidden([
                nvidia_smi,
                "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits"
            ], timeout=4)
            if result.returncode == 0 and result.stdout.strip():
                first_line = result.stdout.strip().splitlines()[0]
                values = [part.strip() for part in first_line.split(",")]
                if len(values) >= 4:
                    def numeric(value):
                        try:
                            return float(value)
                        except (TypeError, ValueError):
                            return None
                    readings["gpu_temp"] = numeric(values[0])
                    readings["gpu_usage"] = numeric(values[1])
                    readings["vram_used_mb"] = numeric(values[2])
                    readings["vram_total_mb"] = numeric(values[3])
                    readings["gpu_source"] = "NVIDIA sürücü sensörü"
        except Exception:
            pass

    # MSI Afterburner çalışıyorsa kendi donanım izleme belleğinden de sensörleri al.
    afterburner = read_afterburner_shared_memory()
    if readings["cpu_temp"] is None and afterburner.get("cpu_temp") is not None:
        readings["cpu_temp"] = afterburner["cpu_temp"]
        readings["cpu_temp_source"] = "MSI Afterburner"
    for key in ("gpu_temp", "gpu_usage", "vram_used_mb", "vram_total_mb"):
        if readings.get(key) is None and afterburner.get(key) is not None:
            readings[key] = afterburner[key]
            readings["gpu_source"] = "MSI Afterburner"

    # Diğer GPU'lar ve CPU package sensörü için LibreHardwareMonitor desteği.
    sensors = read_lhm_sensors()
    cpu_candidates = []
    for sensor in sensors:
        try:
            name = str(sensor.get("Name", ""))
            ident = str(sensor.get("Identifier", ""))
            sensor_type = str(sensor.get("SensorType", "")).lower()
            combined = (name + " " + ident).lower()
            value = float(sensor.get("Value"))
        except (TypeError, ValueError, AttributeError):
            continue

        if sensor_type == "temperature":
            if readings["cpu_temp"] is None and any(tag in combined for tag in ("cpu package", "tctl", "tdie", "cpu core", "cpu")):
                priority = 0 if any(tag in combined for tag in ("package", "tctl", "tdie")) else 1
                cpu_candidates.append((priority, value, "LibreHardwareMonitor"))
            if readings["gpu_temp"] is None and "gpu" in combined and -10 <= value <= 150:
                readings["gpu_temp"] = value
                readings["gpu_source"] = "LibreHardwareMonitor"
        elif sensor_type == "load" and readings["gpu_usage"] is None and "gpu" in combined and "memory" not in combined:
            readings["gpu_usage"] = max(0.0, min(100.0, value))
            readings["gpu_source"] = "LibreHardwareMonitor"
        elif sensor_type in ("data", "smalldata") and readings["vram_used_mb"] is None and "gpu" in combined and ("memory" in combined or "vram" in combined):
            # LHM bellek sensörleri bazı sürümlerde GB, bazılarında MB olarak raporlanabilir.
            readings["vram_used_mb"] = value * 1024.0 if value < 128 else value
            readings["gpu_source"] = readings["gpu_source"] or "LibreHardwareMonitor"

    if cpu_candidates:
        cpu_candidates.sort(key=lambda item: item[0])
        readings["cpu_temp"] = cpu_candidates[0][1]
        readings["cpu_temp_source"] = cpu_candidates[0][2]

    if readings["cpu_temp"] is None:
        acpi_temp = read_acpi_cpu_temperature()
        if acpi_temp is not None:
            readings["cpu_temp"] = acpi_temp
            readings["cpu_temp_source"] = "ACPI termal bölge (yaklaşık)"

    return readings

# --- 📂 DOSYA YOLLARI ---
if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or APP_DIR, "FPSGuardian")
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:
    DATA_DIR = APP_DIR

WHITELIST_FILE = os.path.join(APP_DIR, "fps_guardian_whitelist.txt")
LOG_FILE = os.path.join(APP_DIR, "fps_guardian_log.txt")
VERSION_TRACKER_FILE = os.path.join(APP_DIR, "fps_guardian_version.txt")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
TURBO_STATE_FILE = os.path.join(DATA_DIR, "turbo_state.json")
ULTIMATE_BACKUP_FILE = os.path.join(DATA_DIR, "ultimate_backup.json")

AUTOSTART_NAME = "FPSGuardian"
MUTEX_NAME = "Local\\FPSGuardian_SingleInstance"
GLOBAL_SOUND_ENABLED = True
DEFAULT_SETTINGS = {"sound": True, "eye_work_min": 60, "eye_break_min": 5, "eye_auto_repeat": False}
GUID_RE = re.compile(r"([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})", re.I)
DWORD = winreg.REG_DWORD
SZ = winreg.REG_SZ
HIVES = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}


# --- 🧰 GENEL YARDIMCILAR ---
def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def safe_run(command, timeout=20):
    """Komutu gizli çalıştırır; hata/zaman aşımında None döner."""
    try:
        return run_hidden(command, timeout=timeout)
    except Exception:
        return None


def run_parallel(func, items, workers=6):
    items = list(items)
    if not items:
        return []

    def _wrapped(item):
        try:
            return func(item)
        except Exception:
            return False

    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        return list(pool.map(_wrapped, items))


def fmt_clock(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    mins, secs = divmod(rest, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"


def fmt_size(num_bytes):
    mb = num_bytes / (1024 * 1024)
    return f"{mb / 1024:.2f} GB" if mb >= 1024 else f"{mb:.1f} MB"


# --- 🔒 TEK ÖRNEK KORUMASI ---
_instance_mutex = None


def acquire_single_instance(wait_seconds=0.0):
    """Program zaten açıksa False döner. Yükseltilmiş yeniden başlatmada eski süreç kapanana kadar bekler."""
    global _instance_mutex
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        deadline = time.monotonic() + wait_seconds
        while True:
            ctypes.set_last_error(0)
            handle = k32.CreateMutexW(None, False, MUTEX_NAME)
            err = ctypes.get_last_error()
            if handle and err != 183:  # 183 = ERROR_ALREADY_EXISTS
                _instance_mutex = handle
                return True
            if handle:
                k32.CloseHandle(handle)
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.25)
    except Exception:
        return True


# --- 🗝️ KAYIT DEFTERİ ---
def _jsonable(value):
    if isinstance(value, (bytes, bytearray)):
        return {"hex": bytes(value).hex()}
    return value


def _from_json(value):
    if isinstance(value, dict) and "hex" in value:
        return bytes.fromhex(value["hex"])
    return value


def reg_read(hive, path, name):
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, name)
    except OSError:
        return None


def reg_write(hive, path, name, typ, value):
    with winreg.CreateKeyEx(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, name, 0, typ, value)


def reg_delete_value(hive, path, name):
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            winreg.DeleteValue(key, name)
    except OSError:
        pass


def reg_snapshot(tweaks, backup):
    """Değiştirilecek değerlerin ilk (orijinal) halini yedekler. Zaten yedeklenmiş olanlara dokunmaz."""
    for hive, path, name, typ, _value in tweaks:
        ident = f"{hive}|{path}|{name}"
        if ident in backup:
            continue
        current = reg_read(hive, path, name)
        backup[ident] = {
            "existed": current is not None,
            "type": current[1] if current else typ,
            "value": _jsonable(current[0]) if current else None,
        }


def reg_apply(tweaks, backup):
    ok = 0
    failed = []
    reg_snapshot(tweaks, backup)
    for hive, path, name, typ, value in tweaks:
        try:
            reg_write(hive, path, name, typ, value)
            ok += 1
        except Exception:
            failed.append(f"{hive}\\{path}\\{name}")
    return ok, failed


def reg_restore(backup):
    restored = 0
    for ident, info in list(backup.items()):
        try:
            hive, path, name = ident.split("|", 2)
            if info.get("existed"):
                reg_write(hive, path, name, info["type"], _from_json(info["value"]))
            else:
                reg_delete_value(hive, path, name)
            restored += 1
        except Exception:
            pass
    return restored


# --- 🛠️ SERVİSLER VE GÖREVLER ---
def get_service_config(name):
    """Servisin başlangıç türünü ve çalışıp çalışmadığını döndürür; servis yoksa None."""
    start = reg_read("HKLM", rf"SYSTEM\CurrentControlSet\Services\{name}", "Start")
    if start is None:
        return None
    delayed = reg_read("HKLM", rf"SYSTEM\CurrentControlSet\Services\{name}", "DelayedAutostart")
    running = False
    try:
        running = psutil.win_service_get(name).status() == "running"
    except Exception:
        pass
    return {"start": int(start[0]), "delayed": bool(delayed and delayed[0] == 1), "running": running}


def service_set_start(name, start, delayed=False):
    mode = {0: "boot", 1: "system", 2: "delayed-auto" if delayed else "auto", 3: "demand", 4: "disabled"}.get(start, "demand")
    result = safe_run(["sc.exe", "config", name, "start=", mode], timeout=20)
    return bool(result and result.returncode == 0)


def service_stop(name):
    safe_run(["net.exe", "stop", name, "/y"], timeout=45)


def service_start(name):
    safe_run(["sc.exe", "start", name], timeout=30)


def snapshot_services(names, store):
    """Servislerin orijinal halini store içine yazar; işlem yapılacakları döndürür."""
    targets = []
    for name in names:
        cfg = get_service_config(name)
        if cfg is None:
            continue
        if name not in store:
            store[name] = cfg
        targets.append((name, store[name]))
    return targets


def disable_service_item(item):
    name, cfg = item
    ok = service_set_start(name, 4)
    current = get_service_config(name)
    if (cfg.get("running") or (current and current["running"])):
        service_stop(name)
    return ok


def restore_service_item(item):
    name, cfg = item
    ok = service_set_start(name, cfg.get("start", 3), cfg.get("delayed", False))
    if cfg.get("running"):
        service_start(name)
    return ok


def tasks_enabled_map(paths):
    """Her görev için durum: -1 yok, 1 devre dışı, diğerleri etkin."""
    quoted = ",".join("'" + p.replace("'", "''") + "'" for p in paths)
    script = (
        "$r=@{}; foreach($p in @(" + quoted + ")) { "
        "$i=$p.LastIndexOf([char]92); $tp=$p.Substring(0,$i+1); $tn=$p.Substring($i+1); "
        "$t=Get-ScheduledTask -TaskPath $tp -TaskName $tn -ErrorAction SilentlyContinue; "
        "if($t){$r[$p]=[int]$t.State}else{$r[$p]=-1} }; $r | ConvertTo-Json -Compress"
    )
    result = safe_run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], timeout=60)
    try:
        data = json.loads((result.stdout or "").strip())
        return {k: int(v) for k, v in data.items()}
    except Exception:
        return {}


def task_set_enabled(path, enabled):
    result = safe_run(["schtasks.exe", "/Change", "/TN", path, "/ENABLE" if enabled else "/DISABLE"], timeout=25)
    return bool(result and result.returncode == 0)


def snapshot_tasks(store):
    """Telemetri görevlerinin orijinal durumunu kaydeder; kapatılması gerekenleri döndürür."""
    states = tasks_enabled_map(TELEMETRY_TASKS)
    todo = []
    for path in TELEMETRY_TASKS:
        state = states.get(path, -1)
        if state == -1:
            continue
        if path not in store:
            store[path] = (state != 1)
        if state != 1:
            todo.append(path)
    return todo


# --- ⚡ GÜÇ PLANI ---
def get_active_power_scheme():
    result = safe_run(["powercfg.exe", "/getactivescheme"], timeout=10)
    match = GUID_RE.search((result.stdout or "") if result else "")
    return match.group(1) if match else None


def set_active_power_scheme(guid):
    if guid:
        safe_run(["powercfg.exe", "/setactive", guid], timeout=10)


def get_or_create_power_plan():
    result = safe_run(["powercfg.exe", "/list"], timeout=10)
    if result:
        for line in (result.stdout or "").splitlines():
            if "FPS Guardian Turbo" in line:
                match = GUID_RE.search(line)
                if match:
                    return match.group(1)
    for base_guid in ("e9a42b02-d5df-448d-aa00-03f14749eb61", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"):
        dup = safe_run(["powercfg.exe", "-duplicatescheme", base_guid], timeout=15)
        match = GUID_RE.search((dup.stdout or "") if dup else "")
        if dup and dup.returncode == 0 and match:
            new_guid = match.group(1)
            safe_run(["powercfg.exe", "-changename", new_guid, "FPS Guardian Turbo"], timeout=10)
            return new_guid
    return "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"


# --- 📋 TWEAK VERİLERİ (Chris Titus WinUtil mantığı) ---
TELEMETRY_SERVICES = ["DiagTrack", "dmwappushservice", "WerSvc"]
ULTIMATE_SERVICES = [
    "MapsBroker", "RetailDemo", "Fax", "RemoteRegistry", "wisvc", "lfsvc",
    "WalletService", "PhoneSvc", "DoSvc", "diagnosticshub.standardcollector.service",
]
TURBO_SERVICES = [
    "DiagTrack", "dmwappushservice", "WerSvc", "DoSvc", "SysMain", "WSearch", "MapsBroker",
    "wuauserv", "Spooler", "Fax", "RetailDemo", "diagnosticshub.standardcollector.service",
]
TELEMETRY_PROCESSES = {"compattelrunner.exe", "devicecensus.exe", "wsqmcons.exe"}

TELEMETRY_TASKS = [
    r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser",
    r"\Microsoft\Windows\Application Experience\ProgramDataUpdater",
    r"\Microsoft\Windows\Application Experience\StartupAppTask",
    r"\Microsoft\Windows\Application Experience\PcaPatchDbTask",
    r"\Microsoft\Windows\Application Experience\MareBackup",
    r"\Microsoft\Windows\Autochk\Proxy",
    r"\Microsoft\Windows\Customer Experience Improvement Program\Consolidator",
    r"\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip",
    r"\Microsoft\Windows\Customer Experience Improvement Program\KernelCeipTask",
    r"\Microsoft\Windows\DiskDiagnostic\Microsoft-Windows-DiskDiagnosticDataCollector",
    r"\Microsoft\Windows\Feedback\Siuf\DmClient",
    r"\Microsoft\Windows\Feedback\Siuf\DmClientOnScenarioDownload",
    r"\Microsoft\Windows\Windows Error Reporting\QueueReporting",
]

REG_TELEMETRY = [
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry", DWORD, 0),
    ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\DataCollection", "AllowTelemetry", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DataCollection", "DoNotShowFeedbackNotifications", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\SQMClient\Windows", "CEIPEnable", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\AppCompat", "AITEnable", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\AppCompat", "DisableInventory", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\AppCompat", "DisableUAR", DWORD, 1),
    ("HKLM", r"SOFTWARE\Microsoft\Windows\Windows Error Reporting", "Disabled", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Error Reporting", "Disabled", DWORD, 1),
    ("HKCU", r"Software\Microsoft\Siuf\Rules", "NumberOfSIUFInPeriod", DWORD, 0),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Privacy", "TailoredExperiencesWithDiagnosticDataEnabled", DWORD, 0),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo", "Enabled", DWORD, 0),
    ("HKCU", r"Software\Microsoft\InputPersonalization", "RestrictImplicitTextCollection", DWORD, 1),
    ("HKCU", r"Software\Microsoft\InputPersonalization", "RestrictImplicitInkCollection", DWORD, 1),
    ("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "POWERSHELL_TELEMETRY_OPTOUT", SZ, "1"),
]

_CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
REG_PRIVACY = [
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\System", "EnableActivityFeed", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\System", "PublishUserActivities", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\System", "UploadUserActivities", DWORD, 0),
    ("HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location", "Value", SZ, "Deny"),
    ("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Sensor\Overrides\{BFA794E4-F964-4FDB-90F6-51056BFE4B44}", "SensorPermissionState", DWORD, 0),
    ("HKLM", r"SYSTEM\CurrentControlSet\Services\lfsvc\Service\Configuration", "Status", DWORD, 0),
    ("HKLM", r"SOFTWARE\Microsoft\PolicyManager\default\WiFi\AllowWiFiHotSpotReporting", "value", DWORD, 0),
    ("HKLM", r"SOFTWARE\Microsoft\PolicyManager\default\WiFi\AllowAutoConnectToWiFiSenseHotspots", "value", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "DisableWindowsConsumerFeatures", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Search", "DisableWebSearch", DWORD, 1),
    ("HKCU", r"Software\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions", DWORD, 1),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Search", "BingSearchEnabled", DWORD, 0),
] + [
    ("HKCU", _CDM, name, DWORD, 0) for name in (
        "ContentDeliveryAllowed", "OemPreInstalledAppsEnabled", "PreInstalledAppsEnabled",
        "PreInstalledAppsEverEnabled", "SilentInstalledAppsEnabled", "SystemPaneSuggestionsEnabled",
        "SoftLandingEnabled", "RotatingLockScreenEnabled", "RotatingLockScreenOverlayEnabled",
        "FeatureManagementEnabled", "SubscribedContent-310093Enabled", "SubscribedContent-338387Enabled",
        "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled", "SubscribedContent-338393Enabled",
        "SubscribedContent-353694Enabled", "SubscribedContent-353696Enabled", "SubscribedContent-353698Enabled",
    )
]

REG_GAME_BASIC = [
    ("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", DWORD, 0),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", DWORD, 0),
    ("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled", DWORD, 1),
    ("HKCU", r"Software\Microsoft\GameBar", "AllowAutoGameMode", DWORD, 1),
    ("HKCU", r"Software\Microsoft\GameBar", "ShowStartupPanel", DWORD, 0),
]
_MM = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
REG_GAMING = REG_GAME_BASIC + [
    ("HKLM", _MM, "SystemResponsiveness", DWORD, 10),
    ("HKLM", _MM + r"\Tasks\Games", "GPU Priority", DWORD, 8),
    ("HKLM", _MM + r"\Tasks\Games", "Priority", DWORD, 6),
    ("HKLM", _MM + r"\Tasks\Games", "Scheduling Category", SZ, "High"),
    ("HKLM", _MM + r"\Tasks\Games", "SFIO Priority", SZ, "High"),
]
REG_POWER_THROTTLING = [
    ("HKLM", r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "PowerThrottlingOff", DWORD, 1),
]

_ADV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
REG_UI = [
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", DWORD, 0),
    ("HKCU", _ADV, "TaskbarDa", DWORD, 0),
    ("HKCU", _ADV, "TaskbarMn", DWORD, 0),
    ("HKCU", _ADV, "ShowCopilotButton", DWORD, 0),
    ("HKCU", _ADV, "ShowSyncProviderNotifications", DWORD, 0),
    ("HKCU", _ADV, "LaunchTo", DWORD, 1),
    ("HKCU", _ADV, "TaskbarAnimations", DWORD, 0),
    ("HKCU", _ADV, "ListviewShadow", DWORD, 0),
    ("HKCU", _ADV + r"\TaskbarDeveloperSettings", "TaskbarEndTask", DWORD, 1),
    ("HKCU", r"Control Panel\Desktop", "MenuShowDelay", SZ, "0"),
    ("HKCU", r"Control Panel\Desktop\WindowMetrics", "MinAnimate", SZ, "0"),
    ("HKCU", r"Software\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\WindowsAI", "DisableAIDataAnalysis", DWORD, 1),
]

REG_BACKGROUND = [
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", DWORD, 1),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Search", "BackgroundAppGlobalToggle", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsRunInBackground", DWORD, 2),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Edge", "StartupBoostEnabled", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Edge", "BackgroundModeEnabled", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Edge", "HideFirstRunExperience", DWORD, 1),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Edge", "PersonalizationReportingEnabled", DWORD, 0),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Edge", "UserFeedbackAllowed", DWORD, 0),
    ("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager", "DisableWpbtExecution", DWORD, 1),
]

REG_STORAGE = [
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy", "01", DWORD, 0),
]
REG_ONEDRIVE = [
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\OneDrive", "DisableFileSyncNGSC", DWORD, 1),
]

BLOAT_APPS = [
    "Microsoft.BingNews", "Microsoft.BingWeather", "Microsoft.BingFinance", "Microsoft.BingSports",
    "Microsoft.GetHelp", "Microsoft.Getstarted", "Microsoft.Microsoft3DViewer", "Microsoft.MicrosoftOfficeHub",
    "Microsoft.MicrosoftSolitaireCollection", "Microsoft.MixedReality.Portal", "Microsoft.People",
    "Microsoft.SkypeApp", "Microsoft.WindowsFeedbackHub", "Microsoft.YourPhone", "Microsoft.ZuneMusic",
    "Microsoft.ZuneVideo", "Clipchamp.Clipchamp", "Microsoft.549981C3F5F10", "MicrosoftTeams", "MSTeams",
    "Microsoft.PowerAutomateDesktop", "Microsoft.Windows.DevHome", "Microsoft.WindowsMaps",
    "Microsoft.OneConnect", "Microsoft.Wallet", "Microsoft.Copilot",
    "*CandyCrush*", "*Facebook*", "*TikTok*", "*Instagram*", "*Twitter*",
]

ULTIMATE_GROUPS = [
    ("telemetry", "Telemetri ve veri toplama: kayıt defteri, CEIP, hata raporlama, geri bildirim, telemetri görevleri, DiagTrack/WerSvc servisleri"),
    ("services", "Gereksiz servisler: Haritalar, Demo, Faks, Uzak Kayıt Defteri, Insider, Cüzdan, Telefon, Konum, Delivery Optimization"),
    ("privacy", "Gizlilik: reklam kimliği, aktivite geçmişi, konum izleme, Wi-Fi Sense, Başlat/kilit ekranı reklamları, Bing web araması"),
    ("gaming", "Oyun: GameDVR/Game Bar kaydı kapat, Game Mode aç, MMCSS oyun önceliği, Power Throttling kapat (masaüstü)"),
    ("ui", "Arayüz: Widgets/Haberler, Copilot, Recall, Sohbet, animasyon gecikmeleri, sağ tıkla Görevi Sonlandır, Teredo"),
    ("background", "Arka plan: arka plan uygulamaları, Edge başlangıç hızlandırma ve arka plan modu, WPBT"),
    ("storage", "Depolama: Reserved Storage ve Storage Sense kapat, geçici dosyaları temizle"),
    ("hibernate", "Hazırda bekletmeyi kapat (hiberfil.sys silinir, Hızlı Başlangıç da kapanır)"),
    ("onedrive", "OneDrive'ı kaldır (geri alınamaz; Masaüstü/Belgeler OneDrive'a taşınmışsa güvenlik için atlanır)"),
    ("bloat", "Gereksiz Microsoft uygulamalarını kaldır: Haberler, Hava Durumu, Solitaire, Clipchamp, Teams, Feedback Hub... (geri alınamaz; Xbox ve Store'a dokunulmaz)"),
]


# --- 🧠 GERÇEK RAM TEMİZLEME ---
def enable_privilege(name):
    """Mevcut işlem için bir Windows ayrıcalığını (privilege) etkinleştirir."""
    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class LUID(ctypes.Structure):
            _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

        class LUID_AND_ATTRIBUTES(ctypes.Structure):
            _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]

        class TOKEN_PRIVILEGES(ctypes.Structure):
            _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]

        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(LUID)]
        advapi32.LookupPrivilegeValueW.restype = wintypes.BOOL
        advapi32.AdjustTokenPrivileges.argtypes = [
            wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES),
            wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p
        ]
        advapi32.AdjustTokenPrivileges.restype = wintypes.BOOL

        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0028, ctypes.byref(token)):
            return False
        try:
            luid = LUID()
            if not advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
                return False
            tp = TOKEN_PRIVILEGES()
            tp.PrivilegeCount = 1
            tp.Privileges[0].Luid = luid
            tp.Privileges[0].Attributes = 0x00000002  # SE_PRIVILEGE_ENABLED
            ctypes.set_last_error(0)
            advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(tp), 0, None, None)
            return ctypes.get_last_error() == 0
        finally:
            kernel32.CloseHandle(token)
    except Exception:
        return False


def _nt_memory_command(command):
    """NtSetSystemInformation(SystemMemoryListInformation): 3=değiştirilmiş liste boşalt, 4=standby boşalt, 5=düşük öncelikli standby."""
    try:
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtSetSystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        ntdll.NtSetSystemInformation.restype = ctypes.c_long
        value = ctypes.c_int(command)
        return ntdll.NtSetSystemInformation(80, ctypes.byref(value), ctypes.sizeof(value)) == 0
    except Exception:
        return False


def flush_file_cache():
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetSystemFileCacheSize.argtypes = [ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
        kernel32.SetSystemFileCacheSize.restype = wintypes.BOOL
        return bool(kernel32.SetSystemFileCacheSize(ctypes.c_size_t(-1), ctypes.c_size_t(-1), 0))
    except Exception:
        return False


def empty_working_sets(exclude_names=()):
    """Tüm işlemlerin çalışma kümesini (working set) küçültür; oyun/uygulama hariç tutulabilir."""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet.restype = wintypes.BOOL
    except Exception:
        return 0

    skip = {str(n).lower() for n in exclude_names if n}
    count = 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pid = proc.info["pid"]
            name = (proc.info["name"] or "").lower()
            if pid in (0, 4) or name in skip:
                continue
            handle = kernel32.OpenProcess(0x0100 | 0x0400, False, pid)  # SET_QUOTA | QUERY_INFORMATION
            if not handle:
                continue
            try:
                if psapi.EmptyWorkingSet(handle):
                    count += 1
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            continue
    return count


def deep_ram_clean(aggressive=True, exclude_names=()):
    """Kapsamlı RAM temizliği. aggressive=False (Game Turbo) oyunu yavaşlatmamak için standby listesini tamamen boşaltmaz."""
    stats = {"before": 0, "after": 0, "processes": 0, "privileged": False,
             "modified": False, "standby": False, "cache": False}
    try:
        stats["before"] = psutil.virtual_memory().available
    except Exception:
        pass

    stats["privileged"] = enable_privilege("SeProfileSingleProcessPrivilege")
    enable_privilege("SeIncreaseQuotaPrivilege")

    stats["processes"] = empty_working_sets(exclude_names)
    if stats["privileged"]:
        stats["modified"] = _nt_memory_command(3)
        if aggressive:
            stats["standby"] = _nt_memory_command(4)
            stats["cache"] = flush_file_cache()
        else:
            stats["standby"] = _nt_memory_command(5)
    try:
        gc.collect()
    except Exception:
        pass
    time.sleep(1.0)
    try:
        stats["after"] = psutil.virtual_memory().available
    except Exception:
        stats["after"] = stats["before"]
    return stats


def _delete_tree_contents(folder, skip_prefix=None):
    freed = 0
    count = 0
    for root, dirs, files in os.walk(folder, topdown=False):
        if skip_prefix and os.path.normpath(root).lower().startswith(skip_prefix):
            continue
        for name in files:
            path = os.path.join(root, name)
            try:
                size = os.path.getsize(path)
                os.remove(path)
                freed += size
                count += 1
            except OSError:
                pass
        for name in dirs:
            path = os.path.join(root, name)
            if skip_prefix and os.path.normpath(path).lower().startswith(skip_prefix):
                continue
            try:
                os.rmdir(path)
            except OSError:
                pass
    return freed, count


def clean_temp_files(include_shader=True):
    """Geçici dosyaları, hata raporlarını ve (isteğe bağlı) GPU shader önbelleklerini siler."""
    local = os.environ.get("LOCALAPPDATA", "")
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    progdata = os.environ.get("ProgramData", r"C:\ProgramData")

    def L(*parts):
        return os.path.join(local, *parts) if local else None

    targets = [
        os.environ.get("TEMP"), os.environ.get("TMP"), L("Temp"),
        os.path.join(windir, "Temp"), os.path.join(windir, "Minidump"),
        L("CrashDumps"), L("Microsoft", "Windows", "WER", "ReportArchive"),
        L("Microsoft", "Windows", "WER", "ReportQueue"), L("Microsoft", "Windows", "INetCache"),
        os.path.join(progdata, "Microsoft", "Windows", "WER", "ReportArchive"),
        os.path.join(progdata, "Microsoft", "Windows", "WER", "ReportQueue"),
    ]
    if include_shader:
        targets += [
            L("D3DSCache"), L("NVIDIA", "DXCache"), L("NVIDIA", "GLCache"),
            L("NVIDIA Corporation", "NV_Cache"), L("AMD", "DxCache"), L("AMD", "GLCache"),
        ]

    skip_prefix = None
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        skip_prefix = os.path.normpath(meipass).lower()

    total_freed = 0
    total_files = 0
    seen = set()
    for folder in targets:
        if not folder:
            continue
        key = os.path.normpath(folder).lower()
        if key in seen or not os.path.isdir(folder):
            continue
        seen.add(key)
        try:
            freed, count = _delete_tree_contents(folder, skip_prefix)
            total_freed += freed
            total_files += count
        except Exception:
            continue
    return total_freed, total_files


def kill_telemetry_processes():
    killed = 0
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info["name"] or "").lower() in TELEMETRY_PROCESSES:
                proc.kill()
                killed += 1
        except Exception:
            continue
    return killed


# --- 🌐 AĞ ÖNBELLEKLERİ ---
def flush_network_caches():
    """DNS, NetBIOS, ARP ve hedef önbelleklerini temizler. [(açıklama, başarılı_mı), ...] döner."""
    steps = [
        ("DNS çözümleme önbelleği", ["ipconfig.exe", "/flushdns"]),
        ("NetBIOS ad önbelleği", ["nbtstat.exe", "-R"]),
        ("ARP önbelleği", ["arp.exe", "-d", "*"]),
        ("Hedef (route) önbelleği", ["netsh.exe", "interface", "ip", "delete", "destinationcache"]),
    ]
    results = []
    for label, command in steps:
        result = safe_run(command, timeout=20)
        results.append((label, bool(result and result.returncode == 0)))
    return results


# --- ⚡ GAME TURBO (GERİ YÜKLENEBİLİR) ---
def process_names():
    names = set()
    for proc in psutil.process_iter(["name"]):
        try:
            names.add((proc.info["name"] or "").lower())
        except Exception:
            continue
    return names


def turbo_apply(game_proc=None):
    """Telemetri/gereksiz servisleri, görevleri ve ayarları kapatır. Önce orijinal durumu diske yedekler."""
    state = load_json(TURBO_STATE_FILE, None) or {}
    for key in ("reg", "services", "tasks"):
        state.setdefault(key, {})
    summary = {"services": 0, "tasks": 0, "reg": 0, "ram_mb": 0.0, "killed": 0}

    updating = bool(process_names() & {"tiworker.exe", "trustedinstaller.exe"})
    names = [n for n in TURBO_SERVICES if not (n == "wuauserv" and updating)]
    service_targets = snapshot_services(names, state["services"])
    task_todo = snapshot_tasks(state["tasks"])
    tweaks = REG_TELEMETRY + REG_GAME_BASIC
    reg_snapshot(tweaks, state["reg"])
    if "power_prev" not in state:
        state["power_prev"] = get_active_power_scheme()
    save_json(TURBO_STATE_FILE, state)

    summary["services"] = sum(1 for r in run_parallel(disable_service_item, service_targets) if r)
    summary["tasks"] = sum(1 for r in run_parallel(lambda p: task_set_enabled(p, False), task_todo) if r)
    ok, _failed = reg_apply(tweaks, state["reg"])
    summary["reg"] = ok
    set_active_power_scheme(get_or_create_power_plan())
    summary["killed"] = kill_telemetry_processes()

    ram = deep_ram_clean(aggressive=False, exclude_names=[game_proc])
    summary["ram_mb"] = max(0.0, (ram["after"] - ram["before"]) / (1024 * 1024))
    return summary


def restore_turbo_state():
    """Game Turbo'nun kapattığı her şeyi orijinal haline döndürür."""
    state = load_json(TURBO_STATE_FILE, None)
    if not state:
        return None
    summary = {"services": 0, "tasks": 0, "reg": 0}
    summary["reg"] = reg_restore(state.get("reg", {}))
    summary["services"] = sum(1 for r in run_parallel(restore_service_item, list(state.get("services", {}).items())) if r)
    enable_paths = [p for p, was_enabled in state.get("tasks", {}).items() if was_enabled]
    summary["tasks"] = sum(1 for r in run_parallel(lambda p: task_set_enabled(p, True), enable_paths) if r)
    set_active_power_scheme(state.get("power_prev") or "381b4222-f694-41f0-9685-ff5bb260df2e")
    if is_admin():
        try:
            os.remove(TURBO_STATE_FILE)
        except OSError:
            pass
    return summary


# --- 🚀 ULTIMATE OPTİMİZASYON ---
ONEDRIVE_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-Process -Name OneDrive | Stop-Process -Force
$p = Join-Path $env:SystemRoot 'SysWOW64\OneDriveSetup.exe'
if (-not (Test-Path $p)) { $p = Join-Path $env:SystemRoot 'System32\OneDriveSetup.exe' }
if (Test-Path $p) {
    Start-Process -FilePath $p -ArgumentList '/uninstall' -Wait -NoNewWindow
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'OneDrive'
    Write-Output 'OD_REMOVED'
} else { Write-Output 'OD_NOTFOUND' }
"""


def bloat_script():
    items = ",".join("'" + name + "'" for name in BLOAT_APPS)
    return (
        "$ErrorActionPreference='SilentlyContinue'; "
        f"foreach($a in @({items})) {{ "
        "Get-AppxPackage -AllUsers -Name $a | Remove-AppxPackage -AllUsers; "
        "Get-AppxProvisionedPackage -Online | Where-Object { $_.DisplayName -like $a } | "
        "Remove-AppxProvisionedPackage -Online | Out-Null }; "
        "Write-Output 'BLOAT_DONE'"
    )


def run_powershell(script, timeout=300):
    return safe_run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        timeout=timeout
    )


def onedrive_folders_redirected():
    """Masaüstü/Belgeler/Resimler OneDrive'a taşınmışsa True (kaldırmak dosyaları gizleyebilir)."""
    for name in ("Desktop", "Personal", "My Pictures"):
        value = reg_read("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders", name)
        if value and "onedrive" in str(value[0]).lower():
            return True
    return False


def hibernate_file_exists():
    drive = os.environ.get("SystemDrive", "C:")
    return os.path.exists(drive + "\\hiberfil.sys")


def apply_ultimate(groups, progress):
    """Seçilen kategorileri uygular. Orijinal değerler diske yedeklenir (GERİ AL için)."""
    groups = set(groups)
    backup = load_json(ULTIMATE_BACKUP_FILE, None) or {}
    for key in ("reg", "services", "tasks", "flags"):
        backup.setdefault(key, {})
    report = {"reg": 0, "services": 0, "tasks": 0, "commands": 0, "failed": [], "notes": []}

    def save():
        save_json(ULTIMATE_BACKUP_FILE, backup)

    def apply_regs(label, tweaks):
        progress(label)
        reg_snapshot(tweaks, backup["reg"])
        save()
        ok, failed = reg_apply(tweaks, backup["reg"])
        report["reg"] += ok
        report["failed"].extend(failed)

    def apply_services(label, names):
        progress(label)
        targets = snapshot_services(names, backup["services"])
        save()
        report["services"] += sum(1 for r in run_parallel(disable_service_item, targets) if r)

    def command(cmd, timeout=90):
        result = safe_run(cmd, timeout=timeout)
        ok = bool(result and result.returncode == 0)
        if ok:
            report["commands"] += 1
        return ok

    if "telemetry" in groups:
        apply_regs("Telemetri ayarları uygulanıyor...", REG_TELEMETRY)
        apply_services("Telemetri servisleri kapatılıyor...", TELEMETRY_SERVICES)
        progress("Telemetri görevleri kapatılıyor...")
        todo = snapshot_tasks(backup["tasks"])
        save()
        report["tasks"] += sum(1 for r in run_parallel(lambda p: task_set_enabled(p, False), todo) if r)

    if "services" in groups:
        apply_services("Gereksiz servisler kapatılıyor...", ULTIMATE_SERVICES)

    if "privacy" in groups:
        apply_regs("Gizlilik ayarları uygulanıyor...", REG_PRIVACY)

    if "gaming" in groups:
        tweaks = list(REG_GAMING)
        try:
            is_laptop = psutil.sensors_battery() is not None
        except Exception:
            is_laptop = False
        if is_laptop:
            report["notes"].append("Dizüstü bilgisayar algılandı: Power Throttling pil için açık bırakıldı.")
        else:
            tweaks += REG_POWER_THROTTLING
        apply_regs("Oyun ayarları uygulanıyor...", tweaks)

    if "ui" in groups:
        apply_regs("Arayüz ayarları uygulanıyor...", REG_UI)
        backup["flags"]["teredo"] = True
        save()
        command(["netsh.exe", "interface", "teredo", "set", "state", "disabled"], timeout=30)

    if "background" in groups:
        apply_regs("Arka plan ayarları uygulanıyor...", REG_BACKGROUND)

    if "storage" in groups:
        apply_regs("Depolama ayarları uygulanıyor...", REG_STORAGE)
        progress("Reserved Storage kapatılıyor...")
        backup["flags"]["reserved_storage"] = True
        save()
        command(["dism.exe", "/Online", "/Set-ReservedStorageState", "/State:Disabled", "/Quiet"], timeout=180)
        progress("Geçici dosyalar temizleniyor...")
        freed, _count = clean_temp_files(include_shader=False)
        report["notes"].append(f"Geçici dosyalardan {fmt_size(freed)} temizlendi.")

    if "hibernate" in groups:
        progress("Hazırda bekletme kapatılıyor...")
        if "hibernate_was_on" not in backup["flags"]:
            backup["flags"]["hibernate_was_on"] = hibernate_file_exists()
            save()
        command(["powercfg.exe", "-h", "off"], timeout=30)

    if "onedrive" in groups:
        if onedrive_folders_redirected():
            report["notes"].append("OneDrive kaldırılmadı: Masaüstü/Belgeler/Resimler OneDrive'a taşınmış görünüyor. Dosyaların kaybolmaması için atlandı.")
        else:
            apply_regs("OneDrive politikası uygulanıyor...", REG_ONEDRIVE)
            progress("OneDrive kaldırılıyor...")
            result = run_powershell(ONEDRIVE_SCRIPT, timeout=180)
            out = (result.stdout or "") if result else ""
            if "OD_REMOVED" in out:
                report["notes"].append("OneDrive kaldırıldı.")
            elif "OD_NOTFOUND" in out:
                report["notes"].append("OneDrive kurulum dosyası bulunamadı (zaten kaldırılmış olabilir).")
            else:
                report["failed"].append("OneDrive kaldırma")

    if "bloat" in groups:
        progress("Gereksiz uygulamalar kaldırılıyor (birkaç dakika sürebilir)...")
        result = run_powershell(bloat_script(), timeout=900)
        if result and "BLOAT_DONE" in (result.stdout or ""):
            report["notes"].append("Gereksiz Microsoft uygulamaları kaldırıldı.")
        else:
            report["failed"].append("Uygulama kaldırma")

    save()
    return report


def undo_ultimate(progress):
    """Ultimate optimizasyonun geri alınabilir ayarlarını eski haline getirir."""
    backup = load_json(ULTIMATE_BACKUP_FILE, None)
    if not backup:
        return None
    report = {"reg": 0, "services": 0, "tasks": 0}
    progress("Kayıt defteri ayarları geri yükleniyor...")
    report["reg"] = reg_restore(backup.get("reg", {}))
    progress("Servisler geri yükleniyor...")
    report["services"] = sum(1 for r in run_parallel(restore_service_item, list(backup.get("services", {}).items())) if r)
    progress("Görevler geri yükleniyor...")
    enable_paths = [p for p, was_enabled in backup.get("tasks", {}).items() if was_enabled]
    report["tasks"] = sum(1 for r in run_parallel(lambda p: task_set_enabled(p, True), enable_paths) if r)
    flags = backup.get("flags", {})
    if flags.get("hibernate_was_on"):
        safe_run(["powercfg.exe", "-h", "on"], timeout=30)
    if flags.get("teredo"):
        safe_run(["netsh.exe", "interface", "teredo", "set", "state", "default"], timeout=30)
    if flags.get("reserved_storage"):
        safe_run(["dism.exe", "/Online", "/Set-ReservedStorageState", "/State:Enabled", "/Quiet"], timeout=180)
    try:
        os.remove(ULTIMATE_BACKUP_FILE)
    except OSError:
        pass
    return report


# --- 🚀 WINDOWS İLE BAŞLAT (GÜVENİLİR) ---
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
APPROVED_ENABLED_BLOB = bytes([0x02, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])

TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>FPS Guardian - Windows ile başlat</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
      <Delay>PT8S</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>{arguments}</Arguments>
      <WorkingDirectory>{workdir}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def autostart_command_parts():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [get_gui_executable(), os.path.abspath(__file__)]


def task_exists():
    result = safe_run(["schtasks.exe", "/Query", "/TN", AUTOSTART_NAME], timeout=15)
    return bool(result and result.returncode == 0)


def run_entry_exists():
    return reg_read("HKCU", RUN_KEY, AUTOSTART_NAME) is not None


def run_entry_approved():
    """Görev Yöneticisi/Ayarlar'dan 'devre dışı' bırakılmış başlangıç girdisi Windows'ta hiç çalışmaz."""
    value = reg_read("HKCU", APPROVED_KEY, AUTOSTART_NAME)
    if value is None:
        return True
    data = value[0]
    return not (isinstance(data, (bytes, bytearray)) and len(data) > 0 and data[0] % 2 == 1)


def check_autostart_status():
    return task_exists() or (run_entry_exists() and run_entry_approved())


def create_logon_task(parts):
    domain = os.environ.get("USERDOMAIN", "")
    username = os.environ.get("USERNAME", "")
    user = f"{domain}\\{username}" if domain else username
    xml = TASK_XML.format(
        user=xml_escape(user),
        command=xml_escape(parts[0]),
        arguments=xml_escape(subprocess.list2cmdline(parts[1:] + ["--startup"])),
        workdir=xml_escape(APP_DIR),
    )
    path = os.path.join(tempfile.gettempdir(), "fpsguardian_task.xml")
    try:
        with open(path, "w", encoding="utf-16") as f:
            f.write(xml)
        result = safe_run(["schtasks.exe", "/Create", "/TN", AUTOSTART_NAME, "/XML", path, "/F"], timeout=30)
        return bool(result and result.returncode == 0)
    except Exception:
        return False
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def remove_run_entry():
    reg_delete_value("HKCU", RUN_KEY, AUTOSTART_NAME)
    reg_delete_value("HKCU", APPROVED_KEY, AUTOSTART_NAME)


def enable_autostart():
    """Yöneticiyken Görev Zamanlayıcı (en yüksek yetki, pilde de çalışır), değilse Run anahtarı kullanır."""
    parts = autostart_command_parts()
    if is_admin() and create_logon_task(parts):
        remove_run_entry()
        return True
    try:
        reg_write("HKCU", RUN_KEY, AUTOSTART_NAME, SZ, subprocess.list2cmdline(parts + ["--startup"]))
        reg_write("HKCU", APPROVED_KEY, AUTOSTART_NAME, winreg.REG_BINARY, APPROVED_ENABLED_BLOB)
        return True
    except Exception:
        return False


def disable_autostart():
    if task_exists():
        safe_run(["schtasks.exe", "/Delete", "/TN", AUTOSTART_NAME, "/F"], timeout=20)
    remove_run_entry()
    return not check_autostart_status()


def repair_autostart_if_enabled():
    """Eski sürümden kalan/bozuk başlangıç kaydını güvenilir olana çevirir ve yolu günceller."""
    if is_admin() and check_autostart_status():
        enable_autostart()


def play_sound(sound_type):
    if not GLOBAL_SOUND_ENABLED:
        return
    def _snd():
        try:
            if sound_type == "click":
                winsound.Beep(1200, 8)
            elif sound_type == "turbo_on":
                for freq in [400, 500, 600, 800]:
                    winsound.Beep(freq, 20)
            elif sound_type == "turbo_off":
                for freq in [700, 550, 450, 350]:
                    winsound.Beep(freq, 20)
            elif sound_type == "clean":
                winsound.Beep(900, 10)
                winsound.Beep(1100, 10)
        except Exception:
            pass
    threading.Thread(target=_snd, daemon=True).start()

def get_neon_color(step):
    h = (step % 360) / 360.0
    s, v = 1.0, 1.0
    i = int(h * 6.0)
    f = (h * 6.0) - i
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    i %= 6
    if i == 0: r, g, b = v, t, p
    elif i == 1: r, g, b = q, v, p
    elif i == 2: r, g, b = p, v, t
    elif i == 3: r, g, b = p, q, t
    elif i == 4: r, g, b = t, p, v
    else: r, g, b = v, p, q
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"

class NeonRGBBar(tk.Canvas):
    def __init__(self, parent, height=4, **kwargs):
        super().__init__(parent, height=height, bg="#11111b", highlightthickness=0, bd=0, **kwargs)
        self.hue = 0
        self.active = True
        self.animate()

    def set_active(self, active):
        if self.active == active: return
        self.active = active
        if active:
            self.animate()
        else:
            self.delete("all")

    def animate(self):
        if not self.active: return
        self.delete("all")
        w = self.winfo_width()
        if w > 1:
            step_size = 18
            for x in range(0, w, step_size):
                color = get_neon_color(self.hue + x)
                self.create_line(x, 2, x + step_size, 2, fill=color, width=4)
        self.hue = (self.hue + 10) % 360
        self.after(100, self.animate)

class CyberpunkMatrixCanvas(tk.Canvas):
    def __init__(self, parent, height=65, **kwargs):
        super().__init__(parent, height=height, bg="#0d0d15", highlightthickness=0, bd=0, **kwargs)
        self.drops = []
        self.is_turbo = False
        self.active = True
        self.bind("<Configure>", self.init_drops)
        self.animate()

    def set_active(self, active):
        if self.active == active: return
        self.active = active
        if active:
            self.animate()
        else:
            self.delete("all")

    def init_drops(self, event=None):
        w = self.winfo_width()
        if w <= 1: return
        num_cols = max(8, w // 25)
        self.drops = [{
            'x': i * 25 + 12,
            'y': random.randint(-80, 0),
            'speed': random.randint(3, 7),
            'char': random.choice("01FPS⚡🎮"),
            'size': random.randint(8, 10)
        } for i in range(num_cols)]

    def set_turbo(self, active):
        self.is_turbo = active

    def animate(self):
        if not self.active: return
        self.delete("all")
        h = self.winfo_height()
        main_color = "#f38ba8" if self.is_turbo else "#a6e3a1"
        glow_color = "#f5e0dc" if self.is_turbo else "#94e2d5"
        for d in self.drops:
            d['y'] += d['speed']
            if d['y'] > h + 15:
                d['y'] = random.randint(-30, 0)
                d['speed'] = random.randint(3, 7)
                d['char'] = random.choice("01FPS⚡🎮")
            color = main_color if random.random() > 0.25 else glow_color
            self.create_text(d['x'], d['y'], text=d['char'], fill=color, font=("Consolas", d['size'], "bold"))
        self.after(120, self.animate)

class AnimatedButton(tk.Canvas):
    def __init__(self, parent, text, command, bg_color, hover_color, click_color, fg_color="#11111b", height=42, font_size=10, width=None, **kwargs):
        super().__init__(parent, height=height, bg=parent['bg'], highlightthickness=0, bd=0, **kwargs)
        if width:
            self.configure(width=width)
        self.command = command
        self.base_bg = bg_color
        self.hover_bg = hover_color
        self.click_bg = click_color
        self.fg_color = fg_color
        self.text_str = text
        self.font_size = font_size
        self.is_hovered = False
        self.is_pressed = False
        self.is_disabled = False
        self.text_offset_x = 0
        
        self.bind("<Configure>", self.draw)
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Motion>", self.on_motion)
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<ButtonRelease-1>", self.on_release)

    def set_text(self, new_text):
        self.text_str = new_text
        self.draw()

    def set_colors(self, bg_color, hover_color, click_color):
        self.base_bg = bg_color
        self.hover_bg = hover_color
        self.click_bg = click_color
        self.draw()

    def set_state(self, state):
        self.is_disabled = (state == "disabled")
        self.draw()

    def draw(self, event=None):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1 or h <= 1: return
        
        if self.is_disabled:
            curr_bg = "#45475a"
            curr_fg = "#a6adc8"
            pad = 4
        else:
            curr_fg = self.fg_color
            if self.is_pressed:
                pad = 7  
                curr_bg = self.click_bg
            elif self.is_hovered:
                pad = 1  
                curr_bg = self.hover_bg
            else:
                pad = 4  
                curr_bg = self.base_bg

        self.create_rectangle(pad, pad, w - pad, h - pad, fill=curr_bg, outline="", tags="btn_rect")
        cx = (w / 2) + self.text_offset_x
        cy = h / 2
        f_size = self.font_size + (1 if (self.is_hovered and not self.is_pressed and not self.is_disabled) else 0)
        if self.is_pressed: f_size = max(7, self.font_size - 1)
        self.create_text(cx, cy, text=self.text_str, fill=curr_fg, font=("Segoe UI", f_size, "bold"), tags="btn_text")

    def on_enter(self, e):
        if not self.is_disabled:
            self.is_hovered = True
            self.draw()

    def on_leave(self, e):
        self.is_hovered = False
        self.is_pressed = False
        self.text_offset_x = 0
        self.draw()

    def on_motion(self, e):
        if self.is_hovered and not self.is_disabled:
            w = self.winfo_width()
            if w > 0:
                rel_x = (e.x - (w / 2)) / (w / 2)
                self.text_offset_x = int(rel_x * 7)
                self.draw()

    def on_press(self, e):
        if not self.is_disabled:
            self.is_pressed = True
            self.draw()

    def on_release(self, e):
        if not self.is_disabled and self.is_pressed:
            self.is_pressed = False
            self.draw()
            play_sound("click")
            if self.command:
                self.command()

class DynamicProgressBar(tk.Canvas):
    def __init__(self, parent, height=16, **kwargs):
        super().__init__(parent, height=height, bg="#181825", highlightthickness=0, bd=0, **kwargs)
        self.value = 0.0
        self.bind("<Configure>", self.draw)

    def set_value(self, val):
        self.value = max(0.0, min(100.0, val))
        self.draw()

    def draw(self, event=None):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1 or h <= 1: return
        if self.value < 50.0: bar_color = "#a6e3a1"
        elif self.value < 75.0: bar_color = "#fab387"
        else: bar_color = "#f38ba8"
        self.create_rectangle(0, 0, w, h, fill="#313244", outline="")
        fill_w = (w * self.value) / 100.0
        if fill_w > 0:
            self.create_rectangle(0, 0, fill_w, h, fill=bar_color, outline="")

def clamp_int(value, low, high, default):
    try:
        return max(low, min(high, int(float(str(value).strip()))))
    except (TypeError, ValueError):
        return default


class FPSGuardianApp:
    def __init__(self):
        global GLOBAL_SOUND_ENABLED
        self.game_mode = False
        self.is_running = True
        self.is_startup_mode = "--startup" in sys.argv
        self.window_visible = True
        self.selected_game_proc = None
        self.whitelist = self.load_whitelist()
        self.turbo_lock = threading.Lock()

        self.curr_cpu_val = 0.0
        self.curr_ram_val = 0.0
        self.curr_ram_used_gb = 0.0
        self.curr_ram_total_gb = 0.0
        self.curr_cpu_temp = None
        self.curr_cpu_temp_source = None
        self.curr_gpu_temp = None
        self.curr_gpu_val = None
        self.curr_vram_used_mb = None
        self.curr_vram_total_mb = None
        self.gpu_sensor_source = None

        # Kayıtlı ayarlar (ses + mola sayacı)
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(load_json(SETTINGS_FILE, {}) or {})
        GLOBAL_SOUND_ENABLED = bool(self.settings.get("sound", True))
        self.eye_work_min = clamp_int(self.settings.get("eye_work_min"), 1, 720, 60)
        self.eye_break_min = clamp_int(self.settings.get("eye_break_min"), 1, 120, 5)
        self.eye_auto_repeat = bool(self.settings.get("eye_auto_repeat", False))
        self.eye_timer_state = "stopped"
        self.eye_seconds_left = self.eye_work_min * 60
        self.eye_end_time = 0.0
        self.eye_after_id = None
        self.eye_break_popup = None

        self.psutil = psutil
        self.tray_icon = None
        self.tray_available = False
        self.tray_ready = threading.Event()
        self._update_check_pending = True
        self._exiting = False
        self.admin_task = None
        for arg in sys.argv:
            if arg.startswith("--admin-task="):
                self.admin_task = arg.split("=", 1)[1].strip().lower()
                break

        self.root = tk.Tk()
        self.root.title("🛡️ FPS Guardian - Gamer Edition")
        self.root.geometry("900x800")
        self.root.minsize(760, 700)
        self.root.resizable(True, True)
        self.root.configure(bg="#11111b")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        self.build_ui()

        try:
            import pystray
            from PIL import Image, ImageDraw
            self.pystray = pystray
            self.Image = Image
            self.ImageDraw = ImageDraw
            threading.Thread(target=self.setup_tray, daemon=True).start()
            # Windows açılışında tepsi (explorer) geç hazır olabilir; açılışta daha uzun beklenir.
            self.tray_ready.wait(timeout=8.0 if self.is_startup_mode else 2.5)
        except Exception:
            self.tray_available = False
            self.tray_ready.set()

        # --startup yalnızca tepsi gerçekten kurulabildiyse gizlenir.
        if self.is_startup_mode and self.tray_available:
            self.window_visible = False
            self.root.withdraw()
        else:
            self.window_visible = True
            self.root.deiconify()

        self.update_animations_state()
        threading.Thread(target=self.monitor_loop, daemon=True).start()
        self.update_live_stats()

        # Arka plan başlangıcı sessiz kalır; sürüm notları ve güncelleme sorusu
        # kullanıcı ana pencereyi ilk kez açtığında gösterilir.
        if not self.is_startup_mode and not self.admin_task:
            self._run_deferred_startup_checks()

        task = self.admin_task or ""
        if task == "ultimate" or task.startswith("ultimate:"):
            groups = [g for g in task.partition(":")[2].split(",") if g] or None
            self.root.after(1200, lambda: self.apply_ultimate_optimization(groups))
        elif task == "ultimate-undo":
            self.root.after(1200, lambda: self.undo_ultimate_optimization(confirm=False))
        elif task.startswith("gameturbo:"):
            self.selected_game_proc = task.split(":", 1)[1].strip()
            if self.selected_game_proc:
                self.root.after(1200, self.activate_game_turbo)
        else:
            self.root.after(2500, self.post_launch_maintenance)

        self.root.mainloop()

    def post_launch_maintenance(self):
        """Çökme/kapanma sonrası kalan Game Turbo ayarlarını geri yükler; bozuk başlangıç kaydını onarır."""
        def _work():
            if not is_admin():
                return
            try:
                with self.turbo_lock:
                    if not self.game_mode and os.path.exists(TURBO_STATE_FILE):
                        restore_turbo_state()
            except Exception:
                pass
            if not self.is_startup_mode:
                try:
                    repair_autostart_if_enabled()
                except Exception:
                    pass
        threading.Thread(target=_work, daemon=True).start()

    def ui(self, func):
        """Arka plan thread'lerinden arayüzü güvenle güncellemek için."""
        try:
            if self.is_running:
                self.root.after(0, func)
        except Exception:
            pass

    def save_settings(self):
        self.settings.update({
            "sound": GLOBAL_SOUND_ENABLED,
            "eye_work_min": self.eye_work_min,
            "eye_break_min": self.eye_break_min,
            "eye_auto_repeat": self.eye_auto_repeat,
        })
        save_json(SETTINGS_FILE, self.settings)

    def _run_deferred_startup_checks(self):
        if not self._update_check_pending:
            return
        self._update_check_pending = False
        self.check_first_run_after_update()
        self.check_for_updates()


    def monitor_loop(self):
        last_sensor_read = 0.0
        last_turbo_tick = 0.0
        while self.is_running:
            try:
                self.curr_cpu_val = self.psutil.cpu_percent(interval=1)
                memory = self.psutil.virtual_memory()
                self.curr_ram_val = memory.percent
                self.curr_ram_used_gb = memory.used / (1024 ** 3)
                self.curr_ram_total_gb = memory.total / (1024 ** 3)
            except Exception:
                time.sleep(1)
                continue

            now = time.monotonic()
            if now - last_sensor_read >= 10.0:
                try:
                    readings = read_hardware_sensors()
                    self.curr_cpu_temp = readings.get("cpu_temp")
                    self.curr_cpu_temp_source = readings.get("cpu_temp_source")
                    self.curr_gpu_temp = readings.get("gpu_temp")
                    self.curr_gpu_val = readings.get("gpu_usage")
                    self.curr_vram_used_mb = readings.get("vram_used_mb")
                    self.curr_vram_total_mb = readings.get("vram_total_mb")
                    self.gpu_sensor_source = readings.get("gpu_source")
                except Exception:
                    pass
                last_sensor_read = now

            # Game Turbo açıkken telemetri işlemlerini öldür ve oyun önceliğini koru.
            if self.game_mode and now - last_turbo_tick >= 10.0:
                last_turbo_tick = now
                try:
                    kill_telemetry_processes()
                    self.apply_high_priority_to_game()
                except Exception:
                    pass

    def check_for_updates(self):
        """GitHub'dan güncel sürüm numarasını kontrol eder; yalnızca daha yeni sürüm varsa sorar."""
        def _check():
            try:
                url = f"{VERSION_URL}?t={int(time.time())}"
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=5) as response:
                    remote_version = response.read().decode("utf-8").strip()
                    if version_tuple(remote_version) > version_tuple(CURRENT_VERSION):
                        self.root.after(0, lambda: self.prompt_update(remote_version))
            except Exception:
                pass

        threading.Thread(target=_check, daemon=True).start()

    def prompt_update(self, remote_version):
        """Kullanıcıya yeni sürüm olduğunu belirten pencere çıkarır."""
        answer = messagebox.askyesno(
            "🚀 Yeni Sürüm Bulundu!", 
            f"FPS Guardian v{remote_version} yayınlandı!\n\nŞimdi otomatik olarak indirip güncellemek ister misin?"
        )
        if answer:
            self.download_and_install_update()

    def download_and_install_update(self):
        """Setup dosyasını indirir ve çalıştırır."""
        prog_popup = tk.Toplevel(self.root)
        prog_popup.title("Güncelleniyor...")
        prog_popup.geometry("360x120")
        prog_popup.configure(bg="#181825")
        prog_popup.attributes('-topmost', True)
        
        sw = prog_popup.winfo_screenwidth()
        sh = prog_popup.winfo_screenheight()
        prog_popup.geometry(f"360x120+{sw//2 - 180}+{sh//2 - 60}")

        tk.Label(prog_popup, text="📥 Yeni Sürüm İndiriliyor...", font=("Segoe UI", 11, "bold"), fg="#cba6f7", bg="#181825").pack(pady=(20, 5))
        tk.Label(prog_popup, text="Lütfen birkaç saniye bekleyin...", font=("Segoe UI", 8), fg="#a6adc8", bg="#181825").pack()

        def _download_worker():
            try:
                temp_dir = tempfile.gettempdir()
                installer_path = os.path.join(temp_dir, "Fps_Guardian_setup.exe")
                
                # EXE'yi indir
                urllib.request.urlretrieve(EXE_URL, installer_path)
                
                prog_popup.destroy()
                
                # Setup'ı çalıştır ve mevcut uygulamayı kapat
                subprocess.Popen([installer_path])
                self.root.after(0, self.exit_app)
            except Exception as e:
                prog_popup.destroy()
                self.root.after(0, lambda: messagebox.showerror("Güncelleme Hatası", f"Dosya indirilemedi:\n{e}"))

        threading.Thread(target=_download_worker, daemon=True).start()

    def update_live_stats(self):
        if not self.is_running:
            return

        self.lbl_cpu.config(text=f"{self.curr_cpu_val:.0f}%")
        self.progress_cpu.set_value(self.curr_cpu_val)

        self.lbl_ram.config(text=f"{self.curr_ram_val:.0f}%")
        self.detail_ram.config(text=f"{self.curr_ram_used_gb:.1f} / {self.curr_ram_total_gb:.1f} GB")
        self.progress_ram.set_value(self.curr_ram_val)

        if self.curr_gpu_val is None:
            self.lbl_gpu.config(text="Desteklenmiyor")
            self.detail_gpu.config(text="NVIDIA sürücüsü, MSI Afterburner veya LHM gerekli")
            self.progress_gpu.set_value(0)
        else:
            self.lbl_gpu.config(text=f"{self.curr_gpu_val:.0f}%")
            self.detail_gpu.config(text=self.gpu_sensor_source or "GPU kullanımı")
            self.progress_gpu.set_value(self.curr_gpu_val)

        if self.curr_cpu_temp is None:
            self.lbl_cpu_temp.config(text="— °C")
            self.detail_cpu_temp.config(text="MSI Afterburner / LHM / ACPI sensörü bulunamadı")
        else:
            self.lbl_cpu_temp.config(text=f"{self.curr_cpu_temp:.0f} °C")
            self.detail_cpu_temp.config(text=self.curr_cpu_temp_source or "Sıcaklık sensörü")

        if self.curr_gpu_temp is None:
            self.lbl_gpu_temp.config(text="— °C")
            self.detail_gpu_temp.config(text="NVIDIA / MSI Afterburner / LHM sensörü bulunamadı")
        else:
            self.lbl_gpu_temp.config(text=f"{self.curr_gpu_temp:.0f} °C")
            self.detail_gpu_temp.config(text=self.gpu_sensor_source or "Sıcaklık sensörü")

        if self.curr_vram_used_mb is None:
            self.lbl_vram.config(text="Desteklenmiyor")
            self.detail_vram.config(text="VRAM sensörü bulunamadı")
            self.progress_vram.set_value(0)
        else:
            used = self.curr_vram_used_mb / 1024.0
            if self.curr_vram_total_mb:
                total = self.curr_vram_total_mb / 1024.0
                self.lbl_vram.config(text=f"{used:.1f} / {total:.1f} GB")
                self.progress_vram.set_value((self.curr_vram_used_mb / self.curr_vram_total_mb) * 100)
            else:
                self.lbl_vram.config(text=f"{used:.1f} GB")
                self.progress_vram.set_value(0)
            self.detail_vram.config(text="Kullanılan ekran kartı belleği")

        self.root.after(1000, self.update_live_stats)

    def hide_window(self):
        if not self.tray_available:
            # Tepsi yoksa kullanıcıyı görünmez bir süreçte bırakma.
            self.exit_app()
            return
        self.window_visible = False
        self.root.withdraw()
        self.update_animations_state()

    def show_window(self):
        self.window_visible = True
        self.root.deiconify()
        self.root.lift()
        self.update_animations_state()
        self._run_deferred_startup_checks()


    def exit_app(self):
        if self._exiting:
            return
        self._exiting = True
        was_turbo = self.game_mode
        self.is_running = False
        if was_turbo:
            # Çıkmadan önce Game Turbo'nun kapattığı her şey geri açılır (thread bitene kadar beklenir).
            try:
                self.deactivate_game_turbo(wait=True)
            except Exception:
                pass
        try:
            if self.eye_after_id:
                self.root.after_cancel(self.eye_after_id)
        except Exception:
            pass
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()

    def setup_tray(self):
        try:
            # Önceki sürümdeki tepsi simgesi: mor zemin ve ortada koyu kare.
            image = self.Image.new("RGB", (64, 64), color=(203, 166, 247))
            draw = self.ImageDraw.Draw(image)
            draw.rectangle([16, 16, 48, 48], fill=(17, 17, 27))

            menu = self.pystray.Menu(
                self.pystray.MenuItem("Göster / Gizle", lambda: self.root.after(0, self.toggle_window_visibility)),
                self.pystray.MenuItem("Çıkış", lambda: self.root.after(0, self.exit_app))
            )
            self.tray_icon = self.pystray.Icon("FPS Guardian", image, "FPS Guardian", menu)
            self.tray_available = True
            self.tray_ready.set()
            self.tray_icon.run()
        except Exception:
            self.tray_available = False
            self.tray_ready.set()

    def toggle_window_visibility(self):
        if self.window_visible:
            self.hide_window()
        else:
            self.show_window()

    def update_tray_menu(self):
        pass

    def check_first_run_after_update(self):
        last_version = "0.0"
        if os.path.exists(VERSION_TRACKER_FILE):
            try:
                with open(VERSION_TRACKER_FILE, "r", encoding="utf-8") as f:
                    last_version = f.read().strip()
            except Exception:
                pass

        if last_version != CURRENT_VERSION:
            self.root.after(500, self.show_release_notes)
            try:
                with open(VERSION_TRACKER_FILE, "w", encoding="utf-8") as f:
                    f.write(CURRENT_VERSION)
            except Exception:
                pass

    def show_release_notes(self):
        play_sound("turbo_on")
        popup = tk.Toplevel(self.root)
        popup.title("✨ Yeni Sürüm Notları")
        popup.geometry("520x480")
        popup.configure(bg="#181825")
        popup.attributes('-topmost', True)

        sw = popup.winfo_screenwidth()
        sh = popup.winfo_screenheight()
        popup.geometry(f"520x480+{sw//2 - 260}+{sh//2 - 240}")

        tk.Label(popup, text="🛡️ FPS GUARDIAN", font=("Segoe UI", 18, "bold"), fg="#cba6f7", bg="#181825").pack(pady=(18, 2))
        tk.Label(popup, text=f"v{CURRENT_VERSION} Sürüm Notları", font=("Segoe UI", 10, "bold"), fg="#f38ba8", bg="#181825").pack(pady=(0, 8))

        btn_close = AnimatedButton(
            popup, text="🚀 HARİKA, DEVAM ET!", command=popup.destroy,
            bg_color="#89b4fa", hover_color="#b4befe", click_color="#74c7ec", fg_color="#11111b", height=40, font_size=10
        )
        btn_close.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=15)

        txt_frame = tk.Frame(popup, bg="#11111b", bd=1, relief="solid")
        txt_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

        txt_area = tk.Text(
            txt_frame, bg="#11111b", fg="#cdd6f4", font=("Segoe UI", 10),
            bd=0, highlightthickness=0, wrap=tk.WORD, padx=12, pady=12
        )
        txt_area.insert(tk.END, RELEASE_NOTES)
        txt_area.config(state=tk.DISABLED)
        txt_area.pack(fill=tk.BOTH, expand=True)

    def show_about_popup(self):
        play_sound("click")
        popup = tk.Toplevel(self.root)
        popup.title("ℹ️ Hakkında - FPS Guardian")
        popup.geometry("520x560")
        popup.configure(bg="#181825")
        popup.attributes('-topmost', True)

        sw = popup.winfo_screenwidth()
        sh = popup.winfo_screenheight()
        popup.geometry(f"520x560+{sw//2 - 260}+{sh//2 - 280}")

        tk.Label(popup, text="🛡️ FPS GUARDIAN", font=("Segoe UI", 18, "bold"), fg="#cba6f7", bg="#181825").pack(pady=(16, 2))
        tk.Label(popup, text=f"Versiyon {CURRENT_VERSION}", font=("Segoe UI", 10, "bold"), fg="#89b4fa", bg="#181825").pack(pady=(0, 6))

        btn_close = AnimatedButton(
            popup, text="KAPAT", command=popup.destroy,
            bg_color="#313244", hover_color="#45475a", click_color="#585b70", fg_color="#cdd6f4", height=34, font_size=9
        )
        btn_close.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=(5, 12))

        dev_card = tk.Frame(popup, bg="#1e1e2e", bd=1, relief="solid")
        dev_card.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=(5, 5))

        tk.Label(dev_card, text="👨‍💻 GELİŞTİRİCİ", font=("Segoe UI", 8, "bold"), fg="#a6adc8", bg="#1e1e2e").pack(anchor="w", padx=12, pady=(6, 0))
        tk.Label(dev_card, text="Yasir Bakır", font=("Segoe UI", 12, "bold"), fg="#f38ba8", bg="#1e1e2e").pack(anchor="w", padx=12, pady=(0, 4))

        def open_bio():
            webbrowser.open("https://yasirbakir.is-a.dev/")

        btn_bio = AnimatedButton(
            dev_card, text="🌐 BİO SİTEMİ ZİYARET ET", command=open_bio,
            bg_color="#cba6f7", hover_color="#b4befe", click_color="#f5c2e7", fg_color="#11111b", height=32, font_size=9
        )
        btn_bio.pack(fill=tk.X, padx=12, pady=(0, 8))

        txt_frame = tk.Frame(popup, bg="#11111b", bd=1, relief="solid")
        txt_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

        txt_area = tk.Text(
            txt_frame, bg="#11111b", fg="#cdd6f4", font=("Segoe UI", 10),
            bd=0, highlightthickness=0, wrap=tk.WORD, padx=12, pady=12
        )
        txt_area.insert(tk.END, RELEASE_NOTES)
        txt_area.config(state=tk.DISABLED)
        txt_area.pack(fill=tk.BOTH, expand=True)

    def load_whitelist(self):
        if os.path.exists(WHITELIST_FILE):
            try:
                with open(WHITELIST_FILE, "r", encoding="utf-8") as f:
                    return set(line.strip().lower() for line in f if line.strip())
            except Exception:
                pass
        return set()

    def update_animations_state(self):
        should_run = self.window_visible and not self.game_mode
        self.rgb_bar.set_active(should_run)
        self.matrix_canvas.set_active(should_run)

    def soft_shake_window(self):
        def _shake():
            try:
                x = self.root.winfo_x()
                y = self.root.winfo_y()
                for _ in range(3):
                    for dx, dy in ((-4, 3), (4, -3), (-3, -4), (3, 4)):
                        if not self.is_running: return
                        self.root.geometry(f"+{x + dx}+{y + dy}")
                        time.sleep(0.015)
                self.root.geometry(f"+{x}+{y}")
            except Exception:
                pass
        threading.Thread(target=_shake, daemon=True).start()

    def open_game_selector(self):
        sel_win = Toplevel(self.root)
        sel_win.title("🎮 Oyun/Uygulama Seç")
        sel_win.geometry("400x450")
        sel_win.configure(bg="#181825")
        sel_win.attributes('-topmost', True)

        sw = sel_win.winfo_screenwidth()
        sh = sel_win.winfo_screenheight()
        sel_win.geometry(f"400x450+{sw//2 - 200}+{sh//2 - 225}")

        tk.Label(sel_win, text="🎮 Yüksek Öncelik Verilecek Oyunu Seç", font=("Segoe UI", 10, "bold"), fg="#cba6f7", bg="#181825").pack(pady=10)

        frame_list = tk.Frame(sel_win, bg="#181825")
        frame_list.pack(fill=tk.BOTH, expand=True, padx=15, pady=5)

        scrollbar = Scrollbar(frame_list)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        lb = Listbox(frame_list, bg="#11111b", fg="#cdd6f4", font=("Segoe UI", 9), selectbackground="#f38ba8", selectmode=SINGLE, yscrollcommand=scrollbar.set, bd=0, highlightthickness=0)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=lb.yview)

        visible_pids = set()
        def enum_windows_callback(hwnd, lParam):
            if ctypes.windll.user32.IsWindowVisible(hwnd):
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    pid = ctypes.c_ulong()
                    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    visible_pids.add(pid.value)
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        callback = WNDENUMPROC(enum_windows_callback)
        ctypes.windll.user32.EnumWindows(callback, 0)

        procs_set = set()
        for p in self.psutil.process_iter(['pid', 'name', 'username']):
            try:
                pid = p.info['pid']
                name = p.info['name']
                if not name or pid in (0, 4):
                    continue

                session_id = ctypes.c_ulong()
                if ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session_id)):
                    if session_id.value == 0:
                        continue

                username = (p.info['username'] or '').lower()
                if not username or 'system' in username or 'local service' in username or 'network service' in username:
                    continue

                if pid not in visible_pids:
                    continue

                system_exes = {
                    'explorer.exe', 'taskmgr.exe', 'searchhost.exe', 'shellexperiencehost.exe',
                    'applicationframehost.exe', 'cmd.exe', 'powershell.exe', 'conhost.exe',
                    'sihost.exe', 'fontdrvhost.exe', 'ctfmon.exe', 'smartscreen.exe',
                    'runtimebroker.exe', 'dwm.exe', 'dllhost.exe', 'wermgr.exe','compattelrunner.exe', 'devicecensus.exe', 
                    'werfault.exe', 'onedrive.exe', 'microsoftedgeupdate.exe', 'vdsctr.exe'
                }
                if name.lower() in system_exes:
                    continue

                procs_set.add(name)
            except Exception:
                continue

        procs = sorted(list(procs_set))
        for p in procs:
            lb.insert(tk.END, p)

        def confirm_selection():
            try:
                selected_idx = lb.curselection()
                if selected_idx:
                    self.selected_game_proc = lb.get(selected_idx[0]).lower()
                    sel_win.destroy()
                    self.activate_game_turbo()
                else:
                    messagebox.showwarning("Uyarı", "Lütfen listeden bir oyun seçin!")
            except Exception as e:
                messagebox.showerror("Hata", f"Seçim yapılamadı: {e}")

        btn_confirm = AnimatedButton(sel_win, text="⚡ OYUNU SEÇ VE TURBOYU BAŞLAT", command=confirm_selection, bg_color="#f38ba8", hover_color="#f5e0dc", click_color="#f2cdcd", height=40, font_size=10)
        btn_confirm.pack(fill=tk.X, padx=15, pady=15)

    def toggle_game_turbo(self):
        if not self.game_mode:
            self.open_game_selector()
        else:
            self.deactivate_game_turbo()


    def activate_game_turbo(self):
        if not is_admin():
            selected = self.selected_game_proc or ""
            if selected:
                self.request_elevated_task("gameturbo:" + selected)
            else:
                messagebox.showwarning("Yönetici izni gerekli", "Game Turbo için yönetici izni gerekiyor.")
            return
        self.game_mode = True
        self.matrix_canvas.set_turbo(True)
        self.update_animations_state()
        play_sound("turbo_on")
        self.soft_shake_window()
        self.apply_theme(
            root_bg="#1a090d", header_bg="#2a0e14", stats_bg="#260c12",
            title_fg="#f38ba8", status_fg="#f38ba8",
            status_text="⚡ GAME TURBO: HAZIRLANIYOR... 🚀"
        )
        self.btn_turbo.set_text("⚡ GAME TURBO: AKTİF (KAPAT) 🎮")
        self.btn_turbo.set_colors("#f38ba8", "#f5e0dc", "#f2cdcd")
        game = self.selected_game_proc
        if game:
            self.apply_high_priority_to_game()

        def _work():
            summary = None
            with self.turbo_lock:
                try:
                    summary = turbo_apply(game)
                except Exception:
                    summary = None

            def _done():
                if not self.game_mode:
                    return
                if summary:
                    self.lbl_status.configure(
                        text=(f"⚡ GAME TURBO AKTİF — {summary['services']} servis ve {summary['tasks']} telemetri görevi kapatıldı"
                              f" • RAM +{summary['ram_mb']:.0f} MB")
                    )
                else:
                    self.lbl_status.configure(text="⚡ GAME TURBO AKTİF — bazı ayarlar uygulanamadı")
            self.ui(_done)

        threading.Thread(target=_work, daemon=True).start()
        self.update_tray_menu()

    def deactivate_game_turbo(self, wait=False):
        self.game_mode = False
        self.selected_game_proc = None
        self.matrix_canvas.set_turbo(False)
        self.update_animations_state()
        play_sound("turbo_off")
        self.apply_theme(
            root_bg="#11111b", header_bg="#181825", stats_bg="#1e1e2e",
            title_fg="#cba6f7", status_fg="#cba6f7",
            status_text="DURUM: NORMAL MOD — ayarlar geri yükleniyor..."
        )
        self.btn_turbo.set_text("💤 GAME TURBO: PASİF (BAŞLAT)")
        self.btn_turbo.set_colors("#313244", "#45475a", "#585b70")

        def _work():
            with self.turbo_lock:
                try:
                    restore_turbo_state()
                except Exception:
                    pass

            def _done():
                if not self.game_mode:
                    self.lbl_status.configure(text="DURUM: NORMAL MOD — servisler, telemetri ve güç planı eski haline getirildi")
            self.ui(_done)

        worker = threading.Thread(target=_work, daemon=True)
        worker.start()
        if wait:
            worker.join(timeout=90)
        self.update_tray_menu()

    def apply_high_priority_to_game(self):
        if not self.selected_game_proc: return
        for proc in self.psutil.process_iter(['name', 'pid']):
            try:
                if proc.info['name'] and proc.info['name'].lower() == self.selected_game_proc:
                    p = self.psutil.Process(proc.info['pid'])
                    p.nice(self.psutil.HIGH_PRIORITY_CLASS)
            except Exception:
                pass


    def toggle_sound(self):
        global GLOBAL_SOUND_ENABLED
        GLOBAL_SOUND_ENABLED = not GLOBAL_SOUND_ENABLED
        if GLOBAL_SOUND_ENABLED:
            play_sound("click")
            self.btn_sound.set_text("🔊 SESLER: AÇIK")
        else:
            self.btn_sound.set_text("🔇 SESLER: KAPALI")
        self.save_settings()
        self.update_tray_menu()

    def check_autostart_status(self):
        return check_autostart_status()

    def set_autostart_button(self, active):
        if active:
            self.btn_autostart.set_text("🚀 WINDOWS İLE BAŞLAT: AÇIK (TEPSİDE)")
            self.btn_autostart.set_colors("#a6e3a1", "#94e2d5", "#89dceb")
            self.btn_autostart.fg_color = "#11111b"
        else:
            self.btn_autostart.set_text("🚀 WINDOWS İLE BAŞLAT: KAPALI")
            self.btn_autostart.set_colors("#313244", "#45475a", "#585b70")
            self.btn_autostart.fg_color = "#cdd6f4"
        self.btn_autostart.draw()

    def toggle_autostart(self):
        self.btn_autostart.set_state("disabled")

        def _work():
            was_active = False
            now_active = False
            error = None
            try:
                was_active = check_autostart_status()
                if was_active:
                    disable_autostart()
                else:
                    enable_autostart()
                now_active = check_autostart_status()
            except Exception as exc:
                error = str(exc)
                now_active = was_active

            def _done():
                self.btn_autostart.set_state("normal")
                self.set_autostart_button(now_active)
                if error or now_active == was_active:
                    messagebox.showerror(
                        "Hata",
                        "Başlangıç ayarı değiştirilemedi. Programın yönetici olarak çalıştığından emin ol."
                        + (f"\n{error}" if error else "")
                    )
                else:
                    play_sound("turbo_on" if now_active else "turbo_off")
            self.ui(_done)

        threading.Thread(target=_work, daemon=True).start()

    def launch_msi_afterburner(self):
        play_sound("click")
        paths = [
            r"C:\Program Files (x86)\MSI Afterburner\MSIAfterburner.exe",
            r"C:\Program Files\MSI Afterburner\MSIAfterburner.exe",
            r"D:\Program Files (x86)\MSI Afterburner\MSIAfterburner.exe"
        ]
        launched = False
        for path in paths:
            if os.path.exists(path):
                subprocess.Popen([path])
                launched = True
                break
        if not launched:
            messagebox.showerror("Hata", "MSI Afterburner bilgisayarınızda bulunamadı!")


    def apply_theme(self, root_bg, header_bg, stats_bg, title_fg, status_fg, status_text):
        self.root.configure(bg=root_bg)
        self.header_frame.configure(bg=header_bg)
        self.lbl_title.configure(bg=header_bg, fg=title_fg)
        self.lbl_subtitle.configure(bg=header_bg)
        self.stats_frame.configure(bg=root_bg)
        self.btn_frame.configure(bg=root_bg)
        self.tools_frame.configure(bg=root_bg)
        self.tools_frame2.configure(bg=root_bg)
        self.tools_frame3.configure(bg=root_bg)
        self.lbl_status.configure(bg=root_bg, fg=status_fg, text=status_text)
        for button_name in (
            "btn_turbo", "btn_ram", "btn_ping", "btn_afterburner", "btn_sound",
            "btn_eye_timer", "btn_eye_settings", "btn_autostart", "btn_ultimate", "btn_about"
        ):
            button = getattr(self, button_name, None)
            if button is not None:
                button.configure(bg=root_bg)

    def trigger_ram_clean(self):
        play_sound("clean")
        self.btn_ram.set_text("⏳ TEMİZLENİYOR...")
        self.btn_ram.set_state("disabled")
        game = self.selected_game_proc

        def mark(ok):
            return "✔" if ok else "✖"

        def _clean():
            try:
                ram = deep_ram_clean(aggressive=True, exclude_names=[game])
                freed_bytes, file_count = clean_temp_files(include_shader=True)
                gained = ram["after"] - ram["before"]
                gain_text = f" (+{fmt_size(gained)})" if gained > 0 else ""
                lines = [
                    "Temizlik tamamlandı!", "",
                    f"• Kullanılabilir RAM: {fmt_size(ram['before'])} → {fmt_size(ram['after'])}{gain_text}",
                    f"• Çalışma kümesi küçültülen işlem sayısı: {ram['processes']}",
                    f"{mark(ram['modified'])} Değiştirilmiş bellek listesi boşaltıldı",
                    f"{mark(ram['standby'])} Standby bellek listesi boşaltıldı",
                    f"{mark(ram['cache'])} Sistem dosya önbelleği boşaltıldı",
                    f"• Geçici dosya ve shader önbelleği: {fmt_size(freed_bytes)} ({file_count} dosya) silindi",
                ]
                if not ram["privileged"]:
                    lines += ["", "✖ işaretli adımlar için programı yönetici olarak çalıştır."]
                msg = "\n".join(lines)
            except Exception as e:
                msg = f"Temizlik sırasında hata oluştu:\n{e}"

            def _done():
                self.btn_ram.set_text("🧹 RAM & ÖNBELLEK TEMİZLE")
                self.btn_ram.set_state("normal")
                messagebox.showinfo("Sistem Temizliği", msg)

            self.ui(_done)

        threading.Thread(target=_clean, daemon=True).start()

    def clean_ping(self):
        play_sound("clean")
        self.btn_ping.set_text("⏳ TEMİZLENİYOR...")
        self.btn_ping.set_state("disabled")

        def _work():
            try:
                results = flush_network_caches()
                lines = ["Ağ önbellekleri temizlendi:", ""]
                lines += [f"{'✔' if ok else '✖'} {label}" for label, ok in results]
                if not all(ok for _label, ok in results):
                    lines += ["", "✖ işaretli adımlar yönetici izni gerektirir veya bu sistemde desteklenmiyor."]
                msg = "\n".join(lines)
            except Exception as e:
                msg = f"Ağ önbelleği temizlenemedi: {e}"

            def _done():
                self.btn_ping.set_text("🌐 DNS ÖNBELLEĞİNİ TEMİZLE")
                self.btn_ping.set_state("normal")
                messagebox.showinfo("DNS & Ağ Önbelleği 🌐", msg)
            self.ui(_done)

        threading.Thread(target=_work, daemon=True).start()

    def request_elevated_task(self, task_name):
        """Otomatik başlangıçtaki normal kullanıcı sürecinden gerekli işi UAC ile yükseltir."""
        if is_admin():
            return False
        try:
            if getattr(sys, "frozen", False):
                parameters = subprocess.list2cmdline([f"--admin-task={task_name}"])
            else:
                parameters = subprocess.list2cmdline([os.path.abspath(__file__), f"--admin-task={task_name}"])
            result = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", get_gui_executable(), parameters, APP_DIR, 1
            )
            if result > 32:
                self.exit_app()
                return True
            messagebox.showwarning("Yönetici izni gerekli", "İşlem için yönetici izni verilmedi. FPS Guardian açık bırakıldı.")
        except Exception as exc:
            messagebox.showerror("Yönetici izni gerekli", f"Yükseltilmiş işlem başlatılamadı:\n{exc}")
        return False

    def _create_restore_point_sync(self):
        ps_script = (
            "$ErrorActionPreference='Stop'; "
            "try { Checkpoint-Computer -Description 'FPS Guardian - Before Optimization' "
            "-RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop; "
            "Write-Output 'FPS_GUARDIAN_RESTORE_POINT_OK'; exit 0 } "
            "catch { Write-Error $_; exit 1 }"
        )
        try:
            result = run_hidden(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                timeout=180
            )
            if result.returncode == 0 and "FPS_GUARDIAN_RESTORE_POINT_OK" in (result.stdout or ""):
                return True, "Windows sistem geri yükleme noktası başarıyla oluşturuldu."
            detail = (result.stderr or result.stdout or "Windows geri yükleme noktası oluşturulamadı.").strip()
            return False, detail[-1800:]
        except subprocess.TimeoutExpired:
            return False, "Geri yükleme noktası oluşturma işlemi zaman aşımına uğradı."
        except Exception as exc:
            return False, str(exc)


    def confirm_ultimate_optimization(self):
        play_sound("click")
        popup = tk.Toplevel(self.root)
        popup.title("🚀 Ultimate Optimizasyon")
        sw = popup.winfo_screenwidth()
        sh = popup.winfo_screenheight()
        width = 620
        height = min(740, sh - 90)
        popup.geometry(f"{width}x{height}+{sw // 2 - width // 2}+{max(10, sh // 2 - height // 2 - 20)}")
        popup.minsize(540, 480)
        popup.configure(bg="#181825")
        popup.attributes("-topmost", True)

        tk.Label(
            popup, text="⚡ ULTIMATE SİSTEM OPTİMİZASYONU",
            font=("Segoe UI", 14, "bold"), fg="#f38ba8", bg="#181825"
        ).pack(pady=(14, 4))
        tk.Label(
            popup,
            text=("Chris Titus WinUtil mantığıyla hazırlanmış ayarlar. Önce sistem geri yükleme noktası oluşturulur. "
                  "Kategorileri tek tek seçebilirsin. Kayıt defteri, servis ve görev ayarları GERİ AL ile eski haline döner."),
            font=("Segoe UI", 9), fg="#cdd6f4", bg="#181825", wraplength=570, justify="left"
        ).pack(pady=(0, 8), padx=20)

        btn_frame_popup = tk.Frame(popup, bg="#181825")
        btn_frame_popup.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=12)

        list_outer = tk.Frame(popup, bg="#11111b", bd=1, relief="solid")
        list_outer.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)
        canvas = tk.Canvas(list_outer, bg="#11111b", highlightthickness=0, bd=0)
        scroll = Scrollbar(list_outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg="#11111b")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window_id, width=e.width))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        def _wheel(event):
            canvas.yview_scroll(int(-event.delta / 120), "units")

        canvas.bind("<MouseWheel>", _wheel)
        inner.bind("<MouseWheel>", _wheel)

        group_vars = {}
        for key, label in ULTIMATE_GROUPS:
            var = tk.BooleanVar(value=True)
            group_vars[key] = var
            check = tk.Checkbutton(
                inner, text=label, variable=var, bg="#11111b", fg="#cdd6f4", selectcolor="#313244",
                activebackground="#11111b", activeforeground="#a6e3a1", font=("Segoe UI", 9),
                anchor="w", justify="left", wraplength=520, bd=0, highlightthickness=0, cursor="hand2"
            )
            check.pack(fill=tk.X, padx=10, pady=6, anchor="w")
            check.bind("<MouseWheel>", _wheel)

        def do_opt():
            groups = [key for key, var in group_vars.items() if var.get()]
            if not groups:
                messagebox.showwarning("Uyarı", "En az bir kategori seçmelisin.", parent=popup)
                return
            popup.destroy()
            self.apply_ultimate_optimization(groups)

        def do_undo():
            popup.destroy()
            self.undo_ultimate_optimization()

        btn_yes = AnimatedButton(
            btn_frame_popup, text="✔ SEÇİLENLERİ UYGULA", command=do_opt,
            bg_color="#a6e3a1", hover_color="#94e2d5", click_color="#89dceb", fg_color="#11111b", height=40, font_size=10
        )
        btn_yes.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        btn_undo = AnimatedButton(
            btn_frame_popup, text="↩ GERİ AL", command=do_undo,
            bg_color="#f9e2af", hover_color="#f5e0dc", click_color="#f2cdcd", fg_color="#11111b", height=40, font_size=10
        )
        btn_undo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        btn_no = AnimatedButton(
            btn_frame_popup, text="İPTAL", command=popup.destroy,
            bg_color="#313244", hover_color="#45475a", click_color="#585b70", fg_color="#cdd6f4", height=40, font_size=10
        )
        btn_no.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    def apply_ultimate_optimization(self, groups=None, skip_restore=False):
        if groups is None:
            groups = [key for key, _label in ULTIMATE_GROUPS]
        if not is_admin():
            self.request_elevated_task("ultimate:" + ",".join(groups))
            return

        play_sound("turbo_on")
        prog_popup = tk.Toplevel(self.root)
        prog_popup.title("Optimizasyon Uygulanıyor...")
        prog_popup.geometry("460x150")
        prog_popup.configure(bg="#181825")
        prog_popup.attributes("-topmost", True)
        tk.Label(
            prog_popup, text="⚡ Sistem Optimizasyonu Çalışıyor...",
            font=("Segoe UI", 11, "bold"), fg="#cba6f7", bg="#181825"
        ).pack(pady=(28, 5))
        progress_label = tk.Label(
            prog_popup, text="Önce sistem geri yükleme noktası oluşturuluyor...",
            font=("Segoe UI", 8), fg="#a6adc8", bg="#181825", wraplength=420
        )
        progress_label.pack()

        def progress(message):
            def _set():
                try:
                    if progress_label.winfo_exists():
                        progress_label.config(text=message)
                except Exception:
                    pass
            self.ui(_set)

        def _worker():
            try:
                if skip_restore:
                    restore_ok, restore_message = True, "Kullanıcı geri yükleme noktası olmadan devam etmeyi onayladı."
                else:
                    restore_ok, restore_message = self._create_restore_point_sync()
                if not restore_ok:
                    def restore_failed():
                        if prog_popup.winfo_exists():
                            prog_popup.destroy()
                        proceed = messagebox.askyesno(
                            "Geri yükleme noktası oluşturulamadı",
                            "Windows geri yükleme noktası oluşturulamadı. Sistem Koruması kapalı olabilir "
                            "veya Windows yakın zamanda bir nokta oluşturmuş olabilir.\n\n"
                            + restore_message +
                            "\n\nYedek olmadan devam etmek daha risklidir. Yine de optimizasyonu uygulamak istiyor musun?"
                        )
                        if proceed:
                            self.apply_ultimate_optimization(groups, skip_restore=True)
                    self.ui(restore_failed)
                    return

                report = apply_ultimate(groups, progress)

                def finish():
                    if prog_popup.winfo_exists():
                        prog_popup.destroy()
                    lines = []
                    if not skip_restore:
                        lines.append("Geri yükleme noktası oluşturuldu.")
                    lines.append(
                        f"Uygulanan: {report['reg']} kayıt defteri ayarı, {report['services']} servis, "
                        f"{report['tasks']} zamanlanmış görev, {report['commands']} sistem komutu."
                    )
                    for note in report["notes"]:
                        lines.append("• " + note)
                    failed = report["failed"]
                    if failed:
                        lines.append("")
                        lines.append(f"Uygulanamayan {len(failed)} ayar (Windows sürümüne bağlı olabilir):")
                        lines += [f"• {item}" for item in failed[:8]]
                    lines.append("")
                    lines.append("Değişikliklerin tamamen oturması için bilgisayarını yeniden başlat.")
                    text = "\n".join(lines)
                    if failed:
                        messagebox.showwarning("Optimizasyon kısmen tamamlandı", text)
                    else:
                        messagebox.showinfo("Ultimate Optimizasyon", text)
                self.ui(finish)
            except Exception as exc:
                def show_error(error=exc):
                    if prog_popup.winfo_exists():
                        prog_popup.destroy()
                    messagebox.showerror("Optimizasyon hatası", f"İşlem sırasında hata oluştu:\n{error}")
                self.ui(show_error)

        threading.Thread(target=_worker, daemon=True).start()

    def undo_ultimate_optimization(self, confirm=True):
        if not os.path.exists(ULTIMATE_BACKUP_FILE):
            messagebox.showinfo("Geri Al", "Geri alınacak kayıtlı bir Ultimate optimizasyon bulunamadı.")
            return
        if confirm and not messagebox.askyesno(
            "Ultimate Optimizasyonu Geri Al",
            "Kayıt defteri, servis, görev ve güç ayarları optimizasyondan önceki haline döndürülecek.\n\n"
            "OneDrive ve kaldırılan uygulamalar geri gelmez (uygulamalar Microsoft Store'dan yüklenebilir).\n\nDevam edilsin mi?"
        ):
            return
        if not is_admin():
            self.request_elevated_task("ultimate-undo")
            return
        play_sound("turbo_off")

        def _work():
            try:
                report = undo_ultimate(lambda _msg: None)
                if report is None:
                    text = "Geri alınacak kayıt bulunamadı."
                else:
                    text = (f"Geri alındı: {report['reg']} kayıt defteri ayarı, {report['services']} servis, "
                            f"{report['tasks']} zamanlanmış görev.\n\nDeğişikliklerin oturması için bilgisayarını yeniden başlat.")
            except Exception as exc:
                text = f"Geri alma sırasında hata oluştu:\n{exc}"
            self.ui(lambda: messagebox.showinfo("Geri Al", text))

        threading.Thread(target=_work, daemon=True).start()


    # --- 👁️ MOLA SAYACI (AYARLANABİLİR) ---
    def eye_idle_text(self):
        minutes = self.eye_work_min
        if minutes % 60 == 0:
            label = f"{minutes // 60} SAAT"
        elif minutes > 60:
            label = f"{minutes // 60} SA {minutes % 60} DK"
        else:
            label = f"{minutes} DK"
        return f"👁️ {label} MOLA SAYACINI BAŞLAT"

    def begin_eye_countdown(self, seconds):
        if self.eye_after_id:
            try:
                self.root.after_cancel(self.eye_after_id)
            except Exception:
                pass
            self.eye_after_id = None
        self.eye_seconds_left = int(seconds)
        self.eye_end_time = time.monotonic() + seconds
        self.eye_timer_state = "running"
        play_sound("click")
        self.update_eye_timer()

    def stop_eye_timer(self, event=None):
        if self.eye_after_id:
            try:
                self.root.after_cancel(self.eye_after_id)
            except Exception:
                pass
            self.eye_after_id = None
        self.eye_timer_state = "stopped"
        self.eye_seconds_left = self.eye_work_min * 60
        self.btn_eye_timer.set_text(self.eye_idle_text())

    def start_eye_rest_timer(self):
        if self.eye_timer_state == "stopped":
            self.begin_eye_countdown(self.eye_work_min * 60)
            return

        if self.eye_timer_state == "running":
            self.eye_timer_state = "paused"
            if self.eye_after_id:
                self.root.after_cancel(self.eye_after_id)
                self.eye_after_id = None
            self.eye_seconds_left = max(0, int(round(self.eye_end_time - time.monotonic())))
            play_sound("click")
            self.btn_eye_timer.set_text(f"⏸️ DURAKLATILDI ({fmt_clock(self.eye_seconds_left)})")
            return

        if self.eye_timer_state == "paused":
            self.eye_timer_state = "running"
            self.eye_end_time = time.monotonic() + self.eye_seconds_left
            play_sound("click")
            self.update_eye_timer()

    def update_eye_timer(self):
        if self.eye_timer_state != "running":
            return

        remaining = int(round(self.eye_end_time - time.monotonic()))
        if remaining > 0:
            self.eye_seconds_left = remaining
            self.btn_eye_timer.set_text(f"👁️ MOLA SAYACI ÇALIŞIYOR ({fmt_clock(remaining)})")
            self.eye_after_id = self.root.after(500, self.update_eye_timer)
        else:
            self.eye_timer_state = "stopped"
            self.eye_after_id = None
            self.eye_seconds_left = self.eye_work_min * 60
            self.btn_eye_timer.set_text(self.eye_idle_text())
            self.show_eye_rest_popup()

    def show_eye_rest_popup(self):
        if self.eye_break_popup is not None:
            try:
                self.eye_break_popup.destroy()
            except Exception:
                pass
            self.eye_break_popup = None

        play_sound("turbo_on")
        popup = tk.Toplevel(self.root)
        self.eye_break_popup = popup
        popup.title("👁️ Göz Dinlendirme Molası!")
        popup.configure(bg="#181825")
        popup.attributes('-topmost', True)
        sw = popup.winfo_screenwidth()
        sh = popup.winfo_screenheight()
        popup.geometry(f"440x260+{sw // 2 - 220}+{sh // 2 - 130}")

        work_text = f"{self.eye_work_min} DAKİKA" if self.eye_work_min < 60 else fmt_clock(self.eye_work_min * 60)
        tk.Label(popup, text=f"👁️ {work_text} DOLDU!", font=("Segoe UI", 13, "bold"), fg="#f9e2af", bg="#181825").pack(pady=(20, 5))
        tk.Label(
            popup, text=f"Lütfen ekranı bırakıp gözlerinizi {self.eye_break_min} dakika dinlendirin.",
            font=("Segoe UI", 9), fg="#cdd6f4", bg="#181825"
        ).pack()

        break_seconds = self.eye_break_min * 60
        end_time = time.monotonic() + break_seconds
        lbl_rest_counter = tk.Label(
            popup, text=f"Kalan Mola Süresi: {fmt_clock(break_seconds)}",
            font=("Segoe UI", 12, "bold"), fg="#a6e3a1", bg="#181825"
        )
        lbl_rest_counter.pack(pady=14)

        finished = [False]

        def finish():
            if finished[0]:
                return
            finished[0] = True
            try:
                popup.destroy()
            except Exception:
                pass
            self.eye_break_popup = None
            if self.eye_auto_repeat and self.is_running and self.eye_timer_state == "stopped":
                self.begin_eye_countdown(self.eye_work_min * 60)

        def tick():
            if finished[0]:
                return
            try:
                if not popup.winfo_exists():
                    return
            except Exception:
                return
            left = int(round(end_time - time.monotonic()))
            if left <= 0:
                play_sound("turbo_on")
                finish()
                return
            lbl_rest_counter.configure(text=f"Kalan Mola Süresi: {fmt_clock(left)}")
            popup.after(500, tick)

        popup.protocol("WM_DELETE_WINDOW", finish)
        btn_end = AnimatedButton(
            popup, text="✔ MOLAYI BİTİR", command=finish,
            bg_color="#a6e3a1", hover_color="#94e2d5", click_color="#89dceb", fg_color="#11111b", height=38, font_size=10
        )
        btn_end.pack(fill=tk.X, padx=30, pady=(4, 10))
        tick()

    def open_eye_settings(self):
        play_sound("click")
        win = tk.Toplevel(self.root)
        win.title("⚙️ Mola Sayacı Ayarları")
        win.configure(bg="#181825")
        win.attributes('-topmost', True)
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        win.geometry(f"460x520+{sw // 2 - 230}+{max(10, sh // 2 - 260)}")

        tk.Label(win, text="👁️ MOLA SAYACI AYARLARI", font=("Segoe UI", 13, "bold"), fg="#89dceb", bg="#181825").pack(pady=(16, 4))

        work_var = tk.StringVar(value=str(self.eye_work_min))
        break_var = tk.StringVar(value=str(self.eye_break_min))
        auto_var = tk.BooleanVar(value=self.eye_auto_repeat)

        def spin_block(title, var, low, high, presets):
            tk.Label(win, text=title, font=("Segoe UI", 10, "bold"), fg="#cdd6f4", bg="#181825").pack(anchor="w", padx=26, pady=(14, 4))
            row = tk.Frame(win, bg="#181825")
            row.pack(fill=tk.X, padx=26)
            tk.Spinbox(
                row, from_=low, to=high, textvariable=var, width=6, justify="center",
                font=("Segoe UI", 13, "bold"), bg="#11111b", fg="#cdd6f4", insertbackground="#cdd6f4",
                buttonbackground="#313244", relief="flat", bd=4
            ).pack(side=tk.LEFT)
            tk.Label(row, text="dakika", font=("Segoe UI", 10), fg="#a6adc8", bg="#181825").pack(side=tk.LEFT, padx=8)
            preset_row = tk.Frame(win, bg="#181825")
            preset_row.pack(fill=tk.X, padx=26, pady=(6, 0))
            for minutes in presets:
                tk.Button(
                    preset_row, text=str(minutes), command=lambda m=minutes: var.set(str(m)),
                    bg="#313244", fg="#cdd6f4", activebackground="#45475a", activeforeground="#ffffff",
                    relief="flat", bd=0, padx=11, pady=4, font=("Segoe UI", 9, "bold"), cursor="hand2"
                ).pack(side=tk.LEFT, padx=(0, 6))

        spin_block("Çalışma süresi (mola sayacının süresi)", work_var, 1, 720, (15, 20, 30, 45, 60, 90, 120))
        spin_block("Mola süresi", break_var, 1, 120, (1, 3, 5, 10, 15, 20))

        tk.Checkbutton(
            win, text="Mola bitince sayacı otomatik yeniden başlat", variable=auto_var,
            bg="#181825", fg="#cdd6f4", selectcolor="#313244", activebackground="#181825",
            activeforeground="#a6e3a1", font=("Segoe UI", 10), bd=0, highlightthickness=0, cursor="hand2"
        ).pack(anchor="w", padx=22, pady=(18, 4))
        tk.Label(
            win,
            text="Sayaç butonu: tıkla = başlat / duraklat / devam et. Sağ tık = durdur ve sıfırla.\nÇalışan sayaç yeni süreyle baştan başlar.",
            font=("Segoe UI", 8), fg="#7f849c", bg="#181825", justify="left"
        ).pack(anchor="w", padx=26, pady=(4, 0))

        def save():
            work = clamp_int(work_var.get(), 1, 720, None)
            brk = clamp_int(break_var.get(), 1, 120, None)
            if work is None or brk is None:
                messagebox.showwarning("Uyarı", "Süreler tam sayı (dakika) olmalıdır.", parent=win)
                return
            self.eye_work_min = work
            self.eye_break_min = brk
            self.eye_auto_repeat = bool(auto_var.get())
            self.save_settings()
            if self.eye_timer_state == "stopped":
                self.eye_seconds_left = self.eye_work_min * 60
                self.btn_eye_timer.set_text(self.eye_idle_text())
            else:
                self.begin_eye_countdown(self.eye_work_min * 60)
            win.destroy()

        def reset():
            self.stop_eye_timer()
            win.destroy()

        btns = tk.Frame(win, bg="#181825")
        btns.pack(side=tk.BOTTOM, fill=tk.X, padx=22, pady=16)
        AnimatedButton(
            btns, text="💾 KAYDET", command=save, bg_color="#a6e3a1", hover_color="#94e2d5",
            click_color="#89dceb", fg_color="#11111b", height=38, font_size=10
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        AnimatedButton(
            btns, text="⏹ SIFIRLA", command=reset, bg_color="#f9e2af", hover_color="#f5e0dc",
            click_color="#f2cdcd", fg_color="#11111b", height=38, font_size=10
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        AnimatedButton(
            btns, text="İPTAL", command=win.destroy, bg_color="#313244", hover_color="#45475a",
            click_color="#585b70", fg_color="#cdd6f4", height=38, font_size=10
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    def build_ui(self):
        self.root.configure(bg="#11111b")

        self.rgb_bar = NeonRGBBar(self.root, height=4)
        self.rgb_bar.pack(fill=tk.X)

        self.header_frame = tk.Frame(self.root, bg="#181825", pady=10)
        self.header_frame.pack(fill=tk.X)
        self.lbl_title = tk.Label(
            self.header_frame, text="🛡️ FPS Guardian", font=("Segoe UI", 19, "bold"),
            fg="#cba6f7", bg="#181825"
        )
        self.lbl_title.pack()
        self.lbl_subtitle = tk.Label(
            self.header_frame, text=f"Sistem Performans Yükseltici (v{CURRENT_VERSION})",
            font=("Segoe UI", 9, "bold"), fg="#a6adc8", bg="#181825"
        )
        self.lbl_subtitle.pack(pady=(2, 0))

        self.matrix_canvas = CyberpunkMatrixCanvas(self.root, height=48)
        self.matrix_canvas.pack(fill=tk.X, padx=24, pady=(8, 2))

        self.stats_frame = tk.Frame(self.root, bg="#11111b")
        self.stats_frame.pack(fill=tk.X, padx=22, pady=(6, 8))
        for column in range(3):
            self.stats_frame.grid_columnconfigure(column, weight=1, uniform="metrics")

        def metric_card(row, column, title, initial, detail, with_bar=False):
            card = tk.Frame(self.stats_frame, bg="#1e1e2e", highlightbackground="#313244", highlightthickness=1)
            card.grid(row=row, column=column, sticky="nsew", padx=5, pady=5, ipadx=5, ipady=5)
            tk.Label(card, text=title, font=("Segoe UI", 8, "bold"), fg="#a6adc8", bg="#1e1e2e").pack(anchor="w", padx=11, pady=(7, 1))
            value_label = tk.Label(card, text=initial, font=("Segoe UI", 17, "bold"), fg="#cdd6f4", bg="#1e1e2e")
            value_label.pack(anchor="w", padx=11)
            detail_label = tk.Label(card, text=detail, font=("Segoe UI", 8), fg="#7f849c", bg="#1e1e2e", anchor="w")
            detail_label.pack(anchor="w", padx=11, pady=(1, 5))
            bar = None
            if with_bar:
                bar = DynamicProgressBar(card, height=7)
                bar.pack(fill=tk.X, padx=11, pady=(0, 8))
            return value_label, detail_label, bar

        self.lbl_cpu, self.detail_cpu, self.progress_cpu = metric_card(0, 0, "CPU KULLANIMI", "0%", "İşlemci yükü", True)
        self.lbl_ram, self.detail_ram, self.progress_ram = metric_card(0, 1, "RAM KULLANIMI", "0%", "0.0 / 0.0 GB", True)
        self.lbl_gpu, self.detail_gpu, self.progress_gpu = metric_card(0, 2, "GPU KULLANIMI", "—", "Sensör aranıyor", True)
        self.lbl_cpu_temp, self.detail_cpu_temp, _ = metric_card(1, 0, "CPU SICAKLIĞI", "— °C", "Sensör aranıyor")
        self.lbl_gpu_temp, self.detail_gpu_temp, _ = metric_card(1, 1, "GPU SICAKLIĞI", "— °C", "Sensör aranıyor")
        self.lbl_vram, self.detail_vram, self.progress_vram = metric_card(1, 2, "GPU BELLEĞİ (VRAM)", "—", "Sensör aranıyor", True)

        self.btn_frame = tk.Frame(self.root, bg="#11111b")
        self.btn_frame.pack(fill=tk.BOTH, expand=True, padx=24, pady=(2, 4))

        self.btn_turbo = AnimatedButton(
            self.btn_frame, text="⚡ GAME TURBO: BAŞLAT", command=self.toggle_game_turbo,
            bg_color="#313244", hover_color="#45475a", click_color="#585b70", fg_color="#cdd6f4", height=44, font_size=11
        )
        self.btn_turbo.pack(fill=tk.X, pady=(2, 5))

        self.tools_frame = tk.Frame(self.btn_frame, bg="#11111b")
        self.tools_frame.pack(fill=tk.X, pady=3)
        self.btn_ram = AnimatedButton(
            self.tools_frame, text="🧹 RAM & ÖNBELLEK TEMİZLE", command=self.trigger_ram_clean,
            bg_color="#89b4fa", hover_color="#b4befe", click_color="#74c7ec", fg_color="#11111b", height=36, font_size=9
        )
        self.btn_ram.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_ping = AnimatedButton(
            self.tools_frame, text="🌐 DNS ÖNBELLEĞİNİ TEMİZLE", command=self.clean_ping,
            bg_color="#a6e3a1", hover_color="#94e2d5", click_color="#89dceb", fg_color="#11111b", height=36, font_size=9
        )
        self.btn_ping.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        self.tools_frame2 = tk.Frame(self.btn_frame, bg="#11111b")
        self.tools_frame2.pack(fill=tk.X, pady=3)
        self.btn_afterburner = AnimatedButton(
            self.tools_frame2, text="📊 MSI AFTERBURNER AÇ", command=self.launch_msi_afterburner,
            bg_color="#f9e2af", hover_color="#f5e0dc", click_color="#f2cdcd", fg_color="#11111b", height=36, font_size=9
        )
        self.btn_afterburner.pack(fill=tk.X)

        self.tools_frame3 = tk.Frame(self.btn_frame, bg="#11111b")
        self.tools_frame3.pack(fill=tk.X, pady=3)
        self.btn_sound = AnimatedButton(
            self.tools_frame3, text=("🔊 SESLER: AÇIK" if GLOBAL_SOUND_ENABLED else "🔇 SESLER: KAPALI"), command=self.toggle_sound,
            bg_color="#cba6f7", hover_color="#b4befe", click_color="#f5c2e7", fg_color="#11111b", height=34, font_size=9
        )
        self.btn_sound.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_eye_settings = AnimatedButton(
            self.tools_frame3, text="⚙️", command=self.open_eye_settings,
            bg_color="#89b4fa", hover_color="#b4befe", click_color="#74c7ec", fg_color="#11111b",
            height=34, font_size=10, width=48
        )
        self.btn_eye_settings.pack(side=tk.RIGHT, padx=(4, 0))
        self.btn_eye_timer = AnimatedButton(
            self.tools_frame3, text=self.eye_idle_text(), command=self.start_eye_rest_timer,
            bg_color="#89dceb", hover_color="#94e2d5", click_color="#74c7ec", fg_color="#11111b", height=34, font_size=9
        )
        self.btn_eye_timer.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
        self.btn_eye_timer.bind("<Button-3>", self.stop_eye_timer)

        autostart_active = self.check_autostart_status()
        autostart_text = "🚀 WINDOWS İLE BAŞLAT: AÇIK (TEPSİDE)" if autostart_active else "🚀 WINDOWS İLE BAŞLAT: KAPALI"
        autostart_bg = "#a6e3a1" if autostart_active else "#313244"
        autostart_hover = "#94e2d5" if autostart_active else "#45475a"
        autostart_click = "#89dceb" if autostart_active else "#585b70"
        self.btn_autostart = AnimatedButton(
            self.btn_frame, text=autostart_text, command=self.toggle_autostart,
            bg_color=autostart_bg, hover_color=autostart_hover, click_color=autostart_click,
            fg_color="#11111b" if autostart_active else "#cdd6f4", height=36, font_size=9
        )
        self.btn_autostart.pack(fill=tk.X, pady=3)

        self.btn_ultimate = AnimatedButton(
            self.btn_frame, text="🚀 ULTIMATE SİSTEM OPTİMİZASYONU", command=self.confirm_ultimate_optimization,
            bg_color="#fab387", hover_color="#f5e0dc", click_color="#f2cdcd", fg_color="#11111b", height=42, font_size=10
        )
        self.btn_ultimate.pack(fill=tk.X, pady=(4, 4))

        self.lbl_status = tk.Label(
            self.root, text="DURUM: NORMAL MOD", font=("Segoe UI", 9, "bold"),
            fg="#cba6f7", bg="#11111b"
        )
        self.lbl_status.pack(pady=(3, 0))
        self.lbl_sensor_status = tk.Label(
            self.root, text="👨‍💻 Geliştirici: Yasir Bakır",
            font=("Segoe UI", 7), fg="#6c7086", bg="#11111b"
        )
        self.lbl_sensor_status.pack(pady=(1, 3))

        self.btn_about = AnimatedButton(
            self.root, text="ℹ️ HAKKINDA & SÜRÜM NOTLARI", command=self.show_about_popup,
            bg_color="#1e1e2e", hover_color="#313244", click_color="#45475a", fg_color="#a6adc8", height=28, font_size=8
        )
        self.btn_about.pack(fill=tk.X, padx=24, pady=(0, 8))


if __name__ == "__main__":
    run_as_admin()
    wait_seconds = 10.0 if any(arg.startswith("--admin-task=") for arg in sys.argv) else 0.0
    if not acquire_single_instance(wait_seconds):
        if "--startup" not in sys.argv:
            try:
                ctypes.windll.user32.MessageBoxW(
                    None, "FPS Guardian zaten çalışıyor. Sistem tepsisindeki simgeden açabilirsin.", "FPS Guardian", 0x40
                )
            except Exception:
                pass
        sys.exit(0)
    app = FPSGuardianApp()

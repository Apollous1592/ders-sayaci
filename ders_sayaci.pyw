"""
Ders Sayacı — sadece "çalışma" olarak işaretlediğin pencerelerde süre sayar.
İstersen kamerayla ara ara ekrana bakıp bakmadığını kontrol eder; telefona
bakıyorsan sayacı durdurur ve uyarır.

Windows 10/11, Python 3.8+  ·  kamera için: pip install opencv-python
Veriler: %APPDATA%\\DersSayaci\\veri.json  (kamera görüntüsü hiçbir yere kaydedilmez)

Kısayollar (hangi penceredeysen orada bas):
  Ctrl+Alt+F8  : bu sayfayı / sekmeyi çalışma listesine ekle-çıkar
  Ctrl+Alt+F9  : bu uygulamanın tamamını ekle-çıkar
  Ctrl+Alt+F10 : mola ver / devam et
"""
import ctypes
import ctypes.wintypes as wt
import datetime as dt
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import statistics
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import cv2
    import numpy as np
except Exception:
    cv2 = None

MY_PID = os.getpid()
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
MODEL = os.path.join(BASE_DIR, "face_detection_yunet_2023mar.onnx")
OBJ_MODEL = os.path.join(BASE_DIR, "object_detection_nanodet_2022nov.onnx")
ICON = os.path.join(BASE_DIR, "ders_sayaci.ico")
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DersSayaci")
DATA_FILE = os.path.join(APP_DIR, "veri.json")
DEFAULT = {"rules": [], "idle_min": 3, "goal_h": 4, "days": {},
           "cam_on": False, "cam_every": 3, "cam_secs": 20, "cam_tol": 3, "cam_idx": 0, "cam_base": None,
           "cam_mode": "telefon", "phone_on": False, "phone_mode": "adb", "phone_port": 8765}
CHK = {True: "☑", False: "☐"}
GUNLER = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]

C_ON, C_OFF, C_IDLE, C_PAUSE, C_PHONE = "#1e9e4a", "#7f8c8d", "#d68910", "#34495e", "#c0392b"


# ----------------------------------------------------------------- yardımcılar
def fmt(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def fmt_short(sec):
    sec = int(sec)
    return f"{sec // 3600}s {sec % 3600 // 60:02d}dk"


def day_key(d=None):
    return (d or dt.date.today()).isoformat()


def clean_title(title):
    """'(3) Ders 5 - Anten - YouTube - Opera' -> 'Ders 5 - Anten - YouTube'"""
    t = title.strip()
    t = re.sub(r"^\(\d+\)\s*", "", t)
    t = re.sub(r"^[●•*]\s*", "", t)
    parts = re.split(r"\s[-—–]\s", t)
    if len(parts) > 1:
        t = t[: t.rfind(parts[-1])].rstrip(" -—–")
    return t.strip()


def rule_name(r):
    return f"{r['exe']} · {r['kw']}" if r["kw"] else f"{r['exe']} (tümü)"


def match_rule(rules, exe, title):
    tl = title.lower()
    app_rule = None
    for r in rules:
        if r["exe"] not in (exe, "*"):
            continue
        if r["kw"]:
            if r["kw"].lower() in tl:
                return r
        elif app_rule is None:
            app_rule = r
    return app_rule


def load_data():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        d = {}
    except Exception:
        try:
            os.replace(DATA_FILE, DATA_FILE + ".bozuk")
        except OSError:
            pass
        d = {}
    for k, v in DEFAULT.items():
        d.setdefault(k, json.loads(json.dumps(v)))
    return d


def save_data(d):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA_FILE)


def beep(ok=True):
    try:
        import winsound
        winsound.MessageBeep(0x40 if ok else 0x10)
    except Exception:
        pass


# ----------------------------------------------------------------- kamera
class FaceMeter:
    """YuNet yüz bulucu: 5 nokta (gözler, burun, ağız köşeleri) -> kafa açısı.
    pitch = burnun göz-ağız arasındaki dikey konumu (aşağı bakınca büyür)
    yaw   = burnun gözlerin ortasına göre yatay kayması (yana dönünce büyür)"""

    def __init__(self):
        self.det = None

    def measure(self, frame):
        h, w = frame.shape[:2]
        if self.det is None:
            self.det = cv2.FaceDetectorYN.create(MODEL, "", (w, h), 0.6)
        self.det.setInputSize((w, h))
        _, faces = self.det.detect(frame)
        if faces is None or len(faces) == 0:
            return None
        r = max(faces, key=lambda f: f[2] * f[3])
        eye_y = (r[5] + r[7]) / 2
        mouth_y = (r[11] + r[13]) / 2
        eye_d = abs(r[6] - r[4]) or 1.0
        if mouth_y - eye_y < 2:
            return None
        pitch = (r[9] - eye_y) / (mouth_y - eye_y)
        yaw = (r[8] - (r[4] + r[6]) / 2) / eye_d
        return float(pitch), float(yaw), r


COCO_PERSON, COCO_PHONE = 0, 67
PHONE_THR = 0.45   # telefon sayılması için en düşük güven


class ObjDet:
    """NanoDet-Plus (OpenCV Zoo, COCO 80 sınıf). Sadece 'kişi' ve 'cep telefonu' kullanılıyor."""
    SIZE = 416

    def __init__(self, path, thr=0.3):
        self.net = cv2.dnn.readNet(path)
        self.thr = thr
        self.mean = np.array([103.53, 116.28, 123.675], np.float32).reshape(1, 1, 3)
        self.std = np.array([57.375, 57.12, 58.395], np.float32).reshape(1, 1, 3)
        self.anchors = []
        for s in (8, 16, 32):
            n = self.SIZE // s
            xv, yv = np.meshgrid(np.arange(n) * s, np.arange(n) * s)
            self.anchors.append(np.column_stack((xv.ravel() + 0.5 * (s - 1), yv.ravel() + 0.5 * (s - 1))))

    def detect(self, frame):
        """[(sınıf, güven, [x1, y1, x2, y2]), ...]"""
        h, w = frame.shape[:2]
        r = self.SIZE / max(h, w)
        img = np.zeros((self.SIZE, self.SIZE, 3), np.uint8)
        img[:int(h * r), :int(w * r)] = cv2.resize(frame, (int(w * r), int(h * r)))
        self.net.setInput(cv2.dnn.blobFromImage((img.astype(np.float32) - self.mean) / self.std))
        outs = self.net.forward(self.net.getUnconnectedOutLayersNames())
        cls_o = sorted([o for o in outs if o.shape[-1] == 80], key=lambda o: -o.shape[1])
        reg_o = sorted([o for o in outs if o.shape[-1] == 32], key=lambda o: -o.shape[1])
        boxes, scores = [], []
        for s, cls, reg, anc in zip((8, 16, 32), cls_o, reg_o, self.anchors):
            reg = reg.reshape(-1, 8)
            e = np.exp(reg - reg.max(axis=1, keepdims=True))
            d = ((e / e.sum(axis=1, keepdims=True)) @ np.arange(8)).reshape(-1, 4) * s
            boxes.append(np.column_stack([anc[:, 0] - d[:, 0], anc[:, 1] - d[:, 1],
                                          anc[:, 0] + d[:, 2], anc[:, 1] + d[:, 3]]))
            scores.append(cls.reshape(-1, 80))
        boxes, scores = np.concatenate(boxes) / r, np.concatenate(scores)
        cid, conf = scores.argmax(1), scores.max(1)
        keep = (conf >= self.thr) & ((cid == COCO_PERSON) | (cid == COCO_PHONE))
        boxes, cid, conf = boxes[keep], cid[keep], conf[keep]
        if not len(conf):
            return []
        wh = boxes.copy()
        wh[:, 2:] -= wh[:, :2]
        idx = cv2.dnn.NMSBoxes(wh.tolist(), conf.tolist(), self.thr, 0.6)
        return [(int(cid[i]), float(conf[i]), boxes[i]) for i in np.array(idx).ravel()]


def is_looking(m, base, tol):
    """Kafa ekrana dönük mü? tol: 1 (sıkı) .. 5 (gevşek)"""
    if m is None:
        return False
    p, y, _ = m
    p0, y0 = base if base else (0.55, 0.0)
    return (p - p0) <= 0.04 + 0.03 * tol and abs(y - y0) <= 0.12 + 0.06 * tol


class Judge:
    """Bir kareye bakıp karar verir: (iyi_mi, neden, yüz_ölçümü, nesneler)

    mod 'telefon' (varsayılan): sadece görüntüde telefon varsa ya da masada kimse yoksa kötü.
        Defter/kâğıda eğilmek sorun değil.
    mod 'aci': ek olarak kafa kalibrasyondan fazla aşağı/yana dönükse de kötü."""

    def __init__(self, base, tol, mode):
        self.base, self.tol, self.mode = base, tol, mode
        self.fm = FaceMeter()
        self.od = ObjDet(OBJ_MODEL) if os.path.exists(OBJ_MODEL) else None
        if self.od is None:
            self.mode = "aci"

    def __call__(self, frame):
        m = self.fm.measure(frame)
        objs = self.od.detect(frame) if self.od else []
        if any(c == COCO_PHONE and s >= PHONE_THR for c, s, _ in objs):
            return False, "telefon", m, objs
        if m is None and not any(c == COCO_PERSON for c, _, _ in objs):
            return False, "yok", m, objs
        if self.mode == "aci" and not is_looking(m, self.base, self.tol):
            return False, "bakmiyor", m, objs
        return True, "tamam", m, objs


def open_cam(idx):
    cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(idx)
    if not cap.isOpened():
        cap.release()
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    for _ in range(6):   # pozlama otursun
        cap.read()
    return cap


CAM_ERR = "Kamera açılamadı (başka bir program kullanıyor olabilir ya da kamera numarası yanlış)"


def cam_check(q, idx, rule, secs):
    cap = open_cam(idx)
    if cap is None:
        q.put(("cam", "err", CAM_ERR))
        return
    ok, total, why = 0, 0, {}
    end = time.monotonic() + secs
    try:
        judge = Judge(*rule)
        while time.monotonic() < end:
            ret, frame = cap.read()
            if ret:
                total += 1
                good, reason, _, _ = judge(frame)
                ok += good
                if not good:
                    why[reason] = why.get(reason, 0) + 1
            time.sleep(0.25)
    except Exception as e:
        q.put(("cam", "err", f"Kamera hatası: {e}"))
        return
    finally:
        cap.release()
    q.put(("cam", "check", (ok, total, why)))


def cam_watch(q, idx, rule, stop, max_secs=600):
    """Dikkat dağılınca: geri dönene kadar sürekli bakar (en fazla 10 dk)."""
    cap = open_cam(idx)
    if cap is None:
        q.put(("cam", "err", CAM_ERR))
        return
    streak = 0
    end = time.monotonic() + max_secs
    try:
        judge = Judge(*rule)
        while not stop.is_set():
            if time.monotonic() > end:
                q.put(("cam", "watch_timeout", None))
                return
            ret, frame = cap.read()
            if ret:
                streak = streak + 1 if judge(frame)[0] else 0
                if streak >= 3:
                    q.put(("cam", "back", None))
                    return
            time.sleep(0.4)
        q.put(("cam", "stopped", None))
    except Exception as e:
        q.put(("cam", "err", f"Kamera hatası: {e}"))
    finally:
        cap.release()


def cam_calib(q, idx, secs=5):
    cap = open_cam(idx)
    if cap is None:
        q.put(("cam", "err", CAM_ERR))
        return
    fm, ps, ys = FaceMeter(), [], []
    end = time.monotonic() + secs
    try:
        while time.monotonic() < end:
            ret, frame = cap.read()
            if ret:
                m = fm.measure(frame)
                if m:
                    ps.append(m[0])
                    ys.append(m[1])
            time.sleep(0.15)
    finally:
        cap.release()
    if len(ps) < 5:
        q.put(("cam", "err", "Yüzün bulunamadı — ışığı aç, kameranın açısını kontrol et, tekrar dene"))
    else:
        q.put(("cam", "calib", (statistics.median(ps), statistics.median(ys))))


REASON_TXT = {"tamam": "TAMAM, SAYIYOR", "telefon": "TELEFON GORULDU", "yok": "MASADA KIMSE YOK",
              "bakmiyor": "EKRANA BAKMIYOR"}


def cam_test(q, idx, rule, secs=40):
    cap = open_cam(idx)
    if cap is None:
        q.put(("cam", "err", CAM_ERR))
        return
    win = "Kamera testi  (kapatmak icin Q)"
    end = time.monotonic() + secs
    try:
        judge = Judge(*rule)
        while time.monotonic() < end:
            ret, frame = cap.read()
            if not ret:
                continue
            good, reason, m, objs = judge(frame)
            col = (60, 180, 60) if good else (40, 40, 200)
            for c, s, b in objs:
                x1, y1, x2, y2 = [int(v) for v in b]
                if c == COCO_PHONE:
                    pc = (40, 40, 220) if s >= PHONE_THR else (0, 165, 255)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), pc, 3)
                    cv2.putText(frame, f"telefon {s:.2f}", (x1, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, pc, 2)
            if m:
                for i in range(4, 14, 2):
                    cv2.circle(frame, (int(m[2][i]), int(m[2][i + 1])), 3, col, -1)
                cv2.putText(frame, f"asagi={m[0]:.2f}  yana={m[1]:+.2f}", (10, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
            cv2.putText(frame, REASON_TXT[reason], (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 2)
            cv2.putText(frame, "mod: " + ("sadece telefon" if judge.mode == "telefon" else "kafa acisi + telefon"),
                        (10, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 220, 220), 1)
            cv2.imshow(win, frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q"), 27):
                break
            try:
                if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except Exception:
                break
    except Exception as e:
        q.put(("cam", "err", f"Test hatası: {e}"))
    finally:
        cap.release()
        try:
            cv2.destroyWindow(win)
            cv2.waitKey(1)
        except Exception:
            pass
    q.put(("cam", "test_done", None))


# ----------------------------------------------------------------- telefon sinyali
def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # paket gönderilmez, sadece yerel IP'yi öğrenir
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


PHONE_PATHS = {"/acik": True, "/on": True, "/kapali": False, "/off": False}


def phone_server(q, port):
    """Telefondaki otomasyon uygulaması (MacroDroid vb.) ekran açılınca /acik,
    kapanınca /kapali adresine istek atar."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state = PHONE_PATHS.get(self.path.split("?")[0].rstrip("/").lower())
            self.send_response(200 if state is not None else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(("ok" if state is not None else "bilinmeyen adres: /acik veya /kapali").encode("utf-8"))
            if state is not None:
                q.put(("phone", state, "http"))

        do_POST = do_GET

        def log_message(self, *args):
            pass

    try:
        srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    except OSError as e:
        q.put(("phone_err", f"Telefon bağlantısı başlatılamadı (port {port} dolu olabilir): {e}"))
        return
    srv.daemon_threads = True
    srv.serve_forever()


ADB_CMD = ("dumpsys power | grep -E 'mWakefulness=|Display Power: state='; "
           "dumpsys window | grep -iE 'keyguardshowing|dreaminglockscreen|showinglockscreen'")


def find_adb():
    for p in (os.path.join(BASE_DIR, "platform-tools", "adb.exe"), shutil.which("adb")):
        if p and os.path.exists(p):
            return p
    return None


def parse_phone_state(out):
    """dumpsys çıktısından (ekran_açık, kilitli)"""
    m = re.search(r"mWakefulness=(\w+)", out)
    if m:
        screen = m.group(1).lower() == "awake"
    else:
        m = re.search(r"Display Power: state=(\w+)", out)
        screen = bool(m) and m.group(1).upper() == "ON"
    locked = bool(re.search(r"(KeyguardShowing|DreamingLockscreen|ShowingLockscreen)=true", out, re.I))
    return screen, locked


def adb_poller(q, stop, interval=2.0):
    """Kabloyla (ya da kablosuz hata ayıklamayla) bağlı Android telefona 2 sn'de bir sorar:
    ekran açık ve kilit açık mı? -> telefon kullanımda."""
    adb = find_adb()
    if not adb:
        q.put(("phone_stat", "adb bulunamadı — KUR.bat'ı tekrar çalıştır"))
        return
    kw = dict(capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
              creationflags=0x08000000 if sys.platform == "win32" else 0)   # konsol penceresi açma
    in_use, last_stat = None, None
    while not stop.is_set():
        try:
            out = subprocess.run([adb, "devices"], **kw).stdout
            devs = [ln.split() for ln in out.splitlines()[1:] if ln.strip() and len(ln.split()) >= 2]
            ready = [d[0] for d in devs if d[1] == "device"]
            if ready:
                r = subprocess.run([adb, "-s", ready[0], "shell", ADB_CMD], **kw)
                screen, locked = parse_phone_state(r.stdout)
                now_use = screen and not locked
                stat = "bağlı ✔ — " + ("telefon kullanımda 📱" if now_use else
                                       ("ekran açık ama kilitli" if screen else "ekran kapalı"))
                if now_use != in_use:
                    q.put(("phone", now_use, "adb"))
                    in_use = now_use
            else:
                if any(d[1] == "unauthorized" for d in devs):
                    stat = "Telefonda çıkan ‘USB hata ayıklamaya izin verilsin mi?’ sorusuna ‘İzin ver’ de"
                else:
                    stat = "Telefon görünmüyor — kabloyu tak ve USB hata ayıklamayı aç"
                if in_use:
                    q.put(("phone", False, "adb"))
                in_use = None
        except Exception as e:
            stat = f"adb hatası: {e}"
        if stat != last_stat:
            q.put(("phone_stat", stat))
            last_stat = stat
        stop.wait(interval)


# ----------------------------------------------------------------- Windows API
if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    except OSError:
        dwmapi = None

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]

    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    user32.GetForegroundWindow.restype = wt.HWND
    user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetWindowThreadProcessId.restype = wt.DWORD
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
    user32.GetWindow.restype = wt.HWND
    user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
    user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    user32.GetMessageW.restype = wt.BOOL
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.GetTickCount.restype = wt.DWORD
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    kernel32.CreateMutexW.restype = wt.HANDLE


def window_title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_pid(hwnd):
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_exe(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return "?"
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return "?"
    finally:
        kernel32.CloseHandle(h)


def foreground():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = window_pid(hwnd)
    return pid, process_exe(pid), window_title(hwnd)


def idle_seconds():
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(lii)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    return ((kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


def open_windows():
    out = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x80:
            return True
        if dwmapi:
            cloaked = ctypes.c_int(0)
            dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            if cloaked.value:
                return True
        title = window_title(hwnd)
        if not title or title == "Program Manager":
            return True
        pid = window_pid(hwnd)
        if pid != MY_PID:
            out.append((process_exe(pid), title))
        return True

    proc = WNDENUMPROC(cb)
    user32.EnumWindows(proc, 0)
    return out


def hotkey_worker(q):
    MOD = 0x0001 | 0x0002 | 0x4000  # ALT | CTRL | NOREPEAT
    ok = all([
        user32.RegisterHotKey(None, 1, MOD, 0x77),  # F8
        user32.RegisterHotKey(None, 2, MOD, 0x78),  # F9
        user32.RegisterHotKey(None, 3, MOD, 0x79),  # F10
    ])
    if not ok:
        q.put(("fail", 0))
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            q.put(("hk", int(msg.wParam)))


# ----------------------------------------------------------------- arayüz
class App:
    def __init__(self, root):
        self.root = root
        self.d = load_data()
        self.running = True
        self.counting = False
        self.session = 0.0
        self.last_t = time.monotonic()
        self.last_save = self.last_t
        self.ticks = 0
        self.last_other = None
        self.flash_msg, self.flash_until = "", 0.0
        self.mini = None
        self.win_rows = {}
        self.q = queue.Queue()
        # kamera durumu
        self.cam_busy = None          # None | "check" | "watch" | "calib" | "test"
        self.distracted = False
        self.check_snap = None
        self.watch_stop = threading.Event()
        self.next_check = self.last_t + self.d["cam_every"] * 60
        self.alert = None
        self.cam_status = "Henüz kontrol yapılmadı"
        self.phone_screen = False
        self.phone_since = 0.0
        self.phone_status = "Henüz sinyal gelmedi"
        self.phone_srv = False
        self.adb_stop = None
        self.start_phone_server()
        threading.Thread(target=hotkey_worker, args=(self.q,), daemon=True).start()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.tick()

    # ---------- kurulum
    def _tree(self, parent, cols, height=12, expand=True):
        fr = ttk.Frame(parent)
        fr.pack(fill="both", expand=expand, pady=4)
        tv = ttk.Treeview(fr, columns=[c[0] for c in cols], show="headings", height=height)
        for key, head, width, anchor in cols:
            tv.heading(key, text=head)
            tv.column(key, width=width, anchor=anchor, stretch=(anchor == "w"))
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return tv

    def _spin(self, parent, row, text, var, lo, hi):
        ttk.Label(parent, text=text).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Spinbox(parent, from_=lo, to=hi, width=5, textvariable=var).grid(row=row, column=1, sticky="w", padx=6)

    def _build(self):
        r = self.root
        r.title("Ders Sayacı")
        r.geometry("660x580")
        r.minsize(520, 460)
        if os.path.exists(ICON):
            try:
                r.iconbitmap(default=ICON)
            except tk.TclError:
                pass
        st = ttk.Style()
        try:
            st.theme_use("vista")
        except tk.TclError:
            pass
        st.configure("Treeview", rowheight=24)

        self.nb = ttk.Notebook(r)
        self.nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.on_tab())

        # --- Sayaç
        t1 = ttk.Frame(self.nb, padding=12)
        self.nb.add(t1, text="  Sayaç  ")
        ttk.Label(t1, text="Bugün çalışılan", font=("Segoe UI", 11)).pack()
        self.lbl_time = tk.Label(t1, text="0:00:00", font=("Segoe UI", 44, "bold"))
        self.lbl_time.pack()
        self.lbl_state = tk.Label(t1, text="", font=("Segoe UI", 13, "bold"))
        self.lbl_state.pack(pady=(2, 0))
        self.lbl_win = ttk.Label(t1, text="", foreground="#666", wraplength=600, justify="center")
        self.lbl_win.pack(pady=(2, 10))
        self.pb = ttk.Progressbar(t1, length=440, maximum=100)
        self.pb.pack()
        self.lbl_goal = ttk.Label(t1, text="")
        self.lbl_goal.pack(pady=(2, 6))
        self.lbl_sess = ttk.Label(t1, text="")
        self.lbl_sess.pack()
        bf = ttk.Frame(t1)
        bf.pack(pady=12)
        self.btn_run = ttk.Button(bf, text="⏸  Mola ver", width=24, command=self.toggle_run)
        self.btn_run.grid(row=0, column=0, padx=4, pady=3)
        ttk.Button(bf, text="📌  Mini sayaç", width=24, command=self.toggle_mini).grid(row=0, column=1, padx=4, pady=3)
        ttk.Button(bf, text="+  Son sayfayı ekle/çıkar", width=24,
                   command=lambda: self.add_last(True)).grid(row=1, column=0, padx=4, pady=3)
        ttk.Button(bf, text="+  Son uygulamayı ekle/çıkar", width=24,
                   command=lambda: self.add_last(False)).grid(row=1, column=1, padx=4, pady=3)
        ttk.Label(t1, foreground="#666", justify="center", text=(
            "Hangi penceredeysen orada:\n"
            "Ctrl+Alt+F8 → bu sayfa/sekme   ·   Ctrl+Alt+F9 → bu uygulamanın tamamı   ·   Ctrl+Alt+F10 → mola/devam"
        )).pack(side="bottom")

        # --- Pencereler
        t2 = ttk.Frame(self.nb, padding=8)
        self.nb.add(t2, text="  Açık pencereler  ")
        ttk.Label(t2, foreground="#555", text=(
            "Kutucuğa tıkla →  Sayfa: sadece bu sekme/dosya   ·   Uygulama: programın tamamı\n"
            "Tarayıcıda sadece aktif sekme görünür; diğer sekme için o sekmeye geçip Ctrl+Alt+F8'e bas."
        )).pack(anchor="w")
        self.tv_win = self._tree(t2, [("page", "Sayfa", 60, "center"), ("app", "Uygulama", 80, "center"),
                                      ("exe", "Program", 130, "center"), ("title", "Pencere başlığı", 340, "w")])
        self.tv_win.bind("<Button-1>", self.on_win_click)
        ttk.Button(t2, text="⟳  Yenile", command=self.refresh_windows).pack(anchor="e", pady=(4, 0))

        # --- Kurallar
        t3 = ttk.Frame(self.nb, padding=8)
        self.nb.add(t3, text="  Çalışma listesi  ")
        ttk.Label(t3, foreground="#555", text=(
            "Çift tık: program / anahtar kelimeyi düzenle  (Program '*' = her uygulama, ör. başlıkta 'Anten' geçen her şey)\n"
            "Video sütunu ☑: hiç dokunmasan da sayar (ders videosu izlerken boşta sayılmasın diye)."
        )).pack(anchor="w")
        self.tv_rules = self._tree(t3, [("video", "Video", 60, "center"), ("exe", "Program", 140, "center"),
                                        ("kw", "Başlıkta geçen", 380, "w")])
        self.tv_rules.bind("<Button-1>", self.on_rule_click)
        self.tv_rules.bind("<Double-1>", self.on_rule_dbl)
        bf3 = ttk.Frame(t3)
        bf3.pack(fill="x", pady=(4, 0))
        ttk.Button(bf3, text="+ Elle ekle", command=self.add_manual).pack(side="left")
        ttk.Button(bf3, text="Seçiliyi sil", command=self.delete_rule).pack(side="left", padx=6)
        self.idle_var = tk.IntVar(value=self.d["idle_min"])
        self.goal_var = tk.IntVar(value=self.d["goal_h"])
        ttk.Spinbox(bf3, from_=1, to=16, width=4, textvariable=self.goal_var).pack(side="right")
        ttk.Label(bf3, text="   Günlük hedef (saat):").pack(side="right")
        ttk.Spinbox(bf3, from_=1, to=60, width=4, textvariable=self.idle_var).pack(side="right")
        ttk.Label(bf3, text="Şu kadar dk dokunmazsan dur:").pack(side="right")
        self.idle_var.trace_add("write", lambda *a: self.save_settings())
        self.goal_var.trace_add("write", lambda *a: self.save_settings())

        # --- Kamera
        t5 = ttk.Frame(self.nb, padding=12)
        self.nb.add(t5, text="  Kamera  ")
        self.cam_on_var = tk.BooleanVar(value=self.d["cam_on"])
        ttk.Checkbutton(t5, text="Kamerayla kontrol et — telefona bakıyorsam sayacı durdur ve uyar",
                        variable=self.cam_on_var, command=self.save_cam).pack(anchor="w")
        self.cam_mode_var = tk.StringVar(value=self.d["cam_mode"])
        mf = ttk.Frame(t5)
        mf.pack(anchor="w", pady=(6, 0), padx=(20, 0))
        ttk.Radiobutton(mf, text="Sadece elimde telefon görürse dur (defter/kâğıda eğilmek sorun değil) — önerilen",
                        value="telefon", variable=self.cam_mode_var, command=self.save_cam).pack(anchor="w")
        ttk.Radiobutton(mf, text="Ekrana bakmadığım her an dur (kafa açısı + telefon)",
                        value="aci", variable=self.cam_mode_var, command=self.save_cam).pack(anchor="w")
        if cv2 is None:
            tk.Label(t5, fg=C_PHONE, justify="left", text=(
                "OpenCV kurulu değil, kamera özelliği çalışmaz.\n"
                "Kurulum dosyasını (KUR.bat) çalıştır ya da:  pip install opencv-python")).pack(anchor="w", pady=6)
        elif not os.path.exists(MODEL):
            tk.Label(t5, fg=C_PHONE, text=f"Yüz modeli bulunamadı: {MODEL}").pack(anchor="w", pady=6)
        g = ttk.Frame(t5)
        g.pack(anchor="w", pady=8)
        self.cam_every_var = tk.IntVar(value=self.d["cam_every"])
        self.cam_secs_var = tk.IntVar(value=self.d["cam_secs"])
        self.cam_tol_var = tk.IntVar(value=self.d["cam_tol"])
        self.cam_idx_var = tk.IntVar(value=self.d["cam_idx"])
        self._spin(g, 0, "Kaç dakikada bir kontrol:", self.cam_every_var, 1, 30)
        self._spin(g, 1, "Her kontrolde kaç saniye bak:", self.cam_secs_var, 5, 60)
        self._spin(g, 2, "Tolerans (1 = çok sıkı, 5 = gevşek):", self.cam_tol_var, 1, 5)
        self._spin(g, 3, "Kamera numarası (genelde 0):", self.cam_idx_var, 0, 4)
        for v in (self.cam_every_var, self.cam_secs_var, self.cam_tol_var, self.cam_idx_var):
            v.trace_add("write", lambda *a: self.save_cam())
        cb = ttk.Frame(t5)
        cb.pack(anchor="w", pady=4)
        ttk.Button(cb, text="Kalibre et (2. mod için)", command=self.start_calib).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(cb, text="Canlı test", command=self.start_test).grid(row=0, column=1, padx=6)
        ttk.Button(cb, text="Şimdi kontrol et", command=lambda: self.start_check(manual=True)).grid(row=0, column=2, padx=6)
        self.lbl_calib = ttk.Label(t5, text="")
        self.lbl_calib.pack(anchor="w", pady=(8, 0))
        self.lbl_cam = ttk.Label(t5, text="", font=("Segoe UI", 10, "bold"))
        self.lbl_cam.pack(anchor="w", pady=(2, 10))
        ttk.Label(t5, foreground="#555", justify="left", wraplength=600, text=(
            "Nasıl çalışır: sayaç sayarken her X dakikada bir kamera Y saniye açılır ve görüntüde elinde telefon "
            "olup olmadığına bakar. Telefon görürse ya da masada kimse yoksa o kontrolün süresi geri alınır, sayaç "
            "durur ve uyarı çıkar. Telefonu bırakınca kendiliğinden devam eder. Defter/kâğıda eğilmek sorun değil.\n\n"
            "• ‘Canlı test’ ile dene: telefonu eline al, kırmızı kutuyla ‘telefon’ yazmalı. Turuncu kutu = emin değil.\n"
            "• Telefonu kameranın görmediği yerde (masanın altında) tutarsan göremez. Daha sıkı istersen ikinci modu seç "
            "(önce ‘Kalibre et’) ya da Telefon sekmesinden telefonun kendisini bağla.\n"
            "• Hesap makinesi bazen telefon sanılabilir; testte görürsen söyle.\n"
            "• Görüntü hiçbir yere kaydedilmez ve gönderilmez; sadece o an işlenip atılır. Kameranın ışığı kontrol "
            "sırasında yanar."
        )).pack(anchor="w")

        # --- Telefon
        t6 = ttk.Frame(self.nb, padding=12)
        self.nb.add(t6, text="  Telefon  ")
        self.phone_on_var = tk.BooleanVar(value=self.d["phone_on"])
        ttk.Checkbutton(t6, text="Telefonumun kilidini açınca sayacı durdur (kilitleyince devam etsin)",
                        variable=self.phone_on_var, command=self.save_phone).pack(anchor="w")
        self.phone_mode_var = tk.StringVar(value=self.d["phone_mode"])
        pm = ttk.Frame(t6)
        pm.pack(anchor="w", padx=(20, 0), pady=(6, 0))
        ttk.Radiobutton(pm, text="USB kablosuyla (telefona uygulama kurmaya gerek yok) — önerilen",
                        value="adb", variable=self.phone_mode_var, command=self.save_phone).pack(anchor="w")
        ttk.Radiobutton(pm, text="Wi-Fi üzerinden, MacroDroid uygulamasıyla",
                        value="http", variable=self.phone_mode_var, command=self.save_phone).pack(anchor="w")
        self.lbl_phone = ttk.Label(t6, text="", font=("Segoe UI", 10, "bold"), wraplength=610)
        self.lbl_phone.pack(anchor="w", pady=(8, 6))
        ttk.Label(t6, foreground="#333", justify="left", wraplength=610, text=(
            "USB kurulumu (bir kere yapılır):\n"
            "1) Telefonda: Ayarlar → Telefon hakkında → ‘Yapım numarası’na 7 kez dokun (Samsung'da ‘Yazılım bilgileri’ "
            "altında). ‘Geliştirici oldunuz’ yazar.\n"
            "2) Ayarlar → Geliştirici seçenekleri → ‘USB hata ayıklama’yı aç.\n"
            "3) Kabloyu tak. Telefonda ‘USB hata ayıklamaya izin verilsin mi?’ çıkınca ‘Bu bilgisayara her zaman izin ver’i "
            "işaretleyip ‘İzin ver’ de.\n"
            "Yukarıda ‘bağlı ✔’ görünce hazır. Kablo takılıyken telefonun kilidini açınca sayaç durur."
        )).pack(anchor="w")
        ip, port = local_ip(), self.d["phone_port"]
        ttk.Label(t6, foreground="#555", justify="left", wraplength=610, text=(
            f"\nMacroDroid (Wi-Fi) kurulumu: iki makro yap. ‘Cihaz kilidi açıldı’ → HTTP İsteği (GET) "
            f"http://{ip}:{port}/acik   ·   ‘Ekran kapalı’ → HTTP İsteği (GET) http://{ip}:{port}/kapali\n"
            "Telefon ve bilgisayar aynı Wi-Fi'da olmalı; Windows Güvenlik Duvarı sorarsa ‘Özel ağlar’a izin ver.\n\n"
            "Not: Phone Link telefonun ekran durumunu başka programlara vermediği için bu iki yoldan biri gerekiyor. "
            "Kapanış sinyali 20 dk gelmezse sayaç kendiliğinden devam eder."
        )).pack(anchor="w")

        # --- İstatistik
        t4 = ttk.Frame(self.nb, padding=8)
        self.nb.add(t4, text="  İstatistik  ")
        ttk.Label(t4, text="Bugün — neye ne kadar", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.tv_stats = self._tree(t4, [("name", "Kaynak", 420, "w"), ("time", "Süre", 110, "e")], height=8)
        ttk.Label(t4, text="Son 7 gün", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(8, 0))
        self.lbl_week = tk.Label(t4, font=("Consolas", 11), justify="left", anchor="w")
        self.lbl_week.pack(fill="x")
        self.update_calib_label()

    # ---------- kurallar
    @property
    def rules(self):
        return self.d["rules"]

    def toggle_rule(self, exe, kw):
        for r in self.rules:
            if r["exe"] == exe and r["kw"].lower() == kw.lower():
                self.rules.remove(r)
                added = False
                break
        else:
            self.rules.append({"exe": exe, "kw": kw, "video": False})
            added = True
        self.save()
        self.refresh_rules()
        return added

    def toggle_target(self, exe, title, page):
        kw = clean_title(title) if page else ""
        if page and not kw:
            self.flash("Bu pencerenin başlığı yok, uygulama olarak eklemeyi dene")
            return
        added = self.toggle_rule(exe, kw)
        what = f"“{kw[:60]}”" if kw else f"{exe} (tümü)"
        self.flash(("✚ Eklendi: " if added else "✖ Çıkarıldı: ") + what)
        beep(added)

    def add_last(self, page):
        if not self.last_other:
            self.flash("Önce çalışacağın pencereye bir geç, sonra buraya dön")
            return
        self.toggle_target(*self.last_other, page=page)

    def add_manual(self):
        exe = simpledialog.askstring("Program", "Program adı (ör. sumatrapdf.exe, opera.exe) ya da * (hepsi):",
                                     parent=self.root)
        if not exe:
            return
        kw = simpledialog.askstring("Anahtar kelime", "Başlıkta geçmesi gereken kelime (boş = programın tamamı):",
                                    parent=self.root) or ""
        self.rules.append({"exe": exe.strip().lower(), "kw": kw.strip(), "video": False})
        self.save()
        self.refresh_rules()

    def delete_rule(self):
        for iid in sorted(self.tv_rules.selection(), key=int, reverse=True):
            del self.rules[int(iid)]
        self.save()
        self.refresh_rules()

    def on_rule_click(self, e):
        if self.tv_rules.identify_region(e.x, e.y) != "cell" or self.tv_rules.identify_column(e.x) != "#1":
            return
        iid = self.tv_rules.identify_row(e.y)
        if iid:
            r = self.rules[int(iid)]
            r["video"] = not r.get("video", False)
            self.save()
            self.refresh_rules()

    def on_rule_dbl(self, e):
        col, iid = self.tv_rules.identify_column(e.x), self.tv_rules.identify_row(e.y)
        if not iid or col not in ("#2", "#3"):
            return
        r = self.rules[int(iid)]
        if col == "#2":
            v = simpledialog.askstring("Program", "Program adı (* = hepsi):", initialvalue=r["exe"], parent=self.root)
            if v:
                r["exe"] = v.strip().lower()
        else:
            v = simpledialog.askstring("Anahtar kelime", "Başlıkta geçen (boş = programın tamamı):",
                                       initialvalue=r["kw"], parent=self.root)
            if v is not None:
                r["kw"] = v.strip()
        self.save()
        self.refresh_rules()

    def save_settings(self):
        try:
            self.d["idle_min"] = max(1, int(self.idle_var.get()))
            self.d["goal_h"] = max(1, int(self.goal_var.get()))
        except (tk.TclError, ValueError):
            return
        self.save()

    # ---------- kamera
    def cam_ready(self):
        if cv2 is None:
            self.flash("Kamera için opencv kurulu değil (KUR.bat'ı çalıştır)", 6)
            return False
        if not os.path.exists(MODEL):
            self.flash("Yüz modeli dosyası bulunamadı", 6)
            return False
        if self.cam_busy:
            self.flash("Kamera şu an meşgul, birkaç saniye sonra tekrar dene")
            return False
        return True

    def save_cam(self):
        try:
            self.d["cam_on"] = bool(self.cam_on_var.get())
            self.d["cam_mode"] = self.cam_mode_var.get()
            new_every = min(30, max(1, int(self.cam_every_var.get())))
            if new_every != self.d["cam_every"]:
                self.next_check = time.monotonic() + new_every * 60
            self.d["cam_every"] = new_every
            self.d["cam_secs"] = min(60, max(5, int(self.cam_secs_var.get())))
            self.d["cam_tol"] = min(5, max(1, int(self.cam_tol_var.get())))
            self.d["cam_idx"] = min(4, max(0, int(self.cam_idx_var.get())))
        except (tk.TclError, ValueError):
            return
        if self.d["cam_on"] and self.d["cam_mode"] == "aci" and not self.d["cam_base"]:
            self.flash("İpucu: Kamera sekmesinde önce ‘Kalibre et’e bas", 6)
        self.save()

    def cam_rule(self):
        return (self.d["cam_base"], self.d["cam_tol"], self.d.get("cam_mode", "telefon"))

    def start_phone_server(self):
        """Seçili moda göre telefon dinleyicisini başlatır/durdurur."""
        if self.adb_stop is not None:
            self.adb_stop.set()
            self.adb_stop = None
        if not self.d["phone_on"]:
            return
        if self.d["phone_mode"] == "adb":
            self.adb_stop = threading.Event()
            self.phone_status = "telefon aranıyor…"
            threading.Thread(target=adb_poller, args=(self.q, self.adb_stop), daemon=True).start()
        elif not self.phone_srv:
            self.phone_srv = True
            threading.Thread(target=phone_server, args=(self.q, self.d["phone_port"]), daemon=True).start()
            self.phone_status = "Wi-Fi sinyali bekleniyor"

    def save_phone(self):
        self.d["phone_on"] = bool(self.phone_on_var.get())
        self.d["phone_mode"] = self.phone_mode_var.get()
        if self.phone_screen:
            self.phone_screen = False
            if not self.distracted:
                self.close_alert()
        self.start_phone_server()
        if not self.d["phone_on"]:
            self.phone_status = "kapalı"
        self.save()

    def handle_phone(self, on, src):
        if not self.d["phone_on"] or src != self.d["phone_mode"]:
            return
        if src == "http":
            now = dt.datetime.now().strftime("%H:%M:%S")
            self.phone_status = f"{now} — telefon {'açık 📱' if on else 'kapalı ✔'}"
        if on and not self.phone_screen:
            self.phone_screen = True
            self.phone_since = time.monotonic()
            beep(False)
            if self.running:
                self.show_alert(phone=True)
        elif not on and self.phone_screen:
            self.phone_screen = False
            if not self.distracted:
                self.close_alert()
            self.flash("Telefon kapandı, devam 💪")
            beep(True)

    def update_calib_label(self):
        b = self.d.get("cam_base")
        self.lbl_calib.config(text=(f"Kalibrasyon: tamam (aşağı={b[0]:.2f}, yana={b[1]:+.2f})" if b
                                    else "Kalibrasyon: yapılmadı — varsayılan değerler kullanılıyor"))

    def _run_cam(self, kind, target, *args):
        self.cam_busy = kind
        threading.Thread(target=target, args=(self.q, *args), daemon=True).start()

    def start_calib(self):
        if self.cam_ready():
            self.flash("📷 Kalibrasyon: 5 saniye normal şekilde ekrana bak…", 6)
            self._run_cam("calib", cam_calib, self.d["cam_idx"])

    def start_test(self):
        if self.cam_ready():
            self._run_cam("test", cam_test, self.d["cam_idx"], self.cam_rule())

    def start_check(self, manual=False):
        if not self.cam_ready():
            return
        day = self.d["days"].get(day_key(), {})
        self.check_snap = (day_key(), dict(day), self.session)
        self.next_check = time.monotonic() + self.d["cam_every"] * 60
        if manual:
            self.flash(f"📷 {self.d['cam_secs']} sn kontrol ediliyor…")
        self._run_cam("check", cam_check, self.d["cam_idx"], self.cam_rule(), self.d["cam_secs"])

    def revert_check(self):
        """Dikkat dağınıkken sayılan kontrol süresini geri al."""
        if not self.check_snap:
            return 0.0
        key, before, sess = self.check_snap
        self.check_snap = None
        day = self.d["days"].get(key, {})
        removed = 0.0
        for k in list(day):
            b = before.get(k, 0.0)
            if day[k] > b:
                removed += day[k] - b
                if b:
                    day[k] = b
                else:
                    del day[k]
        self.session = max(0.0, self.session - removed)
        return removed

    def show_alert(self, timeout=False, phone=False):
        if self.alert is None:
            a = tk.Toplevel(self.root)
            a.title("Ders Sayacı")
            a.attributes("-topmost", True)
            a.configure(bg=C_PHONE)
            a.resizable(False, False)
            self.alert_lbl = tk.Label(a, bg=C_PHONE, fg="white", font=("Segoe UI", 14, "bold"), justify="center")
            self.alert_lbl.pack(padx=30, pady=(20, 10))
            ttk.Button(a, text="Buradayım, devam et", command=self.resume_from_phone).pack(pady=(0, 18))
            a.protocol("WM_DELETE_WINDOW", self.resume_from_phone)
            a.update_idletasks()
            a.geometry(f"+{(a.winfo_screenwidth() - a.winfo_width()) // 2}+{a.winfo_screenheight() // 4}")
            self.alert = a
        if phone:
            text = "📱  Telefon açık — sayaç durdu.\nTelefonu kilitleyince kendiliğinden devam eder."
        else:
            first = {"telefon": "📵  Telefonu bırak!\nElinde telefon gördüm, sayaç durdu.",
                     "yok": "🪑  Masada değilsin, sayaç durdu.",
                     }.get(getattr(self, "distract_reason", ""), "👀  Ekrana dön!\nEkrana bakmıyorsun, sayaç durdu.")
            text = first + "\n" + ("Kamera kapandı — dönünce butona bas." if timeout
                                    else "Telefonu bırakıp çalışmaya dönünce kendiliğinden devam eder.")
        self.alert_lbl.config(text=text)
        self.alert.lift()

    def close_alert(self):
        if self.alert is not None:
            self.alert.destroy()
            self.alert = None

    def resume_from_phone(self):
        self.watch_stop.set()
        self.distracted = False
        self.phone_screen = False
        self.close_alert()
        self.next_check = time.monotonic() + self.d["cam_every"] * 60
        self.flash("Devam! 💪")

    def handle_cam(self, kind, val):
        if kind not in ("stopped",):
            self.cam_busy = None
        now = dt.datetime.now().strftime("%H:%M")
        if kind == "err":
            self.cam_status = f"{now} — {val}"
            self.flash(val, 8)
            if self.distracted:
                self.show_alert(timeout=True)
        elif kind == "check":
            ok, total, why = val
            if total == 0:
                self.cam_status = f"{now} — kameradan görüntü alınamadı"
                return
            frac = ok / total
            phone_frac = why.get("telefon", 0) / total
            # telefon karelerin %30'unda görünse yeter (çoğu zaman kadrajın kenarında kalır)
            if frac < 0.5 or phone_frac >= 0.3:
                removed = self.revert_check()
                reason = "telefon" if phone_frac >= 0.3 else max(why, key=why.get)
                self.distract_reason = reason
                what = {"telefon": "telefon görüldü", "yok": "masada değildin",
                        "bakmiyor": "ekrana bakmıyordun"}.get(reason, reason)
                self.cam_status = f"{now} — {what} ✖  ({int(removed)} sn geri alındı)"
                self.distracted = True
                beep(False)
                self.show_alert()
                self.watch_stop = threading.Event()
                self._run_cam("watch", cam_watch, self.d["cam_idx"], self.cam_rule(), self.watch_stop)
            else:
                self.check_snap = None
                self.cam_status = f"{now} — sorun yok ✔ (%{frac * 100:.0f})"
        elif kind == "back":
            self.distracted = False
            self.close_alert()
            self.next_check = time.monotonic() + self.d["cam_every"] * 60
            self.cam_status = f"{now} — geri döndün ✔"
            self.flash("Hoş geldin, sayaç devam ediyor 💪")
            beep(True)
        elif kind == "watch_timeout":
            self.show_alert(timeout=True)
        elif kind == "stopped":
            self.cam_busy = None
        elif kind == "calib":
            self.d["cam_base"] = list(val)
            self.save()
            self.update_calib_label()
            self.flash("Kalibrasyon tamam ✔")
            beep(True)

    # ---------- listeler
    def refresh_windows(self):
        tv = self.tv_win
        tv.delete(*tv.get_children())
        self.win_rows.clear()
        seen = set()
        for exe, title in sorted(open_windows(), key=lambda x: (x[0], x[1].lower())):
            if (exe, title) in seen:
                continue
            seen.add((exe, title))
            tl = title.lower()
            page_on = any(r["exe"] in (exe, "*") and r["kw"] and r["kw"].lower() in tl for r in self.rules)
            app_on = any(r["exe"] == exe and not r["kw"] for r in self.rules)
            iid = tv.insert("", "end", values=(CHK[page_on], CHK[app_on], exe, title))
            self.win_rows[iid] = (exe, title)

    def on_win_click(self, e):
        if self.tv_win.identify_region(e.x, e.y) != "cell":
            return
        col, iid = self.tv_win.identify_column(e.x), self.tv_win.identify_row(e.y)
        if iid not in self.win_rows or col not in ("#1", "#2"):
            return
        exe, title = self.win_rows[iid]
        self.toggle_target(exe, title, page=(col == "#1"))
        self.refresh_windows()

    def refresh_rules(self):
        tv = self.tv_rules
        tv.delete(*tv.get_children())
        for i, r in enumerate(self.rules):
            tv.insert("", "end", iid=str(i),
                      values=(CHK[r.get("video", False)], r["exe"], r["kw"] or "— (uygulamanın tamamı)"))

    def refresh_stats(self):
        day = self.d["days"].get(day_key(), {})
        tv = self.tv_stats
        tv.delete(*tv.get_children())
        for name, s in sorted(day.items(), key=lambda x: -x[1]):
            tv.insert("", "end", values=(name, fmt(s)))
        goal = self.d["goal_h"] * 3600
        lines = []
        for i in range(6, -1, -1):
            d = dt.date.today() - dt.timedelta(days=i)
            tot = sum(self.d["days"].get(day_key(d), {}).values())
            n = min(20, int(round(20 * tot / goal))) if goal else 0
            lines.append(f"{GUNLER[d.weekday()]} {d:%d.%m}  {'█' * n}{'░' * (20 - n)}  {fmt_short(tot)}")
        self.lbl_week.config(text="\n".join(lines))

    def on_tab(self):
        name = self.nb.tab(self.nb.select(), "text").strip()
        if name == "Açık pencereler":
            self.refresh_windows()
        elif name == "Çalışma listesi":
            self.refresh_rules()
        elif name == "İstatistik":
            self.refresh_stats()

    # ---------- mola / mini
    def toggle_run(self):
        self.running = not self.running
        self.btn_run.config(text="⏸  Mola ver" if self.running else "▶  Devam et")
        if not self.running and self.distracted:
            self.resume_from_phone()
            self.running = False
        self.flash("Devam!" if self.running else "Mola — sayaç durdu")

    def toggle_mini(self):
        if self.mini:
            self.mini.destroy()
            self.mini = None
            return
        m = tk.Toplevel(self.root)
        m.overrideredirect(True)
        m.attributes("-topmost", True)
        m.attributes("-alpha", 0.92)
        m.geometry(f"170x46+{self.root.winfo_screenwidth() - 200}+40")
        self.mini_lbl = tk.Label(m, text="", font=("Segoe UI", 18, "bold"), fg="white", bg=C_OFF, cursor="fleur")
        self.mini_lbl.pack(fill="both", expand=True)

        def start(e):
            m._dx, m._dy = e.x, e.y

        def move(e):
            m.geometry(f"+{e.x_root - m._dx}+{e.y_root - m._dy}")

        self.mini_lbl.bind("<ButtonPress-1>", start)
        self.mini_lbl.bind("<B1-Motion>", move)
        self.mini_lbl.bind("<Double-1>", lambda e: self.toggle_mini())
        self.mini_lbl.bind("<Button-3>", lambda e: self.toggle_run())
        self.mini = m

    def flash(self, msg, secs=3.5):
        self.flash_msg, self.flash_until = msg, time.monotonic() + secs

    # ---------- ana döngü
    def process_queue(self):
        while True:
            try:
                item = self.q.get_nowait()
            except queue.Empty:
                return
            if item[0] == "cam":
                self.handle_cam(item[1], item[2])
            elif item[0] == "phone":
                self.handle_phone(item[1], item[2])
            elif item[0] == "phone_stat":
                if self.d["phone_on"] and self.d["phone_mode"] == "adb":
                    self.phone_status = item[1]
            elif item[0] == "phone_err":
                self.phone_status = item[1]
                self.flash(item[1], 8)
            elif item[0] == "fail":
                self.flash("Kısayol tuşları alınamadı (başka bir program kullanıyor olabilir)", 8)
            elif item[1] == 3:
                self.toggle_run()
            else:
                fg = foreground()
                if fg and fg[0] != MY_PID:
                    self.toggle_target(fg[1], fg[2], page=(item[1] == 1))

    def tick(self):
        now = time.monotonic()
        step = min(now - self.last_t, 5.0)
        self.last_t = now
        self.ticks += 1
        self.process_queue()

        fg = foreground()
        if fg and fg[0] != MY_PID:
            self.last_other = (fg[1], fg[2])
        today = day_key()
        self.counting = False
        info = ""
        if not self.running:
            state, color = "⏸  Mola", C_PAUSE
        elif self.phone_screen and self.d["phone_on"]:
            state, color = "📱  Telefon açık — durdu", C_PHONE
            if self.d["phone_mode"] == "http" and now - self.phone_since > 20 * 60:   # 'kapalı' sinyali kaçtıysa
                self.phone_screen = False
                self.close_alert()
        elif self.distracted:
            state, color = {"telefon": "📵  Telefon görüldü — durdu", "yok": "🪑  Masada değilsin — durdu"}.get(
                getattr(self, "distract_reason", ""), "👀  Ekrana bakmıyorsun — durdu"), C_PHONE
        elif fg is None:
            state, color = "⏹  Aktif pencere yok", C_OFF
        elif fg[0] == MY_PID:
            state, color = "⏹  Sayaç penceresi (sayılmıyor)", C_OFF
        else:
            info = f"{fg[1]}  —  {fg[2]}"
            r = match_rule(self.rules, fg[1], fg[2])
            if r is None:
                state, color = "⏹  Çalışma sayfası değil", C_OFF
            elif idle_seconds() > self.d["idle_min"] * 60 and not r.get("video"):
                state, color = f"💤  {self.d['idle_min']} dk'dır dokunmadın — durdu", C_IDLE
            else:
                day = self.d["days"].setdefault(today, {})
                key = rule_name(r)
                day[key] = day.get(key, 0.0) + step
                self.session += step
                self.counting = True
                state, color = "●  Sayıyor", C_ON

        # kamera zamanlayıcısı: sadece sayarken kontrol et
        cam_txt = ""
        if self.d["cam_on"] and cv2 is not None:
            if self.cam_busy == "check":
                cam_txt = "  ·  📷 kontrol ediliyor…"
            elif not self.distracted and not self.cam_busy:
                left = self.next_check - now
                if self.counting and left <= 0:
                    self.start_check()
                    cam_txt = "  ·  📷 kontrol ediliyor…"
                else:
                    cam_txt = f"  ·  📷 sonraki kontrol {max(0, int(left)) // 60}:{max(0, int(left)) % 60:02d}"

        total = sum(self.d["days"].get(today, {}).values())
        goal = self.d["goal_h"] * 3600
        self.lbl_time.config(text=fmt(total), fg=color if self.counting else "#222")
        self.lbl_state.config(text=state, fg=color)
        self.lbl_win.config(text=self.flash_msg if now < self.flash_until else info)
        self.pb["value"] = min(100, 100 * total / goal)
        self.lbl_goal.config(text=f"Hedef {self.d['goal_h']} saat  ·  %{int(100 * total / goal)}"
                                  + ("  🎉" if total >= goal else ""))
        self.lbl_sess.config(text=f"Bu oturum: {fmt(self.session)}{cam_txt}")
        self.lbl_cam.config(text=f"Son kontrol: {self.cam_status}")
        self.lbl_phone.config(text=f"Durum: {self.phone_status}")
        self.root.title(f"{'● ' if self.counting else ''}{fmt(total)} — Ders Sayacı")
        if self.mini:
            self.mini_lbl.config(text=("● " if self.counting else "") + fmt(total), bg=color)

        if self.ticks % 5 == 0 and self.nb.tab(self.nb.select(), "text").strip() == "İstatistik":
            self.refresh_stats()
        if now - self.last_save > 15:
            self.save()
        self.root.after(1000, self.tick)

    def save(self):
        self.last_save = time.monotonic()
        try:
            save_data(self.d)
        except Exception as e:
            self.flash(f"Kaydedilemedi: {e}", 6)

    def on_close(self):
        self.watch_stop.set()
        if self.adb_stop is not None:
            self.adb_stop.set()
        self.save()
        self.root.destroy()


def main():
    if sys.platform != "win32":
        print("Bu program sadece Windows'ta çalışır.")
        sys.exit(1)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:  # görev çubuğunda Python değil kendi ikonumuz görünsün
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Samet.DersSayaci")
    except Exception:
        pass
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, "DersSayaci_TekKopya")
    if ctypes.get_last_error() == 183:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("Ders Sayacı", "Ders Sayacı zaten açık.")
        r.destroy()
        return
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()

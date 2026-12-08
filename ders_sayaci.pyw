"""
Ders Sayacı 2 — sadece "çalışma" olarak işaretlediğin pencerelerde süre sayar.

Modlar: Serbest (sadece sayar) · Pomodoro (25/5, 4 turda bir uzun mola) · Özel (ör. 50/10)
Odak süresi sadece gerçekten çalışırken ilerler: başka pencereye geçince, telefona bakınca
ya da boşta kalınca durur.

Windows 10/11 · Python 3.9+ · pip install pywebview opencv-python
Veriler: %APPDATA%\\DersSayaci\\veri.json  (kamera görüntüsü hiçbir yere kaydedilmez)

Kısayollar (hangi penceredeysen orada bas):
  Ctrl+Alt+F8  : bu sayfayı / sekmeyi çalışma listesine ekle-çıkar
  Ctrl+Alt+F9  : bu uygulamanın tamamını ekle-çıkar
  Ctrl+Alt+F10 : durdur / devam et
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
import statistics
import subprocess
import sys
import threading
import time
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
UI_HTML = os.path.join(BASE_DIR, "ui", "index.html")
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DersSayaci")
DATA_FILE = os.path.join(APP_DIR, "veri.json")
LOG_FILE = os.path.join(APP_DIR, "hata.log")
DEFAULT = {"rules": [], "idle_min": 3, "goal_h": 4, "days": {},
           "cam_on": False, "cam_every": 3, "cam_secs": 20, "cam_tol": 3, "cam_idx": 0, "cam_base": None,
           "cam_mode": "telefon", "phone_on": False, "phone_mode": "adb", "phone_port": 8765,
           # modlar
           "mode": "serbest", "pomo_work": 25, "pomo_short": 5, "pomo_long": 15, "pomo_every": 4,
           "cust_work": 50, "cust_break": 10, "auto_next": True, "sound": True, "pomos": {},
           "auto_video": True, "mini_size": "m"}
MINI_SIZES = {"s": (260, 60), "m": (300, 82), "l": (400, 110)}
GUNLER = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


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


def chime(name):
    """Windows'un kendi sesleri: 'mola', 'odak', 'uyari'"""
    alias = {"mola": "SystemAsterisk", "odak": "SystemExclamation", "uyari": "SystemHand"}.get(name, "SystemDefault")
    try:
        import winsound
        winsound.PlaySound(alias, winsound.SND_ALIAS | winsound.SND_ASYNC)
    except Exception:
        pass


def log_note(msg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}")
    except Exception:
        pass


def log_error(where):
    try:
        import traceback
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {where}\n{traceback.format_exc()}")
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


# ----------------------------------------------------------------- video/ses algılama
AUDIO_PEAK = 0.002     # bunun üstü "ses çıkıyor" sayılır
AUDIO_HOLD = 8         # konuşmadaki kısa sessizlikler için: son sesten sonra bu kadar sn daha "oynuyor" say


def media_poller(q, stop):
    """Saniyede bir hangi programların ses çıkardığına bakar (Windows ses karıştırıcısındaki seviye).
    Ders videosu oynarken tarayıcı ses çıkarır -> dokunmasan da sayılır."""
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities
        try:
            from pycaw.pycaw import IAudioMeterInformation
        except ImportError:
            from pycaw.api.endpointvolume import IAudioMeterInformation
    except Exception:
        q.put(("media_err", "Video algılama için pycaw kurulu değil (KUR.bat'ı tekrar çalıştır)"))
        return
    try:
        comtypes.CoInitialize()
    except Exception:
        pass
    errors = 0
    while not stop.wait(1.0):
        playing = set()
        try:
            for ses in AudioUtilities.GetAllSessions():
                proc = ses.Process
                if proc is None:
                    continue
                meter = ses._ctl.QueryInterface(IAudioMeterInformation)
                if meter.GetPeakValue() > AUDIO_PEAK:
                    playing.add(proc.name().lower())
            errors = 0
        except Exception:
            errors += 1
            if errors in (1, 30):
                log_error("media_poller")
        q.put(("media", playing))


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
        user32.RegisterHotKey(None, 4, MOD, 0x7A),  # F11 -> mini sayaç aç/kapat
    ])
    if not ok:
        q.put(("fail", 0))
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            q.put(("hk", int(msg.wParam)))



# ----------------------------------------------------------------- motor (arayüzden bağımsız)
RANGES = {"idle_min": (1, 60), "goal_h": (1, 16), "pomo_work": (5, 120), "pomo_short": (1, 30),
          "pomo_long": (5, 60), "pomo_every": (2, 8), "cust_work": (5, 180), "cust_break": (1, 60),
          "cam_every": (1, 30), "cam_secs": (5, 60), "cam_tol": (1, 5), "cam_idx": (0, 4)}
BOOLS = {"auto_next", "sound", "cam_on", "phone_on", "auto_video"}
CHOICES = {"cam_mode": ("telefon", "aci"), "phone_mode": ("adb", "http"), "mode": ("serbest", "pomodoro", "ozel"),
           "mini_size": ("s", "m", "l")}


def fmt_clock(sec):
    """Geri sayım için mm:ss (saat varsa h:mm:ss)"""
    sec = max(0, int(round(sec)))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


class Engine:
    """Bütün mantık burada; arayüz sadece state() okur ve eylem çağırır."""

    def __init__(self):
        self.lock = threading.RLock()
        self.d = load_data()
        self.q = queue.Queue()
        self.ui = None                       # Gui: alert_changed(), toggle_mini()
        self.running = True
        self.counting = False
        self.session = 0.0
        self.last_t = time.monotonic()
        self.last_save = self.last_t
        self.last_other = None
        self.flash_msg, self.flash_until, self.flash_id = "", 0.0, 0
        self.state_text, self.state_kind, self.info = "", "off", ""
        # kamera
        self.cam_busy = None
        self.distracted = False
        self.distract_reason = ""
        self.check_snap = None
        self.watch_stop = threading.Event()
        self.next_check = self.last_t + self.d["cam_every"] * 60
        self.cam_status = "Henüz kontrol yapılmadı"
        # telefon
        self.phone_screen = False
        self.phone_since = 0.0
        self.phone_status = "kapalı"
        self.phone_srv = False
        self.adb_stop = None
        # modlar
        self.cycle = 0
        self.phase = "work"
        self.phase_long = False
        self.reset_phase()
        # uyarı
        self.alert = None
        self.alert_seq = 0
        self.stop_ev = threading.Event()
        self.audio_seen = {}            # exe -> son ses duyulan an
        self.media_status = "bekleniyor"
        threading.Thread(target=hotkey_worker, args=(self.q,), daemon=True).start()
        threading.Thread(target=media_poller, args=(self.q, self.stop_ev), daemon=True).start()
        self.start_phone()

    # ---------- döngü
    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.stop_ev.wait(1.0):
            with self.lock:
                try:
                    self.tick()
                except Exception:
                    log_error("tick")

    def shutdown(self):
        with self.lock:
            self.stop_ev.set()
            self.watch_stop.set()
            if self.adb_stop is not None:
                self.adb_stop.set()
            self.save()

    # ---------- yardımcılar
    @property
    def rules(self):
        return self.d["rules"]

    def flash(self, msg, secs=3.5):
        self.flash_msg, self.flash_until = msg, time.monotonic() + secs
        self.flash_id += 1

    def save(self):
        self.last_save = time.monotonic()
        try:
            save_data(self.d)
        except Exception as e:
            self.flash(f"Kaydedilemedi: {e}", 6)

    def playing(self, exe, now):
        """Bu program son birkaç saniyede ses çıkardı mı? (video/ders kaydı oynuyor)"""
        return now - self.audio_seen.get(exe, -1e9) < AUDIO_HOLD

    def today_total(self):
        return sum(self.d["days"].get(day_key(), {}).values())

    # ---------- uyarılar (ayrı, hep üstte duran küçük pencere)
    def raise_alert(self, kind, title, text, buttons, auto_close=None):
        self.alert_seq += 1
        self.alert = {"id": self.alert_seq, "kind": kind, "title": title, "text": text,
                      "buttons": buttons, "until": time.monotonic() + auto_close if auto_close else None}
        if self.ui:
            self.ui.alert_changed()

    def clear_alert(self, kinds=None):
        if self.alert and (kinds is None or self.alert["kind"] in kinds):
            self.alert = None
            if self.ui:
                self.ui.alert_changed()

    def alert_action(self, act):
        if act == "skip":
            self.skip()
        elif act == "here":
            self.resume_from_phone()
        elif act == "extend":
            self.extend()
        elif act == "start":
            self.running = True
        self.clear_alert()

    # ---------- modlar
    def mode_on(self):
        return self.d["mode"] in ("pomodoro", "ozel")

    def work_len(self):
        return 60 * (self.d["pomo_work"] if self.d["mode"] == "pomodoro" else self.d["cust_work"])

    def break_len(self, long=False):
        if self.d["mode"] == "pomodoro":
            return 60 * (self.d["pomo_long"] if long else self.d["pomo_short"])
        return 60 * self.d["cust_break"]

    def reset_phase(self):
        self.phase, self.phase_long = "work", False
        self.phase_total = self.work_len()
        self.phase_left = self.phase_total

    def set_mode(self, m):
        if m not in CHOICES["mode"]:
            return
        self.d["mode"] = m
        self.cycle = 0
        self.reset_phase()
        self.clear_alert({"break", "work"})
        self.flash({"serbest": "Serbest mod: sadece sayar",
                    "pomodoro": f"Pomodoro: {self.d['pomo_work']} dk odak / {self.d['pomo_short']} dk mola",
                    "ozel": f"Özel: {self.d['cust_work']} dk odak / {self.d['cust_break']} dk mola"}[m])
        self.save()

    def finish_work(self, skipped=False):
        if not skipped:
            pom = self.d.setdefault("pomos", {})
            pom[day_key()] = pom.get(day_key(), 0) + 1
        self.cycle += 1
        long = self.d["mode"] == "pomodoro" and self.cycle % self.d["pomo_every"] == 0
        self.phase, self.phase_long = "break", long
        self.phase_total = self.phase_left = self.break_len(long)
        mins = self.phase_total // 60
        if skipped:
            self.flash(f"Molaya geçildi ({mins} dk)")
        else:
            if self.d["sound"]:
                chime("mola")
            self.raise_alert("break", "☕ Mola zamanı!",
                             f"{'Uzun mola' if long else 'Mola'}: {mins} dk. Kalk, su iç, gözlerini dinlendir.",
                             [["Molayı atla", "skip"], ["Tamam", "dismiss"]], auto_close=25)
        self.save()

    def end_break(self, skipped=False):
        self.phase, self.phase_long = "work", False
        self.phase_total = self.phase_left = self.work_len()
        mins = self.phase_total // 60
        self.clear_alert({"break"})
        if skipped:
            self.flash(f"Odak başladı ({mins} dk)")
            return
        if self.d["sound"]:
            chime("odak")
        if self.d["auto_next"]:
            self.raise_alert("work", "💪 Mola bitti", f"Sıradaki odak: {mins} dk. Hadi başlayalım!",
                             [["Tamam", "dismiss"]], auto_close=15)
        else:
            self.running = False
            self.raise_alert("work", "💪 Mola bitti", f"Sıradaki odak: {mins} dk. Hazır olunca başla.",
                             [["Başla", "start"]])

    def skip(self):
        if not self.mode_on():
            return
        if self.phase == "work":
            self.finish_work(skipped=True)
        else:
            self.end_break(skipped=True)

    def extend(self, mins=5):
        if self.mode_on():
            self.phase_left += mins * 60
            self.phase_total += mins * 60
            self.flash(f"+{mins} dk eklendi")

    def resize_phase(self):
        """Süre ayarı değişince: geçen süreyi koru, kalanı yeni toplamdan hesapla."""
        if not self.mode_on():
            return
        new_total = self.work_len() if self.phase == "work" else self.break_len(self.phase_long)
        elapsed = self.phase_total - self.phase_left
        self.phase_total = new_total
        self.phase_left = max(1.0, new_total - elapsed)

    def toggle_run(self):
        self.running = not self.running
        if not self.running and (self.distracted or self.phone_screen):
            self.resume_from_phone()
            self.running = False
        if self.running:
            self.clear_alert({"work"})
        self.flash("Devam!" if self.running else "Durduruldu")

    # ---------- kurallar
    def toggle_rule(self, exe, kw):
        for r in self.rules:
            if r["exe"] == exe and r["kw"].lower() == kw.lower():
                self.rules.remove(r)
                self.save()
                return False
        self.rules.append({"exe": exe, "kw": kw, "video": False})
        self.save()
        return True

    def toggle_target(self, exe, title, page):
        kw = clean_title(title) if page else ""
        if page and not kw:
            self.flash("Bu pencerenin başlığı yok, uygulama olarak eklemeyi dene")
            return
        added = self.toggle_rule(exe, kw)
        what = f"“{kw[:60]}”" if kw else f"{exe} (tümü)"
        self.flash(("✚ Eklendi: " if added else "✖ Çıkarıldı: ") + what)
        beep(added)

    def last_page(self):
        """Mini sayaçta / ana ekranda gösterilen 'son çalıştığın sayfa' bilgisi."""
        if not self.last_other:
            return None
        exe, title = self.last_other
        kw = clean_title(title)
        r = match_rule(self.rules, exe, title)
        exact = any(x["exe"] == exe and x["kw"] and x["kw"].lower() == kw.lower() for x in self.rules)
        return {"exe": exe, "title": kw or title, "counted": r is not None, "exact": exact,
                "by": rule_name(r) if r else None}

    def add_last_page(self):
        lp = self.last_page()
        if not lp:
            self.flash("Önce çalışacağın sayfaya geç, sonra tuşa bas")
            return
        if lp["counted"] and not lp["exact"]:
            self.flash(f"Zaten sayılıyor ({lp['by']})")
            return
        self.toggle_target(*self.last_other, page=True)

    # ---------- kamera
    def cam_rule(self):
        return (self.d["cam_base"], self.d["cam_tol"], self.d.get("cam_mode", "telefon"))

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
        self.check_snap = (day_key(), dict(day), self.session,
                           self.phase_left if self.mode_on() and self.phase == "work" else None)
        self.next_check = time.monotonic() + self.d["cam_every"] * 60
        if manual:
            self.flash(f"📷 {self.d['cam_secs']} sn kontrol ediliyor…")
        self._run_cam("check", cam_check, self.d["cam_idx"], self.cam_rule(), self.d["cam_secs"])

    def revert_check(self):
        if not self.check_snap:
            return 0.0
        key, before, sess, pleft = self.check_snap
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
        if pleft is not None and self.mode_on() and self.phase == "work":
            self.phase_left = min(self.phase_total, self.phase_left + removed)
        return removed

    def distraction_alert(self, timeout=False):
        first = {"telefon": ("📵 Telefonu bırak!", "Elinde telefon gördüm, sayaç durdu."),
                 "yok": ("🪑 Masada değilsin", "Sayaç durdu.")}.get(
            self.distract_reason, ("👀 Ekrana dön!", "Ekrana bakmıyorsun, sayaç durdu."))
        tail = "Kamera kapandı — dönünce butona bas." if timeout else "Çalışmaya dönünce kendiliğinden devam eder."
        self.raise_alert("distracted", first[0], f"{first[1]} {tail}", [["Buradayım, devam", "here"]])

    def resume_from_phone(self):
        self.watch_stop.set()
        self.distracted = False
        self.phone_screen = False
        self.clear_alert({"distracted", "phone"})
        self.next_check = time.monotonic() + self.d["cam_every"] * 60

    def handle_cam(self, kind, val):
        if kind != "stopped":
            self.cam_busy = None
        now = dt.datetime.now().strftime("%H:%M")
        if kind == "err":
            self.cam_status = f"{now} — {val}"
            self.flash(val, 8)
            if self.distracted:
                self.distraction_alert(timeout=True)
        elif kind == "check":
            ok, total, why = val
            if total == 0:
                self.cam_status = f"{now} — kameradan görüntü alınamadı"
                return
            frac = ok / total
            phone_frac = why.get("telefon", 0) / total
            if frac < 0.5 or phone_frac >= 0.3:
                removed = self.revert_check()
                self.distract_reason = "telefon" if phone_frac >= 0.3 else max(why, key=why.get)
                what = {"telefon": "telefon görüldü", "yok": "masada değildin",
                        "bakmiyor": "ekrana bakmıyordun"}.get(self.distract_reason, self.distract_reason)
                self.cam_status = f"{now} — {what} ✖ ({int(removed)} sn geri alındı)"
                self.distracted = True
                if self.d["sound"]:
                    chime("uyari")
                self.distraction_alert()
                self.watch_stop = threading.Event()
                self._run_cam("watch", cam_watch, self.d["cam_idx"], self.cam_rule(), self.watch_stop)
            else:
                self.check_snap = None
                self.cam_status = f"{now} — sorun yok ✔ (%{frac * 100:.0f})"
        elif kind == "back":
            self.distracted = False
            self.clear_alert({"distracted"})
            self.next_check = time.monotonic() + self.d["cam_every"] * 60
            self.cam_status = f"{now} — geri döndün ✔"
            self.flash("Hoş geldin, sayaç devam ediyor 💪")
            beep(True)
        elif kind == "watch_timeout":
            self.distraction_alert(timeout=True)
        elif kind == "stopped":
            self.cam_busy = None
        elif kind == "calib":
            self.d["cam_base"] = list(val)
            self.save()
            self.flash("Kalibrasyon tamam ✔")
            beep(True)

    # ---------- telefon
    def start_phone(self):
        if self.adb_stop is not None:
            self.adb_stop.set()
            self.adb_stop = None
        if not self.d["phone_on"]:
            self.phone_status = "kapalı"
            return
        if self.d["phone_mode"] == "adb":
            self.adb_stop = threading.Event()
            self.phone_status = "telefon aranıyor…"
            threading.Thread(target=adb_poller, args=(self.q, self.adb_stop), daemon=True).start()
        else:
            if not self.phone_srv:
                self.phone_srv = True
                threading.Thread(target=phone_server, args=(self.q, self.d["phone_port"]), daemon=True).start()
            self.phone_status = "Wi-Fi sinyali bekleniyor"

    def handle_phone(self, on, src):
        if not self.d["phone_on"] or src != self.d["phone_mode"]:
            return
        if src == "http":
            self.phone_status = f"{dt.datetime.now():%H:%M:%S} — telefon {'açık 📱' if on else 'kapalı ✔'}"
        if on and not self.phone_screen:
            self.phone_screen = True
            self.phone_since = time.monotonic()
            if self.d["sound"]:
                chime("uyari")
            if self.running and not (self.mode_on() and self.phase == "break"):
                self.raise_alert("phone", "📱 Telefon açık", "Sayaç durdu. Telefonu kilitleyince kendiliğinden devam eder.",
                                 [["Devam et", "here"]])
        elif not on and self.phone_screen:
            self.phone_screen = False
            self.clear_alert({"phone"})
            self.flash("Telefon kapandı, devam 💪")
            beep(True)

    # ---------- kuyruk + tick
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
            elif item[0] == "media":
                now = time.monotonic()
                for exe in item[1]:
                    self.audio_seen[exe] = now
                self.media_status = "çalışıyor"
            elif item[0] == "media_err":
                self.media_status = item[1]
            elif item[0] == "fail":
                self.flash("Kısayol tuşları alınamadı (başka bir program kullanıyor olabilir)", 8)
            elif item[1] == 3:
                self.toggle_run()
            elif item[1] == 4:
                if self.ui:
                    threading.Thread(target=self.ui.toggle_mini, daemon=True).start()
            else:
                fg = foreground()
                if fg and fg[0] != MY_PID:
                    self.toggle_target(fg[1], fg[2], page=(item[1] == 1))

    def tick(self):
        now = time.monotonic()
        step = min(now - self.last_t, 5.0)
        self.last_t = now
        self.process_queue()

        fg = foreground()
        if fg and fg[0] != MY_PID:
            self.last_other = (fg[1], fg[2])
        today = day_key()
        self.counting = False
        info = ""
        on_break = self.mode_on() and self.phase == "break"
        if not self.running:
            waiting = self.alert is not None and self.alert["kind"] == "work"
            text, kind = ("Başlamak için Devam'a bas" if waiting else "Durduruldu"), "pause"
        elif on_break:
            self.phase_left -= step
            text, kind = ("Uzun mola" if self.phase_long else "Mola") + " — dinlen", "break"
            if self.phase_left <= 0:
                self.end_break()
        elif self.phone_screen and self.d["phone_on"]:
            text, kind = "Telefon açık — durdu", "phone"
            if self.d["phone_mode"] == "http" and now - self.phone_since > 20 * 60:
                self.phone_screen = False
                self.clear_alert({"phone"})
        elif self.distracted:
            text, kind = {"telefon": "Telefon görüldü — durdu", "yok": "Masada değilsin — durdu"}.get(
                self.distract_reason, "Ekrana bakmıyorsun — durdu"), "phone"
        elif fg is None:
            text, kind = "Aktif pencere yok", "off"
        elif fg[0] == MY_PID:
            text, kind = "Sayaç penceresi (sayılmıyor)", "off"
        else:
            info = f"{fg[1]} — {fg[2]}"
            r = match_rule(self.rules, fg[1], fg[2])
            if r is None:
                text, kind = "Çalışma sayfası değil", "off"
            elif (idle_seconds() > self.d["idle_min"] * 60 and not r.get("video")
                  and not (self.d["auto_video"] and self.playing(fg[1], now))):
                text, kind = f"{self.d['idle_min']} dk'dır dokunmadın — durdu", "idle"
            else:
                day = self.d["days"].setdefault(today, {})
                key = rule_name(r)
                day[key] = day.get(key, 0.0) + step
                self.session += step
                self.counting = True
                text, kind = "Sayıyor", "on"
                if self.d["auto_video"] and self.playing(fg[1], now):
                    text = "Sayıyor, video oynuyor"
                if self.mode_on() and self.phase == "work":
                    self.phase_left -= step
                    if self.phase_left <= 0:
                        self.finish_work()
        self.state_text, self.state_kind, self.info = text, kind, info

        # kamera zamanlayıcısı: sadece sayarken
        if (self.d["cam_on"] and cv2 is not None and not self.distracted and not self.cam_busy
                and self.counting and now >= self.next_check):
            self.start_check()

        if self.alert and self.alert["until"] and now > self.alert["until"]:
            self.clear_alert()
        if now - self.last_save > 15:
            self.save()

    # ---------- arayüz için veri
    def snapshot(self):
        now = time.monotonic()
        total = self.today_total()
        goal = self.d["goal_h"] * 3600
        mode_on = self.mode_on()
        if mode_on:
            big = fmt_clock(self.phase_left)
            pct = 1 - self.phase_left / self.phase_total if self.phase_total else 0
            if self.phase == "work":
                every = self.d["pomo_every"] if self.d["mode"] == "pomodoro" else 0
                sub = f"Odak {self.cycle % every + 1}/{every}" if every else f"Odak, {self.cycle + 1}. tur"
            else:
                sub = "Uzun mola" if self.phase_long else "Mola"
        else:
            big, pct, sub = fmt(total), min(1.0, total / goal), "Bugün"
        cam_next = None
        if self.d["cam_on"] and not self.cam_busy and not self.distracted:
            cam_next = max(0, int(self.next_check - now))
        return {
            "big": big, "sub": sub, "pct": pct, "mode": self.d["mode"], "phase": self.phase if mode_on else None,
            "cycle": self.cycle, "every": self.d["pomo_every"],
            "state": self.state_text, "kind": self.state_kind, "counting": self.counting, "running": self.running,
            "info": self.info, "flash": self.flash_msg if now < self.flash_until else "", "flash_id": self.flash_id,
            "today": fmt(total), "today_sec": total, "goal_h": self.d["goal_h"], "goal_pct": min(1.0, total / goal),
            "session": fmt(self.session), "pomos": self.d.get("pomos", {}).get(day_key(), 0),
            "cam": {"on": self.d["cam_on"], "busy": self.cam_busy, "status": self.cam_status, "next": cam_next,
                    "base": self.d["cam_base"], "ready": cv2 is not None},
            "phone": {"on": self.d["phone_on"], "mode": self.d["phone_mode"], "status": self.phone_status},
            "alert": {k: v for k, v in self.alert.items() if k != "until"} if self.alert else None,
            "mini": bool(self.ui and self.ui.mini), "mini_size": self.d.get("mini_size", "m"),
            "last": self.last_page(),
        }


class Api:
    """JavaScript'ten çağrılan köprü (window.pywebview.api.*)."""

    def __init__(self, eng, gui, view):
        self._eng, self._gui, self._view = eng, gui, view

    def view(self):
        return self._view

    def state(self):
        with self._eng.lock:
            return self._eng.snapshot()

    def action(self, name, arg=None):
        e = self._eng
        if name == "mini_close":
            self._gui.later(self._gui.close_mini)
            return True
        if name == "mini_size":
            with e.lock:
                order = ["s", "m", "l"]
                cur = e.d.get("mini_size", "m")
                nxt = arg if arg in order else order[(order.index(cur) + 1) % 3 if cur in order else 1]
                e.d["mini_size"] = nxt
                e.save()
            self._gui.later(self._gui.resize_mini, nxt)
            return nxt
        if name == "mini":
            try:
                self._gui.toggle_mini()
            except Exception as ex:
                log_error("mini sayaç")
                with e.lock:
                    e.flash(f"Mini sayaç açılamadı: {ex} (ayrıntı: hata.log)", 8)
            return True
        with e.lock:
            if name == "toggle_run":
                e.toggle_run()
            elif name == "skip":
                e.skip()
            elif name == "extend":
                e.extend()
            elif name == "reset":
                e.cycle = 0
                e.reset_phase()
                e.flash("Tur sıfırlandı")
            elif name == "alert":
                e.alert_action(arg)
            elif name == "cam_calib":
                e.start_calib()
            elif name == "cam_test":
                e.start_test()
            elif name == "cam_check":
                e.start_check(manual=True)
            elif name == "add_page":
                e.add_last_page()
            elif name == "add_last":
                if e.last_other:
                    e.toggle_target(*e.last_other, page=bool(arg))
                else:
                    e.flash("Önce çalışacağın pencereye bir geç")
        return True

    def drag(self, phase, dx=0, dy=0):
        """Mini sayaç sürükleme: phase = start | move | end; dx, dy fiziksel piksel."""
        try:
            if phase == "start":
                return self._gui.drag_start()
            if phase == "move":
                self._gui.drag_move(int(dx), int(dy))
            elif phase == "end":
                self._gui.drag_end()
        except Exception:
            log_error("drag")
        return True

    def set(self, key, value):
        e = self._eng
        with e.lock:
            d = e.d
            if key in RANGES:
                lo, hi = RANGES[key]
                try:
                    value = min(hi, max(lo, int(float(value))))
                except (TypeError, ValueError):
                    return d[key]
            elif key in BOOLS:
                value = bool(value)
            elif key in CHOICES:
                if value not in CHOICES[key]:
                    return d[key]
            else:
                return None
            if key == "mode":
                e.set_mode(value)
                return value
            old = d[key]
            d[key] = value
            if key in ("pomo_work", "pomo_short", "pomo_long", "cust_work", "cust_break") and old != value:
                e.resize_phase()
            elif key == "cam_every":
                e.next_check = time.monotonic() + value * 60
            elif key == "mini_size" and self._gui:
                self._gui.later(self._gui.resize_mini, value)
            elif key in ("phone_on", "phone_mode"):
                if e.phone_screen:
                    e.phone_screen = False
                    e.clear_alert({"phone"})
                e.start_phone()
            elif key == "cam_on" and value and d["cam_mode"] == "aci" and not d["cam_base"]:
                e.flash("İpucu: bu mod için önce ‘Kalibre et’e bas", 6)
            e.save()
            return value

    def settings(self):
        with self._eng.lock:
            keys = list(RANGES) + list(BOOLS) + list(CHOICES)
            out = {k: self._eng.d[k] for k in keys}
            out.update(media=self._eng.media_status, ip=local_ip(), port=self._eng.d["phone_port"], data=DATA_FILE,
                       cam_ready=cv2 is not None, obj_model=os.path.exists(OBJ_MODEL))
            return out

    # ---- pencereler & kurallar
    def windows(self):
        rows, seen = [], set()
        try:
            wins = open_windows()
        except Exception:
            log_error("open_windows")
            wins = []
        with self._eng.lock:
            rules = list(self._eng.rules)
        for exe, title in sorted(wins, key=lambda x: (x[0], x[1].lower())):
            if (exe, title) in seen:
                continue
            seen.add((exe, title))
            tl = title.lower()
            rows.append({"exe": exe, "title": title,
                         "page": any(r["exe"] in (exe, "*") and r["kw"] and r["kw"].lower() in tl for r in rules),
                         "app": any(r["exe"] == exe and not r["kw"] for r in rules)})
        return rows

    def toggle_window(self, exe, title, page):
        with self._eng.lock:
            self._eng.toggle_target(exe, title, bool(page))
        return True

    def rules(self):
        with self._eng.lock:
            return [dict(r, name=rule_name(r)) for r in self._eng.rules]

    def rule_set(self, i, field, value):
        e = self._eng
        with e.lock:
            if not 0 <= i < len(e.rules):
                return False
            r = e.rules[i]
            if field == "video":
                r["video"] = bool(value)
            elif field == "exe":
                v = str(value).strip().lower()
                if not v:
                    return False
                r["exe"] = v
            elif field == "kw":
                r["kw"] = str(value).strip()
            e.save()
            return True

    def rule_del(self, i):
        e = self._eng
        with e.lock:
            if 0 <= i < len(e.rules):
                del e.rules[i]
                e.save()
        return True

    def rule_add(self, exe, kw):
        e = self._eng
        exe = str(exe).strip().lower()
        if not exe:
            return False
        with e.lock:
            e.rules.append({"exe": exe, "kw": str(kw).strip(), "video": False})
            e.save()
        return True

    # ---- istatistik
    def stats(self):
        e = self._eng
        with e.lock:
            days = e.d["days"]
            today = days.get(day_key(), {})
            week = []
            for i in range(6, -1, -1):
                d = dt.date.today() - dt.timedelta(days=i)
                tot = sum(days.get(day_key(d), {}).values())
                week.append({"label": GUNLER[d.weekday()], "date": f"{d:%d.%m}", "sec": tot,
                             "pomos": e.d.get("pomos", {}).get(day_key(d), 0), "today": i == 0})
            # seri: hedefe ulaşılan ardışık gün sayısı (bugün dahil, bugün henüz değilse dünden say)
            goal = e.d["goal_h"] * 3600
            streak, i = 0, 0
            if sum(today.values()) < goal:
                i = 1
            while True:
                d = dt.date.today() - dt.timedelta(days=i)
                if sum(days.get(day_key(d), {}).values()) >= goal:
                    streak += 1
                    i += 1
                else:
                    break
            return {"today": sorted(({"name": k, "sec": v} for k, v in today.items()), key=lambda x: -x["sec"]),
                    "week": week, "goal_sec": goal, "streak": streak,
                    "week_total": sum(w["sec"] for w in week),
                    "pomos_today": e.d.get("pomos", {}).get(day_key(), 0)}


# ----------------------------------------------------------------- pencereler (pywebview)
def find_window(title, tries=40):
    u = ctypes.windll.user32
    u.FindWindowW.restype = wt.HWND
    for _ in range(tries):
        hwnd = u.FindWindowW(None, title)
        if hwnd:
            return hwnd
        time.sleep(0.1)
    return None


def place_window(title, where="topright", pos=None):
    """Pencereyi Windows'un çalışma alanına göre yerleştirir (ölçekleme %125/%150 olsa da doğru).
    where: 'topright' | 'center' ; pos: kayıtlı [x, y] (fiziksel piksel) varsa oraya."""
    try:
        u = ctypes.windll.user32
        hwnd = find_window(title)
        if not hwnd:
            log_note(f"place_window: pencere bulunamadı ({title})")
            return
        time.sleep(0.35)   # WinForms 'shown'dan hemen sonra kendi konumunu bir kez daha ayarlıyor; ondan sonra yerleştir
        work = wt.RECT()
        u.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)      # SPI_GETWORKAREA (görev çubuğu hariç)
        wr = wt.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(wr))
        w, h = wr.right - wr.left, wr.bottom - wr.top
        try:
            m = int(24 * u.GetDpiForWindow(hwnd) / 96)
        except Exception:
            m = 24
        if pos:   # kayıtlı/şu anki konum: ekran dışına taşmasın
            x = min(max(pos[0], work.left), work.right - w)
            y = min(max(pos[1], work.top), work.bottom - h)
        elif where == "center":
            x, y = work.left + (work.right - work.left - w) // 2, work.top + (work.bottom - work.top) // 4
        else:
            x, y = work.right - w - m, work.top + m
        u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        # HWND_TOPMOST, SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
        u.SetWindowPos(hwnd, wt.HWND(-1), x, y, 0, 0, 0x0001 | 0x0010 | 0x0040)
    except Exception:
        log_error("place_window")


def window_pos(title):
    try:
        hwnd = find_window(title, tries=1)
        if hwnd:
            r = wt.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r))
            return [r.left, r.top]
    except Exception:
        log_error("window_pos")
    return None


def move_window_to(title, x, y):
    """Pencereyi fiziksel piksel konumuna taşır (boyut ve hep-üstte durumu korunur)."""
    try:
        u = ctypes.windll.user32
        hwnd = find_window(title, tries=1)
        if not hwnd:
            return
        u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        u.SetWindowPos(hwnd, wt.HWND(-1), int(x), int(y), 0, 0, 0x0001 | 0x0010)  # NOSIZE | NOACTIVATE
    except Exception:
        log_error("move_window_to")


class Gui:
    TITLE = "Ders Sayacı"
    MINI = "Ders Sayacı · mini"
    ALERT = "Ders Sayacı · uyarı"

    def __init__(self, eng, webview):
        self.eng, self.wv = eng, webview
        self.main = self.mini = self.alertw = None
        self.wlock = threading.Lock()

    def open_main(self):
        self.main = self.wv.create_window(
            self.TITLE, url=UI_HTML, js_api=Api(self.eng, self, "main"), width=1000, height=700,
            min_size=(820, 600), background_color="#0e1116")
        self.main.events.closed += self.on_main_closed

    def on_main_closed(self):
        self.remember_mini()
        for w in (self.mini, self.alertw):
            try:
                if w:
                    w.destroy()
            except Exception:
                pass

    def remember_mini(self):
        if self.mini:
            pos = window_pos(self.MINI)
            if pos:
                with self.eng.lock:
                    self.eng.d["mini_pos"] = pos

    def toggle_mini(self):
        with self.wlock:
            if self.mini:
                self.remember_mini()
                w, self.mini = self.mini, None
                w.destroy()
                return
            # konum vermiyoruz (ölçekli ekranlarda dışarı taşıyordu); açılınca place_window yerleştirir.
            # easy_drag kapalı: sadece .pywebview-drag-region olan yerden (saat yazısı) sürüklenir,
            # tuşlara basınca sürükleme başlamaz.
            mw, mh = MINI_SIZES.get(self.eng.d.get("mini_size", "m"), MINI_SIZES["m"])
            self.mini = self.wv.create_window(
                self.MINI, url=UI_HTML, js_api=Api(self.eng, self, "mini"), width=mw, height=mh,
                min_size=(200, 40),   # varsayılan en az 100 yükseklik mini sayacı uzatıyordu
                frameless=True, on_top=True, easy_drag=False, resizable=False,
                focus=False, background_color="#0e1116")
            w = self.mini
            pos = self.eng.d.get("mini_pos")
            w.events.shown += lambda: threading.Thread(target=place_window, args=(self.MINI, "topright", pos),
                                                       daemon=True).start()
            w.events.closed += lambda: self._forget("mini", w)

    def later(self, fn, *args):
        """Pencere işlemlerini JS çağrısının dışında yap (kendi tuşundan kapatılan pencere takılmasın)."""
        def run():
            time.sleep(0.05)
            try:
                fn(*args)
            except Exception:
                log_error(f"gui: {getattr(fn, '__name__', fn)}")
        threading.Thread(target=run, daemon=True).start()

    # ---- sürükleme: JS fareyi yakalar, konumu buradan Windows'a verir
    def drag_start(self):
        self._drag_from = window_pos(self.MINI)
        return self._drag_from is not None

    def drag_move(self, dx, dy):
        if getattr(self, "_drag_from", None):
            move_window_to(self.MINI, self._drag_from[0] + dx, self._drag_from[1] + dy)

    def drag_end(self):
        pos = window_pos(self.MINI)
        if pos:
            with self.eng.lock:
                self.eng.d["mini_pos"] = pos
                self.eng.save()
        self._drag_from = None

    def close_mini(self):
        if self.mini:
            self.toggle_mini()

    def resize_mini(self, size):
        with self.wlock:
            if not self.mini:
                return
            mw, mh = MINI_SIZES[size]
            pos = window_pos(self.MINI)
            self.mini.resize(mw, mh)
        place_window(self.MINI, "topright", pos)

    def _forget(self, attr, w):
        if getattr(self, attr) is w:
            setattr(self, attr, None)

    def alert_changed(self):
        threading.Thread(target=self._sync_alert, daemon=True).start()

    def _sync_alert(self):
        try:
            with self.wlock:
                want = self.eng.alert is not None
                if want and not self.alertw:
                    self.alertw = self.wv.create_window(
                        self.ALERT, url=UI_HTML, js_api=Api(self.eng, self, "alert"), width=440, height=230,
                        frameless=True, on_top=True, easy_drag=True, resizable=False,
                        focus=False, background_color="#0e1116")
                    w = self.alertw
                    w.events.shown += lambda: threading.Thread(target=place_window, args=(self.ALERT, "center"),
                                                               daemon=True).start()
                    w.events.closed += lambda: self._forget("alertw", w)
                elif not want and self.alertw:
                    w, self.alertw = self.alertw, None
                    w.destroy()
        except Exception:
            log_error("alert penceresi")


def msgbox(text, title="Ders Sayacı"):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    except Exception:
        print(text)


def main():
    if sys.platform != "win32":
        print("Bu program sadece Windows'ta çalışır.")
        sys.exit(1)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Samet.DersSayaci")
    except Exception:
        pass
    log_note("başlatılıyor")
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, "DersSayaci_TekKopya")
    if ctypes.get_last_error() == 183:
        log_note("zaten açık bir kopya var (mutex)")
        msgbox("Ders Sayacı zaten açık.")
        return
    try:
        import webview
    except Exception:
        msgbox("Arayüz kütüphanesi (pywebview) kurulu değil.\nKurulum klasöründeki KUR.bat'ı çalıştır.")
        return
    try:  # pywebview'in kendi hatalarını da günlüğe yaz
        import logging
        os.makedirs(APP_DIR, exist_ok=True)
        logging.basicConfig(filename=LOG_FILE, level=logging.WARNING,
                            format="[%(asctime)s] %(name)s: %(message)s")
    except Exception:
        pass
    eng = Engine()
    gui = Gui(eng, webview)
    eng.ui = gui
    gui.open_main()
    eng.start()
    try:
        webview.start(gui="edgechromium", private_mode=False, storage_path=os.path.join(APP_DIR, "webview"),
                      icon=ICON if os.path.exists(ICON) else None)
    except Exception:
        log_error("webview.start")
        msgbox(f"Pencere açılamadı. Ayrıntı: {LOG_FILE}\n"
               "Microsoft Edge WebView2 Runtime kurulu olmalı (Windows 10/11'de genelde vardır).")
    finally:
        eng.shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_error("main")
        raise

"""VitalRhythm PC — Native Windows Desktop App (PyWebView + WASAPI Audio + Win32 Idle)."""
import ctypes
import os
import re
import sys
import threading
import time
import webview

try:
    import comtypes
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    HAS_PYCAW = True
except Exception:
    HAS_PYCAW = False


HEADSET_REGEX = re.compile(
    r"(headphone|headset|earphone|earbud|airpod|buds|bluetooth|hands-free|stereo|usb audio|usb pnp|arctis|hyperx|razer|logitech g|sony wh|sony wf|bose|jbl|sennheiser|beats|anker|soundcore|boat|oneplus buds|galaxy buds|nothing ear)",
    re.IGNORECASE,
)


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def get_windows_idle_seconds() -> int:
    if sys.platform != "win32":
        return 0
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
            return max(0, int(millis // 1000))
    except Exception:
        pass
    return 0


def probe_windows_audio() -> dict:
    """Query Windows WASAPI default playback device, master volume, and active audio sessions."""
    result = {
        "outputDevice": "Speakers",
        "earphoneConnected": False,
        "earphoneDevice": "",
        "earphoneStreaming": False,
        "volumePercent": -1,
    }
    if not HAS_PYCAW or sys.platform != "win32":
        return result

    try:
        comtypes.CoInitialize()
        speakers = AudioUtilities.GetSpeakers()
        if speakers is None:
            return result

        dev_name = ""
        try:
            dev_obj = AudioUtilities.CreateDevice(speakers)
            if dev_obj is not None and getattr(dev_obj, "FriendlyName", None):
                dev_name = str(dev_obj.FriendlyName)
        except Exception:
            pass

        if not dev_name:
            dev_name = "Audio Output"
        result["outputDevice"] = dev_name

        is_headset = bool(HEADSET_REGEX.search(dev_name))
        result["earphoneConnected"] = is_headset
        if is_headset:
            result["earphoneDevice"] = dev_name[:32]

        vol_pct = 50
        is_muted = False
        try:
            iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(iface, POINTER(IAudioEndpointVolume))
            is_muted = bool(volume.GetMute())
            vol_pct = int(round(volume.GetMasterVolumeLevelScalar() * 100))
            result["volumePercent"] = 0 if is_muted else vol_pct
        except Exception:
            pass

        any_active_audio = False
        try:
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                if getattr(session, "State", 0) == 1:
                    any_active_audio = True
                    break
        except Exception:
            pass

        result["earphoneStreaming"] = bool(is_headset and any_active_audio and (not is_muted) and vol_pct > 0)
    except Exception:
        pass
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass
    return result


class DesktopApi:
    """Native Windows API exposed to VitalRhythm UI via window.pywebview.api."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_poll = time.monotonic()
        self._idle_rest_triggered = False
        self._screen_rest_reset_pending = False
        self._acc_screen_sec = 0.0
        self._acc_ear_sec = 0.0
        self._last_audio = {
            "outputDevice": "Speakers",
            "earphoneConnected": False,
            "earphoneDevice": "",
            "earphoneStreaming": False,
            "volumePercent": -1,
        }
        self._running = True
        self._bg_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._bg_thread.start()

    def _monitor_loop(self) -> None:
        while self._running:
            time.sleep(2.0)
            now = time.monotonic()
            idle_sec = get_windows_idle_seconds()
            audio = probe_windows_audio()
            with self._lock:
                dt = max(0.0, min(10.0, now - self._last_poll))
                self._last_poll = now
                self._last_audio = audio

                if idle_sec >= 600:
                    if not self._idle_rest_triggered:
                        self._idle_rest_triggered = True
                        self._acc_screen_sec = 0.0
                        self._screen_rest_reset_pending = True
                elif idle_sec < 60:
                    self._idle_rest_triggered = False
                    self._acc_screen_sec += dt

                if audio["earphoneStreaming"]:
                    self._acc_ear_sec += dt

    def consume_windows_metrics(self) -> dict:
        idle_sec = get_windows_idle_seconds()
        with self._lock:
            screen_secs = int(self._acc_screen_sec)
            self._acc_screen_sec -= screen_secs
            ear_secs = int(self._acc_ear_sec)
            self._acc_ear_sec -= ear_secs
            reset_flag = self._screen_rest_reset_pending
            self._screen_rest_reset_pending = False
            audio = dict(self._last_audio)

        return {
            "seconds": screen_secs,
            "earphoneSeconds": ear_secs,
            "screenOn": idle_sec < 60,
            "earphoneConnected": audio["earphoneConnected"],
            "earphoneStreaming": audio["earphoneStreaming"],
            "earphoneDevice": audio["earphoneDevice"],
            "volumePercent": audio["volumePercent"],
            "screenRestReset": reset_flag,
        }

    def scan_audio_device(self) -> dict:
        audio = probe_windows_audio()
        with self._lock:
            self._last_audio = audio
        return audio

    def update_thresholds(self, opts=None) -> dict:
        return {"ok": True}

    def reset_break_cycle(self, opts=None) -> dict:
        return {"ok": True}

    def notify_desktop(self, title: str, body: str) -> dict:
        return {"ok": True}

    def stop(self) -> None:
        self._running = False


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def main() -> None:
    html_path = resource_path("index.html")
    api = DesktopApi()
    window = webview.create_window(
        title="VitalRhythm",
        url=html_path,
        js_api=api,
        width=1240,
        height=820,
        min_size=(940, 660),
        background_color="#050907",
    )
    window.events.closed += lambda: api.stop()
    webview.start(debug=False)


if __name__ == "__main__":
    main()

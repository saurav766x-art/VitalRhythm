"""VitalRhythm PC — Native Windows Desktop App (PyWebView + WASAPI Multi-Endpoint & Equalizer Support)."""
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
    try:
        from pycaw.pycaw import IAudioMeterInformation
    except Exception:
        IAudioMeterInformation = None
    HAS_PYCAW = True
except Exception:
    HAS_PYCAW = False
    IAudioMeterInformation = None


# Physical headphones, earbuds, Bluetooth, USB, and gaming headsets
HEADSET_REGEX = re.compile(
    r"(headphone|headset|earphone|earbud|airpod|buds|bluetooth|hands-free|stereo|usb audio|usb pnp|"
    r"arctis|hyperx|razer|logitech|sony|bose|jbl|sennheiser|beats|anker|soundcore|boat|oneplus|"
    r"galaxy|nothing|realme|boult|noise|jabra|skullcandy|marshall|audio-technica|beyerdynamic|"
    r"steelseries|corsair|astro|turtle beach|apple|aux|jack|3\.5mm|line out|wireless|tws|neckband|pod)",
    re.IGNORECASE,
)

# Virtual audio equalizers / enhancers / mixers that sit in front of the real physical headphones
VIRTUAL_EQ_REGEX = re.compile(
    r"(fxsound|fx sound|voicemeeter|vb-audio|vb-cable|virtual|cable|sonar|boom\s*3d|"
    r"nahimic|dolby|dts|thx|wave link|elgato|equalizer|enhancer|surround|heSuVi|apo)",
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


def _read_friendly_name(device) -> str:
    name = getattr(device, "FriendlyName", None)
    if name:
        return str(name)
    try:
        wrapped = AudioUtilities.CreateDevice(device)
        if wrapped is not None and getattr(wrapped, "FriendlyName", None):
            return str(wrapped.FriendlyName)
    except Exception:
        pass
    return "Audio Output"


def _read_volume_and_mute(device) -> tuple:
    try:
        vp = getattr(device, "volume_percent", None)
        muted = getattr(device, "muted", None)
        if vp is not None:
            return int(round(float(vp))), bool(muted)
    except Exception:
        pass

    try:
        ep = getattr(device, "EndpointVolume", None)
        if ep is not None:
            is_muted = bool(ep.GetMute())
            vol_pct = int(round(ep.GetMasterVolumeLevelScalar() * 100))
            return vol_pct, is_muted
    except Exception:
        pass

    try:
        raw_dev = getattr(device, "_dev", device)
        iface = raw_dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(iface, POINTER(IAudioEndpointVolume))
        is_muted = bool(volume.GetMute())
        vol_pct = int(round(volume.GetMasterVolumeLevelScalar() * 100))
        return vol_pct, is_muted
    except Exception:
        pass

    return 50, False


def _read_peak_level(device) -> float:
    """Reads live audio signal amplitude (0.0 to 1.0) on a specific Windows playback endpoint."""
    if IAudioMeterInformation is None:
        return 0.0
    try:
        raw_dev = getattr(device, "_dev", device)
        meter_iface = raw_dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        meter = cast(meter_iface, POINTER(IAudioMeterInformation))
        return float(meter.GetPeakValue())
    except Exception:
        return 0.0


def _has_active_session() -> bool:
    try:
        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            if getattr(session, "State", 0) == 1:
                return True
    except Exception:
        pass
    return False


def _list_active_render_endpoints() -> list:
    """Enumerates all currently active (connected/enabled) Windows playback (eRender) endpoints."""
    endpoints = []
    try:
        enumerator = AudioUtilities.GetDeviceEnumerator()
        # eRender = 0 (playback only), DEVICE_STATE_ACTIVE = 1 (connected only)
        collection = enumerator.EnumAudioEndpoints(0, 1)
        count = collection.GetCount()
        for i in range(count):
            try:
                raw_dev = collection.Item(i)
                wrapped = AudioUtilities.CreateDevice(raw_dev)
                dev = wrapped if wrapped is not None else raw_dev
                name = _read_friendly_name(dev)
                endpoints.append((dev, name))
            except Exception:
                continue
    except Exception:
        # Fallback to GetAllDevices if GetDeviceEnumerator differs
        try:
            for d in AudioUtilities.GetAllDevices():
                st = getattr(d, "state", None)
                st_str = str(st).lower() if st is not None else ""
                if st == 1 or "active" in st_str:
                    name = _read_friendly_name(d)
                    if "microphone" not in name.lower() and "mic " not in name.lower():
                        endpoints.append((d, name))
        except Exception:
            pass
    return endpoints


def probe_windows_audio() -> dict:
    """
    Query Windows WASAPI playback devices — handles BOTH direct headphones AND
    third-party virtual equalizers (FxSound, Voicemeeter, SteelSeries Sonar, Dolby, Boom 3D, etc.).
    """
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
        default_dev = AudioUtilities.GetSpeakers()
        if default_dev is None:
            return result

        default_name = _read_friendly_name(default_dev)
        result["outputDevice"] = default_name

        default_vol, default_muted = _read_volume_and_mute(default_dev)
        default_peak = _read_peak_level(default_dev)
        default_playing = (default_peak > 0.0005) or _has_active_session()

        is_default_virtual_eq = bool(VIRTUAL_EQ_REGEX.search(default_name))
        is_default_headset = bool(HEADSET_REGEX.search(default_name)) and not is_default_virtual_eq

        # Case 1: Physical headset is directly the default Windows output
        if is_default_headset:
            result["earphoneConnected"] = True
            result["earphoneDevice"] = default_name[:32]
            result["volumePercent"] = 0 if default_muted else default_vol
            result["earphoneStreaming"] = bool(default_playing and (not default_muted) and default_vol > 0)
            return result

        # Case 2: Third-party Equalizer (e.g. FxSound) is default OR another app is routing audio to headphones
        # Inspect all ACTIVE physical playback endpoints behind the equalizer!
        active_endpoints = _list_active_render_endpoints()
        headset_candidates = []
        for dev, name in active_endpoints:
            if VIRTUAL_EQ_REGEX.search(name):
                continue
            if HEADSET_REGEX.search(name):
                peak = _read_peak_level(dev)
                vol, muted = _read_volume_and_mute(dev)
                headset_candidates.append((peak, dev, name, vol, muted))

        if headset_candidates:
            # Prefer whichever connected physical headset is actively receiving audio (highest peak)
            headset_candidates.sort(key=lambda item: item[0], reverse=True)
            peak, _dev, h_name, h_vol, h_muted = headset_candidates[0]

            # If audio is physically hitting the headset endpoint OR virtual EQ is actively streaming through it
            if peak > 0.0005:
                streaming = (not h_muted) and h_vol > 0
            elif is_default_virtual_eq:
                # When FxSound/equalizer is default, check if default EQ is actively streaming
                streaming = bool(default_playing and (not default_muted) and default_vol > 0 and (not h_muted) and h_vol > 0)
            else:
                streaming = False

            eff_vol = min(default_vol, h_vol) if is_default_virtual_eq else h_vol
            eff_muted = (default_muted or h_muted) if is_default_virtual_eq else h_muted

            label = h_name
            if is_default_virtual_eq and len(h_name) <= 24:
                label = f"{h_name} (EQ)"

            result["earphoneConnected"] = True
            result["earphoneDevice"] = label[:32]
            result["volumePercent"] = 0 if eff_muted else eff_vol
            result["earphoneStreaming"] = bool(streaming)
            return result

        # No physical headset endpoint found — report default volume
        result["volumePercent"] = 0 if default_muted else default_vol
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
            time.sleep(1.5)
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
            "outputDevice": audio["outputDevice"],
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

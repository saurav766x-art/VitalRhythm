"""VitalRhythm PC — Native Windows Desktop Wrapper (PyWebView / Edge WebView2)."""
import ctypes
import os
import sys
import webview


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


class DesktopApi:
    """Native Windows bridge exposed to the VitalRhythm UI."""

    def get_pc_idle_seconds(self) -> int:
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


def resource_path(rel_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def main() -> None:
    html_path = resource_path("index.html")
    api = DesktopApi()
    webview.create_window(
        title="VitalRhythm",
        url=html_path,
        js_api=api,
        width=1240,
        height=820,
        min_size=(940, 660),
        background_color="#050907",
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()

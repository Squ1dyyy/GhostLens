import ctypes
from typing import Optional
from PIL import Image, ImageGrab
import mss

# Enable DPI awareness on Windows to ensure accurate coordinates on scaled screens (e.g. 125%, 150%)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class ScreenCaptureManager:
    def capture_fullscreen(self) -> Optional[Image.Image]:
        """
        Captures the entire screen using PIL ImageGrab with fallback to mss.
        """
        try:
            img = ImageGrab.grab(all_screens=True)
            if img:
                return img
        except Exception:
            pass

        try:
            with mss.MSS() as sct:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                sct_img = sct.grab(monitor)
                return Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        except Exception as e:
            print(f"[ScreenCapture] Error capturing full screen: {e}")

        return None


capture_manager = ScreenCaptureManager()

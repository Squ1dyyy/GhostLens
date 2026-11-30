import ctypes
from ctypes import wintypes
import re
import sys
import threading
import time
import tkinter as tk
from typing import List, Optional
import keyboard

from config import config
from floating_hud import StealthHUD
from gemini_client import GeminiSolver, is_decision_model
from screen_capture import capture_manager

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02


def format_model_badge(model: str) -> str:
    """Compact stealth badge for the HUD when toggling models."""
    m = (model or "").strip().lower()
    if is_decision_model(m):
        ver = re.search(r"(\d+(?:\.\d+)?)", m)
        return f"D{ver.group(1)}" if ver else "DEC"
    short = re.sub(r"^gemini-", "", m)
    short = short.replace("-flash-lite", "FL").replace("-flash", "F").replace("-pro", "P")
    return short.upper()[:8] or "GEN"


class FullscreenQuizResolver:
    def __init__(self):
        # Hidden root window (no UI, no taskbar presence)
        self.root = tk.Tk()
        self.root.withdraw()

        self.models: List[str] = config.get_models()
        current_model = str(config.get("model", self.models[0])).strip()
        if current_model not in self.models:
            self.models.insert(0, current_model)
        self.model_index = self.models.index(current_model)

        self.solver = GeminiSolver(
            api_key=config.get("api_key", ""),
            model=current_model,
            decision_resolution=config.get("decision_image_resolution", "high"),
            decision_max_questions=config.get("decision_max_questions", 12),
            decision_max_options=config.get("decision_max_options", 12),
            decision_multi_threshold=config.get("decision_multi_threshold", 0.45),
            decision_multi_maybe_threshold=config.get("decision_multi_maybe_threshold", 0.35),
            decision_show_confidence=config.get("decision_show_confidence", False),
        )

        font_size = config.get("hud_font_size", 11)
        font_color = config.get("hud_font_color", "#94a3b8")
        self.hud = StealthHUD(self.root, font_size=font_size, font_color=font_color)

        self.is_processing = False
        self.running = True

        self._setup_hotkeys()
        self._start_mouse_listener()

        mouse_mode = str(config.get("mouse_double_click", "left")).lower()
        hk = str(config.get("hotkey", "g")).strip().upper()
        switch_hk = str(config.get("switch_model_hotkey", "f8")).strip().upper()
        print("=====================================================")
        print(" [GhostLens: Скрытый режим решения с экрана]")
        print(f" Активная модель    : {self.solver.model}")
        print(f" Доступные модели   : {', '.join(self.models)}")
        if mouse_mode in ("left", "right", "both"):
            btn_label = {"left": "Двойной клик ЛКМ", "right": "Двойной клик ПКМ", "both": "Двойной клик ЛКМ/ПКМ"}[mouse_mode]
            print(f" {btn_label:<18} — Скриншот экрана и ответ")
        if hk:
            print(f" Клавиша {hk:<10} — Скриншот экрана и ответ")
        if switch_hk:
            print(f" {switch_hk:<18} — Переключить модель")
        print(" Esc                — Мгновенно убрать ответ")
        print(" Ctrl+Shift+Q       — Полностью закрыть программу")
        print("=====================================================")

    def _setup_hotkeys(self):
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass

        hk = str(config.get("hotkey", "g")).strip().lower()
        switch_hk = str(config.get("switch_model_hotkey", "f8")).strip().lower()
        try:
            if hk:
                keyboard.add_hotkey(hk, lambda: self.root.after(0, self.trigger_solve), suppress=False)
            if switch_hk:
                keyboard.add_hotkey(switch_hk, lambda: self.root.after(0, self.cycle_model), suppress=False)
            keyboard.add_hotkey("esc", lambda: self.root.after(0, self.hud.hide), suppress=False)
            keyboard.add_hotkey("ctrl+shift+q", lambda: self.root.after(0, self.quit_app), suppress=False)
        except Exception as e:
            print(f"[Hotkeys Error] {e}")

    def cycle_model(self):
        """Cycles to the next configured model and shows a brief stealth HUD badge."""
        if not self.models:
            return
        if len(self.models) > 1:
            self.model_index = (self.model_index + 1) % len(self.models)
        new_model = self.models[self.model_index]
        self.solver.model = new_model
        config.set("model", new_model, save=True)
        badge = format_model_badge(new_model)
        print(f"[Model] Переключено на: {new_model} (HUD: {badge})")
        if not self.is_processing:
            self.hud.show_status(badge, auto_hide_seconds=1.6)

    def _start_mouse_listener(self):
        """
        Polls mouse button states via Win32 GetAsyncKeyState to detect double-clicks
        (Left / Right / Both) without blocking mouse input or requiring extra libraries.
        """
        mode = str(config.get("mouse_double_click", "left")).strip().lower()
        buttons: List[int] = []
        if mode in ("left", "both", "lmb"):
            buttons.append(VK_LBUTTON)
        if mode in ("right", "both", "rmb"):
            buttons.append(VK_RBUTTON)

        if not buttons:
            return

        def _poll_mouse():
            user32 = ctypes.windll.user32
            was_down = {vk: False for vk in buttons}
            last_click_time = {vk: 0.0 for vk in buttons}
            last_pos = {vk: (0, 0) for vk in buttons}
            pt = wintypes.POINT()

            while self.running:
                now = time.perf_counter()
                for vk in buttons:
                    is_down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
                    if is_down and not was_down[vk]:
                        user32.GetCursorPos(ctypes.byref(pt))
                        dt = now - last_click_time[vk]
                        dx = abs(pt.x - last_pos[vk][0])
                        dy = abs(pt.y - last_pos[vk][1])

                        # Double-click: within 60ms..360ms and cursor moved <= 12px
                        if 0.06 <= dt <= 0.36 and dx <= 12 and dy <= 12:
                            last_click_time[vk] = 0.0
                            self.root.after(0, self.trigger_solve)
                        else:
                            last_click_time[vk] = now
                            last_pos[vk] = (pt.x, pt.y)

                    was_down[vk] = is_down
                time.sleep(0.01)

        threading.Thread(target=_poll_mouse, daemon=True).start()

    def trigger_solve(self):
        """Instantly grabs full screen and sends to Gemini."""
        if self.is_processing:
            return

        img = capture_manager.capture_fullscreen()
        if not img:
            self.hud.show_error("Capture Err")
            return

        api_key = str(config.get("api_key", "")).strip()
        if not api_key or api_key == "YOUR_GEMINI_API_KEY":
            self.hud.show_error("No API key")
            return

        self.is_processing = True
        self.hud.show_loading()

        def _worker():
            try:
                clean_ans, err = self.solver.solve_image(img)
            except Exception as e:
                clean_ans, err = None, str(e)
            finally:
                self.is_processing = False
            self.root.after(0, lambda: self._on_solve_finished(clean_ans, err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_solve_finished(self, answer: Optional[str], info: Optional[str]):
        if answer:
            auto_hide = config.get("hud_auto_hide_seconds", 8)
            copy_clip = config.get("copy_to_clipboard", True)
            self.hud.show_result(answer, auto_hide_seconds=auto_hide, copy_clip=copy_clip)
        else:
            self.hud.show_error(info or "Err")

    def quit_app(self):
        self.running = False
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass
        sys.exit(0)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = FullscreenQuizResolver()
    app.run()

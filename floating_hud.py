import tkinter as tk
from typing import Optional

class StealthHUD:
    """
    Ultra-compact, borderless, transparent HUD.
    Displays:
    - Single letter or digit for multiple-choice tests.
    - Small words / short phrases for fill-in-the-blank (допишите / впишите) questions.
    Dynamically adjusts size while keeping anchored at the screen edge.
    """
    def __init__(self, root: tk.Tk, font_size: int = 10, font_color: str = "#94a3b8"):
        self.root = root
        self.font_size = font_size
        self.font_color = font_color

        self.hud = tk.Toplevel(self.root)
        self.hud.overrideredirect(True)
        self.hud.attributes("-topmost", True)

        # Transparent background key for Windows
        self.bg_color = "#010101"
        self.hud.configure(bg=self.bg_color)
        try:
            self.hud.attributes("-transparentcolor", self.bg_color)
        except Exception:
            pass

        self.auto_hide_timer = None
        self.current_answer = ""

        # Single minimal label with NO background and NO borders
        self.label = tk.Label(
            self.hud,
            text="",
            font=("Segoe UI", self.font_size, "bold"),
            fg=self.font_color,
            bg=self.bg_color,
            wraplength=250, # Clean text wrap for multi-word answers
            justify="right",
            cursor="hand2"
        )
        self.label.pack(fill="both", expand=True)

        # Click label to copy & dismiss immediately
        self.label.bind("<Button-1>", lambda e: self.on_click())
        self.hud.bind("<Button-1>", lambda e: self.on_click())

        self.hide()

    def _update_geometry(self):
        self.label.update_idletasks()
        self.hud.update_idletasks()

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        req_w = max(24, self.label.winfo_reqwidth() + 8)
        req_h = max(22, self.label.winfo_reqheight() + 4)

        # Anchored to the bottom-right corner (just above taskbar clock)
        x = screen_w - req_w - 8
        y = screen_h - req_h - 48

        self.hud.geometry(f"{req_w}x{req_h}+{x}+{y}")

    def show_loading(self):
        """Displays barely noticeable faint dot while Gemini thinks."""
        self._cancel_auto_hide()
        self.label.config(text="·", fg="#64748b", font=("Segoe UI", self.font_size, "bold"))
        self._update_geometry()
        self.hud.deiconify()
        self.hud.attributes("-topmost", True)

    def show_result(self, answer: str, auto_hide_seconds: int = 8, copy_clip: bool = True):
        """Displays either single letter/digit or small text for fill-in tasks."""
        self._cancel_auto_hide()
        self.current_answer = answer

        # Align left if multiline, right if single token
        align = "left" if "\n" in answer else "right"
        self.label.config(text=answer, fg=self.font_color, font=("Segoe UI", self.font_size, "bold"), justify=align)
        self._update_geometry()
        self.hud.deiconify()
        self.hud.attributes("-topmost", True)

        if copy_clip:
            self.copy_to_clipboard()

        if auto_hide_seconds > 0:
            self.auto_hide_timer = self.root.after(int(auto_hide_seconds * 1000), self.hide)

    def show_error(self, err_msg: str, auto_hide_seconds: int = 4):
        """Minimal error indicator (tiny red dot)."""
        self._cancel_auto_hide()
        self.label.config(text="!", fg="#ef4444", font=("Segoe UI", self.font_size, "bold"))
        self._update_geometry()
        self.hud.deiconify()
        self.hud.attributes("-topmost", True)

        if auto_hide_seconds > 0:
            self.auto_hide_timer = self.root.after(int(auto_hide_seconds * 1000), self.hide)

    def hide(self):
        self._cancel_auto_hide()
        self.hud.withdraw()

    def _cancel_auto_hide(self):
        if self.auto_hide_timer:
            self.root.after_cancel(self.auto_hide_timer)
            self.auto_hide_timer = None

    def copy_to_clipboard(self):
        if self.current_answer:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.current_answer)

    def on_click(self):
        self.copy_to_clipboard()
        self.hide()

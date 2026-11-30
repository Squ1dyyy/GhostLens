import json
import os
from typing import Any, Dict

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    "api_key": "",
    "model": "gemini-3.5-flash-lite",
    "models": [
        "gemini-3.5-flash-lite",
        "gemini-decision-1",
    ],
    "mouse_double_click": "left",
    "hotkey": "g",
    "switch_model_hotkey": "f8",
    "decision_image_resolution": "high",
    "decision_max_questions": 12,
    "decision_max_options": 12,
    "decision_multi_threshold": 0.45,
    "decision_multi_maybe_threshold": 0.35,
    "decision_show_confidence": False,
    "hud_font_size": 11,
    "hud_font_color": "#94a3b8",
    "hud_auto_hide_seconds": 30,
    "copy_to_clipboard": True,
}


class ConfigManager:
    def __init__(self, filepath: str = CONFIG_FILE):
        self.filepath = filepath
        self.data: Dict[str, Any] = DEFAULT_CONFIG.copy()
        self.load()

    def load(self) -> Dict[str, Any]:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    self.data.update(saved)
            except Exception as e:
                print(f"[Config] Error loading config: {e}")
        else:
            self.save()

        # Fallback to environment variable if api_key is empty or placeholder
        api_key = str(self.data.get("api_key", "")).strip()
        if not api_key or api_key == "YOUR_GEMINI_API_KEY":
            env_key = os.environ.get("GEMINI_API_KEY", "").strip()
            if env_key:
                self.data["api_key"] = env_key

        return self.data

    def save(self) -> bool:
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"[Config] Error saving config: {e}")
            return False

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default if default is not None else DEFAULT_CONFIG.get(key))

    def set(self, key: str, value: Any, save: bool = False) -> None:
        self.data[key] = value
        if save:
            self.save()

    def get_models(self) -> list:
        raw_models = self.data.get("models")
        models = [str(m).strip() for m in raw_models if str(m).strip()] if isinstance(raw_models, list) else []
        if not models:
            models = list(DEFAULT_CONFIG["models"])
        current = str(self.get("model", DEFAULT_CONFIG["model"])).strip()
        if current and current not in models:
            models.insert(0, current)
        return models


config = ConfigManager()

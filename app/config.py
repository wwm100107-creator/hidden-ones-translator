from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = APP_ROOT / "data"
CONFIG_PATH = DATA_DIR / "config.json"
CACHE_DB_PATH = DATA_DIR / "translation_cache.db"
USER_GLOSSARY_PATH = DATA_DIR / "user_glossary.json"


@dataclass
class AppConfig:
    # Translation provider: "google", "bing", "gemini", "openai", "ollama"
    provider: str = "google"
    # Optional AI provider settings
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"

    # OCR & capture settings
    use_gpu_dml: bool = True
    ocr_min_score: float = 0.55
    auto_interval_ms: int = 550
    diff_threshold: float = 2.8
    merge_paragraphs: bool = True
    exclude_overlay_from_capture: bool = True
    target_monitor_index: int = 1  # 1 = primary monitor in mss

    # Overlay visual settings
    overlay_opacity: int = 246  # 0..255 backdrop alpha (high opacity cleanly masks underlying Chinese text)
    font_family: str = "Segoe UI"
    min_font_size: int = 10
    max_font_size: int = 22
    show_original_on_subtitle: bool = False
    subtitle_dock_mode: bool = False  # False = In-Place (LagoFast style), True = Bottom Subtitle Dock

    # Selected capture region [x, y, w, h] in physical pixels relative to monitor, or None for full screen
    region: list[int] | None = None

    # Global hotkeys (Win32 RegisterHotKey names)
    hotkey_translate_once: str = "F8"
    hotkey_toggle_live: str = "F9"
    hotkey_select_region: str = "F10"
    hotkey_toggle_visibility: str = "F7"
    hotkey_solve_puzzle: str = "F6"

    # Control HUD position
    hud_x: int = 24
    hud_y: int = 24
    use_glossary: bool = True

    def save(self, path: Path = CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> AppConfig:
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            valid_fields = cls.__dataclass_fields__.keys()
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            return cls(**filtered)
        except (OSError, json.JSONDecodeError, TypeError):
            return cls()

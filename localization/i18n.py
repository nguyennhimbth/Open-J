import json
from pathlib import Path

from PySide6.QtCore import QObject, Signal


class I18nManager(QObject):
    locale_changed = Signal(str)

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(I18nManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        super().__init__()
        self._initialized = True
        self.current_locale = "en"
        self._translations = {}
        self.locales_dir = Path(__file__).resolve().parent / "resources"
        self._load_all_locales()

    def _load_all_locales(self):
        if not self.locales_dir.exists():
            return

        for filepath in sorted(self.locales_dir.glob("*.json")):
            locale_code = filepath.stem
            try:
                with filepath.open("r", encoding="utf-8") as f:
                    self._translations[locale_code] = json.load(f)
            except Exception as exc:
                print(f"Error loading locale {locale_code}: {exc}")

    def t(self, key: str) -> str:
        if key in self._translations.get(self.current_locale, {}):
            return self._translations[self.current_locale][key]
        if key in self._translations.get("en", {}):
            return self._translations["en"][key]
        return key

    def set_locale(self, locale_code: str):
        if locale_code != self.current_locale and locale_code in self._translations:
            self.current_locale = locale_code
            self.locale_changed.emit(self.current_locale)

    def get_available_locales(self) -> list:
        return list(self._translations.keys())


i18n = I18nManager()

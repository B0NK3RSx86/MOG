"""Einstellungen (QSettings) mit Standardwerten."""
import os

from PySide6.QtCore import QSettings, QStandardPaths

from mog import APP_NAME, APP_ORG
from mog.core import secrets

DEFAULTS = {
    "delete/permanent": False,
    "delete/remove_empty_dirs": True,
    "scan/skip_hidden": True,
    "startup/load_library": True,
    "audio/device": "",
    "ui/theme": "dark",
    "key/notation": "camelot",
    "rekordbox/autoload": False,
    "audio/backend": "auto",
    "update/auto": True,
    "update/last_check": 0.0,
    "update/skip": "",
    "update/interval": 6,          # Stunden zwischen zwei automatischen Prüfungen
    "update/notified": "",         # Version, für die schon benachrichtigt wurde
    "tools/ffmpeg": "",
    "tools/fpcalc": "",
    "online/contact": "",
    "online/discogs_token": "",
    "online/spotify_id": "",
    "online/spotify_secret": "",
    "online/acoustid_key": "",
    "bpm/range": "78–155",
    "bpm/round": True,
    "bpm/overwrite": False,
    "convert/preset": "mp3_320",
    "convert/out_dir": "",
    "convert/samplerate": 0,
    "dup/tags": True,
    "dup/identical": True,
    "dup/fingerprint": False,
    "dup/tolerance": 2.0,
    "dup/ignore_mix": False,
    "dup/threshold": 85,
    "dup/version_abs": 10.0,       # andere Version ab Längenabweichung (s) …
    "dup/version_pct": 5.0,        # … bzw. Prozent der Laufzeit (der größere Wert zählt)
    "dup/hide_versions": False,
    "dup/fp_background": True,     # Fingerabdrücke im Hintergrund vorberechnen
    "dj/analyze_tags": False,      # Analyse im rekordbox-/VirtualDJ-Fenster auch in die Datei-Tags schreiben
    "virtualdj/home": "",          # Home-Ordner von VirtualDJ (leer = automatisch suchen)
    "massedit/groups": "",         # eigene Aktionsgruppen (JSON)
    "massedit/last": "",           # zuletzt benutzte Aktionen (JSON)
    "covers/ask_after_scan": True, # nach dem Einlesen fragen, ob Cover gesucht werden sollen
    "covers/sources": "",          # gewählte Cover-Quellen (Komma-Liste, leer = alle verfügbaren)
    "covers/max_px": 1000,
    "covers/only_missing": True,
    "covers/folder_jpg": False,
    "folders/pattern": "",         # zuletzt benutztes Muster für „Ordner umbenennen“
}


class Settings:
    def __init__(self):
        self.q = QSettings(APP_ORG, APP_NAME)

    def get(self, key):
        default = DEFAULTS.get(key)
        if key in SECRET_KEYS:
            v = secrets.get(key)
            if v is not None:
                if not v and self.q.value(key):          # alter Klartext-Wert → in den Schlüsselbund holen
                    old = str(self.q.value(key))
                    if secrets.put(key, old):
                        self.q.remove(key)
                    return old
                return v
        v = self.q.value(key, default)
        if isinstance(default, bool):
            return v in (True, "true", "1", 1)
        if isinstance(default, int) and not isinstance(default, bool):
            try:
                return int(v)
            except (TypeError, ValueError):
                return default
        if isinstance(default, float):
            try:
                return float(v)
            except (TypeError, ValueError):
                return default
        return v if v is not None else ""

    def set(self, key, value):
        if key in SECRET_KEYS and secrets.put(key, str(value or "")):
            self.q.remove(key)                             # kein Klartext in den Einstellungen
            return
        self.q.setValue(key, value)

    def migrate_secrets(self):
        """Beim Start: Zugangsdaten aus den Einstellungen in den Schlüsselbund verschieben."""
        for key in SECRET_KEYS:
            if self.q.value(key):
                self.get(key)

    def value(self, key, default=None):
        return self.q.value(key, default)


# Zugangsdaten – liegen im Schlüsselbund des Systems statt im Klartext in den Einstellungen
SECRET_KEYS = ("online/discogs_token", "online/spotify_secret", "online/acoustid_key")


def data_dir():
    d = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    if not d:
        d = os.path.join(os.path.expanduser("~"), ".musicorganizer")
    os.makedirs(d, exist_ok=True)
    return d


def db_path():
    return os.path.join(data_dir(), "library.sqlite")

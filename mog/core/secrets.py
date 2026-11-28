"""Zugangsdaten (API-Schlüssel, Tokens) im Schlüsselbund des Betriebssystems ablegen.

Windows: Anmeldeinformationsverwaltung · macOS: Schlüsselbund. Ist kein Schlüsselbund verfügbar
(z. B. Linux ohne Secret Service), bleiben die Werte wie bisher in den Einstellungen.
"""
import logging

SERVICE = "MusicOrganizer"
log = logging.getLogger("mog.secrets")
_state = {"kr": None, "checked": False}


def keyring_backend():
    """Das keyring-Modul, wenn ein echter (sicherer) Schlüsselbund verfügbar ist, sonst None."""
    if _state["checked"]:
        return _state["kr"]
    _state["checked"] = True
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        name = type(kr).__module__ + "." + type(kr).__name__
        if isinstance(kr, fail.Keyring) or getattr(kr, "priority", 0) <= 0 or "null" in name.lower() \
                or "plaintext" in name.lower():
            log.info("Kein sicherer Schlüsselbund verfügbar (%s) – Zugangsdaten bleiben in den Einstellungen.",
                     name)
            return None
        _state["kr"] = keyring
        log.info("Zugangsdaten im Schlüsselbund: %s", name)
    except Exception as e:  # noqa: BLE001
        log.info("keyring nicht nutzbar: %s", e)
    return _state["kr"]


def get(key):
    """Wert aus dem Schlüsselbund ('' wenn nicht vorhanden); None, wenn kein Schlüsselbund da ist."""
    kr = keyring_backend()
    if kr is None:
        return None
    try:
        return kr.get_password(SERVICE, key) or ""
    except Exception as e:  # noqa: BLE001
        log.warning("Schlüsselbund lesen fehlgeschlagen (%s): %s", key, e)
        return None


def put(key, value):
    """Speichert (oder löscht bei leerem Wert). True bei Erfolg."""
    kr = keyring_backend()
    if kr is None:
        return False
    try:
        if value:
            kr.set_password(SERVICE, key, value)
        else:
            try:
                kr.delete_password(SERVICE, key)
            except Exception:  # noqa: BLE001  (war nicht vorhanden)
                pass
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("Schlüsselbund schreiben fehlgeschlagen (%s): %s", key, e)
        return False

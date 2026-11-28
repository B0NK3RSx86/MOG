"""Sicherheitstests (1.2.1): Schlüsselbund, Update-Prüfsumme/Adressen, sichere XML, Links."""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp

import keyring  # noqa: E402
from keyring.backend import KeyringBackend  # noqa: E402
from PySide6.QtCore import QCoreApplication  # noqa: E402

QCoreApplication.setOrganizationName("MOG-Test")
QCoreApplication.setApplicationName("MusicOrganizer-Security")
app = QCoreApplication([])


class MemKeyring(KeyringBackend):
    priority = 5
    store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, pw):
        self.store[(service, user)] = pw

    def delete_password(self, service, user):
        self.store.pop((service, user), None)


# --- 1) Zugangsdaten: Klartext aus alten Einstellungen wandert in den Schlüsselbund
from PySide6.QtCore import QSettings  # noqa: E402

from mog import APP_NAME, APP_ORG  # noqa: E402
q = QSettings(APP_ORG, APP_NAME)
q.setValue("online/discogs_token", "ALT-TOKEN-123")
q.sync()
keyring.set_keyring(MemKeyring())
from mog.core import secrets  # noqa: E402
from mog.ui.settings import Settings  # noqa: E402
s = Settings()
s.migrate_secrets()
assert MemKeyring.store[("MusicOrganizer", "online/discogs_token")] == "ALT-TOKEN-123"
assert QSettings(APP_ORG, APP_NAME).value("online/discogs_token") is None, "Klartext noch vorhanden"
assert s.get("online/discogs_token") == "ALT-TOKEN-123"
s.set("online/spotify_secret", "geheim")
assert QSettings(APP_ORG, APP_NAME).value("online/spotify_secret") is None
assert s.get("online/spotify_secret") == "geheim"
s.set("online/spotify_secret", "")
assert ("MusicOrganizer", "online/spotify_secret") not in MemKeyring.store
s.set("online/contact", "mail@example.org")                  # kein Geheimnis → normal gespeichert
assert QSettings(APP_ORG, APP_NAME).value("online/contact") == "mail@example.org"
print("Schlüsselbund OK")
# ohne Schlüsselbund: Rückfall auf Einstellungen
secrets._state.update(kr=None, checked=True)
s.set("online/acoustid_key", "K1")
assert s.get("online/acoustid_key") == "K1"
print("Rückfall ohne Schlüsselbund OK")

# --- 2) Updater: nur eigene Release-Adressen, Prüfsumme Pflicht und korrekt
from mog.core import updater  # noqa: E402
good = {"name": "MusicOrganizer-9.9.9-Windows-x64-Setup.exe",
        "url": updater.DOWNLOAD_PREFIX + "v9.9.9/MusicOrganizer-9.9.9-Windows-x64-Setup.exe", "size": 3}
for bad in ({**good, "url": "https://evil.example/x.exe", "sha256": "0" * 64},
            {**good, "name": "../../evil.exe", "sha256": "0" * 64},
            {**good, "sha256": ""}):
    try:
        updater.download(bad, tmp)
        raise AssertionError(f"angenommen: {bad}")
    except updater.UpdateError as e:
        print("abgewiesen:", str(e)[:70])


class FakeResp:
    def __init__(self, data, url):
        self.data, self.url, self.history, self.status_code = data, url, [], 200
        self.headers = {"Content-Length": str(len(data))}

    def iter_content(self, n):
        yield self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class FakeSession:
    def __init__(self, data, url):
        self.data, self.url = data, url

    def get(self, *a, **k):
        return FakeResp(self.data, self.url)


payload = b"MZ-installer"
ok_asset = {**good, "sha256": hashlib.sha256(payload).hexdigest()}
updater._session = lambda: FakeSession(payload, "https://release-assets.githubusercontent.com/x")
p = updater.download(ok_asset)
assert open(p, "rb").read() == payload and tempfile.gettempdir() in p
print("Download mit gültiger Prüfsumme OK:", p)
updater._session = lambda: FakeSession(b"MZ-manipuliert", "https://release-assets.githubusercontent.com/x")
try:
    updater.download(ok_asset)
    raise AssertionError("manipulierte Datei angenommen")
except updater.UpdateError as e:
    print("manipulierte Datei abgewiesen:", str(e)[:60])
updater._session = lambda: FakeSession(payload, "http://evil.example/x")
try:
    updater.download(ok_asset)
    raise AssertionError("Umleitung auf fremden Server angenommen")
except updater.UpdateError as e:
    print("fremde Umleitung abgewiesen:", e)
with open(p, "ab") as f:
    f.write(b"!")
assert not updater.verify_file(p, ok_asset["sha256"])
try:
    updater.launch_installer(p, ok_asset["sha256"])
    raise AssertionError("veränderte Datei gestartet")
except updater.UpdateError:
    print("Nachträglich veränderte Datei wird nicht gestartet")

# --- 3) Release-Infos: fremde Assets/Seiten werden verworfen
updater._session = lambda: type("S", (), {"get": lambda self, *a, **k: type("R", (), {
    "status_code": 200, "json": lambda self: {
        "tag_name": "v9.9.9", "html_url": "https://evil.example/", "body": "",
        "assets": [{"name": "a.exe", "browser_download_url": "https://evil.example/a.exe",
                    "digest": "sha256:" + "0" * 64},
                   {"name": good["name"], "browser_download_url": good["url"],
                    "digest": "sha256:" + "a" * 64}]}})()})()
info = updater.check_latest()
assert info["page"] == updater.RELEASES_PAGE and [a["name"] for a in info["assets"]] == [good["name"]]
assert info["assets"][0]["sha256"] == "a" * 64
print("Release-Infos gefiltert OK")
print("Sicherheitstests OK")

"""Update-Prüfung über die GitHub-Releases von MusicOrganizer.

Sicherheit: Es werden nur Dateien aus den Releases dieses Repositorys geladen (HTTPS, feste Adresse),
der Dateiname wird bereinigt, und jede Datei wird vor dem Start gegen die SHA-256-Prüfsumme geprüft,
die GitHub für das Release-Asset angibt. Stimmt sie nicht oder fehlt sie, wird nichts gestartet.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

import requests

from .fileops import system_tool

from mog import __version__

REPO = "B0NK3RSx86/MOG"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
TIMEOUT = 15
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
# Hosts, auf die GitHub Release-Downloads weiterleitet
_DOWNLOAD_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
                   "github-releases.githubusercontent.com")


class UpdateError(Exception):
    pass


def parse_version(v):
    """'v0.2.10' -> (0, 2, 10). Unbekannte Teile zählen als 0."""
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_newer(remote, local=__version__):
    return parse_version(remote) > parse_version(local)


def _session():
    s = requests.Session()
    s.headers["User-Agent"] = f"MusicOrganizer-MOG/{__version__}"
    s.headers["Accept"] = "application/vnd.github+json"
    return s


def check_latest():
    """Fragt die neueste veröffentlichte Version ab.

    Gibt dict(version, tag, notes, page, assets=[{name, url, size}]) zurück.
    """
    try:
        r = _session().get(API_LATEST, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise UpdateError(f"Keine Verbindung zu GitHub: {e}") from e
    if r.status_code == 404:
        raise UpdateError("Noch keine veröffentlichte Version gefunden.")
    if r.status_code == 403:
        raise UpdateError("GitHub hat die Anfrage vorübergehend begrenzt – bitte später erneut versuchen.")
    if r.status_code >= 400:
        raise UpdateError(f"GitHub-Fehler {r.status_code}")
    d = r.json()
    tag = d.get("tag_name", "")
    page = d.get("html_url") or ""
    if not page.startswith(RELEASES_PAGE + "/"):
        page = RELEASES_PAGE
    assets = []
    for a in d.get("assets", []):
        name, url = a.get("name", ""), a.get("browser_download_url", "")
        if not _SAFE_NAME.match(name) or not url.startswith(DOWNLOAD_PREFIX):
            continue                       # fremde Adresse oder merkwürdiger Dateiname → ignorieren
        digest = a.get("digest") or ""
        assets.append({"name": name, "url": url, "size": a.get("size", 0),
                       "sha256": digest[7:].lower() if digest.startswith("sha256:") else ""})
    return {
        "version": ".".join(str(x) for x in parse_version(tag)),
        "tag": tag,
        "notes": d.get("body") or "",
        "page": page,
        "assets": assets,
    }


def mac_arch():
    """Echte Prozessor-Architektur – auch wenn MOG per Rosetta (Intel-Version) läuft."""
    arch = platform.machine().lower()
    if arch == "x86_64":
        try:
            out = subprocess.run([system_tool("sysctl"), "-n", "sysctl.proc_translated"], capture_output=True,
                                 text=True, timeout=5).stdout.strip()
            if out == "1":
                return "arm64"
        except Exception:
            pass
    return "arm64" if arch in ("arm64", "aarch64") else "x86_64"


def pick_asset(assets):
    """Wählt das passende Paket für dieses System."""
    names = {a["name"]: a for a in assets}
    if sys.platform.startswith("win"):
        for n, a in names.items():
            if n.endswith("-Setup.exe"):
                return a
        for n, a in names.items():
            if "Windows" in n and n.endswith(".zip"):
                return a
    elif sys.platform == "darwin":
        arch = mac_arch()
        for want in (f"-macOS-{arch}.dmg", "-macOS-x86_64.dmg"):
            for n, a in names.items():
                if n.endswith(want):
                    return a
    return None


def _check_url(url):
    u = urlparse(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in _DOWNLOAD_HOSTS:
        raise UpdateError(f"Unerwartete Download-Adresse: {u.scheme}://{u.hostname}")


def download(asset, dest_dir=None, progress=None, cancel=None):
    """Lädt ein Paket herunter und prüft die SHA-256-Prüfsumme. progress(geladen, gesamt).

    Die Datei landet in einem privaten temporären Ordner (dest_dir=None) bzw. in dest_dir.
    Gibt den Dateipfad zurück; bei falscher oder fehlender Prüfsumme UpdateError."""
    name = asset.get("name", "")
    if not _SAFE_NAME.match(name) or not asset.get("url", "").startswith(DOWNLOAD_PREFIX):
        raise UpdateError("Ungültiges Update-Paket.")
    want = (asset.get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", want):
        raise UpdateError("GitHub liefert für dieses Paket keine Prüfsumme – automatische Installation "
                          "abgebrochen. Bitte über die Download-Seite laden.")
    if dest_dir is None:
        dest_dir = tempfile.mkdtemp(prefix="mog-update-")      # nur für den Benutzer lesbar
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, name)
    tmp = path + ".part"
    h = hashlib.sha256()
    try:
        with _session().get(asset["url"], stream=True, timeout=TIMEOUT) as r:
            _check_url(r.url)
            for resp in r.history:
                _check_url(resp.url)
            if r.status_code >= 400:
                raise UpdateError(f"Download fehlgeschlagen (HTTP {r.status_code})")
            total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
            done = 0
            with open(tmp, "wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    if cancel is not None and cancel.is_set():
                        raise UpdateError("Abgebrochen")
                    fh.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        if h.hexdigest() != want:
            raise UpdateError("Die Prüfsumme des heruntergeladenen Pakets stimmt nicht – die Datei ist "
                              "beschädigt oder wurde verändert. Sie wurde verworfen.")
        os.replace(tmp, path)
        return path
    except requests.RequestException as e:
        raise UpdateError(f"Download fehlgeschlagen: {e}") from e
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def verify_file(path, sha256):
    """Prüft eine Datei erneut unmittelbar vor dem Start."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == (sha256 or "").lower()


def publish_copy(path, dest_dir):
    """Legt eine Kopie (z. B. die portable ZIP) zusätzlich im Download-Ordner ab."""
    os.makedirs(dest_dir, exist_ok=True)
    dst = os.path.join(dest_dir, os.path.basename(path))
    shutil.copy2(path, dst)
    return dst


def launch_installer(path, sha256=None):
    """Startet den Installer (Windows) bzw. öffnet das DMG (macOS) – nur nach erneuter Prüfung."""
    if sha256 is not None and not verify_file(path, sha256):
        raise UpdateError("Die Datei wurde nach dem Download verändert – Start abgebrochen.")
    if sys.platform.startswith("win"):
        if path.lower().endswith(".exe"):
            # Inno Setup: vorhandene Installation wird ersetzt, MOG danach neu gestartet
            subprocess.Popen([path, "/SP-", "/CLOSEAPPLICATIONS"], close_fds=True)
        else:
            os.startfile(os.path.dirname(path))  # portable ZIP: Ordner zeigen
    elif sys.platform == "darwin":
        subprocess.Popen([system_tool("open"), path])
    else:
        subprocess.Popen([system_tool("xdg-open"), os.path.dirname(path)])


def cleanup_old_downloads(max_age_days=1):
    """Entfernt Update-Pakete früherer Updates aus dem Temp-Ordner (je ~100 MB)."""
    import time
    base = tempfile.gettempdir()
    try:
        names = os.listdir(base)
    except OSError:
        return 0
    removed = 0
    for n in names:
        if not n.startswith("mog-update-"):
            continue
        p = os.path.join(base, n)
        try:
            if os.path.isdir(p) and not os.path.islink(p) and time.time() - os.path.getmtime(p) > max_age_days * 86400:
                shutil.rmtree(p, ignore_errors=True)
                removed += 1
        except OSError:
            pass
    return removed

"""Cover für viele Titel automatisch suchen und laden.

Quellen (jede einzeln abschaltbar, Reihenfolge = Vorrang bei gleich guten Treffern):

* **Cover Art Archive** über MusicBrainz – frei, ohne Schlüssel, bis 1200 px (1 Anfrage/s)
* **iTunes** (Apple Search API) – ohne Schlüssel, Bilder bis 1400 px
* **Deezer** – ohne Schlüssel, 1000 px
* **Discogs** – persönlicher Token nötig, meist 600 px
* **Spotify** – Client-ID/Secret nötig, 640 px

Jeder Treffer bekommt eine Bewertung 0–100 (Artist, Titel, Album, Länge). Sichere Treffer werden
automatisch übernommen, unsichere zur Prüfung vorgelegt. Titel desselben Albums werden nur einmal
gesucht. Bilder werden auf eine Höchstgröße verkleinert (JPEG), damit die Dateien nicht unnötig wachsen.

Hinweis: Die Bilder unterliegen den Rechten der jeweiligen Anbieter – gedacht für die private Sammlung.
"""
import difflib
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field

import requests

from mog.online import providers as prov

SOURCES = {
    "caa": "Cover Art Archive (MusicBrainz)",
    "itunes": "iTunes",
    "deezer": "Deezer",
    "discogs": "Discogs",
    "spotify": "Spotify",
}
DEFAULT_ORDER = ["caa", "itunes", "deezer", "discogs", "spotify"]
AUTO_SCORE = 85          # ab hier automatisch übernehmen
MIN_SCORE = 60           # darunter gar nicht anbieten
MAX_BYTES = 15_000_000   # größere Downloads werden verworfen


@dataclass
class Candidate:
    source: str
    url: str
    artist: str = ""
    title: str = ""
    album: str = ""
    duration: float = 0.0
    size_hint: int = 0           # erwartete Kantenlänge in px (0 = unbekannt)
    score: int = 0
    fallback_urls: list = field(default_factory=list)


@dataclass
class CoverJob:
    """Eine Suche – ein Titel oder alle Titel eines Albums."""
    key: str
    track_ids: list
    artist: str
    title: str
    album: str = ""
    duration: float = 0.0
    label: str = ""                       # Anzeige
    status: str = "open"                  # auto | review | none | error
    candidates: list = field(default_factory=list)
    image: tuple = None                   # (bytes, mime, breite, höhe) des gewählten Covers
    chosen: int = -1                      # Index in candidates
    error: str = ""


# --------------------------------------------------------------------------
# Vergleich
# --------------------------------------------------------------------------
_FEAT = re.compile(r"\s*[\(\[]?\b(feat\.?|ft\.?|featuring|with)\b.*$", re.IGNORECASE)
_BRACKETS = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = s.replace("&", " and ").replace("’", "'")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if (len(a) > 3 and a in b) or (len(b) > 3 and b in a):
        return 0.92
    ta, tb = set(a.split()), set(b.split())
    tok = len(ta & tb) / max(1, min(len(ta), len(tb)))
    return max(difflib.SequenceMatcher(None, a, b).ratio(), tok * 0.95)


def _title_sim(a, b):
    full = _sim(a, b)
    bare = _sim(_BRACKETS.sub("", _FEAT.sub("", a or "")), _BRACKETS.sub("", _FEAT.sub("", b or "")))
    return max(full, bare * 0.97)


def _artist_sim(a, b):
    full = _sim(a, b)
    first_a = re.split(r",| & | x | vs\.? | feat\.? | ft\.? ", a or "", flags=re.IGNORECASE)[0]
    first_b = re.split(r",| & | x | vs\.? | feat\.? | ft\.? ", b or "", flags=re.IGNORECASE)[0]
    return max(full, _sim(first_a, first_b) * 0.95)


def score(job, cand):
    """0–100: wie gut passt ein Treffer zum gesuchten Titel/Album?"""
    if job.title:
        s = 0.45 * _artist_sim(job.artist, cand.artist) + 0.45 * _title_sim(job.title, cand.title)
        if job.album and cand.album:
            s += 0.10 * _sim(job.album, cand.album)
        else:
            s += 0.05
    else:                               # Album-Suche ohne Titel
        s = 0.5 * _artist_sim(job.artist, cand.artist) + 0.5 * _sim(job.album, cand.album)
    s *= 100
    if job.duration and cand.duration:
        d = abs(job.duration - cand.duration)
        s += 5 if d <= 3 else (-15 if d > 12 else 0)
    if cand.size_hint and cand.size_hint < 300:
        s -= 10
    return int(max(0, min(100, round(s))))


# --------------------------------------------------------------------------
# Quellen
# --------------------------------------------------------------------------
_lock = threading.Lock()
_last = {}


def _wait(source, gap):
    with _lock:
        d = time.time() - _last.get(source, 0.0)
        if d < gap:
            time.sleep(gap - d)
        _last[source] = time.time()


def _get_json(url, params, contact, name, gap=0.25):
    _wait(name, gap)
    try:
        r = prov._session(contact).get(url, params=params, timeout=prov.TIMEOUT)
    except requests.RequestException as e:
        raise prov.ProviderError(f"{name} nicht erreichbar: {e}") from e
    return prov._check(r, name)


def search_caa(job, cfg):
    res = prov.musicbrainz_search(job.artist, job.title or job.album, cfg.get("contact", ""), limit=8)
    out = []
    for r in res:
        rid = (r.extra or {}).get("release_id")
        if not rid:
            continue
        base = f"https://coverartarchive.org/release/{rid}/front"
        out.append(Candidate("caa", f"{base}-1200", r.artist, r.title if job.title else r.album, r.album,
                             r.duration, 1200, [f"{base}-500"]))
    return out


def search_itunes(job, cfg):
    term = f"{job.artist} {job.title or job.album}".strip()
    data = _get_json("https://itunes.apple.com/search",
                     {"term": term, "entity": "song" if job.title else "album", "limit": 10,
                      "country": cfg.get("country", "DE")}, cfg.get("contact", ""), "iTunes", 0.5)
    out = []
    for it in data.get("results", []):
        art = it.get("artworkUrl100") or ""
        if not art:
            continue
        big = art.replace("100x100bb", "1400x1400bb")
        out.append(Candidate("itunes", big, it.get("artistName", ""), it.get("trackName", "") or
                             it.get("collectionName", ""), it.get("collectionName", ""),
                             (it.get("trackTimeMillis") or 0) / 1000.0, 1400,
                             [art.replace("100x100bb", "600x600bb")]))
    return out


def search_deezer(job, cfg):
    if job.title:
        q = f'artist:"{job.artist}" track:"{job.title}"' if job.artist else job.title
        data = _get_json("https://api.deezer.com/search", {"q": q, "limit": 10}, cfg.get("contact", ""), "Deezer")
    else:
        data = _get_json("https://api.deezer.com/search/album", {"q": f'artist:"{job.artist}" album:"{job.album}"',
                                                                   "limit": 10}, cfg.get("contact", ""), "Deezer")
    if isinstance(data, dict) and data.get("error"):
        raise prov.ProviderError(f"Deezer: {data['error'].get('message', 'Fehler')}")
    out = []
    for it in data.get("data", []):
        alb = it.get("album") or it
        url = alb.get("cover_xl") or alb.get("cover_big")
        if not url:
            continue
        out.append(Candidate("deezer", url, (it.get("artist") or {}).get("name", ""),
                             it.get("title", "") if job.title else alb.get("title", ""), alb.get("title", ""),
                             float(it.get("duration") or 0), 1000 if alb.get("cover_xl") else 500))
    return out


def search_discogs(job, cfg):
    if not cfg.get("discogs_token"):
        return []
    res = prov.discogs_search(job.artist, job.title, cfg["discogs_token"], cfg.get("contact", ""), limit=8)
    out = []
    for r in res:
        if r.cover_url and not r.cover_url.endswith("spacer.gif"):
            out.append(Candidate("discogs", r.cover_url, r.albumartist or r.artist, r.title or r.album, r.album,
                                 0.0, 600))
    return out


def search_spotify(job, cfg):
    if not (cfg.get("spotify_id") and cfg.get("spotify_secret")):
        return []
    res = prov.spotify_search(job.artist, job.title or job.album, cfg["spotify_id"], cfg["spotify_secret"], limit=8)
    out = []
    for r in res:
        if r.cover_url:
            out.append(Candidate("spotify", r.cover_url, r.artist, r.title, r.album, r.duration, 640))
    return out


SEARCH = {"caa": search_caa, "itunes": search_itunes, "deezer": search_deezer, "discogs": search_discogs,
          "spotify": search_spotify}


def available_sources(cfg):
    """Quellen, die mit den vorhandenen Zugangsdaten nutzbar sind."""
    out = ["caa", "itunes", "deezer"]
    if cfg.get("discogs_token"):
        out.append("discogs")
    if cfg.get("spotify_id") and cfg.get("spotify_secret"):
        out.append("spotify")
    return out


def find_candidates(job, sources, cfg, enough=AUTO_SCORE + 5):
    """Fragt die Quellen der Reihe nach; hört auf, sobald ein sehr guter Treffer da ist."""
    found, errors = [], []
    for i, src in enumerate(sources):
        fn = SEARCH.get(src)
        if fn is None:
            continue
        try:
            cands = fn(job, cfg)
        except prov.ProviderError as e:
            errors.append(str(e))
            continue
        except Exception as e:  # noqa: BLE001 – eine kaputte Antwort darf die Suche nicht beenden
            errors.append(f"{SOURCES.get(src, src)}: {type(e).__name__}")
            continue
        for c in cands:
            c.score = score(job, c) - i      # leichter Vorrang für frühere Quellen
        found += [c for c in cands if c.score >= MIN_SCORE]
        if any(c.score >= enough for c in found):
            break
    found.sort(key=lambda c: -c.score)
    # gleiche Bild-Adresse nur einmal
    seen, uniq = set(), []
    for c in found:
        if c.url not in seen:
            seen.add(c.url)
            uniq.append(c)
    return uniq, errors


# --------------------------------------------------------------------------
# Bilder
# --------------------------------------------------------------------------
def download(url, contact=""):
    if not url or not url.startswith("https://"):
        return None
    try:
        r = prov._session(contact).get(url, timeout=prov.TIMEOUT, stream=True)
        if r.status_code != 200:
            return None
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip()
        data = b""
        for chunk in r.iter_content(65536):
            data += chunk
            if len(data) > MAX_BYTES:
                return None
    except requests.RequestException:
        return None
    if not data:
        return None
    return data, (ctype if ctype.startswith("image/") else "image/jpeg")


def prepare(data, max_px=1000, min_px=300):
    """Prüft und verkleinert ein Bild. Gibt (bytes, mime, breite, höhe) oder None zurück."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage
    img = QImage()
    if not img.loadFromData(QByteArray(data)) or img.isNull():
        return None
    w, h = img.width(), img.height()
    if min(w, h) < min_px:
        return None
    is_jpeg = data[:3] == b"\xff\xd8\xff"
    is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
    if max_px and max(w, h) > max_px:
        img = img.scaled(max_px, max_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    elif is_jpeg or is_png:
        return data, ("image/jpeg" if is_jpeg else "image/png"), w, h
    if img.hasAlphaChannel():
        img = img.convertToFormat(QImage.Format_RGB32)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG", 90)
    buf.close()
    return bytes(ba), "image/jpeg", img.width(), img.height()


def load_candidate(cand, contact="", max_px=1000, min_px=300):
    for url in [cand.url] + list(cand.fallback_urls):
        got = download(url, contact)
        if got:
            img = prepare(got[0], max_px, min_px)
            if img:
                return img
    return None


# --------------------------------------------------------------------------
# Gesamtsuche
# --------------------------------------------------------------------------
def make_jobs(tracks, group_albums=True):
    """Titel zu Suchaufträgen bündeln: gleiches Album im selben Ordner = ein Auftrag."""
    import os
    jobs, by_key = [], {}
    for t in tracks:
        artist = t.albumartist or t.artist or ""
        album = (t.album or "").strip()
        if group_albums and album and norm(album) not in ("", "unknown", "unbekannt"):
            key = f"A|{norm(album)}|{os.path.normcase(t.folder)}"     # Compilations: Artist egal
        else:
            key = f"T|{t.id}"
        j = by_key.get(key)
        if j is None:
            title = t.title or os.path.splitext(t.filename)[0]
            j = CoverJob(key, [], artist if key.startswith("A|") else (t.artist or artist), title, album,
                         t.duration or 0.0,
                         label=f"{t.artist} – {title}".strip(" –"))
            by_key[key] = j
            jobs.append(j)
        j.track_ids.append(t.id)
    for j in jobs:
        if len(j.track_ids) > 1:
            j.label = f"{j.artist} – {j.album} ({len(j.track_ids)} Titel)"
            j.duration = 0.0
    return jobs


def run(jobs, sources, cfg, progress=None, cancel=None, max_px=1000, min_px=300, prefetch_review=True):
    """Sucht und lädt für alle Aufträge. Füllt status/candidates/image der Aufträge."""
    total = len(jobs)
    contact = cfg.get("contact", "")
    for n, job in enumerate(jobs):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(n, total, job.label)
        try:
            job.candidates, errs = find_candidates(job, sources, cfg)
        except Exception as e:  # noqa: BLE001
            job.status, job.error = "error", str(e)
            continue
        if not job.candidates:
            job.status = "error" if errs and len(errs) >= len(sources) else "none"
            job.error = "; ".join(errs[:2])
            continue
        best = job.candidates[0]
        if best.score < AUTO_SCORE and not prefetch_review:
            job.status = "review"
            continue
        for i, cand in enumerate(job.candidates[:3]):
            img = load_candidate(cand, contact, max_px, min_px)
            if img:
                job.image, job.chosen = img, i
                break
        if job.image is None:
            job.status = "none"
            job.error = "Bild nicht ladbar oder zu klein"
        else:
            job.status = "auto" if job.candidates[job.chosen].score >= AUTO_SCORE else "review"
    if progress:
        progress(total, total, "")
    return jobs

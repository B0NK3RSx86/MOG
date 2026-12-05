"""Tests 1.5.0: Cover-Download (ohne Netz, mit nachgebildeten Diensten) und Ordner umbenennen.

Aufruf: QT_QPA_PLATFORM=offscreen python tests/test_v150.py <samples-ordner>
"""
import glob
import os
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from mog.core import covers, folders as F, tags  # noqa: E402
from mog.core.library import Library  # noqa: E402
from mog.core.track import Track  # noqa: E402
from mog.online import providers as prov  # noqa: E402

app = QGuiApplication(sys.argv)
samples = sys.argv[1]
work = tempfile.mkdtemp()


def make_img(w, h, fmt="JPEG", color="#FF4D6D"):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor(color))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, fmt)
    return bytes(ba)


# ================================================================ Bewertung
J = covers.CoverJob("k", [1], "Daft Punk", "One More Time", "Discovery", 320.0)
good = covers.Candidate("itunes", "https://x/1", "Daft Punk", "One More Time", "Discovery", 321.0, 1400)
radio = covers.Candidate("itunes", "https://x/2", "Daft Punk", "One More Time (Radio Edit)", "One More Time", 0, 600)
other = covers.Candidate("itunes", "https://x/3", "Romanthony", "Hold On", "Instinctual", 300, 600)
feat = covers.Candidate("deezer", "https://x/4", "Daft Punk, Romanthony", "One More Time", "", 0, 1000)
s_good, s_radio, s_other, s_feat = (covers.score(J, c) for c in (good, radio, other, feat))
print("Bewertungen:", s_good, s_radio, s_other, s_feat)
assert s_good >= 95 and s_radio >= covers.AUTO_SCORE and s_other < covers.MIN_SCORE and s_feat >= covers.AUTO_SCORE
J2 = covers.CoverJob("k", [1], "Daft Punk", "One More Time", "", 320.0)
assert covers.score(J2, covers.Candidate("x", "u", "Daft Punk", "One More Time", "", 400.0)) < s_good, \
    "Längenunterschied soll abwerten"
assert covers.norm("Beyoncé & Jay-Z") == "beyonce and jay z"
assert covers._title_sim("Song (feat. X) [Extended Mix]", "Song") > 0.9

# ================================================================ Aufträge bündeln
ts = [Track(id=1, path="/m/A/01.mp3", artist="A", title="t1", album="Alb", albumartist="A"),
      Track(id=2, path="/m/A/02.mp3", artist="A feat. B", title="t2", album="Alb", albumartist="A"),
      Track(id=3, path="/m/B/x.mp3", artist="C", title="Single"),
      Track(id=4, path="/m/B/y.mp3", artist="D", title="", album="")]
jobs = covers.make_jobs(ts)
assert [j.track_ids for j in jobs] == [[1, 2], [3], [4]], [j.track_ids for j in jobs]
assert jobs[0].label.endswith("(2 Titel)") and jobs[2].title == "y"
assert [len(j.track_ids) for j in covers.make_jobs(ts, group_albums=False)] == [1, 1, 1, 1]

# ================================================================ Bilder vorbereiten
big = make_img(2000, 1800)
out = covers.prepare(big, 1000, 300)
assert out[1] == "image/jpeg" and max(out[2], out[3]) == 1000, out[1:]
small = make_img(200, 200)
assert covers.prepare(small, 1000, 300) is None, "zu kleine Bilder ablehnen"
png = make_img(600, 600, "PNG")
p = covers.prepare(png, 1000, 300)
assert p[0] == png and p[1] == "image/png", "passende Bilder unverändert übernehmen"
assert covers.prepare(b"kein Bild", 1000, 300) is None
assert covers.prepare(png, 0, 300)[0] == png, "Original bei max_px 0"

# ================================================================ Dienste (nachgebildet)
calls = []
IMG = {"https://img/itunes1400.jpg": make_img(1400, 1400), "https://img/itunes600.jpg": make_img(600, 600),
       "https://img/deezer.jpg": make_img(1000, 1000, color="#3DDC97"), "https://img/tiny.jpg": make_img(100, 100)}


class Resp:
    def __init__(self, status, js=None, content=b"", ctype="application/json"):
        self.status_code, self._js, self.content = status, js, content
        self.headers = {"Content-Type": ctype}

    def json(self):
        return self._js

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class Sess:
    headers = {}

    def get(self, url, params=None, timeout=None, stream=False):
        calls.append((url, dict(params or {})))
        if url.startswith("https://itunes.apple.com/search"):
            term = params["term"]
            if "Unbekannt" in term:
                return Resp(200, {"results": []})
            return Resp(200, {"results": [
                {"artistName": "Daft Punk", "trackName": "One More Time", "collectionName": "Discovery",
                 "trackTimeMillis": 320000, "artworkUrl100": "https://img/itunes100x100bb.jpg"},
                {"artistName": "Daft Punk", "trackName": "Aerodynamic", "collectionName": "Discovery",
                 "trackTimeMillis": 212000, "artworkUrl100": "https://img/x100x100bb.jpg"}]})
        if url.startswith("https://api.deezer.com/search"):
            if "Fehler" in params["q"]:
                return Resp(500)
            return Resp(200, {"data": [{"title": "Hold On", "duration": 200, "artist": {"name": "Romanthony"},
                                        "album": {"title": "Hold On", "cover_xl": "https://img/deezer.jpg"}}]})
        if url in IMG or url.replace("1400x1400bb", "1400").replace("600x600bb", "600") in IMG:
            key = url.replace("itunes1400x1400bb", "itunes1400").replace("itunes600x600bb", "itunes600")
            data = IMG.get(key) or IMG.get(url)
            return Resp(200, content=data, ctype="image/jpeg")
        return Resp(404)


prov._session = lambda contact="": Sess()
IMG["https://img/itunes1400x1400bb.jpg"] = IMG["https://img/itunes1400.jpg"]
jobs = covers.make_jobs([
    Track(id=10, path="/m/a.mp3", artist="Daft Punk", title="One More Time", album="Discovery", duration=320),
    Track(id=11, path="/m/b.mp3", artist="Unbekannt", title="Gibt es nicht"),
    Track(id=12, path="/m/c.mp3", artist="Romanthony", title="Hold On", duration=200),
    Track(id=13, path="/m/d.mp3", artist="Fehler", title="Unbekannt")])
prog = []
covers.run(jobs, ["itunes", "deezer"], {"contact": ""}, progress=lambda d, n, t: prog.append(d), max_px=1000)
st = [(j.status, j.candidates[j.chosen].source if j.image else "") for j in jobs]
print("Ergebnis:", st, [j.error for j in jobs])
assert st[0] == ("auto", "itunes") and jobs[0].image[2] == 1000, "iTunes 1400 px → auf 1000 px verkleinert"
assert st[1][0] == "none"
assert st[2] == ("auto", "deezer")
assert st[3][0] in ("none", "error")
assert prog[-1] == len(jobs)
assert not any("deezer" in u for u, _p in calls[:2]), "nach sicherem iTunes-Treffer kein Deezer mehr"
# Abbruch
ev = threading.Event()
ev.set()
jj = covers.make_jobs([Track(id=20, path="/m/z.mp3", artist="Daft Punk", title="One More Time")])
covers.run(jj, ["itunes"], {}, cancel=ev)
assert jj[0].status == "open"
# Quellen ohne Zugangsdaten
assert covers.available_sources({}) == ["caa", "itunes", "deezer"]
assert covers.available_sources({"discogs_token": "x", "spotify_id": "a", "spotify_secret": "b"})[-2:] == \
    ["discogs", "spotify"]
assert covers.search_spotify(J, {}) == [] and covers.search_discogs(J, {}) == []
# nur https
assert covers.download("http://unsicher/bild.jpg") is None
print("Cover-Download OK")

# ================================================================ Ordner: Namen
alb = [Track(id=1, path="/m/x/01.mp3", artist="A", albumartist="", album="Best Of", year="2001", genre="House"),
       Track(id=2, path="/m/x/02.mp3", artist="B", albumartist="", album="Best Of", year="2001", genre="House")]
name, mixed = F.render_name("%albumartist% - %album% (%year%)", alb, "/m/x")
assert name == "Various Artists - Best Of (2001)" and mixed == [], (name, mixed)
name, mixed = F.render_name("%artist% - %album%", alb, "/m/x")
assert mixed == ["artist"], mixed
name, _ = F.render_name("%album% [%label%] (%year%) %_folder%", [Track(id=3, path="/m/old/1.mp3", album="AC/DC")],
                        "/m/old")
assert name == "AC-DC old", name
assert F.folder_of("/a/b/c/d.mp3", 1) == "/a/b/c" and F.folder_of("/a/b/c/d.mp3", 2) == "/a/b"
g = F.group_tracks([Track(id=1, path="/a/b/c.mp3"), Track(id=2, path="/a/b/d.mp3"), Track(id=3, path="/x.mp3")])
assert list(g) == ["/a/b"], g
assert F.moved_path("/m/old/sub/a.mp3", "/m/old", "/m/neu") == os.path.join("/m/neu", "sub", "a.mp3")
assert F.moved_path("/m/older/a.mp3", "/m/old", "/m/neu") is None, "Präfix nur an Ordnergrenzen"

# ================================================================ Ordner: prüfen und umbenennen
base = os.path.join(work, "music")
for d in ("Alt 1", "Alt 2", "Schon da", os.path.join("Alt 1", "CD2")):
    os.makedirs(os.path.join(base, d), exist_ok=True)
probs = F.check([(os.path.join(base, "Alt 1"), "Neu"), (os.path.join(base, "Alt 2"), "Neu"),
                 (os.path.join(base, "Schon da"), "Alt 1"), (os.path.join(base, "Alt 2"), "a/b"),
                 (os.path.join(base, "Alt 2"), ""), (os.path.join(base, "Gibts nicht"), "X")])
assert probs == {0: "Gleicher neuer Name wie ein anderer Ordner", 1: "Gleicher neuer Name wie ein anderer Ordner",
                 2: "Einen Ordner mit diesem Namen gibt es schon", 3: "Ungültige Zeichen im Namen",
                 4: "Leerer Name", 5: "Ordner nicht gefunden"}, probs
order = F.order_for_rename([(os.path.join(base, "Alt 1"), "x"), (os.path.join(base, "Alt 1", "CD2"), "y")])
assert order[0][0].endswith("CD2"), "tiefste Ordner zuerst"

# echte Dateien + Bibliothek
mp3 = sorted(glob.glob(os.path.join(samples, "**", "*.mp3"), recursive=True))[:2]
for i, f in enumerate(mp3):
    shutil.copy(f, os.path.join(base, "Alt 1", f"{i}.mp3"))
shutil.copy(mp3[0], os.path.join(base, "Alt 1", "CD2", "c.mp3"))
with open(os.path.join(base, "Alt 1", "cover.jpg"), "wb") as fh:
    fh.write(make_img(500, 500))
lib = Library(os.path.join(work, "lib.sqlite"))
lib.add_root(os.path.join(base, "Alt 1", "CD2"))
lib.add_root(base)
trs = [tags.read_track(os.path.join(base, "Alt 1", n)) for n in ("0.mp3", "1.mp3", os.path.join("CD2", "c.mp3"))]
lib.upsert([t for t in trs if t])
old_dir = os.path.join(base, "Alt 1")
new_dir = os.path.join(base, "Neu 1")
F.rename_dir(old_dir, new_dir)
changed = lib.rename_folder(old_dir, new_dir)
assert len(changed) == 3, changed
paths = sorted(t.path for t in lib.load_all())
assert all(p.startswith(new_dir + os.sep) for p in paths), paths
assert all(os.path.exists(p) for p in paths)
assert os.path.exists(os.path.join(new_dir, "cover.jpg")), "andere Dateien bleiben im Ordner"
assert os.path.join(new_dir, "CD2") in lib.roots() and base in lib.roots(), lib.roots()
# Ordner mit ähnlichem Präfix bleibt unberührt
os.makedirs(os.path.join(base, "Neu 10"))
shutil.copy(mp3[0], os.path.join(base, "Neu 10", "z.mp3"))
lib.upsert([tags.read_track(os.path.join(base, "Neu 10", "z.mp3"))])
F.rename_dir(new_dir, os.path.join(base, "Neu 2"))
ch = lib.rename_folder(new_dir, os.path.join(base, "Neu 2"))
assert len(ch) == 3 and any(t.path.endswith(os.path.join("Neu 10", "z.mp3")) for t in lib.load_all())
# nur Groß-/Kleinschreibung (auf Linux eigenständige Namen, der Ablauf über den Zwischennamen muss trotzdem gehen)
F.rename_dir(os.path.join(base, "Neu 2"), os.path.join(base, "neu 2"))
assert os.path.isdir(os.path.join(base, "neu 2"))
try:
    F.rename_dir(os.path.join(base, "neu 2"), os.path.join(base, "Neu 10"))
    raise AssertionError("Ziel existiert – hätte abgelehnt werden müssen")
except OSError:
    pass
print("Ordner umbenennen OK")
lib.close()
shutil.rmtree(work, ignore_errors=True)
print("test_v150 OK")

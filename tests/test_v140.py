"""Tests 1.4.0: BPM/Tonart-Analyse für DJ-Bibliotheken, VirtualDJ-Anbindung, Massenbearbeitung.

Aufruf: python tests/test_v140.py <samples-ordner> [rekordbox-master.db-ordner]
"""
import glob
import os
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mog.core import actions as A  # noqa: E402
from mog.core import analysis, encoder, tags, virtualdj as vdj  # noqa: E402
from mog.core.rekordbox import DbLibrary, XmlLibrary  # noqa: E402
from mog.core.track import Track  # noqa: E402

samples = sys.argv[1]
db_dir = sys.argv[2] if len(sys.argv) > 2 else None
work = tempfile.mkdtemp()
files = sorted(f for f in glob.glob(os.path.join(samples, "**", "*.mp3"), recursive=True)
               if not os.path.basename(f).startswith("._"))[:6]
assert files, "keine Testdateien"

# ============================================================== 1. Analyse
ff = encoder.find_ffmpeg(None)
items = [(str(i), f, 0.0, os.path.basename(f)) for i, f in enumerate(files)] + [("x", "/gibt/es/nicht.mp3", 0, "x")]
seen = []
t0 = time.time()
res = analysis.analyze_many(ff, items, progress=lambda d, n, t: seen.append(d), workers=3)
print(f"Analyse: {len(res)} Ergebnisse in {time.time() - t0:.1f}s:",
      [(r.id, r.bpm, r.camelot) for r in res])
assert len(res) == len(items)
assert res[-1].error == "Datei nicht gefunden"
assert sum(1 for r in res[:-1] if r.bpm and r.camelot) >= len(files) - 1, res
assert seen[-1] == len(items)
# gleiche Ergebnisse wie die Einzelanalyse
b, mus, cam = analysis.analyze_file(ff, files[0])
assert (b, cam) == (res[0].bpm, res[0].camelot)
# Abbruch
ev = threading.Event()
ev.set()
part = analysis.analyze_many(ff, items * 3, cancel=ev, workers=2)
assert len(part) < len(items) * 3
print("Analyse parallel + Abbruch OK")

# ============================================================== 2. rekordbox: Tonart-Schreibweise
x = XmlLibrary.new("1.4.0")
mt = [tags.read_track(f) for f in files[:3]]
ids = [x.ensure_track(t).id for t in mt]
x.update_track(ids[0], key="Am")
assert x.key_name("Am", "8A") == "Am"
x.update_track(ids[1], key="8A")
x.update_track(ids[2], key="8A")
assert x.key_name("Am", "8A") == "8A", "häufigste Schreibweise der Sammlung"
assert x.key_name("Gm", "6A") == "Gm"
print("rekordbox-XML Tonart-Schreibweise OK")
if db_dir and os.path.exists(os.path.join(db_dir, "master.db")):
    d = os.path.join(work, "rb")
    shutil.copytree(db_dir, d)
    db = DbLibrary.load(os.path.join(d, "master.db"), backup_dir=os.path.join(work, "rbbak"))
    tid = next(iter(db.tracks))
    db.update_track(tid, key="Am")                 # legt „Am“ an bzw. nimmt es
    kid = db.content[tid].KeyID
    db.update_track(tid, key="8A")                 # gleiche Tonart → vorhandener Eintrag
    assert str(db.content[tid].KeyID) == str(kid), ("8A sollte die vorhandene Tonart Am benutzen", kid, db.content[tid].KeyID)
    assert db.key_name("Am", "8A") == "Am"
    db.update_track(tid, bpm=126.0)
    db.discard()
    db.close()
    print("rekordbox-Datenbank: Tonart wird über Camelot zugeordnet OK")

# ============================================================== 3. VirtualDJ
music = os.path.join(work, "music")
os.makedirs(music)
mp = [shutil.copy(f, os.path.join(music, f"t{i}.mp3")) for i, f in enumerate(files[:3])]
home = os.path.join(work, "vdjhome")
os.makedirs(os.path.join(home, "My Lists", "Gigs"))
NL = "\r\n"
dbxml = NL.join([
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<VirtualDJ_Database Version="2026">',
    f' <Song FilePath="{mp[0]}" FileSize="{os.path.getsize(mp[0])}">',
    '  <Tags Author="Rock &amp; Roll&apos;s" Title="One" Bpm="0.468750" Key="Am" Flag="1" />',
    '  <Infos SongLength="301.5" FirstSeen="1700000000" Bitrate="320" />',
    '  <Scan Version="801" Bpm="0.468750" AltBpm="0.703125" Volume="1.1" Key="Am" Flag="32768" />',
    '  <Poi Pos="1.23" Type="beatgrid" />',
    '  <Poi Name="Drop" Pos="60.0" Num="1" Type="cue" />',
    '  <Comment>Nice &apos;one&apos; &amp; &lt;more&gt;</Comment>',
    ' </Song>',
    f' <Song FilePath="{mp[1]}" FileSize="1">',
    '  <Tags Author="B" Title="Two" Flag="1" />',
    ' </Song>',
    ' <Song FilePath="/weg/geloescht.mp3" FileSize="1">',
    '  <Tags Author="Gone" Title="Missing" />',
    ' </Song>',
    ' <Song FilePath="netsearch://dz123" Flag="257">',
    '  <Tags Author="X" Title="Y" Flag="1" />',
    ' </Song>',
    '</VirtualDJ_Database>', ""])
with open(os.path.join(home, "database.xml"), "w", encoding="utf-8", newline="") as f:
    f.write(dbxml)
lst = NL.join(['<?xml version="1.0" encoding="UTF-8"?>', '<VirtualFolder noDuplicates="no" ordered="yes">',
               f' <song path="{mp[0]}" size="1" title="One" idx="0" />',
               f' <song path="{mp[2]}" size="1" title="Three" idx="1" />',
               f' <song path="{mp[0]}" size="1" title="One" idx="2" />',
               '</VirtualFolder>', ""])
with open(os.path.join(home, "My Lists", "Gigs", "Samstag.xml"), "w", encoding="utf-8", newline="") as f:
    f.write(lst)
with open(os.path.join(home, "My Lists", "Notiz.txt"), "w") as f:
    f.write("bleibt")

assert vdj.bpm_from_vdj("0.468750") == 128.0 and vdj.bpm_from_vdj("126") == 126.0
assert vdj.bpm_from_vdj("0") is None and vdj.bpm_from_vdj("x") is None
assert vdj.key_to_vdj("8A") == "Am" and vdj.key_to_vdj("F#m") == "F#m"
assert abs(60 / float(vdj.bpm_to_vdj(124)) - 124) < 0.001

lib = vdj.VdjLibrary.load(home, backup_dir=os.path.join(work, "vdjbak"), roots=[])
t0_ = lib.track_for_path(mp[0])
assert (t0_.artist, t0_.title, t0_.bpm, t0_.key, t0_.length, t0_.bitrate) == \
    ("Rock & Roll's", "One", 128.0, "Am", 301, 320), t0_
assert t0_.comment == "Nice 'one' & <more>"
assert len(lib.collection()) == 3, "netsearch-Einträge gehören nicht in die Sammlung"
pl = next(n for n in lib.root.walk() if n.kind == "playlist")
assert pl.path_name() == "Gigs / Samstag" and len(pl.tracks) == 3, "Duplikate in Listen bleiben erhalten"
# unverändert speichern = Bytes identisch
db0 = lib.dbs[0]
assert vdj.serialize(db0.tree.getroot(), db0.nl) == dbxml, "Rundreise der database.xml nicht identisch"
assert lib._list_xml(pl) == lst, "Rundreise der Liste nicht identisch"
assert [t.path for t in lib.missing_tracks()] == ["/weg/geloescht.mp3"]

# bearbeiten
lib.update_track(t0_.id, bpm=126.0, key="6A", rating=4, comment="")
t1 = lib.track_for_path(mp[1])
lib.update_track(t1.id, title="Two (Edit)", artist="B & C", bpm=124.0)
assert lib.key_name("Gm", "6A") == "Gm"
f_club = lib.create_folder(None, "Club")
fr = lib.create_playlist(f_club, "Freitag: Peak")
added = lib.add_to_playlist(fr, [t1.id, t0_.id])
assert added == 2 and lib.add_to_playlist(fr, [t1.id]) == 0
lib.move_tracks(pl, fr, [lib.track_for_path(mp[2]).id])          # verschieben
assert len(pl.tracks) == 2 and len(fr.tracks) == 3
lib.move_in_playlist(fr, t0_.id, 0)
lib.rename(pl, "Samstag Nacht")
lib.move_node(pl, f_club)
new1 = os.path.join(music, "t1-neu.mp3")
os.rename(mp[1], new1)
assert lib.update_path(mp[1], new1)
newt = Track(id=99, path=mp[2], title="Three", artist="Z", duration=200.0, bitrate=320000)
assert lib.ensure_track(newt).id == lib.track_for_path(mp[2]).id
for t in lib.missing_tracks():
    lib.remove_track(t.id, from_collection=True)
assert lib.dirty
import mog.core.virtualdj as _v  # noqa: E402
_v.virtualdj_running = lambda: True
try:
    lib.save()
    raise AssertionError("Speichern trotz laufendem VirtualDJ")
except vdj.VirtualDJError:
    pass
_v.virtualdj_running = lambda: False
backup = lib.save()
assert not lib.dirty
assert os.path.exists(os.path.join(backup, "database-1.xml")) and \
    os.path.exists(os.path.join(backup, "My Lists", "Gigs", "Samstag.xml")), "Sicherung unvollständig"
files_now = sorted(os.path.relpath(os.path.join(r, n), os.path.join(home, "My Lists"))
                   for r, _d, fs in os.walk(os.path.join(home, "My Lists")) for n in fs)
assert files_now == sorted([os.path.join("Club", "Freitag_ Peak.xml"), os.path.join("Club", "Samstag Nacht.xml"),
                            "Notiz.txt"]), files_now
assert os.path.isdir(os.path.join(home, "My Lists", "Gigs")), "leerer Ordner (weiterhin im Baum) fehlt"
raw = open(os.path.join(home, "database.xml"), encoding="utf-8", newline="").read()
assert "\r\n" in raw and ' <Song FilePath=' in raw and '  <Tags ' in raw and "&apos;" in raw
assert '<Poi Name="Drop" Pos="60.0" Num="1" Type="cue" />' in raw, "Cue-Punkt verloren"
assert "netsearch://dz123" in raw and "geloescht" not in raw
assert "<Comment>" not in raw.split(mp[1])[0].split(mp[0])[1], "leerer Kommentar sollte entfernt sein"
assert 'Scan Version="801" Bpm="0.476190"' in raw and 'Key="Gm"' in raw, "Scan-Werte nicht angepasst"

lib2 = vdj.VdjLibrary.load(home, roots=[])
a = lib2.track_for_path(mp[0])
b = lib2.track_for_path(new1)
assert (a.bpm, a.key, a.rating, a.comment) == (126.0, "Gm", 4, ""), a
assert (b.title, b.artist, b.bpm) == ("Two (Edit)", "B & C", 124.0), b
frx = next(n for n in lib2.root.walk() if n.name == "Freitag_ Peak")
assert [lib2.tracks[t].path for t in frx.tracks] == [mp[0], new1, mp[2]], frx.tracks
sa = next(n for n in lib2.root.walk() if n.name == "Samstag Nacht")
assert sa.path_name() == "Club / Samstag Nacht" and len(sa.tracks) == 2
# Listen mit idx in Reihenfolge
txt = open(os.path.join(home, "My Lists", "Club", "Freitag_ Peak.xml"), encoding="utf-8").read()
assert 'idx="0"' in txt and 'idx="2"' in txt and f'path="{new1}"' in txt
# Liste löschen
lib2.delete(sa)
lib2.save()
assert not os.path.exists(os.path.join(home, "My Lists", "Club", "Samstag Nacht.xml"))
# Verwerfen lädt neu
lib2.update_track(a.id, title="Weg")
lib3 = lib2.discard()
assert lib3.track_for_path(mp[0]).title == "One"
# Laufwerks-Datenbank wird gefunden
drive = os.path.join(work, "drive")
os.makedirs(os.path.join(drive, "VirtualDJ"))
shutil.copy(os.path.join(home, "database.xml"), os.path.join(drive, "VirtualDJ", "database.xml"))
assert vdj.find_drive_databases(home, [drive, os.path.join(work, "nichts")]) == \
    [(os.path.join(drive, "VirtualDJ", "database.xml"), drive)]
lib4 = vdj.VdjLibrary.load(home, roots=[drive])
assert len(lib4.dbs) == 2 and len(lib4.collection()) == len(lib3.collection())
# kaputte / gefährliche Dateien
evil = os.path.join(work, "evil")
os.makedirs(evil)
with open(os.path.join(evil, "database.xml"), "w") as f:
    f.write('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><VirtualDJ_Database>&a;</VirtualDJ_Database>')
try:
    vdj.VdjLibrary.load(evil, roots=[])
    raise AssertionError("Entitäten nicht abgelehnt")
except vdj.VirtualDJError:
    pass
try:
    vdj.VdjLibrary.load(os.path.join(work, "gibtsnicht"), roots=[])
    raise AssertionError("fehlender Ordner nicht erkannt")
except vdj.VirtualDJError:
    pass
print("VirtualDJ: Laden, Rundreise, Bearbeiten, Listen, Sicherung, Speichern OK")

# ============================================================== 4. Massenbearbeitung
ts = [Track(id=1, path="/m/House/01 - daft punk - one more time (original mix).mp3"),
      Track(id=2, path="/m/House/02 - Bob - Song (feat. Alice).mp3", title="Song (feat. Alice)", artist="Bob", track="2"),
      Track(id=3, path="/m/Techno/x.flac", title="dj  hell  -  my definition", genre="techno",
            comment="a  b ")]
acts = [{"type": "guess", "source": A.FILENAME, "pattern": "%track% - %artist% - %title%"},
        {"type": "replace", "field": "title", "find": " (original mix)", "repl": ""},
        {"type": "case", "field": A.ALL, "mode": "title"},
        {"type": "feat", "mode": "artist"},
        {"type": "remove", "field": A.ALL, "mode": "spaces"},
        {"type": "number", "start": 1, "per_folder": True, "digits": 2, "total": True},
        {"type": "format", "field": A.FILENAME, "pattern": "%track% - %artist% - %title%"},
        {"type": "move", "base": "/out", "pattern": "%genre%/%artist%"}]
P = A.Planner(acts, ts)
r = [P.result(i) for i in range(3)]
assert r[0]["tags"] == {"artist": "Daft Punk", "title": "One More Time", "track": "01/02"}, r[0]
assert r[1]["tags"]["artist"] == "Bob feat. Alice" and r[1]["tags"]["title"] == "Song", r[1]
assert r[2]["tags"]["title"] == "DJ Hell - My Definition" and r[2]["tags"]["comment"] == "A B", r[2]
assert r[0]["path"] == os.path.join("/out", "Daft Punk", "01 - Daft Punk - One More Time.mp3"), r[0]
assert r[2]["path"] == os.path.join("/out", "Techno", "01 - DJ Hell - My Definition.flac"), r[2]
assert not A.find_conflicts(ts, r)
# einzelne Aktionen
def one(a, t):
    return A.Planner([a], [t]).result(0)
t = Track(id=9, path="/m/a/Artist - Title [Extended Mix] (2020).mp3", title="Hello World", artist="AC/DC")
assert one({"type": "replace", "field": "title", "find": "world", "repl": "Welt"}, t)["tags"]["title"] == "Hello Welt"
assert not one({"type": "replace", "field": "title", "find": "world", "repl": "x", "case": True}, t)["tags"]
assert one({"type": "replace", "field": "title", "find": "o", "repl": "0", "word": True}, t)["tags"] == {}
assert one({"type": "replace", "field": "title", "find": "l", "repl": "\\1"}, t)["tags"]["title"] == "He\\1\\1o Wor\\1d"
assert one({"type": "regex", "field": "title", "pattern": r"^(\w+) (\w+)$", "repl": "$2 \\1"},
           t)["tags"]["title"] == "World Hello"
assert one({"type": "remove", "field": A.FILENAME, "mode": "brackets"}, t)["path"].endswith("Artist - Title.mp3")
assert one({"type": "remove", "field": "title", "mode": "first", "n": 6}, t)["tags"]["title"] == "World"
assert one({"type": "remove", "field": "title", "mode": "last", "n": 6}, t)["tags"]["title"] == "Hello"
assert one({"type": "remove", "field": "title", "mode": "chars", "text": "lo"}, t)["tags"]["title"] == "He Wrd"
assert one({"type": "remove", "field": "title", "mode": "after", "text": " W"}, t)["tags"]["title"] == "Hello"
assert one({"type": "remove", "field": "title", "mode": "before", "text": "o "}, t)["tags"]["title"] == "World"
assert one({"type": "case", "field": "title", "mode": "upper"}, t)["tags"]["title"] == "HELLO WORLD"
assert one({"type": "case", "field": "title", "mode": "sentence"}, t)["tags"]["title"] == "Hello world"
assert one({"type": "case", "field": "artist", "mode": "title", "exceptions": "AC/DC"}, t)["tags"] == {}
assert one({"type": "insert", "field": "title", "mode": "prepend", "text": ">"}, t)["tags"]["title"] == ">Hello World"
assert one({"type": "insert", "field": "title", "mode": "position", "pos": 5, "text": ","},
           t)["tags"]["title"] == "Hello, World"
assert one({"type": "format", "field": "comment", "pattern": "%artist%: %title% [%_folder%]"},
           t)["tags"]["comment"] == "AC/DC: Hello World [a]"
assert one({"type": "clear", "field": "artist"}, t)["tags"] == {"artist": ""}
mv = one({"type": "move", "base": "/z", "pattern": "%artist%/../%title%"}, t)["path"]
assert mv == os.path.join("/z", "AC-DC", "_", "Hello World", os.path.basename(t.path)), mv
g = one({"type": "guess", "source": A.FILENAME, "pattern": "%artist% - %title% [%_dummy%] (%year%)"}, t)
assert g["tags"] == {"artist": "Artist", "title": "Title", "year": "2020"}, g
assert one({"type": "guess", "source": A.FILENAME, "pattern": "%album% / %title%"}, t)["tags"] == {}, "passt nicht"
assert one({"type": "lines", "field": "album", "text": "Erstes Album\nZweites"}, t)["tags"] == {"album": "Erstes Album"}
assert one({"type": "format", "field": A.FILENAME, "pattern": "  -  %album% - %title%"},
           t)["path"].endswith(os.sep + "Hello World.mp3"), "leere Platzhalter aufräumen"
assert one({"type": "format", "field": A.FILENAME, "pattern": "%artist%"}, t)["path"].endswith("AC-DC.mp3")
assert one({"type": "format", "field": A.FILENAME, "pattern": "%comment%"}, t)["error"] == "Leerer Dateiname"
# Konflikte: zwei Titel → gleicher Name; vorhandene Datei
d1 = os.path.join(work, "conf")
os.makedirs(d1)
for n in ("a.mp3", "b.mp3", "c.mp3"):
    open(os.path.join(d1, n), "w").close()
ct = [Track(id=i, path=os.path.join(d1, n), title="Same") for i, n in enumerate(("a.mp3", "b.mp3"))]
cp = A.Planner([{"type": "format", "field": A.FILENAME, "pattern": "%title%"}], ct)
assert set(A.find_conflicts(ct, cp.all_results())) == {0, 1}
cp = A.Planner([{"type": "format", "field": A.FILENAME, "pattern": "c"}], ct[:1])
assert A.find_conflicts(ct[:1], cp.all_results()) == {0: "Eine Datei mit diesem Namen gibt es schon"}
cp = A.Planner([{"type": "replace", "field": A.FILENAME, "find": "a", "repl": "b"},
                {"type": "replace", "field": A.FILENAME, "find": "b", "repl": "a"}], ct)
assert A.find_conflicts(ct, cp.all_results()) == {1: "Eine Datei mit diesem Namen gibt es schon"}
# Fehler
for bad in ({"type": "regex", "field": "title", "pattern": "(a"}, {"type": "guess", "pattern": "kein Platzhalter"},
            {"type": "guess", "pattern": "%foo% - %title%"}, {"type": "guess", "pattern": "%title% %title%"}):
    try:
        A.Planner([bad], ts)
        raise AssertionError(f"nicht erkannt: {bad}")
    except A.ActionError:
        pass
assert "Kein Zielordner" in A.Planner([{"type": "move", "pattern": "%artist%"}], ts).result(0)["error"]
# Zeitlimit gegen „ewig laufende“ Ausdrücke
t_evil = Track(id=5, path="/m/x.mp3", title="a" * 40 + "b")
t0 = time.time()
er = A.Planner([{"type": "regex", "field": "title", "pattern": r"^(a|aa)+$", "repl": ""}], [t_evil]).result(0)
print(f"Regex-Zeitlimit: {time.time() - t0:.2f}s →", er["error"] or "kein Fehler")
assert time.time() - t0 < 3 and "Zeitlimit" in er["error"], er
# Gruppen speichern / laden
data = A.clean_groups({"groups": {"Test": [dict(acts[0], _rx="x"), {"type": "case", "field": "title", "mode": "upper",
                                                                   "off": True}]}})
assert data == {"Test": [{"type": "guess", "source": A.FILENAME, "pattern": "%track% - %artist% - %title%"},
                         {"type": "case", "field": "title", "mode": "upper", "off": True}]}, data
for bad in ({"groups": {"x": [{"type": "rm -rf"}]}}, [], {"groups": {}}):
    try:
        A.clean_groups(bad)
        raise AssertionError(f"ungültige Gruppe angenommen: {bad}")
    except A.ActionError:
        pass
for a in acts + list(A.BUILTIN_GROUPS.values())[0]:
    assert A.describe(a) and A.TYPES[a["type"]]
# viele Titel: Vorschau zeilenweise schnell
big = [Track(id=i, path=f"/m/{i % 50}/{i:06d} - Artist {i} - Title {i}.mp3") for i in range(50000)]
t0 = time.time()
bp = A.Planner(acts[:7], big)
_ = [bp.row(i) for i in range(0, 50000, 1000)]
t_rows = time.time() - t0
t0 = time.time()
allr = bp.all_results()
print(f"50.000 Titel: Stichprobe {t_rows:.2f}s, alle {time.time() - t0:.1f}s")
assert allr[1]["tags"]["artist"] == "Artist 1"
print("Massenbearbeitung OK")
shutil.rmtree(work, ignore_errors=True)
print("test_v140 OK")

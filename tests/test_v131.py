"""Tests der Korrekturen in 1.3.1. Aufruf: python tests/test_v131.py <samples> <fpcalc>"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mog.core import duplicates as D, fileops, tags, updater  # noqa: E402
from mog.core.library import Library  # noqa: E402

samples, fpcalc = sys.argv[1], sys.argv[2]
tmp = tempfile.mkdtemp()
src = os.path.join(samples, "Library", "DJ Nova", "DJ Nova - Midnight Drive.mp3")
a, b = os.path.join(tmp, "a.mp3"), os.path.join(tmp, "b.mp3")
shutil.copy(src, a)
shutil.copy(src, b)
lib = Library(os.path.join(tmp, "lib.sqlite"))
ta, tb = tags.read_track(a), tags.read_track(b)
lib.upsert([ta, tb])

# 1) Nicht erreichbare Datei (z. B. Laufwerk getrennt) wird NICHT als „nicht berechenbar“ gemerkt
os.remove(b)
D.compute_fingerprints([ta, tb], fpcalc, lib)
have = lib.fingerprint_ids()
assert ta.id in have and tb.id not in have, have
print("Getrennte Datei bleibt offen für später OK")

# 2) Vorhandene, aber kaputte Datei wird gemerkt – und die Reparatur gibt sie wieder frei
bad = os.path.join(tmp, "kaputt.mp3")
open(bad, "wb").write(b"\x00" * 5000)
from mog.core.track import Track  # noqa: E402
tbad = Track(path=bad, filename="kaputt.mp3", fmt="MP3", size=5000, mtime=time.time())
lib.upsert([tbad])
D.compute_fingerprints([tbad], fpcalc, lib)
assert tbad.id in lib.fingerprint_ids()
assert lib.reset_empty_fingerprints() == 1 and tbad.id not in lib.fingerprint_ids()
print("Kaputte Datei gemerkt, Reparatur gibt frei OK")

# 3) update_fields lässt nur bekannte Spalten zu
try:
    lib.update_fields(ta.id, **{"size=0; DROP TABLE tracks; --": 1})
    raise AssertionError("unbekanntes Feld angenommen")
except ValueError:
    pass
lib.update_fields(ta.id, size=123)
assert lib.get(ta.id).size == 123
print("Feldprüfung OK")

# 4) Alte Update-Pakete im Temp-Ordner werden aufgeräumt, neue bleiben
old = tempfile.mkdtemp(prefix="mog-update-")
new = tempfile.mkdtemp(prefix="mog-update-")
os.utime(old, (time.time() - 3 * 86400,) * 2)
updater.cleanup_old_downloads()
assert not os.path.exists(old) and os.path.exists(new)
shutil.rmtree(new)
print("Aufräumen alter Update-Pakete OK")

# 5) Systemprogramme mit vollem Pfad
p = fileops.system_tool("xdg-open" if sys.platform.startswith("linux") else "open")
assert os.path.isabs(p) or not shutil.which(p), p
print("Systemprogramm-Pfad:", p)
lib.close()
print("Tests 1.3.1 OK")

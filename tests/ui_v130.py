"""Oberflächentest 1.3.0: Fingerabdrücke parallel/im Hintergrund, Tags speichern behält Abdrücke,
Duplikatsuche findet auch Kopien mit gekürztem Anfang.

Aufruf: QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v130.py <ordner-mit-testdateien> <fpcalc> <ausgabe>
Die Testdateien: je Song mehrere Fassungen sXX_a320.mp3, sXX_b128.mp3, sXX_c.m4a, sXX_d.flac, sXX_e_trim.mp3 …
"""
import glob
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src, fpcalc, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
tmp = tempfile.mkdtemp()
lib_dir = os.path.join(tmp, "lib")
os.makedirs(lib_dir)
for f in sorted(glob.glob(os.path.join(src, "*"))):
    m = re.search(r"s(\d\d)_", f)
    if m and (int(m.group(1)) < 4 or 20 <= int(m.group(1)) < 24):
        shutil.copy(f, lib_dir)
os.environ["XDG_DATA_HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QCoreApplication.setOrganizationName("MOG-Test")
QCoreApplication.setApplicationName("MusicOrganizer-Test130")
from mog import applog  # noqa: E402
applog.setup(tmp, "test")
from mog.core.paths import resource  # noqa: E402
from mog.ui import theme  # noqa: E402

app = QApplication(sys.argv)
app.setStyle("Fusion")
theme.apply(app, "dark", resource("check.svg"), resource("chevron.svg"))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

from mog.core.library import Library  # noqa: E402
from mog.ui.main_window import MainWindow  # noqa: E402


def pump(sec=0.2):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = MainWindow()
w.s.set("update/auto", False)
w.s.set("covers/ask_after_scan", False)
w.s.set("tools/fpcalc", fpcalc)
w.s.set("dup/fp_background", True)
w.resize(1400, 820)
w.show()
w.start_scan([lib_dir])
w.scan_thread.wait(120000)
pump(0.5)
n = len(w.model.all)
print("eingelesen:", n)

# --- Hintergrund: erst pausiert → nichts passiert; dann fortsetzen → alles berechnet
bg = w._ensure_fp_background()
bg.set_paused(True)
w._start_fp_background()
pump(3)
lib = Library(w.db_path)
assert lib.fingerprint_counts()[0] == 0, "pausiert, aber gerechnet"
w._toggle_fp_pause()
t0 = time.time()
while bg.running() and time.time() - t0 < 240:
    pump(0.5)
have, total = lib.fingerprint_counts()
print(f"Hintergrund: {have}/{total} in {time.time() - t0:.1f}s, Statusanzeige sichtbar: {w.fp_label.isVisible()}")
assert have == total == n, (have, total, n)

# --- Tags speichern: Fingerabdruck bleibt erhalten
t = w.model.all[0]
w.lib.stage(t.id, {"comment": "Test 1.3.0"})
w.save_pending([t.id])
pump(0.5)
blob, _d = lib.get_fingerprint(t.id)
assert blob, "Fingerabdruck nach Tag-Speichern verloren"
print("Tags gespeichert, Fingerabdruck erhalten")

# --- Duplikatsuche (nur Fingerabdruck) – ohne Rechenzeit, mit gekürzten Kopien
from mog.ui.duplicates_dialog import DuplicatesDialog  # noqa: E402
dd = DuplicatesDialog(w.model.all, w.s, w.db_path, w, rb_info={}, player=None)
dd.cb_tags.setChecked(False)
dd.cb_ident.setChecked(False)
dd.cb_fp.setChecked(True)
t0 = time.time()
dd.search()
el = time.time() - t0
sizes = sorted(len(g.tracks) for g in dd.groups)
print(f"Suche: {len(dd.groups)} Gruppen {sizes} in {el:.2f}s")
assert len(dd.groups) == 4 and all(s == 6 for s in sizes), sizes
for g in dd.groups:
    assert any("e_trim" in x.path for x in g.tracks), "gekürzte Kopie fehlt"
    assert any("f_radio" in x.path for x in g.tracks if x.id in g.other_versions), "Radio Edit nicht als Version"
dd.resize(1300, 700)
dd.show()
pump(0.5)
dd.grab().save(os.path.join(out, "01_fingerprint_duplicates.png"))
dd.close()
lib.close()
w._closing_ok = True
w.close()
print("UI-Test 1.3.0 OK")

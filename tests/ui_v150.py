"""Oberflächentest 1.5.0: Cover-Download und Ordner umbenennen.

Aufruf: QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v150.py <samples-ordner> <ausgabe>
"""
import glob
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
tmp = tempfile.mkdtemp()
root = os.path.join(tmp, "lib")
files = sorted(f for f in glob.glob(os.path.join(src, "**", "*.mp3"), recursive=True)
               if not os.path.basename(f).startswith("._"))[:4]
for i, f in enumerate(files):
    d = os.path.join(root, f"album {i // 2}")
    os.makedirs(d, exist_ok=True)
    shutil.copy(f, os.path.join(d, f"{i}.mp3"))
with open(os.path.join(root, "album 0", "notiz.nfo"), "w") as fh:
    fh.write("bleibt im Ordner")
os.environ["XDG_DATA_HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp

from PySide6.QtCore import QBuffer, QByteArray, QCoreApplication, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QCoreApplication.setOrganizationName("MOG-Test")
QCoreApplication.setApplicationName("MusicOrganizer-Test150")
from mog import applog  # noqa: E402
applog.setup(tmp, "test")
from mog.core.paths import resource  # noqa: E402
from mog.ui import theme  # noqa: E402

app = QApplication(sys.argv)
app.setStyle("Fusion")
theme.apply(app, "dark", resource("check.svg"), resource("chevron.svg"))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
warnings = []
QMessageBox.warning = staticmethod(lambda *a, **k: warnings.append(a[2] if len(a) > 2 else a) or QMessageBox.Ok)

from mog.core import covers, tags  # noqa: E402
from mog.ui import cover_dialog  # noqa: E402
from mog.ui.folder_dialog import FolderRenameDialog  # noqa: E402
from mog.ui.main_window import MainWindow  # noqa: E402


def pump(sec=0.2):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def make_img(w, color):
    img = QImage(w, w, QImage.Format_RGB32)
    img.fill(QColor(color))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG")
    return bytes(ba)


w = MainWindow()
w.s.set("update/auto", False)
w.resize(1400, 820)
w.show()
asked = []
w._ask_covers_for_new = lambda paths: asked.append(len(paths))
w.start_scan([root])
w.scan_thread.wait(120000)
pump(0.6)
tracks = list(w.model.all)
assert len(tracks) == len(files)
assert asked == [len(files)], f"nach dem Einlesen sollte nach Covern gefragt werden: {asked}"
# Tags setzen, damit Muster und Alben greifen
for i, t in enumerate(sorted(tracks, key=lambda t: t.path)):
    w.stage_changes([(t, {"album": f"Album {i // 2}", "albumartist": "Various" if i < 2 else "",
                          "artist": f"Artist {i}", "year": "2020"}, None, False)])
w.save_pending()
pump(0.5)
tracks = sorted(w.model.all, key=lambda t: t.path)
print("Alben:", [(t.album, t.albumartist) for t in tracks])

# ============================================================ Ordner umbenennen
dlg = FolderRenameDialog(tracks, w)
assert dlg.table.rowCount() == 2
dlg.ed_pattern.setText("%albumartist% - %album% (%year%)")
dlg.apply_pattern()
names = [n for _d, n in dlg._names()]
print("Neue Ordnernamen:", names, "Hinweise:", [dlg.table.item(r, 3).text() for r in range(2)])
assert names == ["Various - Album 0 (2020)", "Various Artists - Album 1 (2020)"], names
assert "uneinheitlich" not in dlg.table.item(0, 3).text()
# Ersetzen und Schreibweise
dlg.ed_find.setText("(2020)")
dlg.ed_repl.setText("[2020]")
dlg.b_replace.click()
dlg.cmb_case.setCurrentIndex(dlg.cmb_case.findData("upper"))
dlg.b_case.click()
assert [n for _d, n in dlg._names()][0] == "VARIOUS - ALBUM 0 [2020]"
# Konflikt: beide gleich → beide markiert, Umbenennen nur ohne Konflikte
dlg.table.item(1, 1).setText("VARIOUS - ALBUM 0 [2020]")
assert dlg.problems and not dlg.b_apply.isEnabled()
dlg.table.item(1, 1).setText("Zweites Album")
assert not dlg.problems and dlg.b_apply.isEnabled()
dlg.resize(1080, 420)
dlg.show()
pump(0.3)
dlg.grab().save(os.path.join(out, "01_ordner_umbenennen.png"))
dlg.apply()
pump(0.3)
assert not warnings, warnings
dirs = sorted(os.listdir(root))
print("Ordner danach:", dirs)
assert dirs == ["VARIOUS - ALBUM 0 [2020]", "Zweites Album"], dirs
assert os.path.exists(os.path.join(root, "VARIOUS - ALBUM 0 [2020]", "notiz.nfo"))
assert all(os.path.exists(t.path) and "ALBUM 0" in t.path or "Zweites" in t.path for t in w.model.all)
db_paths = sorted(t.path for t in w.lib.load_all())
assert db_paths == sorted(t.path for t in w.model.all), "Bibliothek und Ansicht nicht gleich"
# rückgängig
assert w.mass_undo and w.mass_undo[-1].get("folders")
w.undo_mass_edit()
pump(0.3)
assert sorted(os.listdir(root)) == ["album 0", "album 1"], os.listdir(root)
assert all(os.path.exists(t.path) for t in w.model.all)
print("Ordner umbenennen + Rückgängig OK")

# eine Ebene höher: Quelle selbst wird nicht angeboten
dlg2 = FolderRenameDialog(tracks[:1], w)
dlg2.cmb_level.setCurrentIndex(1)
assert dlg2.table.rowCount() == 0, "die Quelle selbst darf nicht umbenannt werden"
dlg2.close()

# ============================================================ Cover-Download
tracks = sorted(w.model.all, key=lambda t: t.path)
colors = ["#FF4D6D", "#3DDC97"]


def fake_run(jobs, sources, cfg, progress=None, cancel=None, max_px=1000, min_px=300, prefetch_review=True):
    for i, j in enumerate(jobs):
        if progress:
            progress(i, len(jobs), j.label)
        c = covers.Candidate("itunes", f"https://img/{i}.jpg", j.artist, j.title, j.album, 0, 1000,
                             score=95 if i == 0 else 70)
        j.candidates = [c, covers.Candidate("deezer", f"https://img/{i}b.jpg", j.artist, j.title, j.album,
                                            score=65)]
        j.image, j.chosen = (make_img(800, colors[i % 2]), "image/jpeg", 800, 800), 0
        j.status = "auto" if i == 0 else "review"
    return jobs


cover_dialog.covers.run = fake_run
cd = cover_dialog.CoverDownloadDialog(tracks, w)
assert cd.cb_missing.isChecked()
assert not cd.src_boxes["spotify"].isEnabled(), "Spotify ohne Zugangsdaten nicht wählbar"
cd.resize(980, 560)
cd.show()
pump(0.2)
cd.grab().save(os.path.join(out, "02_cover_optionen.png"))
cd.start()
pump(0.3)
assert cd.stack.currentIndex() == 1 and cd.table.rowCount() == 2, cd.table.rowCount()
assert cd.table.item(0, 0).checkState() == Qt.Checked and cd.table.item(1, 0).checkState() == Qt.Unchecked
assert "2 Suchen" in cd.lbl_sum.text()
cd.grab().save(os.path.join(out, "03_cover_ergebnis.png"))
# Alternativen wählen (Bilder laden nachgebildet)
cover_dialog.covers.load_candidate = lambda c, contact="", max_px=1000, min_px=300: \
    (make_img(700, "#9B3BFF"), "image/jpeg", 700, 700)
cover_dialog.AlternativesDialog.exec = lambda self: (setattr(self, "choice", 1), True)[1]
cd.choose_other(1)
assert cd.jobs[1].status == "manual" and cd.jobs[1].image[2] == 700
assert cd.table.item(1, 0).checkState() == Qt.Checked
cd.cb_folder.setChecked(True)
cd.apply()
pump(0.3)
pend = [t for t in w.model.all if t.id in w.model.pending]
assert len(pend) == len(tracks), (len(pend), len(tracks))
assert all(w.lib.pending_cover(t.id)[0] for t in tracks)
assert os.path.exists(os.path.join(root, "album 0", "cover.jpg"))
w.save_pending()
pump(0.5)
cov = tags.read_cover(tracks[0].path)
assert cov and cov[1] == "image/jpeg", cov and cov[1]
assert all(w.model.by_id[t.id].has_cover for t in tracks)
print("Cover-Download OK")

# Abfrage nach dem Einlesen
del w._ask_covers_for_new
opened = []
w.open_cover_download = lambda ts=None, title_hint="": opened.append(len(ts))
QMessageBox.exec = lambda self: QMessageBox.Yes
noc = os.path.join(root, "album 2")
os.makedirs(noc)
shutil.copy(files[0], os.path.join(noc, "neu.mp3"))
w.start_scan([root])
w.scan_thread.wait(120000)
pump(1.0)
assert opened == [1], opened
w._closing_ok = True
w.close()
print("UI-Test 1.5.0 OK")

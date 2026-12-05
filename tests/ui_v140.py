"""Oberflächentest 1.4.0: Massenbearbeitung (Aktionen), Analyse im rekordbox-Fenster, VirtualDJ-Fenster.

Aufruf: QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v140.py <samples-ordner> <ausgabe>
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
lib_dir = os.path.join(tmp, "lib", "House")
os.makedirs(lib_dir)
files = sorted(f for f in glob.glob(os.path.join(src, "**", "*.mp3"), recursive=True)
               if not os.path.basename(f).startswith("._"))[:5]
for i, f in enumerate(files):
    shutil.copy(f, os.path.join(lib_dir, f"0{i + 1} - artist {i} - title {i}.mp3"))
os.environ["XDG_DATA_HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp

from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QCoreApplication.setOrganizationName("MOG-Test")
QCoreApplication.setApplicationName("MusicOrganizer-Test140")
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

from mog.core import actions as A, rekordbox as rbmod, virtualdj as vdj  # noqa: E402
from mog.ui import rekordbox_dialog  # noqa: E402
from mog.ui.main_window import MainWindow  # noqa: E402
from mog.ui.massedit_dialog import ActionEditor, MassEditDialog  # noqa: E402


def pump(sec=0.2):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


w = MainWindow()
w.s.set("update/auto", False)
w.s.set("covers/ask_after_scan", False)
w.resize(1400, 820)
w.show()
w.start_scan([os.path.dirname(lib_dir)])
w.scan_thread.wait(120000)
pump(0.5)
tracks = list(w.model.all)
print("eingelesen:", len(tracks))
assert len(tracks) == len(files)

# ============================================================ 1. Massenbearbeitung
for typ in A.TYPES:
    ed = ActionEditor({"type": typ, "base": tmp} if typ == "move" else {"type": typ}, tracks, w)
    v = ed.value()
    assert v["type"] == typ
    if typ == "guess":
        ed.w["pattern"].setText("%track% - %artist% - %title%")
        pump(0.05)
        assert "Artist: „artist " in ed.example.text(), ed.example.text()
        ed.resize(620, 360)
        ed.show()
        pump(0.2)
        ed.grab().save(os.path.join(out, "01_aktion_zerlegen.png"))
    ed.close()
print("Aktions-Editoren OK")

dlg = MassEditDialog(tracks, w)
dlg.actions = [
    {"type": "guess", "source": A.FILENAME, "pattern": "%track% - %artist% - %title%"},
    {"type": "case", "field": A.ALL, "mode": "title", "exceptions": A.DEFAULT_EXCEPTIONS},
    {"type": "format", "field": A.FILENAME, "pattern": "%artist% - %title%"},
    {"type": "replace", "field": "title", "find": "Title 4", "repl": "Title 4 (Edit)", "off": True},
]
dlg._fill_list()
dlg._rebuild()
assert dlg.model.rowCount() == len(tracks)
assert "Artist" in [dlg.model.headerData(i, Qt.Horizontal) for i in range(dlg.model.columnCount())]
assert dlg.model.data(dlg.model.index(0, 1)) == "Artist 0 - Title 0", dlg.model.data(dlg.model.index(0, 1))
assert dlg.lbl_sum.text().startswith(f"{len(tracks)} von {len(tracks)}"), dlg.lbl_sum.text()
dlg.resize(1260, 640)
dlg.show()
pump(0.3)
dlg.grab().save(os.path.join(out, "02_massenbearbeitung.png"))
# Gruppe speichern / laden
from PySide6.QtWidgets import QInputDialog  # noqa: E402
QInputDialog.getText = staticmethod(lambda *a, **k: ("Meine Gruppe", True))
dlg.save_group()
assert "Meine Gruppe" in dlg.groups and dlg.cmb_group.findData("user:Meine Gruppe") > 0
# ausführen
dlg.execute()
pump(0.3)
assert not warnings, warnings
names = sorted(os.listdir(lib_dir))
print("nach Ausführen:", names)
assert names[0] == "Artist 0 - Title 0.mp3", names
first_id = next(t.id for t in w.model.all if t.path.endswith("Artist 0 - Title 0.mp3"))
t0 = w.model.by_id[first_id]
assert t0.artist == "Artist 0" and t0.title == "Title 0" and t0.track == "01", (t0.artist, t0.title, t0.track)
assert t0.id in w.model.pending, "Tags nicht vorgemerkt"
assert w.mass_undo and dlg.b_undo.isEnabled()
# rückgängig
dlg.undo()
pump(0.3)
names2 = sorted(os.listdir(lib_dir))
assert names2[0].startswith("01 - artist 0"), names2
t0 = w.model.by_id[first_id]
assert os.path.basename(t0.path).startswith("01 - artist 0"), t0.path
assert t0.artist != "Artist 0", t0.artist
print("Massenbearbeitung: Ausführen + Rückgängig OK")
# Verschieben in Ordnerstruktur
dlg.actions = [{"type": "guess", "source": A.FILENAME, "pattern": "%track% - %artist% - %_dummy%"},
               {"type": "move", "base": os.path.join(tmp, "lib"), "pattern": "Sortiert/%artist%"}]
dlg._fill_list()
dlg._rebuild()
dlg.execute()
pump(0.3)
moved = glob.glob(os.path.join(tmp, "lib", "Sortiert", "*", "*.mp3"))
assert len(moved) == len(files), moved
assert not os.path.exists(lib_dir), "leerer Ordner sollte entfernt werden"
assert all(os.path.exists(w.model.by_id[t.id].path) for t in tracks)
dlg.close()
w.discard_pending(ask=False)
print("Massenbearbeitung: Ordnerstruktur OK")

# ============================================================ 2. rekordbox: Analyse
tracks = list(w.model.all)
x = rbmod.XmlLibrary.new("1.4.0")
for t in tracks:
    x.ensure_track(t)
w.set_rekordbox(x)
rw = w.open_rekordbox()
pump(0.3)
rw.table.selectAll()
rekordbox_dialog.AnalyzeOptions.exec = lambda self: True
rw.analyze(True, True)
pump(0.3)
done = [t for t in x.tracks.values() if t.bpm and t.key]
print("rekordbox-Analyse:", [(t.bpm, t.key) for t in x.tracks.values()], "·", rw.lbl_state.text())
assert len(done) >= len(tracks) - 1, done
assert x.dirty
rw.resize(1300, 640)
rw.grab().save(os.path.join(out, "03_rekordbox_analyse.png"))
rw.close()
w.set_rekordbox(None)

# ============================================================ 3. VirtualDJ
home = os.path.join(tmp, "VirtualDJ")
os.makedirs(os.path.join(home, "My Lists"))
songs = "".join(f' <Song FilePath="{t.path}" FileSize="{t.size}">\n  <Tags Author="{t.artist}" Title="{t.title}" />\n'
                f'  <Infos SongLength="{t.duration:.1f}" Bitrate="320" />\n </Song>\n' for t in tracks[:3])
with open(os.path.join(home, "database.xml"), "w", encoding="utf-8") as f:
    f.write(f'<?xml version="1.0" encoding="UTF-8"?>\n<VirtualDJ_Database Version="2026">\n{songs}</VirtualDJ_Database>\n')
w.s.set("virtualdj/home", home)
vdj.find_drive_databases = lambda h, roots=None: []
vw = w.open_virtualdj()
pump(0.5)
assert w.vdj is not None and len(w.vdj.collection()) == 3, w.vdj
assert all(v.bitrate == 320 for v in w.vdj.collection())
assert len(w.vdj_ids_in_mog()) == 3
vw.table.selectAll()
vw.analyze(True, True)
pump(0.3)
assert sum(1 for t in w.vdj.collection() if t.bpm and t.key) >= 2
# Liste anlegen und Titel aus MOG hinzufügen (Kontextmenü-Weg)
node = w.vdj.create_playlist(None, "Freitag")
w._vdj_add(tracks, node)
assert len(node.tracks) == len(tracks)
vw.refresh()
pump(0.2)
vw.resize(1300, 640)
vw.grab().save(os.path.join(out, "04_virtualdj.png"))
vdj.virtualdj_running = lambda: False
assert vw.save(), warnings
assert os.path.exists(os.path.join(home, "My Lists", "Freitag.xml"))
assert os.path.isdir(os.path.join(w.data_dir, "virtualdj-backups"))
raw = open(os.path.join(home, "database.xml"), encoding="utf-8").read()
assert "Scan" not in raw and 'Bpm="0.' in raw, raw[:400]
# Umbenennen in MOG passt Pfade in VirtualDJ an
t = tracks[0]
w.model.by_id[t.id]
dlg = MassEditDialog([w.model.by_id[t.id]], w)
dlg.actions = [{"type": "insert", "field": A.FILENAME, "mode": "prepend", "text": "X "}]
dlg._rebuild()
dlg.execute()
pump(0.2)
newp = w.model.by_id[t.id].path
assert os.path.basename(newp).startswith("X "), newp
assert w.vdj.track_for_path(newp) is not None and w.vdj.dirty
assert vw.save(), warnings
txt = open(os.path.join(home, "My Lists", "Freitag.xml"), encoding="utf-8").read()
assert os.path.basename(newp).replace("&", "&amp;") in txt, (newp, txt)
dlg.close()
vw.close()
w._closing_ok = True
w.close()
print("UI-Test 1.4.0 OK")

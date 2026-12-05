"""Oberflächentest 1.2.0: andere Versionen in der Duplikatsuche, Anhören/Pause/Stopp im Duplikat-Dialog.

Aufruf: QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v120.py <samples> <ausgabe>
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
src_samples, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
tmp = tempfile.mkdtemp()
lib_dir = os.path.join(tmp, "lib")
os.makedirs(lib_dir)
os.environ["XDG_DATA_HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp

from PySide6.QtCore import QCoreApplication, QObject, Qt, Signal  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QCoreApplication.setOrganizationName("MOG-Test")
QCoreApplication.setApplicationName("MusicOrganizer-Test120")
from mog import applog  # noqa: E402
applog.setup(tmp, "test")
from mog.core.paths import resource  # noqa: E402
from mog.ui import theme  # noqa: E402

app = QApplication(sys.argv)
app.setStyle("Fusion")
theme.apply(app, "dark", resource("check.svg"), resource("chevron.svg"))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

from mog.core import encoder, tags  # noqa: E402
from mog.ui.main_window import MainWindow  # noqa: E402

# --- Testdateien: Original, identische Kopie, Radio Edit, Remix, kürzere Fassung ohne Angabe
ff = encoder.find_ffmpeg()
src = os.path.join(src_samples, "Library", "DJ Nova", "DJ Nova - Midnight Drive.mp3")


def make(name, title, seconds=None, copy=False):
    dst = os.path.join(lib_dir, name)
    if copy:
        shutil.copy(src, dst)
    else:
        args = [ff, "-v", "error", "-y", "-i", src, "-map", "0:a", "-c:a", "libmp3lame", "-b:a", "192k"]
        if seconds:
            args += ["-t", str(seconds)]
        subprocess.run(args + [dst], check=True)
    tags.write_tags(dst, {"artist": "DJ Nova", "title": title})
    return dst


make("a.mp3", "Midnight Drive", copy=True)
shutil.copy(os.path.join(lib_dir, "a.mp3"), os.path.join(lib_dir, "a_kopie.mp3"))   # byte-identisch
make("b.mp3", "Midnight Drive (Radio Edit)", seconds=20)
make("c.mp3", "Midnight Drive - XY Remix")
make("d.mp3", "Midnight Drive", seconds=26)        # gleiche Angabe, aber ~12 s kürzer


class FakePlayer(QObject):
    state_changed = Signal(bool)
    position_changed = Signal(int, int)
    now_playing = Signal(object)

    def __init__(self):
        super().__init__()
        self.track = None
        self.playing = False
        self.auto_advance = True
        self.calls = []

    def play_track(self, t):
        self.track, self.playing = t, True
        self.calls.append(("play", t.filename))
        self.now_playing.emit(t)
        self.state_changed.emit(True)
        self.position_changed.emit(5000, int(t.duration * 1000))

    def toggle(self):
        self.playing = not self.playing
        self.calls.append(("toggle", self.playing))
        self.state_changed.emit(self.playing)

    def stop(self):
        self.playing = False
        self.calls.append(("stop",))
        self.state_changed.emit(False)

    def is_playing(self):
        return self.playing

    def set_position(self, ms):
        self.calls.append(("seek", ms))


def pump(n=40):
    for _ in range(n):
        app.processEvents()


w = MainWindow()
w.s.set("update/auto", False)
w.s.set("covers/ask_after_scan", False)
w.resize(1400, 820)
w.show()
w.start_scan([lib_dir])
w.scan_thread.wait(60000)
pump()
assert len(w.model.all) == 5, [t.filename for t in w.model.all]

from mog.ui.duplicates_dialog import (COL_MARK, COL_TITLE, COL_VERSION, DuplicatesDialog,  # noqa: E402
                                      HEADERS)
assert HEADERS[COL_VERSION] == "Version"
fp = FakePlayer()
dd = DuplicatesDialog(w.model.all, w.s, w.db_path, w, rb_info={}, player=fp)
dd.play_requested.connect(fp.play_track)
assert fp.auto_advance is False, "Player soll im Dialog nicht in der Hauptliste weiterspielen"
dd.cb_tags.setChecked(True)
dd.cb_ident.setChecked(True)
dd.cb_mix.setChecked(True)
dd.sp_tol.setValue(30)
dd.cb_hide.setChecked(False)
dd.search()
pump()
assert len(dd.groups) == 1, len(dd.groups)
g = dd.groups[0]
names = {t.filename: g.other_versions.get(t.id) for t in g.tracks}
print("Einordnung:", names)
assert names["a.mp3"] is None and names["a_kopie.mp3"] is None
assert "Radio Edit" in names["b.mp3"] and "XY Remix" == names["c.mp3"] and names["d.mp3"].startswith("Länge −")

rows = {}
head = dd.tree.topLevelItem(0)
for i in range(head.childCount()):
    it = head.child(i)
    rows[it.data(0, Qt.UserRole).filename] = it
assert rows["b.mp3"].text(COL_MARK) == "≠" and rows["b.mp3"].text(COL_VERSION).startswith("≠ Radio Edit")
assert rows["a.mp3"].text(COL_VERSION) == "Original"
dd.auto_mark()
marked = sorted(t.filename for t in dd.marked())
assert len(marked) == 1 and marked[0] in ("a.mp3", "a_kopie.mp3"), marked
print("Automatisch markiert (nur echte Duplikate):", marked)

# Schwelle ändern: 30 s → die kürzere Fassung ohne Angabe gilt wieder als gleich
dd.sp_vabs.setValue(30)
pump()
assert dd.groups[0].other_versions.get(next(t.id for t in g.tracks if t.filename == "d.mp3")) is None
dd.sp_vabs.setValue(10)
pump()

# Ausblenden
dd.cb_hide.setChecked(True)
pump()
assert dd.tree.topLevelItem(0).childCount() == 2
dd.cb_hide.setChecked(False)
pump()
assert dd.tree.topLevelItem(0).childCount() == 5

# --- Anhören / Pause / Stopp
dd.resize(1300, 720)
dd.show()
pump()
dd.tree.setCurrentItem(dd.tree.topLevelItem(0).child(0))
first = dd.tree.currentItem().data(0, Qt.UserRole)
dd.toggle_play()                       # spielt den ausgewählten Titel
pump()
assert fp.calls[-1] == ("play", first.filename) and dd.b_play.text().strip() == "Pause", (fp.calls, dd.b_play.text())
assert "Midnight Drive" in dd.mp_title.text() and dd.mp_time.text().startswith("0:05")
dd.grab().save(os.path.join(out, "01_duplicates_versions.png"))
dd.toggle_play()                       # Pause
assert fp.calls[-1] == ("toggle", False) and dd.b_play.text().strip() == "Anhören"
# Leertaste im Baum: Pause/Weiter statt Häkchen umschalten
before = dd.tree.currentItem().checkState(COL_MARK)
dd.tree.setFocus()
QTest.keyClick(dd.tree, Qt.Key_Space)
pump()
print("Leertaste:", fp.calls[-1], "Häkchen unverändert:", dd.tree.currentItem().checkState(COL_MARK) == before)
assert fp.calls[-1] == ("toggle", True), fp.calls
# anderer Titel ausgewählt → „Anhören“ spielt diesen
dd.tree.setCurrentItem(dd.tree.topLevelItem(0).child(2))
pump()
assert dd.b_play.text().strip() == "Anhören"
dd.toggle_play()
assert fp.calls[-1][0] == "play"
assert dd.b_stop.text().strip() == "Stop" and dd.mp_stop.toolTip() == "Stop"
assert w.player.btn_stop.toolTip() == "Stop"
dd.stop_play()
assert fp.calls[-1] == ("stop",)
dd.toggle_play()
dd.mp_seek.setValue(12000)
dd.mp_seek.sliderReleased.emit()
assert fp.calls[-1] == ("seek", 12000)
dd.close()
pump()
assert fp.calls[-1] == ("stop",) and fp.auto_advance is True, fp.calls[-3:]
print("Anhören/Pause/Stopp OK, beim Schließen gestoppt")

# Duplikat-Dialog im Hauptfenster mit echtem Player-Objekt öffnen (Verkabelung)
dd2 = DuplicatesDialog(w.model.all, w.s, w.db_path, w, rb_info={}, player=w.player)
assert w.player.auto_advance is False
dd2.show()
pump()
dd2.close()
assert w.player.auto_advance is True

w.lib.discard_pending()
w._closing_ok = True
w.close()
print("UI-Test 1.2.0 OK")

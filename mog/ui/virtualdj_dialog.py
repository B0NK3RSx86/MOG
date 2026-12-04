"""VirtualDJ-Fenster: Datenbanken und Listen von VirtualDJ bearbeiten.

Baut auf dem rekordbox-Fenster auf (gleiche Tabelle, gleicher Listen-Baum mit Drag & Drop,
gleiche Analyse) – anders sind nur das Laden, die Hinweise und „Fehlende Dateien“.
"""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton)

from mog.core import virtualdj as vdj

from .icons import icon
from .rekordbox_dialog import COLLECTION, RekordboxWindow


class VirtualDJWindow(RekordboxWindow):
    APP = "VirtualDJ"

    def _build_top(self, lay):
        top = QHBoxLayout()
        self.b_load = QPushButton(icon("library"), " Laden")
        self.b_load.setToolTip("Datenbanken und Listen von VirtualDJ laden (Home-Ordner und alle angeschlossenen "
                               "Laufwerke)")
        self.b_home = QPushButton(icon("folder"), " Home-Ordner wählen …")
        self.b_missing = QPushButton(icon("x"), " Fehlende Dateien …")
        self.b_missing.setToolTip("Einträge, deren Datei es nicht mehr gibt, anzeigen und entfernen")
        for b in (self.b_load, self.b_home, self.b_missing):
            top.addWidget(b)
        top.addStretch()
        self.lbl_src = QLabel("")
        self.lbl_src.setObjectName("Hint")
        top.addWidget(self.lbl_src)
        lay.addLayout(top)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.b_load.clicked.connect(lambda: self.load())
        self.b_home.clicked.connect(lambda: self.load(choose=True))
        self.b_missing.clicked.connect(lambda: self.clean_missing())
        return [(self.b_load, "library"), (self.b_home, "folder"), (self.b_missing, "x")]

    def _build_body(self, lay):
        super()._build_body(lay)
        self.b_saveas.setVisible(False)
        self.b_add.setText(" Markierte MOG-Titel zur Liste")
        self.b_add.setToolTip("Fügt die im Hauptfenster markierten Titel dieser Liste hinzu. VirtualDJ nimmt "
                              "neue Titel beim nächsten Start selbst in seine Datenbank auf.")
        self.b_newpl.setText(" Liste")

    # ------------------------------------------------------------------ Hooks
    @property
    def lib(self):
        return self.mw.vdj

    def _set_lib(self, lib):
        self.mw.set_virtualdj(lib)

    def _notify(self):
        self.mw.virtualdj_changed()

    def _ids_in_mog(self):
        return self.mw.vdj_ids_in_mog()

    def _kind(self):
        return vdj.VDJ

    def _kind_changed(self, *_):
        self.hint.setObjectName("Warning")
        self.hint.setText(
            "⚠ Direkter Zugriff auf die Datenbanken (database.xml) und Listen („My Lists“) von VirtualDJ – nicht "
            "offiziell von Atomix unterstützt. VirtualDJ muss zum Speichern beendet sein, sonst überschreibt es die "
            "Änderungen beim Beenden. MOG legt vor jedem Speichern eine Sicherung an und lässt Cue-Punkte, "
            "Beatgrid und alles Unbekannte unverändert.")
        self.hint.style().unpolish(self.hint)
        self.hint.style().polish(self.hint)
        self.refresh()

    def refresh(self):
        super().refresh()
        has = self.lib is not None
        self.b_missing.setEnabled(has)
        if has:
            n_db = len(self.lib.dbs)
            self.lbl_src.setText(f"Home: {self.lib.home} · {n_db} Datenbank(en)")
            self.lbl_src.setToolTip("\n".join(self.lib.database_files()) or "keine database.xml gefunden")

    def _on_node(self):
        super()._on_node()
        node = self._node()
        is_pl = node not in (None, COLLECTION) and getattr(node, "kind", "") == "playlist"
        self.b_add.setEnabled(self.lib is not None and is_pl)

    # ------------------------------------------------------------------ Laden
    def load(self, choose=False):
        if not self._ask_unsaved():
            return
        home = self.s.get("virtualdj/home") or vdj.find_home()
        if choose or not home or not os.path.isdir(home):
            start = home or (vdj.home_candidates() or [os.path.expanduser("~")])[0]
            home = QFileDialog.getExistingDirectory(
                self, "Home-Ordner von VirtualDJ wählen (enthält database.xml und „My Lists“)", start)
            if not home:
                return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lib = vdj.VdjLibrary.load(home, backup_dir=os.path.join(self.mw.data_dir, "virtualdj-backups"))
        except vdj.VirtualDJError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "VirtualDJ", str(e))
            return
        QApplication.restoreOverrideCursor()
        if choose:
            self.s.set("virtualdj/home", home)
        self._set_lib(lib)
        self.current = COLLECTION
        if vdj.virtualdj_running():
            QMessageBox.information(self, "VirtualDJ läuft", "VirtualDJ ist gerade geöffnet. Du kannst lesen und "
                                    "bearbeiten – zum Speichern muss VirtualDJ aber beendet sein.")
        self.refresh()

    # ------------------------------------------------------------------ Fehlende Dateien
    def clean_missing(self):
        lib = self.lib
        if lib is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            missing = lib.missing_tracks()
        finally:
            QApplication.restoreOverrideCursor()
        if not missing:
            QMessageBox.information(self, "Fehlende Dateien", "Alle Dateien der angeschlossenen Laufwerke sind "
                                    "vorhanden.")
            return
        sample = "\n".join(t.path for t in missing[:12]) + (f"\n… und {len(missing) - 12} weitere"
                                                           if len(missing) > 12 else "")
        r = QMessageBox.question(
            self, "Fehlende Dateien",
            f"{len(missing)} Einträge verweisen auf Dateien, die es nicht mehr gibt (nur Laufwerke, die gerade "
            f"angeschlossen sind):\n\n{sample}\n\nAus den Datenbanken und allen Listen entfernen? Cue-Punkte "
            "dieser Einträge gehen dabei verloren (eine Sicherung wird beim Speichern angelegt).")
        if r != QMessageBox.Yes:
            return
        for t in missing:
            lib.remove_track(t.id, from_collection=True)
        self._changed()
        self.current = COLLECTION
        self._fill_tree()
        self._on_node()
        self.lbl_state.setText(f"{len(missing)} Einträge entfernt · {lib.changes} ungespeicherte Änderung(en)")

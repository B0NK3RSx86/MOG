"""Ordner umbenennen – einzeln oder mehrere nach Muster, mit Vorschau."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QToolButton, QVBoxLayout)

from mog.core import actions as A
from mog.core import folders as F
from mog.core.track import TAG_FIELDS

from .dialogs import primary
from .icons import icon
from .theme import C

COL_OLD, COL_NEW, COL_N, COL_HINT = range(4)


class FolderRenameDialog(QDialog):
    def __init__(self, tracks, mw):
        super().__init__(mw)
        self.mw = mw
        self.s = mw.s
        self.sel = [t for t in tracks if not t.missing]
        self.setWindowTitle("Ordner umbenennen")
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.resize(1080, 640)
        lay = QVBoxLayout(self)
        t = QLabel("Ordner umbenennen")
        t.setObjectName("BigTitle")
        lay.addWidget(t)
        h = QLabel("Der ganze Ordner wird umbenannt – Cover-Bilder und alle anderen Dateien bleiben darin. Neue Namen "
                   "direkt in die Tabelle tippen oder unten per Muster, Ersetzen oder Schreibweise bilden. Bibliothek, "
                   "rekordbox und VirtualDJ werden angepasst; rückgängig machbar.")
        h.setObjectName("Hint")
        h.setWordWrap(True)
        lay.addWidget(h)

        g = QGridLayout()
        g.addWidget(QLabel("Ordner:"), 0, 0)
        self.cmb_level = QComboBox()
        self.cmb_level.addItem("Ordner der markierten Titel", 1)
        self.cmb_level.addItem("Eine Ebene höher (z. B. Artist-Ordner)", 2)
        self.cmb_level.addItem("Zwei Ebenen höher", 3)
        g.addWidget(self.cmb_level, 0, 1)
        g.addWidget(QLabel("Muster:"), 1, 0)
        self.ed_pattern = QLineEdit(self.s.get("folders/pattern") or "%albumartist% - %album% (%year%)")
        prow = QHBoxLayout()
        prow.addWidget(self.ed_pattern, 1)
        b_ph = QToolButton()
        b_ph.setText("Platzhalter ▾")
        b_ph.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b_ph)
        for f in TAG_FIELDS:
            m.addAction(f"%{f}%  ({A.FIELD_LABELS.get(f, f)})", lambda f=f: self.ed_pattern.insert(f"%{f}%"))
        m.addSeparator()
        for f, lab in (("_folder", "bisheriger Ordnername"), ("_parent", "übergeordneter Ordner"),
                       ("_count", "Anzahl Titel")):
            m.addAction(f"%{f}%  ({lab})", lambda f=f: self.ed_pattern.insert(f"%{f}%"))
        b_ph.setMenu(m)
        prow.addWidget(b_ph)
        self.b_pattern = QPushButton(icon("wand"), " Muster anwenden")
        prow.addWidget(self.b_pattern)
        g.addLayout(prow, 1, 1)
        g.addWidget(QLabel("Ersetzen:"), 2, 0)
        rrow = QHBoxLayout()
        self.ed_find = QLineEdit()
        self.ed_find.setPlaceholderText("Suchen")
        self.ed_repl = QLineEdit()
        self.ed_repl.setPlaceholderText("Ersetzen durch")
        self.b_replace = QPushButton(icon("swap"), " Ersetzen")
        rrow.addWidget(self.ed_find, 1)
        rrow.addWidget(self.ed_repl, 1)
        rrow.addWidget(self.b_replace)
        g.addLayout(rrow, 2, 1)
        g.addWidget(QLabel("Schreibweise:"), 3, 0)
        crow = QHBoxLayout()
        self.cmb_case = QComboBox()
        for k, text in (("title", "Wortanfänge Groß"), ("upper", "ALLES GROSS"), ("lower", "alles klein"),
                        ("sentence", "Satzanfang groß"), ("brackets", "Klammerinhalte entfernen"),
                        ("spaces", "Doppelte Leerzeichen entfernen")):
            self.cmb_case.addItem(text, k)
        self.b_case = QPushButton(icon("tag"), " Anwenden")
        self.b_reset = QPushButton(icon("undo"), " Alle zurücksetzen")
        crow.addWidget(self.cmb_case)
        crow.addWidget(self.b_case)
        crow.addStretch()
        crow.addWidget(self.b_reset)
        g.addLayout(crow, 3, 1)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Ordner (bisher)", "Neuer Name", "Titel", "Hinweis"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(COL_OLD, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_NEW, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_N, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(COL_HINT, QHeaderView.Interactive)
        self.table.setColumnWidth(COL_HINT, 240)
        lay.addWidget(self.table, 1)
        self.lbl_sum = QLabel("")
        self.lbl_sum.setObjectName("Muted")
        lay.addWidget(self.lbl_sum)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.b_apply = primary(QPushButton(icon("check", "#FFFFFF"), "  Umbenennen"))
        bb.addButton(self.b_apply, QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.cmb_level.currentIndexChanged.connect(lambda _i: self._load())
        self.b_pattern.clicked.connect(lambda: self.apply_pattern())
        self.ed_pattern.returnPressed.connect(lambda: self.apply_pattern())
        self.b_replace.clicked.connect(lambda: self._transform({"type": "replace", "find": self.ed_find.text(),
                                                                "repl": self.ed_repl.text()}))
        self.b_case.clicked.connect(lambda: self._apply_case())
        self.b_reset.clicked.connect(lambda: self._load())
        self.table.itemChanged.connect(lambda _it: self._validate())
        self._load()

    # ------------------------------------------------------------------ Daten
    def _load(self):
        level = self.cmb_level.currentData()
        roots = self.mw.lib.roots()
        groups = F.group_tracks(self.sel, level, roots)
        # alle Titel der Bibliothek in diesen Ordnern (für die Tag-Werte), nicht nur die markierten
        keys = {os.path.normcase(d) for d in groups}
        full = {d: [] for d in groups}
        lookup = {os.path.normcase(d): d for d in groups}
        for t in self.mw.model.all:
            d = F.folder_of(t.path, level)
            if os.path.normcase(d) in keys:
                full[lookup[os.path.normcase(d)]].append(t)
        self.groups = sorted(((d, full[d] or groups[d]) for d in groups), key=lambda x: x[0].lower())
        self.mixed = {}
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.groups))
        for r, (d, ts) in enumerate(self.groups):
            it = QTableWidgetItem(d)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            it.setToolTip(d)
            self.table.setItem(r, COL_OLD, it)
            self.table.setItem(r, COL_NEW, QTableWidgetItem(os.path.basename(d)))
            n = QTableWidgetItem(str(len(ts)))
            n.setFlags(Qt.ItemIsEnabled)
            n.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, COL_N, n)
            hint = QTableWidgetItem("")
            hint.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(r, COL_HINT, hint)
        self.table.blockSignals(False)
        self._validate()

    def _names(self):
        return [(d, (self.table.item(r, COL_NEW).text() if self.table.item(r, COL_NEW) else "").strip())
                for r, (d, _ts) in enumerate(self.groups)]

    def _set_names(self, names):
        self.table.blockSignals(True)
        for r, name in enumerate(names):
            if name is not None:
                self.table.item(r, COL_NEW).setText(name)
        self.table.blockSignals(False)
        self._validate()

    # ------------------------------------------------------------------ Werkzeuge
    def apply_pattern(self):
        pat = self.ed_pattern.text().strip()
        if not pat:
            return
        self.s.set("folders/pattern", pat)
        rows = self._target_rows()
        names, self.mixed = [], {}
        for r, (d, ts) in enumerate(self.groups):
            if r not in rows:
                names.append(None)
                continue
            name, mixed = F.render_name(pat, ts, d)
            names.append(name)
            if mixed:
                self.mixed[r] = mixed
        self._set_names(names)

    def _target_rows(self):
        sel = {i.row() for i in self.table.selectedIndexes()}
        return sel if len(sel) > 1 else set(range(len(self.groups)))

    def _transform(self, action):
        if action.get("type") == "replace" and not action.get("find"):
            return
        rows = self._target_rows()
        names = []
        for r, (_d, name) in enumerate(self._names()):
            if r not in rows:
                names.append(None)
                continue
            try:
                names.append(F.clean_name(A._transform(action, name)))
            except A.ActionError as e:
                QMessageBox.warning(self, "Ordner umbenennen", str(e))
                return
        self._set_names(names)

    def _apply_case(self):
        m = self.cmb_case.currentData()
        if m in ("brackets", "spaces"):
            self._transform({"type": "remove", "mode": m})
        else:
            self._transform({"type": "case", "mode": m, "exceptions": A.DEFAULT_EXCEPTIONS})

    # ------------------------------------------------------------------ Prüfen / Ausführen
    def _validate(self):
        names = self._names()
        problems = F.check(names)
        changed = 0
        self.table.blockSignals(True)
        for r, (d, name) in enumerate(names):
            hint = self.table.item(r, COL_HINT)
            new_it = self.table.item(r, COL_NEW)
            is_changed = name != os.path.basename(d)
            if r in problems:
                hint.setText("⚠ " + problems[r])
                hint.setForeground(QColor(C["bad"]))
                new_it.setForeground(QColor(C["bad"]))
            elif r in self.mixed and is_changed:
                hint.setText("? uneinheitlich: " + ", ".join(A.FIELD_LABELS.get(f, f) for f in self.mixed[r]))
                hint.setForeground(QColor(C["warn"]))
                new_it.setForeground(QColor(C["accent2"]))
            else:
                hint.setText("● wird umbenannt" if is_changed else "")
                hint.setForeground(QColor(C["accent2"] if is_changed else C["text2"]))
                new_it.setForeground(QColor(C["accent2"] if is_changed else C["text"]))
            changed += 1 if is_changed and r not in problems else 0
        self.table.blockSignals(False)
        self.problems = problems
        txt = f"{len(names)} Ordner · {changed} werden umbenannt"
        if problems:
            txt += f" · ⚠ {len(problems)} Problem(e) – werden ausgelassen"
        self.lbl_sum.setText(txt)
        self.b_apply.setEnabled(changed > 0)

    def apply(self):
        names = self._names()
        todo = [(d, os.path.join(os.path.dirname(d), name)) for r, (d, name) in enumerate(names)
                if r not in self.problems and name and name != os.path.basename(d)]
        if not todo:
            return
        mixed = [r for r in self.mixed if names[r][1] != os.path.basename(names[r][0])]
        msg = f"{len(todo)} Ordner umbenennen?"
        if mixed:
            msg += (f"\n\nBei {len(mixed)} Ordner(n) sind die Tag-Werte nicht einheitlich (es wurde der häufigste Wert "
                    "genommen) – bitte die mit „?“ markierten Zeilen prüfen.")
        if QMessageBox.question(self, "Ordner umbenennen", msg) != QMessageBox.Yes:
            return
        summary, errors = self.mw.apply_folder_renames(todo)
        if errors:
            QMessageBox.warning(self, "Ordner umbenennen", summary + "\n\nNicht umbenannt:\n" + "\n".join(errors[:15]))
        self.accept()

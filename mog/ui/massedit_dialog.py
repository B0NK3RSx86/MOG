"""Massenbearbeitung wie in Mp3tag: Aktionen und Konverter mit Live-Vorschau.

Links die Aktionsgruppe (Liste von Aktionen, speicherbar), rechts die Vorschau aller markierten
Titel. „Ausführen“ merkt Tag-Änderungen vor (wie jede Tag-Bearbeitung in MOG) und benennt/verschiebt
Dateien sofort – beides lässt sich mit „Letzte Ausführung rückgängig“ zurücknehmen.
"""
import json
import os

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QTableView,
                               QToolButton, QVBoxLayout, QWidget)

from mog.core import actions as A
from mog.core.track import TAG_FIELDS

from .dialogs import primary, run_task
from .icons import icon
from .theme import C

FIELD_CHOICES = [A.ALL] + TAG_FIELDS + [A.FILENAME]
PREVIEW_LIMIT = 5000          # bis zu so vielen Titeln wird die Zusammenfassung sofort berechnet

ADD_MENU = [
    ("Aktionen", [("replace", "Ersetzen …"), ("regex", "Ersetzen mit regulärem Ausdruck …"),
                  ("remove", "Entfernen …"), ("case", "Groß-/Kleinschreibung …"), ("insert", "Text einfügen …"),
                  ("format", "Feld formatieren / Tag → Tag …"), ("guess", "Feld zerlegen …"),
                  ("feat", "„feat.“ aus dem Titel verschieben …"), ("clear", "Feld leeren …"),
                  ("number", "Automatisch nummerieren …")]),
    ("Konverter", [("guess_filename", "Dateiname → Tag …"), ("format_filename", "Tag → Dateiname …"),
                   ("lines", "Textliste → Tag …"), ("move", "Ordnerstruktur aus Tags (verschieben) …")]),
]


def _field_combo(choices, current):
    cb = QComboBox()
    for f in choices:
        cb.addItem(A.FIELD_LABELS.get(f, f), f)
    i = cb.findData(current)
    cb.setCurrentIndex(i if i >= 0 else 0)
    return cb


def _affected(a):
    """Felder, die eine Aktion ändern kann (für die Spalten der Vorschau)."""
    t = a.get("type")
    f = a.get("field", "title")
    if t in ("replace", "regex", "remove", "case", "insert", "clear", "format"):
        return A.TEXT_FIELDS if f == A.ALL else [f]
    if t in ("guess", "lines") and "%" in (a.get("pattern") or ""):
        try:
            return A.guess_regex(a["pattern"])[1]
        except A.ActionError:
            return []
    if t == "lines":
        return [f]
    if t == "feat":
        return ["title", "artist"]
    if t == "number":
        return ["track"]
    if t == "move":
        return ["_folder"]
    return []


# --------------------------------------------------------------------------
# Eine Aktion bearbeiten
# --------------------------------------------------------------------------
class ActionEditor(QDialog):
    def __init__(self, action, sample_tracks, parent=None):
        super().__init__(parent)
        self.a = dict(action)
        self.samples = list(sample_tracks)[:3]
        t = self.a["type"]
        self.setWindowTitle(A.TYPES.get(t, t))
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        self.form = QFormLayout()
        lay.addLayout(self.form)
        self.w = {}
        self._pattern_edits = []
        build = getattr(self, f"_build_{t}")
        build()
        self.hint = QLabel("")
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.example = QLabel("")
        self.example.setObjectName("Muted")
        self.example.setWordWrap(True)
        self.example.setTextFormat(Qt.PlainText)
        lay.addWidget(self.example)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = primary(QPushButton("Übernehmen"))
        bb.addButton(self.ok, QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for wdg in self.w.values():
            for sig in ("textChanged", "currentIndexChanged", "toggled", "valueChanged"):
                if hasattr(wdg, sig):
                    getattr(wdg, sig).connect(self._update)
                    break
        self._update()

    # --- Bausteine ------------------------------------------------------------
    def _line(self, key, label, default="", tip=""):
        e = QLineEdit(str(self.a.get(key, default) or ""))
        if tip:
            e.setToolTip(tip)
        self.w[key] = e
        self.form.addRow(label, e)
        return e

    def _pattern(self, key, label, default=""):
        e = QLineEdit(str(self.a.get(key, default) or ""))
        b = QToolButton()
        b.setText("Platzhalter ▾")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        for f in TAG_FIELDS:
            m.addAction(f"%{f}%  ({A.FIELD_LABELS.get(f, f)})", lambda f=f: e.insert(f"%{f}%"))
        m.addSeparator()
        for f, lab in A.EXTRA_PLACEHOLDERS.items():
            m.addAction(f"%{f}%  ({lab})", lambda f=f: e.insert(f"%{f}%"))
        b.setMenu(m)
        row = QHBoxLayout()
        row.addWidget(e, 1)
        row.addWidget(b)
        self.w[key] = e
        self.form.addRow(label, row)
        return e

    def _combo(self, key, label, items, default):
        cb = QComboBox()
        for k, text in items:
            cb.addItem(text, k)
        i = cb.findData(self.a.get(key, default))
        cb.setCurrentIndex(i if i >= 0 else 0)
        self.w[key] = cb
        self.form.addRow(label, cb)
        return cb

    def _field(self, key="field", label="Feld:", choices=None, default="title"):
        cb = _field_combo(choices or FIELD_CHOICES, self.a.get(key, default))
        self.w[key] = cb
        self.form.addRow(label, cb)
        return cb

    def _check(self, key, text, default=False):
        c = QCheckBox(text)
        c.setChecked(bool(self.a.get(key, default)))
        self.w[key] = c
        self.form.addRow("", c)
        return c

    def _spin(self, key, label, lo, hi, default):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(int(self.a.get(key, default) or default))
        self.w[key] = s
        self.form.addRow(label, s)
        return s

    # --- je Typ ---------------------------------------------------------------
    def _build_replace(self):
        self._field()
        self._line("find", "Suchen:")
        self._line("repl", "Ersetzen durch:")
        self._check("case", "Groß-/Kleinschreibung beachten")
        self._check("word", "Nur ganze Wörter")

    def _build_regex(self):
        self._field()
        self._line("pattern", "Regulärer Ausdruck:")
        self._line("repl", "Ersetzen durch:", tip="Rückverweise auf Gruppen: $1, $2 … (oder \\1)")
        self._check("case", "Groß-/Kleinschreibung beachten")

    def _build_remove(self):
        self._field()
        self._combo("mode", "Entfernen:", [("text", "Text"), ("first", "Erste n Zeichen"), ("last", "Letzte n Zeichen"),
                                          ("brackets", "Klammerinhalte"), ("spaces", "Doppelte Leerzeichen / Rand"),
                                          ("chars", "Einzelne Zeichen"), ("after", "Alles ab Text"),
                                          ("before", "Alles bis einschließlich Text")], "text")
        self._line("text", "Text / Zeichen:")
        self._spin("n", "Anzahl Zeichen:", 0, 500, 1)
        self._combo("brackets", "Klammern:", [("all", "( ) [ ] { }"), ("round", "nur ( )"), ("square", "nur [ ]")],
                    "all")

    def _build_case(self):
        self._field()
        self._combo("mode", "Schreibweise:", [("title", "Wortanfänge Groß"), ("upper", "ALLES GROSS"),
                                             ("lower", "alles klein"), ("sentence", "Satzanfang groß")], "title")
        self._line("exceptions", "Ausnahmen (Komma):", A.DEFAULT_EXCEPTIONS,
                   tip="Diese Wörter behalten genau diese Schreibweise (nur bei „Wortanfänge Groß“)")

    def _build_insert(self):
        self._field()
        self._combo("mode", "Wo:", [("append", "Anhängen"), ("prepend", "Voranstellen"),
                                   ("position", "An Stelle …")], "append")
        self._line("text", "Text:")
        self._spin("pos", "Stelle (0 = Anfang):", 0, 500, 0)

    def _build_format(self):
        self._field(choices=A.TARGET_FIELDS)
        self._pattern("pattern", "Muster:", "%artist% - %title%")

    def _build_guess(self):
        cb = _field_combo(A.SOURCE_FIELDS, self.a.get("source", A.FILENAME))
        cb.setEditable(True)
        cb.setToolTip("Quelle: ein Feld – oder ein Muster wie %_folder% (Ordnername)")
        if "%" in (self.a.get("source") or ""):
            cb.setEditText(self.a["source"])
        self.w["source"] = cb
        self.form.addRow("Quelle:", cb)
        self._pattern("pattern", "Muster:", "%artist% - %title%")
        self._check("keep_empty", "Leere Teile nicht übernehmen (vorhandene Werte bleiben)", True)

    def _build_feat(self):
        self._combo("mode", "„feat. …“:", [("artist", "an den Artist anhängen"), ("remove", "nur entfernen")],
                    "artist")
        self._combo("word", "Schreibweise:", [("feat.", "feat."), ("ft.", "ft."), ("featuring", "featuring")],
                    "feat.")

    def _build_clear(self):
        self._field(choices=[A.ALL] + TAG_FIELDS)

    def _build_number(self):
        self._spin("start", "Beginnen mit:", 0, 99999, 1)
        self._spin("step", "Schrittweite:", 1, 100, 1)
        self._spin("digits", "Stellen (0 = ohne Nullen):", 0, 5, 2)
        self._check("per_folder", "In jedem Ordner neu beginnen", True)
        self._check("total", "Gesamtzahl anhängen (z. B. 03/12)", False)

    def _build_lines(self):
        e = QPlainTextEdit(self.a.get("text", ""))
        e.setPlaceholderText("Eine Zeile je Titel – in der Reihenfolge der Vorschau")
        e.setMinimumHeight(160)
        self.w["text"] = e
        b = QPushButton(icon("plus"), " Aus Zwischenablage einfügen")
        b.clicked.connect(lambda: e.setPlainText(QApplication.clipboard().text()))
        box = QVBoxLayout()
        box.addWidget(e)
        box.addWidget(b)
        self.form.addRow("Zeilen:", box)
        self._field(choices=A.TARGET_FIELDS)
        self._pattern("pattern", "oder Muster:", "")
        self.w["pattern"].setPlaceholderText("leer = ganze Zeile ins Feld; z. B. %artist% - %title%")

    def _build_move(self):
        e = QLineEdit(self.a.get("base", ""))
        b = QPushButton(icon("folder"), "")
        b.clicked.connect(lambda: e.setText(QFileDialog.getExistingDirectory(self, "Zielordner", e.text()) or e.text()))
        row = QHBoxLayout()
        row.addWidget(e, 1)
        row.addWidget(b)
        self.w["base"] = e
        self.form.addRow("Zielordner:", row)
        self._pattern("pattern", "Unterordner-Muster:", "%genre%/%artist%")

    # --- Werte -------------------------------------------------------------------
    def value(self):
        a = {"type": self.a["type"]}
        if "off" in self.a:
            a["off"] = self.a["off"]
        for k, wdg in self.w.items():
            if isinstance(wdg, QCheckBox):
                a[k] = wdg.isChecked()
            elif isinstance(wdg, QSpinBox):
                a[k] = wdg.value()
            elif isinstance(wdg, QComboBox):
                if wdg.isEditable() and wdg.currentText() != wdg.itemText(wdg.currentIndex()):
                    a[k] = wdg.currentText()
                else:
                    a[k] = wdg.currentData()
            elif isinstance(wdg, QPlainTextEdit):
                a[k] = wdg.toPlainText()
            else:
                a[k] = wdg.text()
        return a

    def _update(self, *_):
        a = self.value()
        t = a["type"]
        hints = {
            "regex": "Beispiel: Muster ^(.+) - (.+)$ und Ersetzen $2 - $1 tauscht die Teile.",
            "format": "Platzhalter wie %artist%, %title%, %track% (zweistellig), %_folder% (Ordnername).",
            "guess": "Das Muster beschreibt den Aufbau der Quelle, z. B. „%track% - %artist% - %title%“. "
                     "%_dummy% überspringt einen Teil.",
            "lines": "Zeile 1 gehört zum ersten Titel der Vorschau usw. – Reihenfolge vorher prüfen.",
            "move": "Die Dateien werden beim Ausführen verschoben. Am besten einen Ordner innerhalb einer "
                    "eingelesenen Quelle wählen.",
            "number": "Nummeriert in der Reihenfolge der Vorschau (zuerst nach Ordner sortieren).",
        }
        self.hint.setText(hints.get(t, ""))
        if t in ("remove",):
            m = a.get("mode")
            self.w["text"].setEnabled(m in ("text", "chars", "after", "before"))
            self.w["n"].setEnabled(m in ("first", "last"))
            self.w["brackets"].setEnabled(m == "brackets")
        if t == "case":
            self.w["exceptions"].setEnabled(a.get("mode") == "title")
        if t == "insert":
            self.w["pos"].setEnabled(a.get("mode") == "position")
        # Beispiel an den ersten markierten Titeln
        lines, ok = [], True
        try:
            p = A.Planner([a], self.samples)
            for i, tr in enumerate(self.samples):
                r = p.result(i)
                if r["error"]:
                    lines.append(f"⚠ {r['error']}")
                    ok = False
                    continue
                ch = [f"{A.FIELD_LABELS.get(k, k)}: „{v}“" for k, v in r["tags"].items()]
                if r["path"]:
                    ch.append(f"Datei: {os.path.basename(r['path'])}"
                              + (f"  (Ordner: {os.path.dirname(r['path'])})" if t == "move" else ""))
                lines.append(f"{tr.filename}\n   → " + ("; ".join(ch) if ch else "keine Änderung"))
        except A.ActionError as e:
            lines.append(f"⚠ {e}")
            ok = False
        self.example.setText("Beispiel:\n" + "\n".join(lines) if lines else "")
        self.ok.setEnabled(ok or not self.samples)

    def _accept(self):
        a = self.value()
        try:
            A.Planner([a], [])
        except A.ActionError as e:
            QMessageBox.warning(self, "Aktion", str(e))
            return
        if a["type"] == "move" and not a.get("base"):
            QMessageBox.warning(self, "Aktion", "Bitte einen Zielordner wählen.")
            return
        self.a = a
        self.accept()


# --------------------------------------------------------------------------
# Vorschau
# --------------------------------------------------------------------------
class PreviewModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.planner = None
        self.rows = []              # Indizes in planner.tracks (für „nur geänderte“)
        self.cols = [A.FILENAME]
        self.conflicts = {}

    def set_planner(self, planner, cols, rows=None):
        self.beginResetModel()
        self.planner = planner
        self.cols = cols
        self.rows = rows if rows is not None else list(range(len(planner) if planner else 0))
        self.conflicts = {}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.cols) + 1

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if section == 0:
                return ""
            c = self.cols[section - 1]
            return {"_folder": "Ordner", A.FILENAME: "Dateiname"}.get(c, A.FIELD_LABELS.get(c, c))
        if orientation == Qt.Vertical and role == Qt.DisplayRole:
            return str(section + 1)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or self.planner is None:
            return None
        i = self.rows[index.row()]
        try:
            v, old, err = self.planner.row(i)
        except Exception as e:  # noqa: BLE001 – Vorschau darf nie abstürzen
            v, old, err = {}, {}, str(e)
        conflict = self.conflicts.get(i, "")
        if index.column() == 0:
            if role == Qt.DisplayRole:
                return "⚠" if (err or conflict) else ("●" if self._changed(v, old) else "")
            if role == Qt.ForegroundRole:
                return QColor(C["bad"] if (err or conflict) else C["accent2"])
            if role == Qt.ToolTipRole:
                return err or conflict or None
            if role == Qt.TextAlignmentRole:
                return int(Qt.AlignCenter)
            return None
        c = self.cols[index.column() - 1]
        new, before = v.get(c, ""), old.get(c, "")
        changed = (new or "") != (before or "")
        if role == Qt.DisplayRole:
            return new
        if role == Qt.ToolTipRole:
            return f"vorher: {before}" if changed else before
        if role == Qt.ForegroundRole:
            if err or (conflict and c in (A.FILENAME, "_folder")):
                return QColor(C["bad"])
            return QColor(C["accent2"]) if changed else QColor(C["text2"])
        if role == Qt.FontRole and changed:
            f = QFont()
            f.setBold(True)
            return f
        return None

    @staticmethod
    def _changed(v, old):
        return any((v.get(k) or "") != (old.get(k) or "") for k in TAG_FIELDS + [A.FILENAME, "_folder"])


# --------------------------------------------------------------------------
# Hauptdialog
# --------------------------------------------------------------------------
class MassEditDialog(QDialog):
    def __init__(self, tracks, mw):
        super().__init__(mw)
        self.mw = mw
        self.s = mw.s
        self.tracks = sorted([t for t in tracks if not t.missing],
                             key=lambda t: (os.path.normcase(t.folder), os.path.normcase(t.filename)))
        self.setWindowTitle("Massenbearbeitung – Aktionen & Konverter")
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.resize(1260, 760)
        self.actions = self._load_json("massedit/last", [])
        if not isinstance(self.actions, list):
            self.actions = []
        self.groups = self._load_json("massedit/groups", {})
        if not isinstance(self.groups, dict):
            self.groups = {}

        lay = QVBoxLayout(self)
        n = len(self.tracks)
        t = QLabel(f"{n:,} Titel bearbeiten".replace(",", "."))
        t.setObjectName("BigTitle")
        lay.addWidget(t)
        h = QLabel("Aktionen werden der Reihe nach auf jeden Titel angewandt – die Vorschau rechts zeigt das Ergebnis "
                   "(geänderte Werte hervorgehoben, alter Wert im Tooltip). „Ausführen“ merkt Tag-Änderungen vor "
                   "(Speichern schreibt sie in die Dateien) und benennt/verschiebt Dateien sofort.")
        h.setObjectName("Hint")
        h.setWordWrap(True)
        lay.addWidget(h)

        split = QSplitter(Qt.Horizontal)
        # --- links: Aktionsgruppe
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        grow = QHBoxLayout()
        grow.addWidget(QLabel("Gruppe:"))
        self.cmb_group = QComboBox()
        self.cmb_group.setMinimumWidth(180)
        grow.addWidget(self.cmb_group, 1)
        self.b_gmenu = QToolButton()
        self.b_gmenu.setText("…")
        self.b_gmenu.setPopupMode(QToolButton.InstantPopup)
        gm = QMenu(self.b_gmenu)
        gm.addAction(icon("save"), "Als Gruppe speichern …", lambda: self.save_group())
        gm.addAction(icon("trash", C["bad"]), "Gruppe löschen", lambda: self.delete_group())
        gm.addSeparator()
        gm.addAction(icon("download"), "Gruppen importieren …", lambda: self.import_groups())
        gm.addAction(icon("save"), "Gruppen exportieren …", lambda: self.export_groups())
        self.b_gmenu.setMenu(gm)
        grow.addWidget(self.b_gmenu)
        ll.addLayout(grow)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.model().rowsMoved.connect(lambda *_: self._list_reordered())
        self.list.itemChanged.connect(self._item_toggled)
        self.list.itemDoubleClicked.connect(lambda _it: self.edit_action())
        ll.addWidget(self.list, 1)
        brow = QHBoxLayout()
        self.b_add = QPushButton(icon("plus"), " Aktion")
        am = QMenu(self.b_add)
        for title, entries in ADD_MENU:
            sec = am.addSection(title)
            sec.setEnabled(False)
            for key, text in entries:
                am.addAction(text, lambda k=key: self.add_action(k))
        self.b_add.setMenu(am)
        self.b_edit = QPushButton(icon("tag"), "")
        self.b_edit.setToolTip("Aktion bearbeiten (Doppelklick)")
        self.b_del = QPushButton(icon("x"), "")
        self.b_del.setToolTip("Aktion entfernen")
        self.b_up = QPushButton(icon("up"), "")
        self.b_down = QPushButton(icon("down"), "")
        self.b_clear = QPushButton(icon("eraser"), "")
        self.b_clear.setToolTip("Alle Aktionen entfernen")
        for b in (self.b_add, self.b_edit, self.b_del, self.b_up, self.b_down, self.b_clear):
            brow.addWidget(b)
        brow.addStretch()
        ll.addLayout(brow)
        split.addWidget(left)

        # --- rechts: Vorschau
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        top = QHBoxLayout()
        self.lbl_sum = QLabel("")
        self.lbl_sum.setObjectName("Muted")
        top.addWidget(self.lbl_sum, 1)
        self.chk_changed = QCheckBox("Nur geänderte Titel")
        self.chk_changed.setEnabled(n <= PREVIEW_LIMIT)
        self.chk_changed.toggled.connect(lambda _c: self._rebuild())
        top.addWidget(self.chk_changed)
        rl.addLayout(top)
        self.model = PreviewModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        rl.addWidget(self.table, 1)
        split.addWidget(right)
        split.setSizes([380, 880])
        lay.addWidget(split, 1)

        bottom = QHBoxLayout()
        self.b_undo = QPushButton(icon("undo"), " Letzte Ausführung rückgängig")
        self.b_undo.setToolTip("Nimmt die zuletzt ausgeführte Massenbearbeitung zurück (Tags und Dateinamen)")
        bottom.addWidget(self.b_undo)
        bottom.addStretch()
        self.b_run = primary(QPushButton(icon("check", "#FFFFFF"), "  Ausführen"))
        b_close = QPushButton("Schließen")
        bottom.addWidget(self.b_run)
        bottom.addWidget(b_close)
        lay.addLayout(bottom)

        self.b_edit.clicked.connect(lambda: self.edit_action())
        self.b_del.clicked.connect(lambda: self.remove_action())
        self.b_up.clicked.connect(lambda: self.move_action(-1))
        self.b_down.clicked.connect(lambda: self.move_action(1))
        self.b_clear.clicked.connect(lambda: self.clear_actions())
        self.b_run.clicked.connect(lambda: self.execute())
        self.b_undo.clicked.connect(lambda: self.undo())
        b_close.clicked.connect(self.close)
        self.cmb_group.activated.connect(lambda _i: self._group_chosen())
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._rebuild)
        self._fill_groups()
        self._fill_list()
        self._update_undo()

    # ------------------------------------------------------------------ Speicher
    def _load_json(self, key, default):
        raw = self.s.get(key)
        if not raw:
            return default
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return default

    def _save_state(self):
        self.s.set("massedit/last", json.dumps([A.clean_action(a) for a in self.actions], ensure_ascii=False))
        self.s.set("massedit/groups", json.dumps(self.groups, ensure_ascii=False))

    def closeEvent(self, e):
        self._save_state()
        super().closeEvent(e)

    def done(self, r):
        self._save_state()
        super().done(r)

    # ------------------------------------------------------------------ Gruppen
    def _fill_groups(self, select=None):
        self.cmb_group.blockSignals(True)
        self.cmb_group.clear()
        self.cmb_group.addItem("— aktuelle Aktionen —", None)
        for name in sorted(self.groups, key=str.lower):
            self.cmb_group.addItem(name, "user:" + name)
        if self.groups:
            self.cmb_group.insertSeparator(self.cmb_group.count())
        for name in A.BUILTIN_GROUPS:
            self.cmb_group.addItem(f"★ {name}", "builtin:" + name)
        if select:
            i = self.cmb_group.findData("user:" + select)
            self.cmb_group.setCurrentIndex(max(0, i))
        self.cmb_group.blockSignals(False)

    def _group(self):
        d = self.cmb_group.currentData()
        return tuple(d.split(":", 1)) if d else None

    def _group_chosen(self):
        d = self._group()
        if not d:
            return
        src = self.groups if d[0] == "user" else A.BUILTIN_GROUPS
        acts = [dict(a) for a in src.get(d[1], [])]
        if self.actions and acts != self.actions and QMessageBox.question(
                self, "Gruppe laden", f"Die aktuellen Aktionen durch „{d[1]}“ ersetzen?") != QMessageBox.Yes:
            return
        self.actions = acts
        self._fill_list()

    def save_group(self):
        if not self.actions:
            QMessageBox.information(self, "Gruppe speichern", "Es gibt noch keine Aktionen.")
            return
        d = self._group()
        name, ok = QInputDialog.getText(self, "Gruppe speichern", "Name der Aktionsgruppe:",
                                        text=d[1] if d and d[0] == "user" else "")
        name = (name or "").strip()
        if not ok or not name:
            return
        if name in self.groups and QMessageBox.question(self, "Gruppe speichern",
                                                        f"„{name}“ gibt es schon. Überschreiben?") != QMessageBox.Yes:
            return
        self.groups[name] = [A.clean_action(a) for a in self.actions]
        self._save_state()
        self._fill_groups(select=name)

    def delete_group(self):
        d = self._group()
        if not d or d[0] != "user":
            QMessageBox.information(self, "Gruppe löschen", "Bitte oben eine eigene Gruppe wählen.")
            return
        if QMessageBox.question(self, "Gruppe löschen", f"„{d[1]}“ löschen?") != QMessageBox.Yes:
            return
        self.groups.pop(d[1], None)
        self._save_state()
        self._fill_groups()

    def export_groups(self):
        if not self.groups:
            QMessageBox.information(self, "Exportieren", "Es gibt noch keine eigenen Gruppen.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Aktionsgruppen exportieren",
                                              os.path.join(os.path.expanduser("~"), "MOG-Aktionen.json"),
                                              "Aktionsgruppen (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"mog_actions": 1, "groups": self.groups}, f, ensure_ascii=False, indent=2)
        except OSError as e:
            QMessageBox.warning(self, "Exportieren", str(e))

    def import_groups(self):
        path, _ = QFileDialog.getOpenFileName(self, "Aktionsgruppen importieren", os.path.expanduser("~"),
                                              "Aktionsgruppen (*.json)")
        if not path:
            return
        try:
            if os.path.getsize(path) > 2_000_000:
                raise A.ActionError("Die Datei ist zu groß.")
            with open(path, encoding="utf-8") as f:
                data = A.clean_groups(json.load(f))
        except (OSError, ValueError, A.ActionError) as e:
            QMessageBox.warning(self, "Importieren", f"Die Datei konnte nicht gelesen werden: {e}")
            return
        self.groups.update(data)
        self._save_state()
        self._fill_groups()
        QMessageBox.information(self, "Importieren", f"{len(data)} Gruppe(n) übernommen.")

    # ------------------------------------------------------------------ Aktionsliste
    def _fill_list(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for i, a in enumerate(self.actions):
            it = QListWidgetItem(f"{i + 1}. {A.TYPES.get(a.get('type'), a.get('type'))}\n    {A.describe(a)}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Unchecked if a.get("off") else Qt.Checked)
            it.setData(Qt.UserRole, i)
            it.setToolTip(A.describe(a))
            self.list.addItem(it)
        self.list.blockSignals(False)
        if select is not None and 0 <= select < self.list.count():
            self.list.setCurrentRow(select)
        has = bool(self.actions)
        for b in (self.b_edit, self.b_del, self.b_up, self.b_down, self.b_clear):
            b.setEnabled(has)
        self._timer.start()

    def _list_reordered(self):
        order = [self.list.item(r).data(Qt.UserRole) for r in range(self.list.count())]
        self.actions = [self.actions[i] for i in order]
        self._fill_list(self.list.currentRow())

    def _item_toggled(self, it):
        i = it.data(Qt.UserRole)
        if i is None or i >= len(self.actions):
            return
        if it.checkState() == Qt.Checked:
            self.actions[i].pop("off", None)
        else:
            self.actions[i]["off"] = True
        self._timer.start()

    def add_action(self, key):
        preset = {"guess_filename": {"type": "guess", "source": A.FILENAME, "pattern": "%artist% - %title%"},
                  "format_filename": {"type": "format", "field": A.FILENAME, "pattern": "%artist% - %title%"}}
        a = preset.get(key, {"type": key})
        dlg = ActionEditor(a, self.tracks, self)
        if dlg.exec():
            self.actions.append(dlg.a)
            self._fill_list(len(self.actions) - 1)

    def edit_action(self):
        r = self.list.currentRow()
        if r < 0:
            return
        dlg = ActionEditor(self.actions[r], self.tracks, self)
        if dlg.exec():
            self.actions[r] = dlg.a
            self._fill_list(r)

    def remove_action(self):
        r = self.list.currentRow()
        if r >= 0:
            del self.actions[r]
            self._fill_list(min(r, len(self.actions) - 1))

    def move_action(self, step):
        r = self.list.currentRow()
        j = r + step
        if r < 0 or not 0 <= j < len(self.actions):
            return
        self.actions[r], self.actions[j] = self.actions[j], self.actions[r]
        self._fill_list(j)

    def clear_actions(self):
        if self.actions and QMessageBox.question(self, "Aktionen", "Alle Aktionen entfernen?") == QMessageBox.Yes:
            self.actions = []
            self._fill_list()

    # ------------------------------------------------------------------ Vorschau
    def _active(self):
        return [a for a in self.actions if not a.get("off")]

    def _planner(self):
        return A.Planner(self._active(), self.tracks)

    def _rebuild(self):
        acts = self._active()
        try:
            p = A.Planner(acts, self.tracks)
        except A.ActionError as e:
            self.model.set_planner(None, [A.FILENAME])
            self.lbl_sum.setText(f"⚠ {e}")
            self.b_run.setEnabled(False)
            return
        cols = [A.FILENAME]
        for a in acts:
            for f in _affected(a):
                if f not in cols and f != A.FILENAME:
                    cols.append(f)
        if len(cols) == 1:
            cols += ["artist", "title"]
        rows = None
        n = len(self.tracks)
        if n <= PREVIEW_LIMIT:
            res = [p.result(i) for i in range(n)]
            changed = [i for i, r in enumerate(res) if r["tags"] or r["path"] or r["error"]]
            n_tags = sum(1 for r in res if r["tags"])
            n_files = sum(1 for r in res if r["path"])
            n_err = sum(1 for r in res if r["error"])
            conflicts = A.find_conflicts(self.tracks, res)
            if self.chk_changed.isChecked():
                rows = changed
            self.model.set_planner(p, cols, rows)
            self.model.conflicts = conflicts
            txt = f"{len(changed)} von {n} Titeln ändern sich · Tags: {n_tags} · Dateien: {n_files}"
            if n_err or conflicts:
                txt += f" · ⚠ {n_err + len(conflicts)} Problem(e)"
            self.lbl_sum.setText(txt if acts else "Noch keine Aktionen – links „+ Aktion“ wählen.")
            self.b_run.setEnabled(bool(changed))
        else:
            self.model.set_planner(p, cols)
            self.lbl_sum.setText(f"{n:,} Titel – die Vorschau wird beim Scrollen berechnet, die Zusammenfassung "
                                 "beim Ausführen.".replace(",", ".") if acts else "Noch keine Aktionen.")
            self.b_run.setEnabled(bool(acts))
        for i, c in enumerate(cols, start=1):
            self.table.setColumnWidth(i, 320 if c in (A.FILENAME, "_folder") else 170)
        self.table.setColumnWidth(0, 28)

    # ------------------------------------------------------------------ Ausführen
    def execute(self):
        try:
            p = self._planner()
        except A.ActionError as e:
            QMessageBox.warning(self, "Ausführen", str(e))
            return
        tracks = self.tracks

        def job(progress, cancel, _item):
            return p.all_results(progress, cancel)

        res = run_task(self, f"Berechne {len(tracks)} Titel …", job) if len(tracks) > 2000 else p.all_results()
        if res is None:
            return
        conflicts = A.find_conflicts(tracks, res)
        errors = {i: r["error"] for i, r in enumerate(res) if r["error"]}
        problems = {**conflicts, **errors}
        todo = [(t, r) for i, (t, r) in enumerate(zip(tracks, res))
                if i not in problems and (r["tags"] or r["path"])]
        if not todo:
            QMessageBox.information(self, "Ausführen", "Es gibt nichts zu ändern." if not problems else
                                    f"Keine Änderung ausführbar – {len(problems)} Problem(e), siehe ⚠ in der Vorschau.")
            return
        n_tags = sum(1 for _t, r in todo if r["tags"])
        n_files = sum(1 for _t, r in todo if r["path"])
        msg = []
        if n_tags:
            msg.append(f"• Tags von {n_tags} Titel(n) ändern – wird vorgemerkt, „Speichern“ schreibt in die Dateien")
        if n_files:
            msg.append(f"• {n_files} Datei(en) umbenennen/verschieben – sofort")
        if problems:
            sample = "\n".join(f"   {tracks[i].filename}: {m}" for i, m in list(problems.items())[:8])
            msg.append(f"\n{len(problems)} Titel mit Problemen werden ausgelassen:\n{sample}")
        if QMessageBox.question(self, "Ausführen", "\n".join(msg) + "\n\nJetzt ausführen?") != QMessageBox.Yes:
            return
        summary, errs = self.mw.apply_mass_edit(todo)
        # Titel-Objekte aktualisieren (Pfade/Tags haben sich geändert)
        by_id = self.mw.model.by_id
        self.tracks = sorted([by_id.get(t.id, t) for t in self.tracks if t.id in by_id or not t.missing],
                             key=lambda t: (os.path.normcase(t.folder), os.path.normcase(t.filename)))
        self._update_undo()
        self._rebuild()
        if errs:
            QMessageBox.warning(self, "Ausführen", summary + "\n\nNicht ausgeführt:\n" + "\n".join(errs[:15]))
        else:
            self.lbl_sum.setText("✓ " + summary)

    def undo(self):
        if not self.mw.mass_undo:
            return
        info = self.mw.mass_undo[-1]
        if QMessageBox.question(self, "Rückgängig", f"Letzte Massenbearbeitung ({info['label']}) zurücknehmen?") \
                != QMessageBox.Yes:
            return
        summary, errs = self.mw.undo_mass_edit()
        by_id = self.mw.model.by_id
        self.tracks = sorted([by_id.get(t.id, t) for t in self.tracks],
                             key=lambda t: (os.path.normcase(t.folder), os.path.normcase(t.filename)))
        self._update_undo()
        self._rebuild()
        if errs:
            QMessageBox.warning(self, "Rückgängig", summary + "\n\nNicht zurückgenommen:\n" + "\n".join(errs[:15]))
        else:
            self.lbl_sum.setText("↶ " + summary)

    def _update_undo(self):
        u = self.mw.mass_undo
        self.b_undo.setEnabled(bool(u))
        self.b_undo.setToolTip(f"Zurücknehmen: {u[-1]['label']}" if u else "Noch nichts ausgeführt")

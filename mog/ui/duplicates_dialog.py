"""Duplikate finden, prüfen, anhören, löschen oder in einen Ordner verschieben."""
import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
                               QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSlider, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from mog.core import duplicates
from mog.core.fingerprint import find_fpcalc
from mog.core.library import Library
from mog.core.track import format_date, format_duration, format_size

from .dialogs import primary, run_task
from .icons import format_badge, icon
from .theme import C

REASON_LABEL = {"tags": "gleiche Tags", "identisch": "identische Datei", "fingerprint": "gleicher Klang"}

# Spalten
COL_MARK, COL_ARTIST, COL_TITLE, COL_VERSION, COL_LEN, COL_KBPS, COL_CREATED, COL_FMT, COL_RB, COL_PATH = \
    range(10)
HEADERS = ["Löschen", "Artist", "Titel", "Version", "Länge", "kbps", "Erstellt", "Format", "rekordbox", "Ordner"]
WIDTHS = [92, 180, 220, 200, 58, 54, 122, 66, 96, 300]

RULES = [
    ("quality", "Beste Qualität behalten"),
    ("oldest", "Älteste Datei behalten (Erstellungsdatum)"),
    ("newest", "Neueste Datei behalten (Erstellungsdatum)"),
    ("rekordbox", "Datei aus rekordbox behalten"),
    ("folder", "Datei aus bevorzugtem Ordner behalten …"),
]


def pick_keep(group_tracks, rule, rb_info=None, folder=None):
    """Wählt den zu behaltenden Titel einer Gruppe. group_tracks ist nach Qualität sortiert."""
    ts = list(group_tracks)
    best = ts[0]
    if rule == "oldest":
        dated = [t for t in ts if t.created]
        return min(dated, key=lambda t: t.created) if dated else best
    if rule == "newest":
        dated = [t for t in ts if t.created]
        return max(dated, key=lambda t: t.created) if dated else best
    if rule == "rekordbox" and rb_info:
        inrb = [t for t in ts if t.id in rb_info]
        return max(inrb, key=lambda t: len(rb_info[t.id])) if inrb else best
    if rule == "folder" and folder:
        pref = folder.rstrip("/\\") + os.sep
        inside = [t for t in ts if t.path.startswith(pref)]
        return inside[0] if inside else best
    return best


class DuplicatesDialog(QDialog):
    play_requested = Signal(object)
    delete_requested = Signal(list)          # Liste von Tracks
    move_requested = Signal(list, str)       # Tracks, Zielordner

    def __init__(self, tracks, settings, db_path, parent=None, rb_info=None, player=None):
        super().__init__(parent)
        self.player = player                  # Player des Hauptfensters (gesteuert über die Leiste unten)
        self._started_here = False
        self._prev_auto = None
        if player is not None:
            self._prev_auto = player.auto_advance
            player.auto_advance = False       # am Titelende nicht in der Hauptliste weiterspielen
        self.setWindowTitle("Duplikate finden")
        self.resize(1260, 760)
        self.tracks = tracks
        self.s = settings
        self.db_path = db_path
        self.rb_info = rb_info or {}          # track_id -> [Playlists]
        self.groups = []
        self.fpcalc = find_fpcalc(self.s.get("tools/fpcalc") or None)

        lay = QVBoxLayout(self)
        title = QLabel("Duplikate finden")
        title.setObjectName("BigTitle")
        lay.addWidget(title)
        sub = QLabel(f"Durchsucht {len(tracks):,} Titel der aktuellen Ansicht.".replace(",", "."))
        sub.setObjectName("Hint")
        lay.addWidget(sub)

        # --- Suchoptionen
        opts = QHBoxLayout()
        self.cb_tags = QCheckBox("Gleiche Tags (Artist + Titel)")
        self.cb_tags.setChecked(self.s.get("dup/tags"))
        self.cb_ident = QCheckBox("Identische Dateien")
        self.cb_ident.setChecked(self.s.get("dup/identical"))
        self.cb_fp = QCheckBox("Audio-Fingerabdruck")
        self.cb_fp.setChecked(self.s.get("dup/fingerprint") and bool(self.fpcalc))
        self.cb_fp.setEnabled(bool(self.fpcalc))
        self.cb_fp.setToolTip("Findet auch falsch getaggte Kopien und andere Formate desselben Titels.\n"
                              "Mehrere Dateien parallel, Ergebnisse werden gespeichert – mit „Fingerabdrücke im Hintergrund\n"
                              "vorberechnen“ (Einstellungen) startet die Suche praktisch ohne Wartezeit."
                              if self.fpcalc else
                              "fpcalc (Chromaprint) nicht gefunden – siehe Einstellungen → Encoder.")
        for w in (self.cb_tags, self.cb_ident, self.cb_fp):
            opts.addWidget(w)
        opts.addSpacing(16)
        opts.addWidget(QLabel("Längen-Toleranz:"))
        self.sp_tol = QDoubleSpinBox()
        self.sp_tol.setRange(0, 30)
        self.sp_tol.setSuffix(" s")
        self.sp_tol.setDecimals(1)
        self.sp_tol.setValue(self.s.get("dup/tolerance"))
        self.sp_tol.setMinimumWidth(86)
        opts.addWidget(self.sp_tol)
        self.cb_mix = QCheckBox("Mix-Angaben ignorieren")
        self.cb_mix.setToolTip("Behandelt z. B. „(Extended Mix)“ und „(Radio Edit)“ als denselben Titel.")
        self.cb_mix.setChecked(self.s.get("dup/ignore_mix"))
        opts.addWidget(self.cb_mix)
        opts.addWidget(QLabel("Ähnlichkeit:"))
        self.sp_thr = QSpinBox()
        self.sp_thr.setRange(70, 99)
        self.sp_thr.setSuffix(" %")
        self.sp_thr.setValue(self.s.get("dup/threshold"))
        self.sp_thr.setMinimumWidth(80)
        self.sp_thr.setToolTip("Mindest-Ähnlichkeit beim Audio-Fingerabdruck")
        opts.addWidget(self.sp_thr)
        opts.addStretch()
        self.btn_search = primary(QPushButton(icon("search", "#FFFFFF"), "  Suchen"))
        self.btn_search.clicked.connect(lambda: self.search())
        opts.addWidget(self.btn_search)
        lay.addLayout(opts)

        # --- Andere Versionen
        vrow = QHBoxLayout()
        vlab = QLabel("Andere Version, wenn der Titel eine andere Versionsangabe hat (Remix, Extended, Edit, "
                      "Mashup …) oder die Länge abweicht um mehr als")
        vlab.setObjectName("Muted")
        vrow.addWidget(vlab)
        self.sp_vabs = QDoubleSpinBox()
        self.sp_vabs.setRange(1, 120)
        self.sp_vabs.setDecimals(0)
        self.sp_vabs.setSuffix(" s")
        self.sp_vabs.setValue(float(self.s.get("dup/version_abs")))
        self.sp_vabs.setMinimumWidth(70)
        vrow.addWidget(self.sp_vabs)
        vrow.addWidget(QLabel("bzw."))
        self.sp_vpct = QDoubleSpinBox()
        self.sp_vpct.setRange(1, 50)
        self.sp_vpct.setDecimals(0)
        self.sp_vpct.setSuffix(" %")
        self.sp_vpct.setValue(float(self.s.get("dup/version_pct")))
        self.sp_vpct.setMinimumWidth(70)
        vrow.addWidget(self.sp_vpct)
        tip = ("Es zählt der größere Wert: bei kurzen Titeln die Sekunden, bei langen die Prozent.\n"
               "Andere Versionen werden gekennzeichnet und nie automatisch zum Löschen markiert.\n"
               "Byte-identische Dateien gelten immer als echte Duplikate.")
        for w in (vlab, self.sp_vabs, self.sp_vpct):
            w.setToolTip(tip)
        vrow.addSpacing(12)
        self.cb_hide = QCheckBox("Andere Versionen ausblenden")
        self.cb_hide.setChecked(bool(self.s.get("dup/hide_versions")))
        vrow.addWidget(self.cb_hide)
        vrow.addStretch()
        lay.addLayout(vrow)
        self.sp_vabs.valueChanged.connect(lambda *_: self._reclassify())
        self.sp_vpct.valueChanged.connect(lambda *_: self._reclassify())
        self.cb_hide.toggled.connect(lambda *_: self._hide_changed())

        # --- Liste
        self.tree = QTreeWidget()
        self.tree.setObjectName("DupTree")
        self.tree.setColumnCount(len(HEADERS))
        self.tree.setHeaderLabels(HEADERS)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setIconSize(QSize(46, 18))
        for i, w in enumerate(WIDTHS):
            self.tree.setColumnWidth(i, w)
        self.tree.header().setStretchLastSection(True)
        self.tree.header().setSectionsMovable(True)
        self.tree.itemDoubleClicked.connect(self._play_item)
        self.tree.itemChanged.connect(self._update_summary)
        lay.addWidget(self.tree, 1)

        self.summary = QLabel("Noch keine Suche durchgeführt.")
        self.summary.setObjectName("Muted")
        lay.addWidget(self.summary)

        # --- Markieren
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Regel:"))
        self.cmb_rule = QComboBox()
        for k, label in RULES:
            if k == "rekordbox" and not self.rb_info:
                continue
            self.cmb_rule.addItem(label, k)
        self.cmb_rule.setCurrentIndex(max(0, self.cmb_rule.findData(self.s.value("dup/rule", "quality"))))
        row1.addWidget(self.cmb_rule)
        b_auto = QPushButton(icon("check"), " Automatisch markieren")
        b_auto.setToolTip("Behält je Gruppe eine Datei nach der gewählten Regel und markiert alle anderen.")
        b_auto.clicked.connect(lambda: self.auto_mark())
        row1.addWidget(b_auto)
        b_none = QPushButton("Markierung aufheben")
        b_none.clicked.connect(lambda: self._mark_all(False))
        row1.addWidget(b_none)
        row1.addSpacing(12)
        b_ign = QPushButton(icon("eye"), " Kein Duplikat")
        b_ign.setToolTip("Die ausgewählten Gruppen sind keine Duplikate – sie werden bei künftigen Suchen "
                         "nicht mehr angezeigt.")
        b_ign.clicked.connect(lambda: self._ignore_selected())
        row1.addWidget(b_ign)
        b_reset = QPushButton("Ausgeblendete zurücksetzen")
        b_reset.clicked.connect(lambda: self._reset_ignored())
        row1.addWidget(b_reset)
        row1.addStretch()
        lay.addLayout(row1)

        # --- Aktionen
        row = QHBoxLayout()
        self.b_play = QPushButton(icon("play"), " Anhören")
        self.b_play.setToolTip("Ausgewählten Titel anhören bzw. pausieren (Leertaste)")
        self.b_play.clicked.connect(lambda: self.toggle_play())
        self.b_stop = QPushButton(icon("stop"), " Stopp")
        self.b_stop.clicked.connect(lambda: self.stop_play())
        b_reveal = QPushButton(icon("folder"), " Im Ordner zeigen")
        b_reveal.clicked.connect(lambda: self._reveal())
        row.addWidget(self.b_play)
        row.addWidget(self.b_stop)
        row.addWidget(b_reveal)
        row.addStretch()
        self.btn_move = QPushButton(icon("folder"), "  Markierte verschieben …")
        self.btn_move.setToolTip("Sicherer als Löschen: Die markierten Dateien wandern in einen Ordner "
                                 "deiner Wahl (z. B. „Duplikate prüfen“) und verschwinden aus der MOG-Liste.")
        self.btn_move.setEnabled(False)
        self.btn_move.clicked.connect(lambda: self._move())
        self.btn_delete = QPushButton(icon("trash", C["danger_text"]), "  Markierte löschen …")
        self.btn_delete.setObjectName("Danger")
        self.btn_delete.setEnabled(False)
        self.btn_delete.clicked.connect(lambda: self._delete())
        b_close = QPushButton("Schließen")
        b_close.clicked.connect(self.accept)
        row.addWidget(self.btn_move)
        row.addWidget(self.btn_delete)
        row.addWidget(b_close)

        # --- Player-Leiste (steuert den Player des Hauptfensters)
        bar = QFrame()
        bar.setObjectName("MiniPlayer")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        self.mp_play = QPushButton(icon("play"), "")
        self.mp_play.setToolTip("Abspielen / Pause (Leertaste)")
        self.mp_play.clicked.connect(lambda: self.toggle_play())
        self.mp_stop = QPushButton(icon("stop"), "")
        self.mp_stop.setToolTip("Stopp")
        self.mp_stop.clicked.connect(lambda: self.stop_play())
        for b in (self.mp_play, self.mp_stop):
            b.setFixedWidth(40)
            bl.addWidget(b)
        self.mp_title = QLabel("Doppelklick auf einen Titel oder „Anhören“ zum Abspielen")
        self.mp_title.setObjectName("Muted")
        self.mp_title.setTextFormat(Qt.PlainText)
        self.mp_title.setMinimumWidth(200)
        bl.addWidget(self.mp_title, 1)
        self.mp_seek = QSlider(Qt.Horizontal)
        self.mp_seek.setMinimumWidth(260)
        self.mp_seek.setRange(0, 0)
        self.mp_seek.sliderReleased.connect(lambda: self.player and self.player.set_position(self.mp_seek.value()))
        bl.addWidget(self.mp_seek, 1)
        self.mp_time = QLabel("0:00 / 0:00")
        self.mp_time.setObjectName("Muted")
        self.mp_time.setMinimumWidth(92)
        self.mp_time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bl.addWidget(self.mp_time)
        lay.addWidget(bar)
        lay.addLayout(row)

        QShortcut(QKeySequence(Qt.Key_Space), self, activated=lambda: self.toggle_play())
        self.tree.currentItemChanged.connect(lambda *_: self._sync_play_ui())
        if player is not None:
            player.state_changed.connect(self._on_play_state)
            player.position_changed.connect(self._on_play_pos)
            player.now_playing.connect(lambda *_: self._sync_play_ui())
        self._sync_play_ui()

    # --- Suche -------------------------------------------------------------
    def search(self):
        for k, v in (("dup/tags", self.cb_tags.isChecked()), ("dup/identical", self.cb_ident.isChecked()),
                     ("dup/fingerprint", self.cb_fp.isChecked()), ("dup/tolerance", self.sp_tol.value()),
                     ("dup/ignore_mix", self.cb_mix.isChecked()), ("dup/threshold", self.sp_thr.value()),
                     ("dup/version_abs", self.sp_vabs.value()), ("dup/version_pct", self.sp_vpct.value())):
            self.s.set(k, v)
        if not (self.cb_tags.isChecked() or self.cb_ident.isChecked() or self.cb_fp.isChecked()):
            QMessageBox.information(self, "Duplikate", "Bitte mindestens eine Suchmethode wählen.")
            return
        opts = dict(use_tags=self.cb_tags.isChecked(), use_identical=self.cb_ident.isChecked(),
                    use_fingerprint=self.cb_fp.isChecked(), fpcalc=self.fpcalc,
                    duration_tol=self.sp_tol.value(), ignore_mix=self.cb_mix.isChecked(),
                    threshold=self.sp_thr.value() / 100.0,
                    version_abs=self.sp_vabs.value(), version_pct=self.sp_vpct.value())
        tracks = [t for t in self.tracks if not t.missing]
        db = self.db_path

        def job(progress, cancel, _item):
            lib = Library(db)
            try:
                groups = duplicates.run_search(tracks, lib=lib, progress=progress, cancel=cancel, **opts)
                ignored = lib.dup_ignored()
                groups = [g for g in groups
                          if not any({t.id for t in g.tracks} <= ig for ig in ignored)]
                progress(0, 0, "Lese Erstellungsdaten …")
                lib.fill_created([t for g in groups for t in g.tracks])
                return groups, len(ignored)
            finally:
                lib.close()

        res = run_task(self, "Suche Duplikate …", job)
        if res is None:
            return
        self.groups, self.n_ignored = res
        self._fill()

    def _visible(self, g):
        """Titel der Gruppe, die angezeigt werden (ohne andere Versionen, wenn ausgeblendet)."""
        return g.real_tracks if self.cb_hide.isChecked() else g.tracks

    def _fill(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        italic = QFont()
        italic.setItalic(True)
        gi = 0
        self.n_hidden_groups = 0
        for g in self.groups:
            shown = self._visible(g)
            if len(shown) < 2:
                self.n_hidden_groups += 1
                continue
            gi += 1
            real = [t for t in shown if t.id not in g.other_versions]
            n_other = len(shown) - len(real)
            best = real[0] if real else shown[0]
            reasons = " + ".join(REASON_LABEL.get(r, r) for r in g.reason.split(" + "))
            sim = f" · {g.similarity * 100:.0f} % ähnlich" if g.similarity and "fingerprint" in g.reason else ""
            save = sum(t.size or 0 for t in real) - (best.size or 0) if len(real) > 1 else 0
            info = f"{len(shown)} Dateien · {reasons}{sim}"
            if n_other:
                info += f" · davon {n_other} andere Version" + ("en" if n_other > 1 else "")
            info += f" · bis {format_size(save)} frei" if len(real) > 1 else " · keine echten Duplikate"
            head = QTreeWidgetItem([f"#{gi}", best.display_artist, best.display_title,
                                    g.version.get(best.id, "") or "", "", "", "", "", "", info])
            for c in range(len(HEADERS)):
                head.setFont(c, bold)
                head.setBackground(c, QBrush(QColor(C["panel2"])))
            head.setForeground(COL_PATH, QBrush(QColor(C["text2"])))
            head.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            head.setData(0, Qt.UserRole + 1, g)
            self.tree.addTopLevelItem(head)
            oldest = min((t.created for t in real if t.created), default=None)
            for t in shown:
                other = g.other_versions.get(t.id)
                pl = self.rb_info.get(t.id)
                rb_text = "" if pl is None else (f"● {len(pl)}" if pl else "●")
                ver = g.version.get(t.id, "")
                it = QTreeWidgetItem(["", t.display_artist, t.display_title,
                                      ("≠ " + other) if other else (ver or "Original"),
                                      format_duration(t.duration),
                                      str(round(t.bitrate / 1000)) if t.bitrate else "",
                                      format_date(t.created), "", rb_text, t.folder])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                it.setCheckState(COL_MARK, Qt.Unchecked)
                it.setData(0, Qt.UserRole, t)
                it.setIcon(COL_FMT, format_badge(t.fmt or "?", 18))
                it.setToolTip(COL_PATH, t.path)
                it.setToolTip(COL_TITLE, t.filename)
                for c in (COL_LEN, COL_KBPS, COL_CREATED):
                    it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
                it.setTextAlignment(COL_RB, Qt.AlignCenter)
                if pl is not None:
                    it.setForeground(COL_RB, QBrush(QColor(C["ok"])))
                    it.setToolTip(COL_RB, "In rekordbox" + (":\n• " + "\n• ".join(pl[:12]) if pl else
                                                            " (in keiner Playlist)"))
                if other:
                    tip = ("Wahrscheinlich eine andere Version (" + other + ") – wird nicht automatisch "
                           "zum Löschen markiert. Bei Bedarf von Hand markieren.")
                    for c in (COL_ARTIST, COL_TITLE, COL_LEN, COL_KBPS, COL_CREATED, COL_PATH):
                        it.setForeground(c, QBrush(QColor(C["text3"])))
                    it.setForeground(COL_VERSION, QBrush(QColor(C["accent2"])))
                    it.setFont(COL_VERSION, italic)
                    it.setToolTip(COL_VERSION, tip)
                    it.setText(COL_MARK, "≠")
                    it.setForeground(COL_MARK, QBrush(QColor(C["accent2"])))
                    it.setToolTip(COL_MARK, tip)
                else:
                    if not ver:
                        it.setForeground(COL_VERSION, QBrush(QColor(C["text3"])))
                    if t.created and t.created == oldest and len(real) > 1:
                        it.setToolTip(COL_CREATED, "Älteste Datei dieser Gruppe")
                    if t is best and len(real) > 1:
                        it.setText(COL_MARK, "★")
                        it.setForeground(COL_MARK, QBrush(QColor(C["ok"])))
                        it.setToolTip(COL_MARK, "Beste Qualität in dieser Gruppe")
                head.addChild(it)
            head.setExpanded(True)
        self.tree.blockSignals(False)
        self._update_summary()
        if not gi:
            extra = []
            if getattr(self, "n_ignored", 0):
                extra.append(f"{self.n_ignored} Gruppen als „Kein Duplikat“ ausgeblendet")
            if self.n_hidden_groups:
                extra.append(f"{self.n_hidden_groups} Gruppen enthalten nur andere Versionen")
            self.summary.setText("Keine Duplikate gefunden." + (f" ({'; '.join(extra)})" if extra else ""))
        self._sync_play_ui()

    def _reclassify(self):
        """Schwellen geändert → Gruppen neu einordnen, ohne neu zu suchen."""
        if not self.groups:
            return
        a, p = self.sp_vabs.value(), self.sp_vpct.value()
        self.s.set("dup/version_abs", a)
        self.s.set("dup/version_pct", p)
        for g in self.groups:
            duplicates.classify_versions(g, a, p, g.identical_of)
        self._fill()

    def _hide_changed(self):
        self.s.set("dup/hide_versions", self.cb_hide.isChecked())
        if self.groups:
            self._fill()

    # --- Markieren ---------------------------------------------------------
    def _children(self):
        for i in range(self.tree.topLevelItemCount()):
            head = self.tree.topLevelItem(i)
            yield head, [head.child(j) for j in range(head.childCount())]

    def auto_mark(self):
        rule = self.cmb_rule.currentData()
        self.s.set("dup/rule", rule)
        folder = None
        if rule == "folder":
            folder = QFileDialog.getExistingDirectory(self, "Bevorzugter Ordner (diese Dateien behalten)",
                                                      self.s.value("dup/folder", ""))
            if not folder:
                return
            self.s.set("dup/folder", folder)
        self.tree.blockSignals(True)
        for head, kids in self._children():
            g = head.data(0, Qt.UserRole + 1)
            real = g.real_tracks
            keep = pick_keep(real, rule, self.rb_info, folder) if len(real) > 1 else None
            for it in kids:
                t = it.data(0, Qt.UserRole)
                # andere Versionen nie automatisch markieren
                mark = keep is not None and t is not keep and t.id not in g.other_versions
                it.setCheckState(COL_MARK, Qt.Checked if mark else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_summary()

    def _mark_all(self, state):
        self.tree.blockSignals(True)
        for _head, kids in self._children():
            for it in kids:
                it.setCheckState(COL_MARK, Qt.Checked if state else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_summary()

    def marked(self):
        out = []
        for _head, kids in self._children():
            for it in kids:
                if it.checkState(COL_MARK) == Qt.Checked:
                    out.append(it.data(0, Qt.UserRole))
        return out

    def _update_summary(self, *_):
        m = self.marked()
        heads = [h for h, _k in self._children()]
        n_files = sum(k for k in (h.childCount() for h in heads))
        n_other = sum(1 for h, kids in self._children() for it in kids
                      if it.data(0, Qt.UserRole).id in h.data(0, Qt.UserRole + 1).other_versions)
        size = sum(t.size or 0 for t in m)
        txt = f"{len(heads)} Gruppen · {n_files} Dateien · "
        if n_other:
            txt += f"{n_other} andere Versionen (≠, werden nicht automatisch markiert) · "
        elif self.cb_hide.isChecked() and any(g.other_versions for g in self.groups):
            n = sum(len(g.other_versions) for g in self.groups)
            txt += f"{n} andere Versionen ausgeblendet · "
        self.summary.setText(txt + f"{len(m)} markiert ({format_size(size)} werden frei)")
        self.btn_delete.setEnabled(bool(m))
        self.btn_move.setEnabled(bool(m))

    # --- „Kein Duplikat“ -----------------------------------------------------
    def _selected_groups(self):
        out = []
        for it in self.tree.selectedItems():
            head = it if it.parent() is None else it.parent()
            g = head.data(0, Qt.UserRole + 1)
            if g is not None and g not in out:
                out.append(g)
        return out

    def _ignore_selected(self):
        gs = self._selected_groups()
        if not gs:
            QMessageBox.information(self, "Kein Duplikat", "Bitte zuerst eine oder mehrere Gruppen auswählen.")
            return
        lib = Library(self.db_path)
        try:
            for g in gs:
                lib.add_dup_ignore([t.id for t in g.tracks])
        finally:
            lib.close()
        self.groups = [g for g in self.groups if g not in gs]
        self.n_ignored = getattr(self, "n_ignored", 0) + len(gs)
        self._fill()

    def _reset_ignored(self):
        if QMessageBox.question(self, "Ausgeblendete zurücksetzen",
                                "Alle als „Kein Duplikat“ markierten Gruppen wieder anzeigen?\n"
                                "(Wirkt bei der nächsten Suche.)") != QMessageBox.Yes:
            return
        lib = Library(self.db_path)
        try:
            lib.clear_dup_ignore()
        finally:
            lib.close()
        self.n_ignored = 0

    # --- Anhören -------------------------------------------------------------
    def _current_track(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it is not None else None

    def _is_current(self, t):
        p = self.player
        return bool(p is not None and t is not None and p.track is not None and p.track.path == t.path)

    def _play_item(self, it, *_):
        if it is None:
            return
        t = it.data(0, Qt.UserRole)
        if t:
            self._started_here = True
            self.play_requested.emit(t)
            self._sync_play_ui()

    def toggle_play(self):
        """Anhören / Pause / Weiter für den ausgewählten Titel."""
        t = self._current_track()
        p = self.player
        if t is not None and not self._is_current(t):
            self._play_item(self.tree.currentItem())
        elif p is not None and p.track is not None:
            p.toggle()
        elif t is not None:
            self._play_item(self.tree.currentItem())
        self._sync_play_ui()

    def stop_play(self):
        if self.player is not None:
            self.player.stop()
        self._sync_play_ui()

    def _on_play_state(self, playing):
        self._sync_play_ui()

    def _on_play_pos(self, ms, dur):
        if not self.mp_seek.isSliderDown():
            if self.mp_seek.maximum() != dur:
                self.mp_seek.setRange(0, max(0, dur))
            self.mp_seek.setValue(ms)
        self.mp_time.setText(f"{format_duration(ms / 1000) or '0:00'} / {format_duration(dur / 1000) or '0:00'}")

    def _sync_play_ui(self):
        p = self.player
        playing = bool(p is not None and p.is_playing())
        t = self._current_track()
        sel_playing = playing and (t is None or self._is_current(t))
        self.b_play.setIcon(icon("pause" if sel_playing else "play"))
        self.b_play.setText(" Pause" if sel_playing else " Anhören")
        self.mp_play.setIcon(icon("pause" if playing else "play"))
        has = p is not None and p.track is not None
        self.b_stop.setEnabled(has)
        self.mp_stop.setEnabled(has)
        self.mp_seek.setEnabled(has)
        if has:
            self.mp_title.setText(f"{p.track.display_artist} – {p.track.display_title}")
        else:
            self.mp_title.setText("Doppelklick auf einen Titel oder „Anhören“ zum Abspielen")

    def done(self, r):
        """Beim Schließen: Wiedergabe aus diesem Dialog beenden, Player wieder normal weiterspielen lassen."""
        p = self.player
        if p is not None:
            if self._started_here:
                p.stop()
            if self._prev_auto is not None:
                p.auto_advance = self._prev_auto
            for sig, slot in ((p.state_changed, self._on_play_state), (p.position_changed, self._on_play_pos)):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        super().done(r)

    # --- Aktionen ----------------------------------------------------------

    def _reveal(self):
        it = self.tree.currentItem()
        t = it.data(0, Qt.UserRole) if it else None
        if t:
            from mog.core.fileops import reveal
            reveal(t.path)

    def _confirm_full_groups(self):
        full = [head.text(COL_ARTIST) + " – " + head.text(COL_TITLE) for head, kids in self._children()
                if kids and all(k.checkState(COL_MARK) == Qt.Checked for k in kids)]
        if not full:
            return True
        r = QMessageBox.warning(
            self, "Alle Dateien einer Gruppe markiert",
            "In folgenden Gruppen sind ALLE Dateien markiert – der Titel wäre danach komplett weg:\n\n"
            + "\n".join(full[:10]) + ("\n…" if len(full) > 10 else "") + "\n\nTrotzdem fortfahren?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _delete(self):
        m = self.marked()
        if m and self._confirm_full_groups():
            self.delete_requested.emit(m)

    def _move(self):
        m = self.marked()
        if not m or not self._confirm_full_groups():
            return
        folder = QFileDialog.getExistingDirectory(self, "Zielordner für aussortierte Duplikate",
                                                  self.s.value("dup/move_dir", ""))
        if folder:
            self.s.set("dup/move_dir", folder)
            self.move_requested.emit(m, folder)

    def remove_deleted(self, deleted_ids):
        """Nach Löschen/Verschieben die Einträge aus der Ansicht entfernen."""
        deleted_ids = set(deleted_ids)
        new_groups = []
        for g in self.groups:
            rest = [t for t in g.tracks if t.id not in deleted_ids]
            if len(rest) >= 2:
                ng = duplicates.DuplicateGroup(g.reason, rest, g.similarity)
                ng.identical_of = {k: v for k, v in g.identical_of.items() if k not in deleted_ids}
                duplicates.classify_versions(ng, self.sp_vabs.value(), self.sp_vpct.value(), ng.identical_of)
                new_groups.append(ng)
        self.groups = new_groups
        self.tracks = [t for t in self.tracks if t.id not in deleted_ids]
        self._fill()

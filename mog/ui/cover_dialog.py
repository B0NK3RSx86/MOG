"""Cover-Download für viele Titel: suchen, prüfen, vormerken."""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from mog.core import covers

from .dialogs import primary, run_task
from .icons import icon, placeholder_cover
from .theme import C

THUMB = 64
STATUS_TEXT = {"auto": "✓ sicher", "review": "? prüfen", "none": "– nichts gefunden", "error": "⚠ Fehler",
               "manual": "✓ gewählt", "open": ""}


def cover_cfg(s):
    return {"contact": s.get("online/contact"), "discogs_token": s.get("online/discogs_token"),
            "spotify_id": s.get("online/spotify_id"), "spotify_secret": s.get("online/spotify_secret")}


def _pixmap(data, size):
    pm = QPixmap()
    if data and pm.loadFromData(data):
        return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return placeholder_cover(size)


class AlternativesDialog(QDialog):
    """Zeigt mehrere Treffer eines Auftrags als Vorschaubilder zur Auswahl."""

    def __init__(self, job, images, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Cover wählen – {job.label}")
        self.resize(760, 520)
        self.choice = None
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(200, 200))
        self.list.setGridSize(QSize(230, 270))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setWordWrap(True)
        for i, (cand, img) in enumerate(zip(job.candidates, images)):
            if not img:
                continue
            it = QListWidgetItem(QIcon(_pixmap(img[0], 200)),
                                 f"{covers.SOURCES.get(cand.source, cand.source)} · {img[2]}×{img[3]}\n"
                                 f"{cand.artist} – {cand.album or cand.title}\nBewertung {cand.score}")
            it.setData(Qt.UserRole, i)
            it.setToolTip(f"{cand.artist}\n{cand.title}\n{cand.album}")
            self.list.addItem(it)
        if self.list.count() == 0:
            self.list.addItem("Keine weiteren Bilder verfügbar.")
        self.list.itemDoubleClicked.connect(lambda _it: self._ok())
        lay.addWidget(self.list, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = primary(QPushButton("Dieses nehmen"))
        bb.addButton(ok, QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self):
        it = self.list.currentItem()
        if it is None or it.data(Qt.UserRole) is None:
            return
        self.choice = it.data(Qt.UserRole)
        self.accept()


class CoverDownloadDialog(QDialog):
    def __init__(self, tracks, mw, title_hint=""):
        super().__init__(mw)
        self.mw = mw
        self.s = mw.s
        self.all_tracks = [t for t in tracks if not t.missing]
        self.jobs = []
        self.images = {}          # job.key -> Liste geladener Alternativen
        self.setWindowTitle("Cover-Download")
        self.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.resize(980, 680)
        lay = QVBoxLayout(self)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self._build_options(title_hint)
        self._build_results()

    # ------------------------------------------------------------------ Seite 1
    def _build_options(self, title_hint):
        w = QWidget()
        lay = QVBoxLayout(w)
        n = len(self.all_tracks)
        missing = sum(1 for t in self.all_tracks if not t.has_cover)
        t = QLabel(title_hint or f"Cover für {n} Titel suchen")
        t.setObjectName("BigTitle")
        lay.addWidget(t)
        h = QLabel(f"{missing} der {n} Titel haben noch kein Cover. MOG sucht bei den gewählten Diensten, übernimmt "
                   "sichere Treffer automatisch und legt unsichere zur Prüfung vor. Titel desselben Albums werden "
                   "nur einmal gesucht. Die Cover werden vorgemerkt – „Speichern“ schreibt sie in die Dateien.")
        h.setObjectName("Hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        self.cb_missing = QCheckBox("Nur Titel ohne Cover (vorhandene Cover bleiben)")
        self.cb_missing.setChecked(bool(self.s.get("covers/only_missing")))
        lay.addWidget(self.cb_missing)
        grid = QGridLayout()
        grid.addWidget(QLabel("Quellen:"), 0, 0, Qt.AlignTop)
        cfg = cover_cfg(self.s)
        avail = covers.available_sources(cfg)
        chosen = [x for x in (self.s.get("covers/sources") or "").split(",") if x] or covers.DEFAULT_ORDER
        self.src_boxes = {}
        col = QVBoxLayout()
        for key in covers.DEFAULT_ORDER:
            cb = QCheckBox(covers.SOURCES[key])
            ok = key in avail
            cb.setEnabled(ok)
            cb.setChecked(ok and key in chosen)
            if not ok:
                cb.setToolTip("Zugangsdaten fehlen – Einstellungen → Online-Datenbanken")
                cb.setText(cb.text() + "  (Zugangsdaten fehlen)")
            self.src_boxes[key] = cb
            col.addWidget(cb)
        grid.addLayout(col, 0, 1)
        grid.addWidget(QLabel("Höchstgröße:"), 1, 0)
        self.cmb_size = QComboBox()
        for px, text in ((600, "600 px"), (800, "800 px"), (1000, "1000 px (empfohlen)"), (1400, "1400 px"),
                         (0, "Original")):
            self.cmb_size.addItem(text, px)
        i = self.cmb_size.findData(int(self.s.get("covers/max_px") or 1000))
        self.cmb_size.setCurrentIndex(max(0, i))
        grid.addWidget(self.cmb_size, 1, 1)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.cb_folder = QCheckBox("Zusätzlich „cover.jpg“ in den Ordner legen (nur wenn dort noch keins liegt)")
        self.cb_folder.setChecked(bool(self.s.get("covers/folder_jpg")))
        lay.addWidget(self.cb_folder)
        note = QLabel("Die Bilder unterliegen den Rechten der jeweiligen Anbieter und sind für die private Sammlung "
                      "gedacht. Spotify erlaubt die Weiterverwendung seiner Bilder nur eingeschränkt – deshalb steht "
                      "es zuletzt.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch()
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.b_start = primary(QPushButton(icon("search", "#FFFFFF"), "  Cover suchen"))
        bb.addButton(self.b_start, QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.start)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.stack.addWidget(w)

    # ------------------------------------------------------------------ Seite 2
    def _build_results(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.lbl_sum = QLabel("")
        self.lbl_sum.setObjectName("BigTitle")
        lay.addWidget(self.lbl_sum)
        h = QLabel("Haken = wird übernommen. Unsichere Treffer („? prüfen“) sind nicht angehakt – bitte ansehen. "
                   "Doppelklick oder „Anderes Cover …“ zeigt weitere Treffer.")
        h.setObjectName("Hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Cover", "Titel / Album", "Treffer", "Status"])
        self.table.setIconSize(QSize(THUMB, THUMB))
        self.table.verticalHeader().setDefaultSectionSize(THUMB + 8)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        hh.setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setColumnWidth(0, THUMB + 40)
        self.table.setColumnWidth(2, 260)
        self.table.setColumnWidth(3, 130)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.choose_other(r))
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.b_other = QPushButton(icon("image"), " Anderes Cover …")
        self.b_file = QPushButton(icon("folder"), " Eigenes Bild …")
        self.b_all = QPushButton(icon("check"), " Alle mit Cover anhaken")
        self.b_none = QPushButton(icon("x"), " Keine")
        for b in (self.b_other, self.b_file, self.b_all, self.b_none):
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.b_apply = primary(QPushButton(icon("check", "#FFFFFF"), "  Übernehmen (vormerken)"))
        bb.addButton(self.b_apply, QDialogButtonBox.AcceptRole)
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.b_other.clicked.connect(lambda: self.choose_other(self.table.currentRow()))
        self.b_file.clicked.connect(lambda: self.choose_file(self.table.currentRow()))
        self.b_all.clicked.connect(lambda: self._check_all(True))
        self.b_none.clicked.connect(lambda: self._check_all(False))
        self.stack.addWidget(w)

    # ------------------------------------------------------------------ Ablauf
    def _sources(self):
        return [k for k in covers.DEFAULT_ORDER if self.src_boxes[k].isChecked()]

    def start(self):
        sources = self._sources()
        if not sources:
            QMessageBox.information(self, "Cover-Download", "Bitte mindestens eine Quelle wählen.")
            return
        only_missing = self.cb_missing.isChecked()
        tracks = [t for t in self.all_tracks if not (only_missing and t.has_cover)]
        if not tracks:
            QMessageBox.information(self, "Cover-Download", "Alle gewählten Titel haben schon ein Cover.")
            return
        max_px = self.cmb_size.currentData()
        self.s.set("covers/sources", ",".join(sources))
        self.s.set("covers/max_px", max_px)
        self.s.set("covers/only_missing", only_missing)
        self.s.set("covers/folder_jpg", self.cb_folder.isChecked())
        self.max_px = max_px
        jobs = covers.make_jobs(tracks)
        cfg = cover_cfg(self.s)

        def work(progress, cancel, _item):
            return covers.run(jobs, sources, cfg, progress, cancel, max_px=max_px)

        res = run_task(self, f"Suche Cover für {len(tracks)} Titel ({len(jobs)} Suchen) …", work)
        if res is None:
            return
        self.jobs = [j for j in res if j.status != "open"]
        self.cfg = cfg
        self._fill()
        self.stack.setCurrentIndex(1)

    def _fill(self):
        self.table.setRowCount(len(self.jobs))
        n = {"auto": 0, "review": 0, "none": 0, "error": 0}
        for r, job in enumerate(self.jobs):
            n[job.status if job.status in n else "auto"] = n.get(job.status, 0) + 1
            self._fill_row(r, job)
        parts = [f"{n['auto']} sicher"]
        if n["review"]:
            parts.append(f"{n['review']} zur Prüfung")
        if n["none"]:
            parts.append(f"{n['none']} ohne Treffer")
        if n["error"]:
            parts.append(f"{n['error']} mit Fehler")
        self.lbl_sum.setText(f"{len(self.jobs)} Suchen: " + " · ".join(parts))
        errs = [j.error for j in self.jobs if j.status == "error" and j.error]
        if errs and n["error"] == len(self.jobs):
            QMessageBox.warning(self, "Cover-Download", "Keine Suche war erfolgreich:\n\n" + "\n".join(errs[:5]))

    def _fill_row(self, r, job):
        it0 = QTableWidgetItem()
        it0.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | (Qt.ItemIsUserCheckable if job.image else
                                                               Qt.NoItemFlags))
        if job.image:
            it0.setIcon(QIcon(_pixmap(job.image[0], THUMB)))
            it0.setCheckState(Qt.Checked if job.status in ("auto", "manual") else Qt.Unchecked)
        else:
            it0.setIcon(QIcon(placeholder_cover(THUMB)))
        self.table.setItem(r, 0, it0)
        it1 = QTableWidgetItem(job.label)
        it1.setToolTip(job.label)
        self.table.setItem(r, 1, it1)
        if job.image and 0 <= job.chosen < len(job.candidates):
            c = job.candidates[job.chosen]
            info = f"{covers.SOURCES.get(c.source, c.source)} · {job.image[2]}×{job.image[3]}"
            if job.status != "manual":
                info += f" · {c.score}"
            tip = f"{c.artist}\n{c.title}\n{c.album}"
        elif job.status == "manual" and job.image:
            info, tip = f"eigenes Bild · {job.image[2]}×{job.image[3]}", ""
        else:
            info, tip = (job.error or ""), job.error or ""
        it2 = QTableWidgetItem(info)
        it2.setToolTip(tip)
        self.table.setItem(r, 2, it2)
        it3 = QTableWidgetItem(STATUS_TEXT.get(job.status, job.status))
        col = {"auto": C["ok"], "manual": C["ok"], "review": C["warn"], "error": C["bad"]}.get(job.status,
                                                                                                    C["text2"])
        it3.setForeground(QColor(col))
        self.table.setItem(r, 3, it3)

    def _check_all(self, on):
        for r, job in enumerate(self.jobs):
            it = self.table.item(r, 0)
            if job.image and it is not None:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def choose_other(self, r):
        if not 0 <= r < len(self.jobs):
            return
        job = self.jobs[r]
        if not job.candidates:
            QMessageBox.information(self, "Cover", "Für diesen Eintrag gibt es keine weiteren Treffer – "
                                    "„Eigenes Bild …“ wählen.")
            return
        imgs = self.images.get(job.key)
        if imgs is None:
            contact, max_px = self.cfg.get("contact", ""), self.max_px
            cands = job.candidates[:8]

            def work(progress, cancel, _item):
                out = []
                for i, c in enumerate(cands):
                    if cancel.is_set():
                        break
                    progress(i, len(cands), covers.SOURCES.get(c.source, c.source))
                    out.append(covers.load_candidate(c, contact, max_px, 200))
                return out

            imgs = run_task(self, "Lade weitere Cover …", work)
            if imgs is None:
                return
            self.images[job.key] = imgs
        dlg = AlternativesDialog(job, imgs, self)
        if dlg.exec() and dlg.choice is not None and imgs[dlg.choice]:
            job.image, job.chosen, job.status = imgs[dlg.choice], dlg.choice, "manual"
            self._fill_row(r, job)

    def choose_file(self, r):
        if not 0 <= r < len(self.jobs):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Cover-Bild wählen", os.path.expanduser("~"),
                                              "Bilder (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read(covers.MAX_BYTES + 1)
        except OSError as e:
            QMessageBox.warning(self, "Cover", str(e))
            return
        img = covers.prepare(data, self.max_px, 1) if len(data) <= covers.MAX_BYTES else None
        if not img:
            QMessageBox.warning(self, "Cover", "Das Bild konnte nicht gelesen werden.")
            return
        job = self.jobs[r]
        job.image, job.chosen, job.status = img, -1, "manual"
        self._fill_row(r, job)

    def apply(self):
        by_id = self.mw.model.by_id
        changes, folders = [], {}
        for r, job in enumerate(self.jobs):
            it = self.table.item(r, 0)
            if not job.image or it is None or it.checkState() != Qt.Checked:
                continue
            cover = (job.image[0], job.image[1])
            for tid in job.track_ids:
                t = by_id.get(tid)
                if t is not None:
                    changes.append((t, {}, cover, True))
                    folders.setdefault(t.folder, cover)
        if not changes:
            QMessageBox.information(self, "Cover-Download", "Nichts angehakt.")
            return
        n = self.mw.stage_changes(changes)
        written = 0
        if self.cb_folder.isChecked():
            for folder, (data, mime) in folders.items():
                if any(os.path.exists(os.path.join(folder, n_)) for n_ in ("cover.jpg", "cover.png", "folder.jpg")):
                    continue
                try:
                    with open(os.path.join(folder, "cover.png" if mime == "image/png" else "cover.jpg"), "wb") as f:
                        f.write(data)
                    written += 1
                except OSError:
                    pass
        msg = f"Cover für {n} Titel vorgemerkt – „Speichern“ schreibt sie in die Dateien"
        if written:
            msg += f", {written} × cover.jpg angelegt"
        self.mw.statusBar().showMessage(msg, 12000)
        self.result_count = n
        QApplication.processEvents()
        self.accept()

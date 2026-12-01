"""Fingerabdrücke im Hintergrund vorberechnen (seit 1.3.0).

Läuft mit niedriger Priorität und wenigen Prozessen, solange MOG nichts anderes zu tun hat:
pausiert, während Musik läuft, eingelesen wird oder ein Fortschrittsfenster offen ist. Ergebnisse
landen direkt in der Bibliothek – die Duplikatsuche startet danach ohne Wartezeit. Unterbrechen ist
jederzeit möglich, beim nächsten Start geht es dort weiter.
"""
import logging
import os
import threading
import time

from PySide6.QtCore import QObject, QThread, Signal

from mog.core import fingerprint as fpmod
from mog.core.library import Library

log = logging.getLogger("mog.fingerprint")


class _Worker(QThread):
    counts = Signal(int, int)          # mit Fingerabdruck, insgesamt
    finished_all = Signal()

    def __init__(self, db_path, fpcalc, is_busy, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.fpcalc = fpcalc
        self.is_busy = is_busy          # Funktion ohne Qt-Zugriffe (liest nur einen Merker)
        self.stop_event = threading.Event()
        self.skip = set()               # in diesem Lauf nicht erreichbare Dateien

    def run(self):
        lib = Library(self.db_path)
        try:
            have, total = lib.fingerprint_counts()
            self.counts.emit(have, total)
            workers = fpmod.default_workers(background=True)
            while not self.stop_event.is_set():
                if self.is_busy():
                    time.sleep(1.0)
                    continue
                rows = [r for r in lib.missing_fingerprints(limit=60) if r[0] not in self.skip]
                if not rows:
                    self.finished_all.emit()
                    return
                paths = dict(rows)
                batch = []
                gone = 0
                for tid, _dur, fp, err in fpmod.compute_many(
                        self.fpcalc, rows, workers, cancel=self.stop_event, low_priority=True,
                        pause=self.is_busy):
                    if fp is not None and len(fp) >= 30:
                        batch.append((tid, fpmod.to_blob(fp), _dur))
                        gone = 0
                    elif not os.path.exists(paths.get(tid, "")):
                        # Datei (oder ganzer Datenträger) gerade nicht erreichbar → NICHT als „nicht
                        # berechenbar“ merken, sonst bliebe sie es auch nach dem Wiedereinstecken.
                        self.skip.add(tid)
                        gone += 1
                        if gone >= 5:
                            log.info("Fingerabdrücke: Dateien nicht erreichbar (Laufwerk getrennt?) – Pause "
                                     "bis zum nächsten Einlesen.")
                            self.stop_event.set()
                    else:
                        # vorhanden, aber nicht berechenbar (beschädigt, zu kurz …): leer merken, sonst
                        # ewiger Neuversuch. Ändert sich die Datei, setzt das Einlesen den Abdruck zurück.
                        batch.append((tid, b"", 0.0))
                        if err:
                            log.info("Fingerabdruck nicht möglich (id %s): %s", tid, err[:200])
                    if len(batch) >= 20:
                        lib.set_fingerprints(batch)
                        have += len(batch)
                        batch = []
                        self.counts.emit(have, total)
                if batch:
                    lib.set_fingerprints(batch)
                    have += len(batch)
                    self.counts.emit(have, total)
        except Exception as e:  # noqa: BLE001
            log.warning("Hintergrund-Fingerabdrücke abgebrochen: %s", e)
        finally:
            lib.close()


class FingerprintBackground(QObject):
    """Steuerung aus dem Hauptfenster: start(), stop(), set_paused()."""
    counts = Signal(int, int)
    finished_all = Signal()

    def __init__(self, db_path, fpcalc_getter, busy_getter, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.fpcalc_getter = fpcalc_getter
        self.busy_getter = busy_getter      # läuft im Hauptthread (Qt-Abfragen erlaubt)
        self.user_paused = False
        self._busy = False
        self.worker = None

    # Der Worker liest nur diesen Merker – das Hauptfenster aktualisiert ihn per Timer.
    def refresh_busy(self):
        try:
            self._busy = bool(self.user_paused or self.busy_getter())
        except Exception:  # noqa: BLE001
            self._busy = True

    def _is_busy(self):
        return self._busy

    def running(self):
        return self.worker is not None and self.worker.isRunning()

    def start(self):
        if self.running():
            return True
        fpcalc = self.fpcalc_getter()
        if not fpcalc:
            return False
        self.refresh_busy()
        self.worker = _Worker(self.db_path, fpcalc, self._is_busy, self)
        self.worker.counts.connect(self.counts)
        self.worker.finished_all.connect(self.finished_all)
        self.worker.start(QThread.LowestPriority)
        return True

    def stop(self, wait_ms=8000):
        if self.worker is not None:
            self.worker.stop_event.set()
            self.worker.wait(wait_ms)
            self.worker = None

    def set_paused(self, paused):
        self.user_paused = paused
        self.refresh_busy()

"""BPM- und Tonart-Analyse für viele Dateien auf einmal – parallel.

Wird von den DJ-Fenstern (rekordbox, VirtualDJ) benutzt, um analysierte Werte direkt in deren
Datenbanken zu schreiben. Pro Datei wird nur einmal dekodiert: ein Ausschnitt von 120 s aus der
Mitte, die BPM-Erkennung nutzt davon die mittleren 90 s (Intros/Outros verfälschen oft).
"""
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from . import bpm as bpmmod
from . import keydetect

SR = 11025          # gemeinsame Abtastrate von bpm.py und keydetect.py
SEGMENT = 120.0
BPM_PART = 90.0


@dataclass
class AnalysisResult:
    id: str
    bpm: float = None
    musical: str = ""       # z. B. "Am"
    camelot: str = ""       # z. B. "8A"
    error: str = ""


def default_workers():
    n = os.cpu_count() or 2
    return max(1, min(6, n - 1))


def analyze_file(ffmpeg, path, duration=0.0, do_bpm=True, do_key=True, bpm_min=78, bpm_max=155,
                 round_int=True):
    """Gibt (bpm|None, musikalisch, camelot) zurück."""
    from .encoder import decode_mono
    start = 0.0
    if duration and duration > SEGMENT + 30:
        start = max(0.0, duration * 0.4 - SEGMENT / 2)
    y = decode_mono(ffmpeg, path, SR, start, SEGMENT)
    bpm = None
    musical = camelot = ""
    if do_bpm:
        part = y
        if len(y) > BPM_PART * SR:
            off = int((len(y) - BPM_PART * SR) / 2)
            part = y[off:off + int(BPM_PART * SR)]
        val, _conf = bpmmod.estimate_bpm(part, SR, bpm_min, bpm_max)
        if val is not None:
            bpm = float(round(val)) if round_int else round(val, 1)
    if do_key:
        mus, cam, _conf = keydetect.estimate_key(y, SR)
        musical, camelot = mus or "", cam or ""
    return bpm, musical, camelot


def analyze_many(ffmpeg, items, do_bpm=True, do_key=True, bpm_min=78, bpm_max=155, round_int=True,
                 workers=None, progress=None, cancel=None):
    """items: Liste (id, pfad, dauer_s, anzeigetext). Gibt eine Liste AnalysisResult zurück
    (Reihenfolge wie items; bei Abbruch nur die fertigen)."""
    items = list(items)
    total = len(items)
    results = {}
    if not total:
        return []
    workers = max(1, workers or default_workers())

    def one(item):
        tid, path, dur, _text = item
        if not path or not os.path.exists(path):
            return AnalysisResult(tid, error="Datei nicht gefunden")
        try:
            b, mus, cam = analyze_file(ffmpeg, path, dur or 0.0, do_bpm, do_key, bpm_min, bpm_max, round_int)
        except Exception as e:  # noqa: BLE001 – eine kaputte Datei darf den Rest nicht aufhalten
            return AnalysisResult(tid, error=str(e)[:200] or type(e).__name__)
        r = AnalysisResult(tid, b, mus, cam)
        if (do_bpm and b is None) and (not do_key or not cam):
            r.error = "nichts erkannt"
        return r

    done = 0
    if progress:
        progress(0, total, items[0][3])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {}
        it = iter(items)
        # nicht alles auf einmal einreihen – sonst dauert ein Abbruch lange
        for item in it:
            pending[pool.submit(one, item)] = item
            if len(pending) >= workers * 2:
                break
        while pending:
            fut = next(as_completed(pending))
            item = pending.pop(fut)
            results[item[0]] = fut.result()
            done += 1
            if progress:
                progress(done, total, item[3])
            if cancel is not None and cancel.is_set():
                for f in pending:
                    f.cancel()
                break
            nxt = next(it, None)
            if nxt is not None:
                pending[pool.submit(one, nxt)] = nxt
    return [results[i[0]] for i in items if i[0] in results]

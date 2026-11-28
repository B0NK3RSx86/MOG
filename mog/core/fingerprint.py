"""Akustische Fingerabdrücke über Chromaprint (fpcalc).

Seit 1.3.0: 60 s Analyse statt 120 s (gemessen: Duplikate weiterhin ≥ 98,8 % ähnlich, verschiedene
Titel ≤ 70 %), mehrere fpcalc-Prozesse parallel, im Hintergrund mit niedriger Priorität.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import numpy as np

from .fileops import no_window_flags
from .paths import find_tool


class FingerprintError(Exception):
    pass


def find_fpcalc(configured=None):
    return find_tool("fpcalc", configured)


DEFAULT_LENGTH = 60          # Sekunden Audio, die fpcalc auswertet
FRAMES_PER_SECOND = 8.07     # Chromaprint: ein Wert je ~0,124 s


def default_workers(background=False):
    """Anzahl paralleler fpcalc-Prozesse: im Vordergrund fast alle Kerne, im Hintergrund wenige."""
    n = os.cpu_count() or 2
    return max(1, min(2, n // 4)) if background else max(1, min(8, n - 1))


def _command(fpcalc, path, length, low_priority):
    cmd = [fpcalc, "-raw", "-json", "-length", str(length), path]
    kw = dict(no_window_flags())
    if low_priority:
        if sys.platform.startswith("win"):
            kw["creationflags"] = kw.get("creationflags", 0) | 0x00004000    # BELOW_NORMAL_PRIORITY_CLASS
        else:
            nice = shutil.which("nice")
            if nice:
                cmd = [nice, "-n", "15"] + cmd
    return cmd, kw


def compute_raw(fpcalc, path, length=DEFAULT_LENGTH, low_priority=False):
    """Gibt (dauer, np.uint32-Array) zurück."""
    cmd, kw = _command(fpcalc, path, length, low_priority)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **kw)
    if p.returncode != 0 or not p.stdout.strip():
        raise FingerprintError(p.stderr.strip()[-300:] or "fpcalc-Fehler")
    data = json.loads(p.stdout)
    fp = np.array(data.get("fingerprint", []), dtype=np.int64).astype(np.uint32)
    return float(data.get("duration", 0)), fp


def compute_many(fpcalc, items, workers=None, length=DEFAULT_LENGTH, cancel=None, low_priority=False,
                 pause=None):
    """Berechnet Fingerabdrücke parallel. items: iterierbar aus (id, pfad).

    Liefert (id, dauer, fp, fehler) in der Reihenfolge der Fertigstellung. cancel: threading.Event;
    pause(): True → kurz warten, bevor neue Dateien gestartet werden (z. B. während Musik läuft)."""
    workers = workers or default_workers(low_priority)
    it = iter(items)
    running = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        def fill():
            while len(running) < workers * 2:
                if cancel is not None and cancel.is_set():
                    return
                if pause is not None and pause():
                    return
                nxt = next(it, None)
                if nxt is None:
                    return
                tid, path = nxt
                running[ex.submit(compute_raw, fpcalc, path, length, low_priority)] = tid
        fill()
        while running or (pause is not None and pause() and not (cancel and cancel.is_set())):
            if not running:
                time.sleep(0.5)
                fill()
                continue
            done, _ = wait(list(running), timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in done:
                tid = running.pop(fut)
                try:
                    dur, fp = fut.result()
                    yield tid, dur, fp, None
                except Exception as e:  # noqa: BLE001
                    yield tid, 0.0, None, str(e)
            fill()


def compute_compressed(fpcalc, path, length=120):
    """Für die AcoustID-Abfrage: (dauer, fingerprint-string)."""
    p = subprocess.run([fpcalc, "-json", "-length", str(length), path],
                       capture_output=True, text=True, timeout=180, **no_window_flags())
    if p.returncode != 0 or not p.stdout.strip():
        raise FingerprintError(p.stderr.strip()[-300:] or "fpcalc-Fehler")
    data = json.loads(p.stdout)
    return float(data.get("duration", 0)), data.get("fingerprint", "")


def to_blob(fp):
    return np.asarray(fp, dtype=np.uint32).tobytes()


def from_blob(blob):
    return np.frombuffer(blob, dtype=np.uint32)


def _popcount(x):
    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(x)
    x = x.astype(np.uint32)
    return np.unpackbits(x.view(np.uint8)).reshape(len(x), 32).sum(axis=1)


def similarity_at(a, b, offset, spread=2):
    """Ähnlichkeit, wenn b gegenüber a um ``offset`` Werte verschoben ist (b[i+offset] ≈ a[i])."""
    best = 0.0
    for off in range(offset - spread, offset + spread + 1):
        if off >= 0:
            x, y = a, b[off:]
        else:
            x, y = a[-off:], b
        m = min(len(x), len(y))
        if m < 40:
            continue
        diff = _popcount(np.bitwise_xor(x[:m], y[:m])).sum()
        sim = 1.0 - diff / (32.0 * m)
        best = max(best, sim)
    return best


def similarity(a, b, max_offset=10):
    """1 - Bitfehlerrate bei bester Verschiebung (1.0 = identisch, ~0.5 = unähnlich)."""
    if len(a) < 20 or len(b) < 20:
        return 0.0
    best = 0.0
    for off in range(-max_offset, max_offset + 1):
        if off >= 0:
            x, y = a[off:], b
        else:
            x, y = a, b[-off:]
        m = min(len(x), len(y))
        if m < 20:
            continue
        diff = _popcount(np.bitwise_xor(x[:m], y[:m])).sum()
        sim = 1.0 - diff / (32.0 * m)
        if sim > best:
            best = sim
    return best

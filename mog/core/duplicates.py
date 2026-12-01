"""Duplikaterkennung: Tags + Länge, identischer Dateiinhalt, akustischer Fingerabdruck."""
import hashlib
import os
import re
import threading
import time
import unicodedata
from collections import defaultdict

import numpy as np

from .formats import get_format
from .track import format_duration

_FEAT = re.compile(r"\s*[\(\[]?\s*\b(feat\.?|ft\.?|featuring)\s+[^\)\]]*[\)\]]?", re.I)
_BRACKETS = re.compile(r"[\(\[][^\)\]]*[\)\]]")
_MIX_WORDS = re.compile(r"\b(original|extended|radio|club|album|single)\s+(mix|edit|version)\b", re.I)
_NON_ALNUM = re.compile(r"[^0-9a-z]+")

# Versionsangaben im Titel – in Klammern oder nach einem Bindestrich („Titel - XY Remix“)
_VERSION_WORDS = re.compile(
    r"\b(re-?mix(es|ed)?|rmx|mix|edit|mash-?up|bootleg|re-?work|re-?fix|re-?edit|flip|vip|"
    r"a\s?capp?ella|instrumental|dub|live|remaster(ed)?|version|reprise|cover|re-?make|rerub|"
    r"extended|radio|club|clean|dirty|explicit)\b", re.I)
# gilt als „keine Angabe“ (= Original)
_ORIGINAL = re.compile(r"^\s*(original(\s+(mix|version|edit))?|album\s+(version|mix)|single\s+version|"
                       r"main\s+mix)?\s*$", re.I)
_DASH = re.compile(r"\s+[-–—]\s+")
_BRACKET_SEG = re.compile(r"[\(\[]([^\)\]]*)[\)\]]")
_KEY_FILLER = {"mix", "version", "the", "a", "and"}


def version_label(title):
    """Versionsangabe aus dem Titel in Anzeigeform, z. B. „Extended Mix“ oder „XY Remix“.
    Leer = Original bzw. keine Angabe („Original Mix“ zählt als keine Angabe)."""
    if not title:
        return ""
    t = _FEAT.sub(" ", title)
    parts = []
    for m in _BRACKET_SEG.finditer(t):
        seg = " ".join(m.group(1).split())
        if seg and _VERSION_WORDS.search(seg) and not _ORIGINAL.match(seg):
            parts.append(seg)
    rest = _BRACKET_SEG.sub(" ", t)
    segs = _DASH.split(rest)
    if len(segs) > 1:
        last = " ".join(segs[-1].split())
        if last and len(last.split()) <= 6 and _VERSION_WORDS.search(last) and not _ORIGINAL.match(last):
            parts.append(last)
    return " · ".join(dict.fromkeys(parts))


def version_key(label):
    """Vergleichsschlüssel: „Extended Mix“ = „Extended Version“ = „extended“."""
    if not label:
        return ""
    t = unicodedata.normalize("NFKD", label)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("re-mix", "remix").replace("rmx", "remix").replace("mash-up", "mashup") \
        .replace("re-edit", "reedit").replace("re-work", "rework").replace("acappella", "acapella") \
        .replace("a cappella", "acapella").replace("a capella", "acapella").replace("remastered", "remaster")
    words = [w for w in _NON_ALNUM.split(t) if w and w not in _KEY_FILLER]
    return " ".join(sorted(set(words)))


def _strip_dash_version(text, all_versions):
    segs = _DASH.split(text)
    if len(segs) > 1:
        last = segs[-1].strip()
        if _ORIGINAL.match(last) and last:
            return " - ".join(segs[:-1])
        if all_versions and _VERSION_WORDS.search(last) and len(last.split()) <= 6:
            return " - ".join(segs[:-1])
    return text


def normalize(text, ignore_mix=False):
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("&", " and ").replace("+", " and ")
    t = _FEAT.sub(" ", t)
    t = _strip_dash_version(t, ignore_mix)
    if ignore_mix:
        t = _BRACKETS.sub(" ", t)
    else:
        # „(Original Mix)“, „(Album Version)“ … sind gleichbedeutend mit keiner Angabe
        t = _BRACKET_SEG.sub(lambda m: " " if _ORIGINAL.match(m.group(1)) else m.group(0), t)
    t = _NON_ALNUM.sub(" ", t)
    t = re.sub(r"\bthe\b", " ", t)
    return " ".join(t.split())


def quality_score(t):
    """Höher = besser. Dient zur automatischen Auswahl der zu behaltenden Datei."""
    s = 0.0
    if get_format(t.fmt).lossless:
        s += 10_000 + (t.bits or 16) * 10 + (t.samplerate or 44100) / 1000
    else:
        s += min(t.bitrate or 0, 500_000) / 1000
        if t.fmt == "MP3":
            s += 5  # bei gleicher Bitrate MP3 leicht bevorzugen (DJ-Kompatibilität)
    if not t.tags_missing:
        s += 3
    if t.has_cover:
        s += 1
    if t.bpm:
        s += 1
    if t.missing:
        s -= 100_000
    return s


class DuplicateGroup:
    def __init__(self, reason, tracks, similarity=None):
        self.reason = reason          # "tags" | "identisch" | "fingerprint"
        self.tracks = sorted(tracks, key=quality_score, reverse=True)
        self.similarity = similarity
        self.version = {}             # track_id -> Versionsangabe ("" = Original)
        self.other_versions = {}      # track_id -> Begründung („XY Remix · Länge +1:20“)
        self.ref_version = ""         # Versionsangabe der echten Duplikate
        self.identical_of = {}        # track_id -> Nr. der Gruppe byte-identischer Dateien

    @property
    def best(self):
        return self.tracks[0]

    @property
    def real_tracks(self):
        """Titel ohne die als „andere Version“ erkannten."""
        return [t for t in self.tracks if t.id not in self.other_versions]


def _len_differs(a, b, abs_s, pct):
    da, db = a.duration or 0, b.duration or 0
    if not da or not db:
        return False
    return abs(da - db) > max(abs_s, pct / 100.0 * max(da, db))


def classify_versions(group, abs_s=10.0, pct=5.0, identical_of=None):
    """Erkennt in einer Gruppe Titel, die wahrscheinlich eine andere Version sind
    (andere Versionsangabe im Titel und/oder deutlich andere Laufzeit).
    Byte-identische Dateien gelten immer als echte Duplikate."""
    identical_of = identical_of or {}
    ts = group.tracks
    label = {t.id: version_label(t.title) for t in ts}
    key = {tid: version_key(lb) for tid, lb in label.items()}
    group.version = label
    ref, members = None, []
    for r in ts:                          # nach Qualität sortiert → bei Gleichstand die bessere Datei
        m = [t for t in ts if key[t.id] == key[r.id] and not _len_differs(t, r, abs_s, pct)]
        if len(m) > len(members):
            ref, members = r, m
    ref_ids = {t.id for t in members}
    for t in ts:                          # identischer Inhalt wie ein echtes Duplikat → gehört dazu
        h = identical_of.get(t.id)
        if h is not None and any(identical_of.get(x) == h for x in ref_ids):
            ref_ids.add(t.id)
    others = {}
    for t in ts:
        if t.id in ref_ids:
            continue
        why = []
        if key[t.id] != key[ref.id]:
            why.append(label[t.id] or "Original")
        if _len_differs(t, ref, abs_s, pct):
            d = (t.duration or 0) - (ref.duration or 0)
            why.append(f"Länge {'+' if d > 0 else '−'}{format_duration(abs(d))}")
        others[t.id] = " · ".join(why) or "andere Version"
    group.other_versions = others
    group.ref_version = label[ref.id] if ref else ""
    return group


def _cluster_by_duration(tracks, tol):
    tracks = sorted(tracks, key=lambda t: t.duration or 0)
    clusters, cur = [], []
    for t in tracks:
        if cur and (t.duration or 0) - (cur[-1].duration or 0) > tol:
            clusters.append(cur)
            cur = []
        cur.append(t)
    if cur:
        clusters.append(cur)
    return clusters


def find_by_tags(tracks, duration_tol=2.0, ignore_mix=False, ignore_duration=False):
    buckets = defaultdict(list)
    for t in tracks:
        a, ti = normalize(t.artist, ignore_mix), normalize(t.title, ignore_mix)
        if not ti:
            continue
        buckets[(a, ti)].append(t)
    groups = []
    for items in buckets.values():
        if len(items) < 2:
            continue
        clusters = [items] if ignore_duration else _cluster_by_duration(items, duration_tol)
        for c in clusters:
            if len(c) >= 2:
                groups.append(DuplicateGroup("tags", c))
    return groups


def file_hash(path, chunk=1 << 20):
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def find_identical(tracks, get_hash, progress=None, cancel=None):
    """Byte-identische Dateien. get_hash(track) liefert (ggf. gecachten) Hash."""
    by_size = defaultdict(list)
    for t in tracks:
        if t.size and not t.missing:
            by_size[t.size].append(t)
    cands = [ts for ts in by_size.values() if len(ts) > 1]
    total = sum(len(c) for c in cands)
    done = 0
    groups = []
    for ts in cands:
        by_hash = defaultdict(list)
        for t in ts:
            if cancel is not None and cancel.is_set():
                return groups
            try:
                h = get_hash(t)
            except OSError:
                h = None
            done += 1
            if progress:
                progress(done, total)
            if h:
                by_hash[h].append(t)
        for items in by_hash.values():
            if len(items) > 1:
                groups.append(DuplicateGroup("identisch", items, 1.0))
    return groups


class _UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


# --- Akustischer Fingerabdruck ---------------------------------------------------
# Index über exakte 32-Bit-Werte des Fingerabdrucks mit Versatz-Abstimmung (seit 1.3.0):
# Duplikate teilen in den ersten ~30 s mindestens ~76 exakt gleiche Werte im richtigen Versatz,
# verschiedene Titel höchstens ~10 (gemessen an echter Musik). Damit findet MOG auch Kopien, deren
# Anfang um einige Sekunden gekürzt ist, und muss nur noch wenige Kandidatenpaare genau vergleichen.
FP_HEAD = 200          # Werte vom Anfang (~25 s), die in den Index kommen
FP_SAMPLE_SHIFT = 30   # jeder 4. Wert (Auswahl per Hash – in allen Abdrücken dieselben Werte)
FP_MIN_VOTES = 6       # gemeinsame Werte im selben Versatz, ab denen genau verglichen wird
FP_CAP = 32            # Werte, die in mehr Titeln vorkommen (Stille, leise Stellen …), zählen nicht
FP_EXACT_LIMIT = 4_000_000   # bis zu so vielen Rohpaaren direkt zählen, darüber mit Vorzählung
_SKETCH_BITS = 26


def _fp_sample(vals):
    h = (vals.astype(np.uint64) * np.uint64(2654435761)) & np.uint64(0xFFFFFFFF)
    return (h >> np.uint64(FP_SAMPLE_SHIFT)) == 0


def _index_entries(heads, cancel=None):
    """Sammelt (Wert, Titel, Position) der ausgewählten Werte – speichersparend in wachsenden Puffern."""
    cap = 1 << 16
    K = np.empty(cap, np.uint32)
    I = np.empty(cap, np.int32)
    P = np.empty(cap, np.int16)
    n = 0
    for k, (tid, fp) in enumerate(heads):
        h = np.asarray(fp[:FP_HEAD], dtype=np.uint32)
        p = np.flatnonzero(_fp_sample(h))
        if not len(p):
            continue
        v, first = np.unique(h[p], return_index=True)
        m = len(v)
        if n + m > cap:
            while n + m > cap:
                cap *= 2
            K, I, P = (np.resize(K, cap), np.resize(I, cap), np.resize(P, cap))
        K[n:n + m] = v
        I[n:n + m] = tid
        P[n:n + m] = p[first]
        n += m
        if cancel is not None and k % 2000 == 0 and cancel.is_set():
            return None
    return K[:n], I[:n], P[:n]


def _pair_chunks(K, I, P, cap, max_pairs=1_000_000):
    """Erzeugt für alle Werte, die in 2…cap Titeln vorkommen, die Titelpaare (a, b, versatz) – in Stücken."""
    order = np.argsort(K, kind="quicksort")
    K, I, P = K[order], I[order], P[order]
    cut = np.flatnonzero(K[1:] != K[:-1]) + 1
    starts = np.r_[0, cut]
    sizes = np.diff(np.r_[starts, len(K)])
    for size in range(2, cap + 1):
        st = starts[sizes == size]
        if not len(st):
            continue
        iu, ju = np.triu_indices(size, 1)
        per = len(iu)
        step = max(1, max_pairs // per)
        for c in range(0, len(st), step):
            M = st[c:c + step, None] + np.arange(size)
            a = I[M[:, iu]].ravel().astype(np.int64)
            b = I[M[:, ju]].ravel().astype(np.int64)
            d = (P[M[:, ju]].astype(np.int64) - P[M[:, iu]]).ravel()
            swap = a > b
            yield np.where(swap, b, a), np.where(swap, a, b), np.where(swap, -d, d)


def _sketch_idx(a, b):
    code = (a.astype(np.uint64) << np.uint64(32)) | b.astype(np.uint64)
    sh = np.uint64(64 - _SKETCH_BITS)
    h1 = (code * np.uint64(0x9E3779B97F4A7C15)) >> sh
    h2 = ((code ^ np.uint64(0x5DEECE66D)) * np.uint64(0xC2B2AE3D27D4EB4F)) >> sh
    return h1.astype(np.int64), h2.astype(np.int64)


def _sketch_add(sk, idx):
    u, c = np.unique(idx, return_counts=True)
    sk[u] = np.minimum(sk[u].astype(np.uint32) + c, 65535).astype(np.uint16)


def fingerprint_candidates(heads, min_votes=FP_MIN_VOTES, cap=FP_CAP, cancel=None):
    """heads: iterierbar aus (track_id, np.uint32-Array). Gibt {(a, b): (versatz, stimmen)} zurück,
    a < b, versatz so, dass b[i + versatz] ≈ a[i].

    Speicher bleibt auch bei Hunderttausenden Titeln begrenzt: Rohpaare werden stückweise erzeugt;
    werden es sehr viele, zählt eine kompakte Vorzählung (Count-Min-Sketch) je Titelpaar vor, und
    genau gezählt werden nur Paare, die die Mindeststimmen erreichen können."""
    ent = _index_entries(heads, cancel)
    if ent is None or not len(ent[0]):
        return {}
    K, I, P = ent
    kept_a, kept_b, kept_d = [], [], []
    total = 0
    exact = True
    for a, b, d in _pair_chunks(K, I, P, cap):
        if cancel is not None and cancel.is_set():
            return {}
        total += len(a)
        if total > FP_EXACT_LIMIT:
            exact = False                       # zu viele Rohpaare → Vorzählung in zwei Durchgängen
            kept_a, kept_b, kept_d = [], [], []
            break
        kept_a.append(a)
        kept_b.append(b)
        kept_d.append(d)
    if not exact:
        # 1. Durchgang: Vorzählung je Titelpaar (alle Versätze zusammen – nie weniger als die echten Stimmen)
        sk1 = np.zeros(1 << _SKETCH_BITS, np.uint16)
        sk2 = np.zeros(1 << _SKETCH_BITS, np.uint16)
        for a, b, _d in _pair_chunks(K, I, P, cap):
            if cancel is not None and cancel.is_set():
                return {}
            h1, h2 = _sketch_idx(a, b)
            _sketch_add(sk1, h1)
            _sketch_add(sk2, h2)
        # 2. Durchgang: nur aussichtsreiche Paare genau zählen
        for a, b, d in _pair_chunks(K, I, P, cap):
            h1, h2 = _sketch_idx(a, b)
            ok = np.minimum(sk1[h1], sk2[h2]) >= min_votes
            if ok.any():
                kept_a.append(a[ok])
                kept_b.append(b[ok])
                kept_d.append(d[ok])
        del sk1, sk2
    if not kept_a:
        return {}
    A, B, D = np.concatenate(kept_a), np.concatenate(kept_b), np.concatenate(kept_d)
    keep = A != B
    A, B, D = A[keep], B[keep], D[keep]
    if not len(A):
        return {}
    # Stimmen je (a, b, versatz) zählen; Nachbar-Versätze (±1) mitzählen
    order = np.lexsort((D, B, A))
    A, B, D = A[order], B[order], D[order]
    new = np.r_[True, (A[1:] != A[:-1]) | (B[1:] != B[:-1]) | (D[1:] != D[:-1])]
    idx = np.flatnonzero(new)
    cnt = np.diff(np.r_[idx, len(A)])
    ua, ub, ud = A[idx], B[idx], D[idx]
    same_prev = np.r_[False, (ua[1:] == ua[:-1]) & (ub[1:] == ub[:-1]) & (ud[1:] - ud[:-1] == 1)]
    same_next = np.r_[same_prev[1:], False]
    tot = cnt.copy()
    tot[1:] += np.where(same_prev[1:], cnt[:-1], 0)
    tot[:-1] += np.where(same_next[:-1], cnt[1:], 0)
    good = tot >= min_votes
    out = {}
    for a, b, d, t in zip(ua[good].tolist(), ub[good].tolist(), ud[good].tolist(), tot[good].tolist()):
        if (a, b) not in out or t > out[(a, b)][1]:
            out[(a, b)] = (d, t)
    return out


def _fmt_eta(seconds):
    seconds = int(seconds)
    if seconds < 90:
        return f"noch ca. {max(5, seconds // 5 * 5)} s"
    if seconds < 5400:
        return f"noch ca. {round(seconds / 60)} min"
    return f"noch ca. {seconds / 3600:.1f} h".replace(".", ",")


def compute_fingerprints(tracks, fpcalc, lib=None, progress=None, cancel=None, workers=None):
    """Berechnet fehlende Fingerabdrücke parallel und speichert sie gebündelt.
    Gibt ohne Bibliothek {id: fp} zurück, sonst {} (die Abdrücke liegen dann in der Datenbank)."""
    from .fingerprint import compute_many, default_workers, to_blob
    live = [t for t in tracks if not t.missing]
    have = lib.fingerprint_ids([t.id for t in live]) if lib is not None else set()
    todo = [(t.id, t.path) for t in live if t.id not in have]
    paths = dict(todo)
    mem = {}
    if not todo:
        return mem
    workers = workers or default_workers()
    n = len(todo)
    batch = []
    start = time.monotonic()
    done = 0
    for tid, dur, fp, _err in compute_many(fpcalc, todo, workers, cancel=cancel):
        done += 1
        if fp is not None and len(fp) >= 30:
            if lib is not None:
                batch.append((tid, to_blob(fp), dur))
            else:
                mem[tid] = fp
        elif lib is not None and os.path.exists(paths.get(tid, "")):
            batch.append((tid, b"", 0.0))     # nicht berechenbar – nicht bei jeder Suche neu versuchen
            # (nicht erreichbare Dateien, z. B. getrenntes Laufwerk, werden NICHT so markiert)
        if len(batch) >= 200:
            lib.set_fingerprints(batch)
            batch = []
        if progress and (done % 5 == 0 or done == n):
            el = time.monotonic() - start
            eta = _fmt_eta(el / done * (n - done)) if done >= 10 and done < n else ""
            txt = f"Fingerabdrücke berechnen: {done:,} von {n:,}".replace(",", ".")
            txt += f" · {workers} parallel" + (f" · {eta}" if eta else "")
            progress(done, n, txt)
    if batch:
        lib.set_fingerprints(batch)
    return mem


def find_by_fingerprint(tracks, heads, threshold=0.85, progress=None, cancel=None, full=None, fps=None):
    """Akustische Duplikate.

    heads: iterierbar aus (track_id, np.uint32-Array) – mindestens die ersten ~30 s je Titel.
    full(ids) -> {track_id: Array}: lädt die vollständigen Abdrücke der Kandidaten (sonst aus fps)."""
    from .fingerprint import similarity_at
    if progress:
        progress(0, 0, "Fingerabdrücke vergleichen …")
    if isinstance(heads, dict):
        fps = fps or heads
        heads = heads.items()
    cands = fingerprint_candidates(heads, cancel=cancel)
    need = {x for pair in cands for x in pair}
    data = full(need) if full else {i: fps[i] for i in need if fps and i in fps}
    uf = _UnionFind()
    sims = {}
    by_id = {t.id: t for t in tracks}
    n = len(cands)
    for k, ((a, b), (off, _votes)) in enumerate(cands.items(), 1):
        if cancel is not None and cancel.is_set():
            break
        if a not in data or b not in data or a not in by_id or b not in by_id:
            continue
        s = similarity_at(data[a], data[b], off)
        if s >= threshold:
            uf.union(a, b)
            sims[(a, b)] = s
        if progress and k % 200 == 0:
            progress(k, n, f"Fingerabdrücke vergleichen ({k:,} von {n:,} Kandidaten)".replace(",", "."))
    clusters = defaultdict(list)
    for (a, b) in sims:
        for x in (a, b):
            r = uf.find(x)
            if by_id[x] not in clusters[r]:
                clusters[r].append(by_id[x])
    groups = []
    for r, items in clusters.items():
        if len(items) >= 2:
            ss = [s for (a, b), s in sims.items() if uf.find(a) == r]
            groups.append(DuplicateGroup("fingerprint", items, min(ss) if ss else None))
    return groups


def merge_groups(*group_lists):
    """Führt Gruppen zusammen, die gemeinsame Titel enthalten."""
    uf = _UnionFind()
    reasons = defaultdict(set)
    sims = {}
    tracks = {}
    for gl in group_lists:
        for g in gl:
            ids = [t.id for t in g.tracks]
            for t in g.tracks:
                tracks[t.id] = t
            for x in ids[1:]:
                uf.union(ids[0], x)
            reasons[ids[0]].add(g.reason)
            if g.similarity is not None:
                sims[ids[0]] = g.similarity
    clusters = defaultdict(list)
    for tid in tracks:
        clusters[uf.find(tid)].append(tracks[tid])
    rmap = defaultdict(set)
    smap = {}
    for first, rs in reasons.items():
        rmap[uf.find(first)] |= rs
        if first in sims:
            smap[uf.find(first)] = min(smap.get(uf.find(first), 1.0), sims[first])
    out = []
    for r, items in clusters.items():
        if len(items) >= 2:
            order = ["identisch", "fingerprint", "tags"]
            reason = " + ".join(x for x in order if x in rmap[r])
            out.append(DuplicateGroup(reason, items, smap.get(r)))
    out.sort(key=lambda g: (g.best.artist.lower(), g.best.title.lower()))
    return out


def run_search(tracks, use_tags=True, use_identical=True, use_fingerprint=False, lib=None,
               fpcalc=None, duration_tol=2.0, ignore_mix=False, threshold=0.85,
               progress=None, cancel=None, version_abs=10.0, version_pct=5.0, fp_workers=None):
    """Kombinierbare Suchmethoden; Ergebnisse werden zu Gruppen zusammengeführt."""
    cancel = cancel or threading.Event()
    results = []

    def get_hash(t):
        h = lib.get_hash(t.id) if lib else None
        if not h:
            h = file_hash(t.path)
            if lib:
                lib.set_hash(t.id, h)
        return h

    if use_tags:
        if progress:
            progress(0, 0, "Vergleiche Tags …")
        results.append(find_by_tags(tracks, duration_tol, ignore_mix))
    identical_of = {}
    if use_identical and not cancel.is_set():
        ident = find_identical(
            tracks, get_hash,
            (lambda d, t: progress(d, t, "Prüfe identische Dateien")) if progress else None, cancel)
        for gi, g in enumerate(ident):
            for t in g.tracks:
                identical_of[t.id] = gi
        results.append(ident)
    if use_fingerprint and fpcalc and not cancel.is_set():
        fps = compute_fingerprints(tracks, fpcalc, lib, progress, cancel, workers=fp_workers)
        if not cancel.is_set():
            if lib is not None:
                from .fingerprint import from_blob
                heads = ((tid, from_blob(blob)) for tid, blob in lib.iter_fingerprints(
                    [t.id for t in tracks if not t.missing]))

                def full(need):
                    return {tid: from_blob(blob) for tid, blob in lib.iter_fingerprints(need)}
            else:
                heads, full = fps.items(), None
            results.append(find_by_fingerprint(tracks, heads, threshold, progress, cancel, full=full,
                                               fps=fps))
    groups = merge_groups(*results)
    for g in groups:
        g.identical_of = {t.id: identical_of[t.id] for t in g.tracks if t.id in identical_of}
        classify_versions(g, version_abs, version_pct, g.identical_of)
    return groups

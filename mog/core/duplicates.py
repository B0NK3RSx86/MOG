"""Duplikaterkennung: Tags + Länge, identischer Dateiinhalt, akustischer Fingerabdruck."""
import hashlib
import re
import threading
import unicodedata
from collections import defaultdict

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


def find_by_fingerprint(tracks, get_fp, threshold=0.85, progress=None, cancel=None,
                        min_shared_keys=6):
    """Akustische Duplikate. get_fp(track) -> np.uint32-Array oder None."""
    from .fingerprint import similarity
    fps = {}
    total = len(tracks)
    for i, t in enumerate(tracks, 1):
        if cancel is not None and cancel.is_set():
            return []
        if t.missing:
            continue
        try:
            fp = get_fp(t)
        except Exception:
            fp = None
        if fp is not None and len(fp) >= 30:
            fps[t.id] = fp
        if progress:
            progress(i, total, "Fingerabdrücke berechnen")

    # Index: obere 16 Bit der ersten ~120 Werte (≈ 15 s ab Sekunde 2)
    index = defaultdict(list)
    for tid, fp in fps.items():
        keys = set(int(v) >> 16 for v in fp[16:136])
        for k in keys:
            index[k].append(tid)
    cap = max(50, len(fps) // 50)
    pair_counts = defaultdict(int)
    for k, ids in index.items():
        if len(ids) < 2 or len(ids) > cap:
            continue
        for i in range(len(ids)):
            a = ids[i]
            for b in ids[i + 1:]:
                pair_counts[(a, b) if a < b else (b, a)] += 1

    cands = [p for p, c in pair_counts.items() if c >= min_shared_keys]
    uf = _UnionFind()
    sims = {}
    by_id = {t.id: t for t in tracks}
    for n, (a, b) in enumerate(cands, 1):
        if cancel is not None and cancel.is_set():
            break
        s = similarity(fps[a], fps[b])
        if s >= threshold:
            uf.union(a, b)
            sims[(a, b)] = s
        if progress and n % 50 == 0:
            progress(n, len(cands), "Fingerabdrücke vergleichen")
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
               progress=None, cancel=None, version_abs=10.0, version_pct=5.0):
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

    def get_fp(t):
        from .fingerprint import compute_raw, from_blob, to_blob
        if lib:
            blob, _d = lib.get_fingerprint(t.id)
            if blob:
                return from_blob(blob)
        d, fp = compute_raw(fpcalc, t.path)
        if lib:
            lib.set_fingerprint(t.id, to_blob(fp), d)
        return fp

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
        results.append(find_by_fingerprint(tracks, get_fp, threshold, progress, cancel))
    groups = merge_groups(*results)
    for g in groups:
        g.identical_of = {t.id: identical_of[t.id] for t in g.tracks if t.id in identical_of}
        classify_versions(g, version_abs, version_pct, g.identical_of)
    return groups

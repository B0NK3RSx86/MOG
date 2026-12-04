"""Massenbearbeitung von Tags und Dateinamen – „Aktionen“ und „Konverter“ wie in Mp3tag.

Eine Aktion ist ein einfaches dict (lässt sich als JSON speichern), z. B.::

    {"type": "replace", "field": "title", "find": " (Original Mix)", "repl": ""}

Mehrere Aktionen bilden eine Aktionsgruppe und werden der Reihe nach auf jeden Titel angewandt.
Felder: die Tag-Felder aus ``track.TAG_FIELDS`` sowie ``_filename`` (Dateiname ohne Endung) und
``_all`` (alle Text-Tags). Konverter sind ebenfalls Aktionen („guess“: Dateiname → Tag,
„format“ auf ``_filename``: Tag → Dateiname, „move“: Ordnerstruktur aus Tags, „lines“: Textliste → Tag).

Dieses Modul kennt keine Oberfläche und schreibt nichts – es berechnet nur die neuen Werte.
"""
import os
import re
from functools import lru_cache

from .fileops import sanitize_filename
from .track import TAG_FIELDS, TAG_LABELS

try:                                   # „regex“ kann ein Zeitlimit – schützt vor Mustern, die ewig laufen
    import regex as _rx
    _HAS_TIMEOUT = True
except ImportError:                    # pragma: no cover
    _rx = re
    _HAS_TIMEOUT = False

REGEX_TIMEOUT = 0.5                    # Sekunden je Feld
MAX_LEN = 2000                         # längere Werte werden nicht per regulärem Ausdruck bearbeitet

FILENAME = "_filename"
ALL = "_all"
TEXT_FIELDS = ["artist", "title", "album", "albumartist", "genre", "label", "comment"]
FIELD_LABELS = {**TAG_LABELS, FILENAME: "Dateiname", ALL: "Alle Text-Tags"}
TARGET_FIELDS = TAG_FIELDS + [FILENAME]
SOURCE_FIELDS = TAG_FIELDS + [FILENAME]

DEFAULT_EXCEPTIONS = "DJ, MC, feat., ft., vs., x, VIP, EP, LP, UK, USA, II, III, IV, RMX, ID, a.k.a., NYC, LA, B2B"

# Platzhalter, die zusätzlich zu den Tag-Feldern gehen
EXTRA_PLACEHOLDERS = {"_filename": "Dateiname ohne Endung", "_ext": "Endung", "_folder": "Ordnername",
                      "_parent": "übergeordneter Ordner", "_dummy": "beliebiger Text (nur beim Zerlegen)"}

TYPES = {
    "replace": "Ersetzen",
    "regex": "Ersetzen mit regulärem Ausdruck",
    "remove": "Entfernen",
    "case": "Groß-/Kleinschreibung",
    "insert": "Text einfügen",
    "format": "Feld formatieren / Tag → Tag",
    "guess": "Feld zerlegen / Dateiname → Tag",
    "feat": "„feat.“ aus dem Titel verschieben",
    "clear": "Feld leeren",
    "number": "Automatisch nummerieren",
    "lines": "Textliste → Tag",
    "move": "Ordnerstruktur aus Tags",
}


class ActionError(Exception):
    pass


# --------------------------------------------------------------------------
# Beschreibung (für Listen in der Oberfläche)
# --------------------------------------------------------------------------
def _fl(f):
    return FIELD_LABELS.get(f, f)


def describe(a):
    t = a.get("type")
    f = _fl(a.get("field", ""))
    if t == "replace":
        return f"{f}: „{a.get('find', '')}“ → „{a.get('repl', '')}“" + (" (Groß/Klein)" if a.get("case") else "") \
            + (" (ganze Wörter)" if a.get("word") else "")
    if t == "regex":
        return f"{f}: /{a.get('pattern', '')}/ → „{a.get('repl', '')}“"
    if t == "remove":
        m = a.get("mode", "text")
        what = {"text": f"„{a.get('text', '')}“", "first": f"die ersten {a.get('n', 1)} Zeichen",
                "last": f"die letzten {a.get('n', 1)} Zeichen", "brackets": "Klammerinhalte",
                "spaces": "doppelte Leerzeichen / Leerzeichen am Rand", "chars": f"Zeichen „{a.get('text', '')}“",
                "after": f"alles ab „{a.get('text', '')}“", "before": f"alles bis „{a.get('text', '')}“"}.get(m, m)
        return f"{f}: {what} entfernen"
    if t == "case":
        m = {"upper": "GROSS", "lower": "klein", "title": "Wortanfänge Groß", "sentence": "Satzanfang groß"}
        return f"{f}: {m.get(a.get('mode'), a.get('mode'))}"
    if t == "insert":
        m = {"prepend": "voranstellen", "append": "anhängen", "position": f"an Stelle {a.get('pos', 0)} einfügen"}
        return f"{f}: „{a.get('text', '')}“ {m.get(a.get('mode'), '')}"
    if t == "format":
        return f"{f} = „{a.get('pattern', '')}“"
    if t == "guess":
        return f"{_fl(a.get('source', FILENAME))} → „{a.get('pattern', '')}“"
    if t == "feat":
        return "„feat. …“ aus dem Titel " + ("zum Artist" if a.get("mode", "artist") == "artist" else "entfernen")
    if t == "clear":
        return f"{f} leeren"
    if t == "number":
        return f"Track-Nr. ab {a.get('start', 1)}" + (", je Ordner neu" if a.get("per_folder") else "") + \
            (", mit Gesamtzahl" if a.get("total") else "")
    if t == "lines":
        n = len([x for x in (a.get("text") or "").splitlines()])
        return f"{n} Zeilen → „{a.get('pattern', '')}“"
    if t == "move":
        return f"verschieben nach „{a.get('base', '')}{os.sep}{a.get('pattern', '')}“"
    return t or "?"


# --------------------------------------------------------------------------
# Hilfen
# --------------------------------------------------------------------------
def _rx_flags(case):
    return 0 if case else _rx.IGNORECASE


def _sub(pattern, repl, text, flags=0, count=0):
    if len(text) > MAX_LEN:
        return text
    kw = {"timeout": REGEX_TIMEOUT} if _HAS_TIMEOUT else {}
    try:
        return _rx.sub(pattern, repl, text, count=count, flags=flags, **kw)
    except TimeoutError as e:
        raise ActionError("Der reguläre Ausdruck braucht zu lange (Zeitlimit) – bitte vereinfachen.") from e
    except (_rx.error, re.error, IndexError) as e:
        raise ActionError(f"Ungültiger regulärer Ausdruck: {e}") from e


def _repl_template(s):
    """Mp3tag schreibt Rückverweise als $1 – Python als \\1. Beides erlauben."""
    s = s or ""
    s = re.sub(r"\$(\d+)", r"\\g<\1>", s)
    return s


def check_regex(pattern):
    """Gibt eine Fehlermeldung oder "" zurück."""
    try:
        _rx.compile(pattern)
    except (_rx.error, re.error) as e:
        return str(e)
    return ""


_WORD_START = re.compile(r"(^|[\s(\[{/\-\"_.&+])(\w)")


@lru_cache(maxsize=64)
def _exception_rx(exceptions):
    """Ein gemeinsamer Ausdruck für alle Ausnahmen (schnell auch bei sehr vielen Titeln)."""
    words = sorted({w.strip() for w in exceptions.split(",") if w.strip()}, key=len, reverse=True)
    if not words:
        return None, {}
    parts = [re.escape(w) + (r"(?!\w)" if w[-1].isalnum() else "") for w in words]
    return re.compile(r"(?<![\w.])(?:" + "|".join(parts) + ")", re.IGNORECASE), {w.lower(): w for w in words}


def _title_case(s, exceptions):
    out = _WORD_START.sub(lambda m: m.group(1) + m.group(2).upper(), s.lower())
    # Ausnahmen in genau der angegebenen Schreibweise
    rx, spell = _exception_rx(exceptions if isinstance(exceptions, str) else ",".join(exceptions))
    if rx is not None:
        out = rx.sub(lambda m: spell.get(m.group(0).lower(), m.group(0)), out)
    return out


def _sentence_case(s):
    s = s.lower()
    for i, ch in enumerate(s):
        if ch.isalpha():
            return s[:i] + ch.upper() + s[i + 1:]
    return s


def placeholders(values, track_text=True):
    """Werte für Platzhalter eines Titels (values aus ``initial_values``)."""
    d = {k: values.get(k, "") for k in TAG_FIELDS}
    n = (d.get("track") or "").split("/")[0].strip()
    if track_text and n.isdigit():
        d["track"] = n.zfill(2)
    d["_filename"] = values.get(FILENAME, "")
    d["_ext"] = values.get("_ext", "").lstrip(".")
    folder = values.get("_folder", "")
    d["_folder"] = os.path.basename(folder.rstrip("/\\"))
    d["_parent"] = os.path.basename(os.path.dirname(folder.rstrip("/\\")))
    return d


def render(pattern, values, pad=True):
    ph = placeholders(values, track_text=pad)
    return re.sub(r"%(\w+)%", lambda m: str(ph.get(m.group(1).lower(), m.group(0))), pattern or "")


def _clean_filename(s):
    s = re.sub(r"\(\s*\)|\[\s*\]", "", s)
    s = re.sub(r"(\s*-\s*){2,}", " - ", s)
    s = re.sub(r"^\s*-\s*|\s*-\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return sanitize_filename(s) if s else ""


def guess_regex(pattern):
    """Muster wie „%track% - %artist% - %title%“ in einen regulären Ausdruck umwandeln."""
    if not pattern or "%" not in pattern:
        raise ActionError("Das Muster braucht mindestens einen Platzhalter, z. B. %artist% - %title%.")
    parts = re.split(r"(%\w+%)", pattern)
    rx, names, n_dummy = "^", [], 0
    for i, p in enumerate(parts):
        if not p:
            continue
        m = re.fullmatch(r"%(\w+)%", p)
        if m:
            name = m.group(1).lower()
            last = all(not q for q in parts[i + 1:])
            if name == "_dummy":
                n_dummy += 1
                rx += r"(?:.*?)" if not last else r"(?:.*)"
                continue
            if name not in TAG_FIELDS:
                raise ActionError(f"Unbekannter Platzhalter %{name}% (erlaubt: "
                                  + ", ".join(f"%{f}%" for f in TAG_FIELDS) + ", %_dummy%).")
            if name in names:
                raise ActionError(f"%{name}% kommt doppelt vor.")
            names.append(name)
            rx += f"(?P<{name}>.*?)" if not last else f"(?P<{name}>.*)"
        else:
            rx += re.escape(p)
    return re.compile(rx + "$", re.DOTALL), names


# --------------------------------------------------------------------------
# Anwenden
# --------------------------------------------------------------------------
def initial_values(track):
    v = track.tag_dict()
    v = {k: ("" if v.get(k) is None else str(v.get(k))) for k in TAG_FIELDS}
    stem, ext = os.path.splitext(track.filename)
    v[FILENAME] = stem
    v["_ext"] = ext
    v["_folder"] = track.folder
    return v


def _fields(a):
    f = a.get("field", "title")
    return TEXT_FIELDS if f == ALL else [f]


def _transform(a, s):
    """Eine Text-Aktion auf einen Wert anwenden."""
    t = a.get("type")
    if t == "replace":
        find = a.get("find", "")
        if not find:
            return s
        if not a.get("case") or a.get("word"):
            pat = re.escape(find)
            if a.get("word"):
                pat = r"(?<!\w)" + pat + r"(?!\w)"
            return _sub(pat, (a.get("repl") or "").replace("\\", "\\\\"), s, _rx_flags(a.get("case")))
        return s.replace(find, a.get("repl", ""))
    if t == "regex":
        if not a.get("pattern"):
            return s
        return _sub(a["pattern"], _repl_template(a.get("repl")), s, _rx_flags(a.get("case")))
    if t == "remove":
        m = a.get("mode", "text")
        n = max(0, int(a.get("n") or 0))
        txt = a.get("text", "")
        if m == "text":
            return s.replace(txt, "") if txt else s
        if m == "first":
            return s[n:]
        if m == "last":
            return s[:-n] if n else s
        if m == "brackets":
            kind = a.get("brackets", "all")
            pats = {"round": [r"\s*\([^()]*\)"], "square": [r"\s*\[[^\[\]]*\]"],
                    "all": [r"\s*\([^()]*\)", r"\s*\[[^\[\]]*\]", r"\s*\{[^{}]*\}"]}[kind]
            for p in pats:
                s = re.sub(p, "", s)
            return s.strip()
        if m == "spaces":
            return re.sub(r"\s{2,}", " ", s).strip()
        if m == "chars":
            return "".join(ch for ch in s if ch not in txt)
        if m == "after":
            i = s.find(txt) if txt else -1
            return s[:i].rstrip() if i >= 0 else s
        if m == "before":
            i = s.find(txt) if txt else -1
            return s[i + len(txt):].lstrip() if i >= 0 else s
        return s
    if t == "case":
        m = a.get("mode", "title")
        if m == "upper":
            return s.upper()
        if m == "lower":
            return s.lower()
        if m == "sentence":
            return _sentence_case(s)
        return _title_case(s, a.get("exceptions", DEFAULT_EXCEPTIONS) or "")
    if t == "insert":
        txt = a.get("text", "")
        m = a.get("mode", "append")
        if m == "prepend":
            return txt + s
        if m == "position":
            p = max(0, min(len(s), int(a.get("pos") or 0)))
            return s[:p] + txt + s[p:]
        return s + txt
    return s


_FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:feat\.?|ft\.?|featuring)\s+([^\)\]]+?)\s*[\)\]]?\s*$", re.IGNORECASE)


class Planner:
    """Berechnet für eine Liste von Titeln die Ergebnisse einer Aktionsgruppe (zeilenweise, für
    schnelle Vorschauen auch bei sehr vielen Titeln)."""

    def __init__(self, actions, tracks):
        self.actions = [dict(a) for a in actions]
        self.tracks = list(tracks)
        self._cache = {}
        self._broken = {}
        self.folder_index = []
        totals = {}
        for t in self.tracks:
            f = os.path.normcase(t.folder)
            totals[f] = totals.get(f, 0) + 1
            self.folder_index.append(totals[f] - 1)
        self.folder_total = [totals[os.path.normcase(t.folder)] for t in self.tracks]
        self.lines = {}
        for i, a in enumerate(self.actions):
            if a.get("type") == "lines":
                self.lines[i] = (a.get("text") or "").splitlines()
            if a.get("type") == "guess":
                a["_rx"] = guess_regex(a.get("pattern", ""))
            if a.get("type") == "lines" and "%" in (a.get("pattern") or ""):
                a["_rx"] = guess_regex(a.get("pattern", ""))
            if a.get("type") == "regex" and a.get("pattern"):
                err = check_regex(a["pattern"])
                if err:
                    raise ActionError(f"Aktion {i + 1}: ungültiger regulärer Ausdruck – {err}")

    def __len__(self):
        return len(self.tracks)

    def row(self, i):
        """(neue_werte, alte_werte, fehler) für Titel i."""
        r = self._cache.get(i)
        if r is None:
            r = self._compute(i)
            if len(self._cache) > 20000:
                self._cache.clear()
            self._cache[i] = r
        return r

    def _compute(self, i):
        t = self.tracks[i]
        old = initial_values(t)
        v = dict(old)
        err = ""
        for ai, a in enumerate(self.actions):
            try:
                self._apply(ai, a, v, i)
            except ActionError as e:
                err = f"Aktion {ai + 1}: {e}"
                break
        if FILENAME in v:
            v[FILENAME] = v[FILENAME].strip()
        return v, old, err

    def _apply(self, ai, a, v, i):
        t = a.get("type")
        if ai in self._broken:
            raise ActionError(self._broken[ai])
        if t in ("replace", "regex", "remove", "case", "insert"):
            try:
                for f in _fields(a):
                    v[f] = _transform(a, v.get(f, "") or "")
            except ActionError as e:
                if "Zeitlimit" in str(e):
                    self._broken[ai] = str(e)     # nicht bei jedem weiteren Titel erneut warten
                raise
            return
        if t == "clear":
            for f in _fields(a):
                if f != FILENAME:
                    v[f] = ""
            return
        if t == "format":
            f = a.get("field", "title")
            out = render(a.get("pattern", ""), v, pad=f == FILENAME)
            v[f] = _clean_filename(out) if f == FILENAME else out.strip()
            return
        if t == "guess":
            src = a.get("source", FILENAME)
            text = render(src, v, pad=False) if "%" in src else v.get(src, "")
            rx, names = a["_rx"]
            m = rx.match(text or "")
            if m:
                for n in names:
                    val = m.group(n).strip()
                    if val or not a.get("keep_empty", True):
                        v[n] = val
            return
        if t == "feat":
            m = _FEAT.search(v.get("title", ""))
            if m:
                guest = m.group(1).strip()
                v["title"] = v["title"][:m.start()].rstrip()
                if a.get("mode", "artist") == "artist" and guest and \
                        guest.lower() not in (v.get("artist") or "").lower():
                    word = a.get("word", "feat.")
                    v["artist"] = f"{v.get('artist', '')} {word} {guest}".strip()
            return
        if t == "number":
            start = int(a.get("start") or 1)
            step = int(a.get("step") or 1)
            idx = self.folder_index[i] if a.get("per_folder") else i
            total = self.folder_total[i] if a.get("per_folder") else len(self.tracks)
            n = start + idx * step
            digits = int(a.get("digits") or 0)
            s = str(n).zfill(digits) if digits else str(n)
            if a.get("total"):
                s += "/" + (str(total).zfill(digits) if digits else str(total))
            v["track"] = s
            return
        if t == "lines":
            lines = self.lines.get(ai, [])
            if i >= len(lines):
                return
            line = lines[i]
            if "_rx" in a:
                rx, names = a["_rx"]
                m = rx.match(line)
                if m:
                    for n in names:
                        v[n] = m.group(n).strip()
            else:
                f = a.get("field", "title")
                v[f] = _clean_filename(line) if f == FILENAME else line.strip()
            return
        if t == "move":
            base = a.get("base", "")
            if not base:
                raise ActionError("Kein Zielordner angegeben.")
            # Schrägstriche in Werten (z. B. „AC/DC“) sind keine Ordnertrenner – nur die im Muster
            safe = {k: (str(x).replace("/", "-").replace("\\", "-") if k in TAG_FIELDS else x) for k, x in v.items()}
            rel = render(a.get("pattern", ""), safe)
            parts = [_clean_filename(p) or "_" for p in re.split(r"[\\/]+", rel) if p.strip()]
            v["_folder"] = os.path.join(base, *parts) if parts else base
            return
        raise ActionError(f"Unbekannte Aktion „{t}“")

    # --- Auswertung -------------------------------------------------------------
    def result(self, i):
        """dict mit 'tags' (geänderte Tag-Felder), 'path' (neuer Pfad oder None), 'error'."""
        v, old, err = self.row(i)
        t = self.tracks[i]
        tags = {f: v[f] for f in TAG_FIELDS if (v.get(f) or "") != (old.get(f) or "")}
        new_path = None
        stem = v.get(FILENAME, "")
        if not err and (stem != old[FILENAME] or v["_folder"] != old["_folder"]):
            if not stem:
                err = "Leerer Dateiname"
            else:
                new_path = os.path.join(v["_folder"], sanitize_filename(stem) + old["_ext"])
                if new_path == t.path:
                    new_path = None
        return {"tags": tags, "path": new_path, "error": err}

    def all_results(self, progress=None, cancel=None):
        out = []
        n = len(self.tracks)
        for i in range(n):
            if cancel is not None and cancel.is_set():
                return None
            if progress and i % 500 == 0:
                progress(i, n, "")
            out.append(self.result(i))
        return out


def find_conflicts(tracks, results):
    """Prüft neue Pfade: doppelt vergebene Namen und schon vorhandene Dateien.
    Gibt {index: meldung} zurück."""
    conflicts = {}
    targets = {}
    for i, (t, r) in enumerate(zip(tracks, results)):
        p = r.get("path")
        if not p:
            continue
        key = os.path.normcase(p)
        if key in targets:
            conflicts[i] = "Gleicher neuer Name wie ein anderer Titel"
            conflicts.setdefault(targets[key], "Gleicher neuer Name wie ein anderer Titel")
            continue
        targets[key] = i
        same = os.path.normcase(p) == os.path.normcase(t.path)
        if not same and os.path.exists(p):
            conflicts[i] = "Eine Datei mit diesem Namen gibt es schon"
        if len(os.path.basename(p)) > 240:
            conflicts[i] = "Dateiname zu lang"
    return conflicts


# --------------------------------------------------------------------------
# Aktionsgruppen speichern / laden
# --------------------------------------------------------------------------
def clean_action(a):
    """Interne Felder entfernen und auf bekannte Schlüssel prüfen (für Export/Import)."""
    if not isinstance(a, dict) or a.get("type") not in TYPES:
        raise ActionError("Ungültige Aktion in der Datei.")
    out = {}
    for k, v in a.items():
        if k.startswith("_"):
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[str(k)[:40]] = v if not isinstance(v, str) else v[:20000]
    return out


def clean_groups(data):
    if not isinstance(data, dict):
        raise ActionError("Die Datei enthält keine Aktionsgruppen.")
    groups = data.get("groups", data)
    out = {}
    for name, actions in groups.items():
        if not isinstance(actions, list):
            continue
        out[str(name)[:120]] = [clean_action(a) for a in actions[:200]]
    if not out:
        raise ActionError("Die Datei enthält keine Aktionsgruppen.")
    return out


BUILTIN_GROUPS = {
    "Aufräumen: Leerzeichen & „Original Mix“": [
        {"type": "remove", "field": ALL, "mode": "spaces"},
        {"type": "replace", "field": "title", "find": " (Original Mix)", "repl": "", "case": False},
    ],
    "Wortanfänge groß (Artist & Titel)": [
        {"type": "case", "field": "artist", "mode": "title", "exceptions": DEFAULT_EXCEPTIONS},
        {"type": "case", "field": "title", "mode": "title", "exceptions": DEFAULT_EXCEPTIONS},
    ],
    "Dateiname → Artist - Titel": [
        {"type": "guess", "source": FILENAME, "pattern": "%artist% - %title%"},
    ],
    "Dateiname = Artist - Titel": [
        {"type": "format", "field": FILENAME, "pattern": "%artist% - %title%"},
    ],
}

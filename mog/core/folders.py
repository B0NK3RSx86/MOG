"""Ordner umbenennen – einzeln oder viele auf einmal nach Tag-Muster.

Anders als „Ordnerstruktur aus Tags“ (verschiebt nur Musikdateien) wird hier der ganze Ordner
umbenannt: Cover-Bilder, .cue-, .nfo- und alle anderen Dateien bleiben darin.
"""
import os
import re
import sys
from collections import Counter

from .fileops import sanitize_filename
from .track import TAG_FIELDS

MAX_NAME = 200


def folder_of(path, level=1):
    """Ordner eines Pfads: level 1 = direkt darüber, 2 = eine Ebene höher usw."""
    d = os.path.dirname(path)
    for _ in range(max(0, level - 1)):
        d = os.path.dirname(d)
    return d


def group_tracks(tracks, level=1, roots=()):
    """{ordner: [titel]} – Quell-Wurzeln selbst und Laufwerkswurzeln werden ausgelassen."""
    out = {}
    blocked = {os.path.normcase(os.path.abspath(r)) for r in roots}
    for t in tracks:
        d = folder_of(t.path, level)
        if not d or os.path.dirname(d) == d:          # Laufwerkswurzel
            continue
        if os.path.normcase(os.path.abspath(d)) in blocked and level > 1:
            continue
        out.setdefault(d, []).append(t)
    return out


def common_values(tracks):
    """Häufigster Wert je Tag-Feld und die Felder, deren Werte im Ordner nicht einheitlich sind."""
    vals, mixed = {}, set()
    for f in TAG_FIELDS:
        c = Counter((str(getattr(t, f, "") or "") if f != "bpm" else (t.tag_dict().get("bpm") or ""))
                    for t in tracks)
        c.pop("", None)
        if not c:
            vals[f] = ""
            continue
        vals[f] = c.most_common(1)[0][0]
        if len(c) > 1:
            mixed.add(f)
    if not vals.get("albumartist"):
        vals["albumartist"] = "Various Artists" if "artist" in mixed else vals.get("artist", "")
    return vals, mixed


def render_name(pattern, tracks, folder):
    """Neuer Ordnername aus einem Muster wie „%albumartist% - %album% (%year%)“.
    Gibt (name, gemischte_felder_im_muster) zurück."""
    vals, mixed = common_values(tracks)
    used = {m.lower() for m in re.findall(r"%(\w+)%", pattern or "")}
    ph = dict(vals)
    ph["_folder"] = os.path.basename(folder)
    ph["_parent"] = os.path.basename(os.path.dirname(folder))
    ph["_count"] = str(len(tracks))
    for k in list(ph):
        if k in TAG_FIELDS:
            ph[k] = str(ph[k]).replace("/", "-").replace("\\", "-")
    name = re.sub(r"%(\w+)%", lambda m: str(ph.get(m.group(1).lower(), "")), pattern or "")
    return clean_name(name), sorted(used & mixed)


def clean_name(name):
    name = re.sub(r"\(\s*\)|\[\s*\]", "", name or "")
    name = re.sub(r"(\s*-\s*){2,}", " - ", name)
    name = re.sub(r"^\s*-\s*|\s*-\s*$", "", name)
    name = re.sub(r"\s{2,}", " ", name).strip()
    return sanitize_filename(name) if name else ""


def check(renames):
    """renames: [(alter_ordner, neuer_name)]. Gibt {index: meldung} zurück."""
    problems = {}
    targets = {}
    olds = {os.path.normcase(os.path.abspath(o)) for o, _n in renames}
    for i, (old, name) in enumerate(renames):
        if not name:
            problems[i] = "Leerer Name"
            continue
        if name != sanitize_filename(name):
            problems[i] = "Ungültige Zeichen im Namen"
            continue
        if len(name) > MAX_NAME:
            problems[i] = "Name zu lang"
            continue
        new = os.path.join(os.path.dirname(old), name)
        if new == old:
            continue
        key = os.path.normcase(os.path.abspath(new))
        if key in targets:
            problems[i] = "Gleicher neuer Name wie ein anderer Ordner"
            problems.setdefault(targets[key], "Gleicher neuer Name wie ein anderer Ordner")
            continue
        targets[key] = i
        same_dir = key == os.path.normcase(os.path.abspath(old))   # nur Groß-/Kleinschreibung
        if not same_dir and os.path.exists(new):
            problems[i] = "Einen Ordner mit diesem Namen gibt es schon"
        elif not same_dir and key in olds:
            problems[i] = "Name eines anderen umzubenennenden Ordners"
        elif not os.path.isdir(old):
            problems[i] = "Ordner nicht gefunden"
    return problems


def order_for_rename(renames):
    """Tiefste Ordner zuerst – dann stimmen die Pfade der übergeordneten Ordner noch."""
    return sorted(renames, key=lambda r: -os.path.abspath(r[0]).count(os.sep))


def rename_dir(old, new):
    """Benennt einen Ordner um; unter Windows/macOS auch reine Änderungen der Groß-/Kleinschreibung."""
    if old == new:
        return new
    if os.path.normcase(os.path.abspath(old)) == os.path.normcase(os.path.abspath(new)) or \
            (sys.platform == "darwin" and old.lower() == new.lower()):
        tmp = old + ".mog-umbenennen"
        n = 1
        while os.path.exists(tmp):
            tmp = f"{old}.mog-umbenennen{n}"
            n += 1
        os.rename(old, tmp)
        try:
            os.rename(tmp, new)
        except OSError:
            os.rename(tmp, old)
            raise
        return new
    if os.path.exists(new):
        raise OSError(f"„{os.path.basename(new)}“ gibt es schon")
    os.rename(old, new)
    return new


def moved_path(path, old_dir, new_dir):
    """Neuer Pfad einer Datei, wenn old_dir zu new_dir wurde (sonst None)."""
    if path == old_dir:
        return new_dir
    pre = old_dir.rstrip("\\/") + os.sep
    if path.startswith(pre):
        return new_dir.rstrip("\\/") + os.sep + path[len(pre):]
    if sys.platform.startswith("win") and path.lower().startswith(pre.lower()):
        return new_dir.rstrip("\\/") + os.sep + path[len(pre):]
    return None

"""Anbindung an VirtualDJ (ab 2024, getestet für den Aufbau von VirtualDJ 2026).

VirtualDJ speichert alles in offenen XML-Dateien:

* ``database.xml`` – eine je Laufwerk. Die Datenbank des Laufwerks mit dem VirtualDJ-Home-Ordner
  liegt im Home-Ordner selbst, die der übrigen Laufwerke unter ``<Laufwerk>\\VirtualDJ\\database.xml``.
  Je Titel ein ``<Song FilePath FileSize>`` mit ``Tags``, ``Infos``, ``Scan``, ``Poi`` (Cues,
  Beatgrid), ``Comment`` … BPM-Werte stehen als **Sekunden pro Schlag** darin (BPM = 60 / Wert).
* ``My Lists`` – je Liste eine XML-Datei (``<VirtualFolder>`` mit ``<song path=…>``), Unterordner
  sind normale Ordner.

MOG bildet das auf dieselben Datenobjekte ab wie bei rekordbox (RBTrack, RBNode), damit das
Fenster gleich funktioniert. Grundsätze beim Schreiben:

* nur bei geschlossenem VirtualDJ (es überschreibt die Dateien sonst beim Beenden),
* vorher Sicherung aller betroffenen Dateien,
* alles, was MOG nicht kennt (Cues, Beatgrid, Flags, weitere Attribute), bleibt unverändert,
* geschrieben wird im Stil von VirtualDJ (Einrückung, ``&apos;``), atomar über eine Zwischendatei.
"""
import datetime
import logging
import os
import re
import shutil
import string
import sys
import xml.etree.ElementTree as ET

from .rekordbox import RBNode, RBTrack, RekordboxError, RekordboxLibrary, norm_path

log = logging.getLogger("mog.virtualdj")

VDJ = "vdj"
LISTS_DIR = "My Lists"
DB_NAME = "database.xml"


class VirtualDJError(RekordboxError):
    pass


# --------------------------------------------------------------------------
# Speicherorte
# --------------------------------------------------------------------------
def _looks_like_home(p):
    return bool(p) and os.path.isdir(p) and (
        os.path.exists(os.path.join(p, DB_NAME)) or os.path.exists(os.path.join(p, "settings.xml"))
        or os.path.isdir(os.path.join(p, LISTS_DIR)))


def _registry_home():
    if not sys.platform.startswith("win"):
        return ""
    try:
        import winreg
    except ImportError:
        return ""
    for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\VirtualDJ"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\VirtualDJ")):
        try:
            with winreg.OpenKey(hive, key) as k:
                val, _typ = winreg.QueryValueEx(k, "HomeFolder")
                if val:
                    return os.path.expandvars(str(val))
        except OSError:
            continue
    return ""


def home_candidates():
    """Mögliche Home-Ordner in der Reihenfolge, in der VirtualDJ sie benutzt."""
    out = []
    reg = _registry_home()
    if reg:
        out.append(reg)
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        out.append(os.path.join(local, "VirtualDJ"))
        docs = [os.path.join(home, "Documents")]
        od = os.environ.get("OneDrive")
        if od:
            docs.append(os.path.join(od, "Documents"))
            docs.append(os.path.join(od, "Dokumente"))
        out += [os.path.join(d, "VirtualDJ") for d in docs]
    elif sys.platform == "darwin":
        out.append(os.path.join(home, "Library", "Application Support", "VirtualDJ"))
        out.append(os.path.join(home, "Documents", "VirtualDJ"))
    else:
        out.append(os.path.join(home, "Documents", "VirtualDJ"))
        out.append(os.path.join(home, ".VirtualDJ"))
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def find_home():
    """Home-Ordner von VirtualDJ oder ``""``."""
    for p in home_candidates():
        if _looks_like_home(p):
            return p
    return ""


def _drive_of(path):
    d = os.path.splitdrive(os.path.abspath(path))[0]
    return (d.upper() + "\\") if d else ""


def drive_roots():
    """Wurzeln der angeschlossenen lokalen/Wechsel-Laufwerke (keine Netz- und CD-Laufwerke –
    ein getrenntes Netzlaufwerk kann sonst sekundenlang hängen)."""
    roots = []
    if sys.platform.startswith("win"):
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for i, letter in enumerate(string.ascii_uppercase):
                if mask & (1 << i):
                    root = f"{letter}:\\"
                    if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) in (2, 3):
                        roots.append(root)
        except Exception:  # noqa: BLE001
            pass
    elif sys.platform == "darwin":
        base = "/Volumes"
        try:
            for n in sorted(os.listdir(base)):
                p = os.path.join(base, n)
                if os.path.isdir(p) and not os.path.islink(p):
                    roots.append(p)
        except OSError:
            pass
    else:
        for base in ("/media", "/mnt", "/run/media"):
            try:
                for n in sorted(os.listdir(base)):
                    p = os.path.join(base, n)
                    if os.path.isdir(p):
                        roots.append(p)
                        try:
                            roots += [os.path.join(p, m) for m in sorted(os.listdir(p))
                                      if os.path.isdir(os.path.join(p, m))]
                        except OSError:
                            pass
            except OSError:
                continue
    return roots


def find_drive_databases(home, roots=None):
    """[(pfad_zur_database.xml, laufwerkswurzel)] aller Laufwerke außer dem des Home-Ordners."""
    home_drive = os.path.normcase(_drive_of(home)) if home else ""
    out = []
    for root in (drive_roots() if roots is None else roots):
        if sys.platform.startswith("win") and home_drive and os.path.normcase(_drive_of(root)) == home_drive:
            continue
        p = os.path.join(root, "VirtualDJ", DB_NAME)
        try:
            if os.path.isfile(p):
                out.append((p, root))
        except OSError:
            continue
    return out


def virtualdj_running():
    try:
        import psutil
    except ImportError:
        return False
    for p in psutil.process_iter(["name"]):
        try:
            n = (p.info.get("name") or "").lower()
        except Exception:  # noqa: BLE001
            continue
        if n in ("virtualdj.exe", "virtualdj", "virtualdj8.exe", "virtualdj_pro.exe"):
            return True
    return False


# --------------------------------------------------------------------------
# Werte umrechnen
# --------------------------------------------------------------------------
def bpm_from_vdj(v):
    """VirtualDJ speichert die Dauer eines Schlags in Sekunden. Ältere Daten können schon BPM sein."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f <= 0:
        return None
    bpm = 60.0 / f if f < 10 else f
    return round(bpm, 2) if 20 <= bpm <= 400 else None


def bpm_to_vdj(bpm):
    return f"{60.0 / float(bpm):.6f}"


def key_to_vdj(key):
    """VirtualDJ speichert Tonarten klassisch (Am, C#m, F) und rechnet sie selbst in Camelot um."""
    from .keydetect import CAMELOT_TO_MUSICAL, to_camelot
    if not key:
        return ""
    cam = to_camelot(key)
    return CAMELOT_TO_MUSICAL.get(cam, key) if cam else key


def _is_file_path(raw):
    return bool(raw) and "://" not in raw


# --------------------------------------------------------------------------
# Schreiben im Stil von VirtualDJ
# --------------------------------------------------------------------------
_ATTR_ESC = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;",
                           "\n": "&#10;", "\r": "&#13;", "\t": "&#9;"})
_TEXT_ESC = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&apos;", '"': "&quot;"})


def _attrs(el):
    return "".join(f' {k}="{str(v).translate(_ATTR_ESC)}"' for k, v in el.attrib.items())


def _write_el(out, el, indent, nl):
    pad = " " * indent
    kids = list(el)
    text = el.text if el.text and el.text.strip() else ""
    if not kids and not text:
        out.append(f"{pad}<{el.tag}{_attrs(el)} />{nl}")
        return
    if not kids:
        out.append(f"{pad}<{el.tag}{_attrs(el)}>{text.translate(_TEXT_ESC)}</{el.tag}>{nl}")
        return
    out.append(f"{pad}<{el.tag}{_attrs(el)}>{nl}")
    if text:
        out.append(text.translate(_TEXT_ESC))
    for k in kids:
        _write_el(out, k, indent + 1, nl)
    out.append(f"{pad}</{el.tag}>{nl}")


def serialize(root, nl="\r\n"):
    """Ganzer Baum als Text – Wurzel ohne Einrückung, Kinder je Ebene ein Leerzeichen tiefer."""
    out = [f'<?xml version="1.0" encoding="UTF-8"?>{nl}', f"<{root.tag}{_attrs(root)}>{nl}"]
    for el in root:
        _write_el(out, el, 1, nl)
    out.append(f"</{root.tag}>{nl}")
    return "".join(out)


def _atomic_write(path, text, bom=False):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".mogtmp"
    with open(tmp, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def _safe_parse(path):
    try:
        from defusedxml import DefusedXmlException
        from defusedxml.ElementTree import parse as safe_parse
    except ImportError as e:   # pragma: no cover – defusedxml ist Pflicht-Abhängigkeit
        raise VirtualDJError("defusedxml fehlt") from e
    try:
        return safe_parse(path, forbid_dtd=False, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as e:
        raise VirtualDJError(f"{path}: unzulässige Entitäten/Verweise – aus Sicherheitsgründen nicht "
                             "geöffnet.") from e
    except (ET.ParseError, OSError) as e:
        raise VirtualDJError(f"{path} konnte nicht gelesen werden: {e}") from e


def _file_style(path):
    try:
        with open(path, "rb") as f:
            head = f.read(65536)
    except OSError:
        return "\r\n", False
    return ("\r\n" if b"\r\n" in head or b"\n" not in head else "\n"), head.startswith(b"\xef\xbb\xbf")


# --------------------------------------------------------------------------
# Eine database.xml
# --------------------------------------------------------------------------
class VdjDatabase:
    def __init__(self, path, root=None, is_home=False):
        self.path = path
        self.root = root            # Laufwerkswurzel (für Pfade ohne Laufwerksbuchstaben)
        self.is_home = is_home
        self.tree = None
        self.nl, self.bom = "\r\n", False
        self.dirty = False

    def load(self):
        self.nl, self.bom = _file_style(self.path)
        self.tree = _safe_parse(self.path)
        if self.tree.getroot().tag != "VirtualDJ_Database":
            raise VirtualDJError(f"{self.path}: keine VirtualDJ-Datenbank (VirtualDJ_Database fehlt).")
        return self

    @property
    def songs(self):
        return self.tree.getroot().findall("Song")

    def resolve(self, raw):
        """Gespeicherten FilePath in einen echten Pfad umwandeln."""
        if sys.platform.startswith("win"):
            p = raw.replace("/", "\\")
            if p.startswith("\\") and not p.startswith("\\\\"):
                base = self.root or _drive_of(self.path)
                return base.rstrip("\\") + p
            return p
        if self.root and not raw.startswith("/Volumes/") and not os.path.exists(raw):
            cand = os.path.join(self.root, raw.lstrip("/"))
            if os.path.exists(cand):
                return cand
        return raw

    def to_raw(self, path, old_raw=""):
        """Pfad so speichern, wie es VirtualDJ in dieser Datenbank tut."""
        if sys.platform.startswith("win"):
            relative = old_raw.startswith("\\") and not old_raw.startswith("\\\\")
            base = (self.root or _drive_of(self.path)).rstrip("\\")
            if relative and base and path.lower().startswith(base.lower() + "\\"):
                return path[len(base):]
            return path
        if self.root and old_raw and not old_raw.startswith(self.root) and path.startswith(self.root + "/"):
            return path[len(self.root):]
        return path

    def save(self):
        _atomic_write(self.path, serialize(self.tree.getroot(), self.nl), self.bom)
        self.dirty = False


# --------------------------------------------------------------------------
# Bibliothek
# --------------------------------------------------------------------------
_ORDER = ("Tags", "Infos", "Scan", "Poi", "Comment", "CustomMix", "Link")


def _child(song, tag, create=False):
    el = song.find(tag)
    if el is None and create:
        el = ET.Element(tag)
        # an der von VirtualDJ gewohnten Stelle einfügen
        rank = _ORDER.index(tag) if tag in _ORDER else len(_ORDER)
        pos = len(song)
        for i, c in enumerate(list(song)):
            r = _ORDER.index(c.tag) if c.tag in _ORDER else len(_ORDER)
            if r > rank:
                pos = i
                break
        song.insert(pos, el)
    return el


def _set(el, name, value):
    if value in (None, ""):
        el.attrib.pop(name, None)
    else:
        el.set(name, str(value))


def _clean_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip().rstrip(".")
    return name or "Liste"


class VdjLibrary(RekordboxLibrary):
    kind = VDJ
    label = "VirtualDJ"

    def __init__(self):
        super().__init__()
        self.root = RBNode("root", "VirtualDJ", "root")
        self.home = ""
        self.dbs = []
        self.song_el = {}          # Track-ID -> (VdjDatabase, <Song>)
        self.backup_dir = ""
        self.roots_arg = None
        self._orig_files = set()   # relative Pfade der Listen beim Laden
        self._orig_dirs = set()
        self._next = 0

    # --- Laden ---------------------------------------------------------------
    @classmethod
    def load(cls, home, backup_dir="", roots=None):
        """home: Home-Ordner von VirtualDJ. roots: Laufwerkswurzeln für die Suche nach weiteren
        Datenbanken (None = automatisch, [] = keine)."""
        if not home or not os.path.isdir(home):
            raise VirtualDJError("VirtualDJ-Home-Ordner nicht gefunden. Bitte den Ordner wählen "
                                 "(Einstellungen von VirtualDJ → Zahnrad unten → öffnet den Home-Ordner).")
        lib = cls()
        lib.home = home
        lib.source = home
        lib.backup_dir = backup_dir
        lib.roots_arg = roots
        main = os.path.join(home, DB_NAME)
        if os.path.exists(main):
            lib.dbs.append(VdjDatabase(main, None, is_home=True).load())
        for p, root in find_drive_databases(home, roots):
            try:
                lib.dbs.append(VdjDatabase(p, root).load())
            except VirtualDJError as e:
                log.warning("%s", e)
        if not lib.dbs and not os.path.isdir(os.path.join(home, LISTS_DIR)):
            raise VirtualDJError(f"In „{home}“ gibt es weder eine database.xml noch „{LISTS_DIR}“.")
        lib._read_songs()
        lib._read_lists()
        lib._reindex()
        lib.changes = 0
        return lib

    def _read_songs(self):
        for db in self.dbs:
            for el in db.songs:
                raw = el.get("FilePath", "")
                if not _is_file_path(raw):
                    continue
                path = db.resolve(raw)
                tid = norm_path(path)
                if tid in self.tracks:
                    continue          # derselbe Titel in zwei Datenbanken: die erste gilt
                self.tracks[tid] = self._to_track(tid, path, el)
                self.song_el[tid] = (db, el)

    @staticmethod
    def _to_track(tid, path, el):
        tags = el.find("Tags")
        infos = el.find("Infos")
        scan = el.find("Scan")
        g = (lambda e, k: (e.get(k, "") if e is not None else ""))
        bpm = bpm_from_vdj(g(scan, "Bpm")) or bpm_from_vdj(g(tags, "Bpm"))
        key = g(scan, "Key") or g(tags, "Key")
        com = el.find("Comment")
        try:
            stars = max(0, min(5, int(float(g(tags, "Stars") or 0))))
        except ValueError:
            stars = 0
        try:
            length = int(float(g(infos, "SongLength") or 0))
        except ValueError:
            length = 0
        try:
            br = int(float(g(infos, "Bitrate") or 0))
        except ValueError:
            br = 0
        t = RBTrack(id=tid, path=path, title=g(tags, "Title"), artist=g(tags, "Author"), album=g(tags, "Album"),
                    genre=g(tags, "Genre"), label=g(tags, "Label"),
                    comment=(com.text or "") if com is not None else "", bpm=bpm, key=key, rating=stars,
                    length=length, year=g(tags, "Year"), bitrate=br)
        return t

    def lists_dir(self):
        return os.path.join(self.home, LISTS_DIR)

    def _new_id(self):
        self._next += 1
        return f"v{self._next}"

    def _read_lists(self):
        base = self.lists_dir()
        self.root = RBNode("root", "VirtualDJ", "root")
        self._orig_files, self._orig_dirs = set(), set()
        if not os.path.isdir(base):
            return

        def walk(folder, node, rel):
            try:
                names = sorted(os.listdir(folder), key=str.lower)
            except OSError:
                return
            for n in names:
                p = os.path.join(folder, n)
                r = os.path.join(rel, n) if rel else n
                if os.path.isdir(p):
                    sub = RBNode(self._new_id(), n, "folder", parent=node)
                    sub.orig = r
                    node.children.append(sub)
                    self._orig_dirs.add(r)
                    walk(p, sub, r)
                elif n.lower().endswith(".xml"):
                    pl = self._read_list(p, n[:-4], node)
                    if pl is not None:
                        pl.orig = r
                        self._orig_files.add(r)
                        node.children.append(pl)

        walk(base, self.root, "")

    def _read_list(self, path, name, parent):
        try:
            tree = _safe_parse(path)
        except VirtualDJError as e:
            log.warning("%s", e)
            return None
        r = tree.getroot()
        if r.tag != "VirtualFolder":
            return None
        n = RBNode(self._new_id(), name, "playlist", parent=parent)
        n.attrs = dict(r.attrib)
        n.extra_children = [c for c in r if c.tag != "song"]
        n.entries = []
        n.nl, n.bom = _file_style(path)
        n.dirty = False
        for s in r.findall("song"):
            p = s.get("path", "")
            if not p:
                continue
            tid = norm_path(p)
            if tid not in self.tracks:
                self.tracks[tid] = self._track_from_entry(tid, s.attrib)
            n.tracks.append(tid)
            n.entries.append(dict(s.attrib))
        return n

    @staticmethod
    def _track_from_entry(tid, a):
        try:
            length = int(float(a.get("songlength") or 0))
        except ValueError:
            length = 0
        try:
            bpm = float(a.get("bpm")) if a.get("bpm") else None
        except ValueError:
            bpm = None
        t = RBTrack(id=tid, path=a.get("path", ""), title=a.get("title", ""), artist=a.get("artist", ""),
                    bpm=bpm, key=a.get("key", ""), length=length)
        t.in_db = False
        return t

    # --- Abfragen ------------------------------------------------------------
    def in_database(self, tid):
        return tid in self.song_el

    def collection(self):
        """Titel, die VirtualDJ in einer seiner Datenbanken kennt."""
        return [t for tid, t in self.tracks.items() if tid in self.song_el]

    def database_files(self):
        return [db.path for db in self.dbs]

    # --- Listen ----------------------------------------------------------------
    def _mark(self, node):
        if node is not None and node.kind == "playlist":
            node.dirty = True
        self._touch()

    def _new_playlist(self, parent, name):
        n = RBNode(self._new_id(), name, "playlist", parent=parent)
        n.attrs = {"noDuplicates": "yes", "ordered": "yes"}
        n.extra_children, n.entries, n.orig, n.dirty = [], [], "", True
        n.nl, n.bom = "\r\n" if sys.platform.startswith("win") else "\n", False
        return n

    def create_folder(self, parent, name):
        parent = parent or self.root
        self._check_editable(parent)
        n = RBNode(self._new_id(), _clean_name(name), "folder", parent=parent)
        n.orig = ""
        parent.children.append(n)
        self._touch()
        return n

    def create_playlist(self, parent, name):
        parent = parent or self.root
        self._check_editable(parent)
        if parent.kind not in ("root", "folder"):
            parent = parent.parent or self.root
        n = self._new_playlist(parent, _clean_name(name))
        parent.children.append(n)
        self._touch()
        return n

    def rename(self, node, name):
        self._check_editable(node)
        node.name = _clean_name(name)
        self._touch()

    def delete(self, node):
        self._check_editable(node)
        node.parent.children.remove(node)
        self._touch()

    def move_node(self, node, new_parent, index=None):
        self._check_editable(node)
        new_parent = new_parent or self.root
        if new_parent.kind == "playlist":
            new_parent = new_parent.parent or self.root
        p = new_parent
        while p is not None:
            if p is node:
                raise VirtualDJError("Ein Ordner kann nicht in sich selbst verschoben werden.")
            p = p.parent
        node.parent.children.remove(node)
        new_parent.children.append(node)
        new_parent.children.sort(key=lambda n: (n.kind != "folder", n.name.lower()))
        node.parent = new_parent
        self._touch()

    def _entry_for(self, tid):
        t = self.tracks[tid]
        a = {"path": t.path}
        size = 0
        try:
            size = os.path.getsize(t.path)
        except OSError:
            pass
        if size:
            a["size"] = str(size)
        if t.length:
            a["songlength"] = f"{float(t.length):.1f}"
        if t.bpm:
            a["bpm"] = f"{float(t.bpm):.3f}".rstrip("0").rstrip(".")
        if t.key:
            a["key"] = key_to_vdj(t.key)
        if t.artist:
            a["artist"] = t.artist
        if t.title:
            a["title"] = t.title
        return a

    def add_to_playlist(self, node, track_ids):
        self._check_editable(node)
        added = 0
        for tid in track_ids:
            if tid in self.tracks and tid not in node.tracks:
                node.tracks.append(tid)
                node.entries.append(self._entry_for(tid))
                added += 1
        if added:
            self._mark(node)
        return added

    def remove_from_playlist(self, node, track_ids):
        ids = set(track_ids)
        keep = [(t, e) for t, e in zip(node.tracks, node.entries) if t not in ids]
        if len(keep) != len(node.tracks):
            node.tracks = [t for t, _e in keep]
            node.entries = [e for _t, e in keep]
            self._mark(node)

    def move_in_playlist(self, node, track_id, new_index):
        i = node.tracks.index(track_id)
        t, e = node.tracks.pop(i), node.entries.pop(i)
        j = max(0, min(new_index, len(node.tracks)))
        node.tracks.insert(j, t)
        node.entries.insert(j, e)
        self._mark(node)

    # --- Titel ------------------------------------------------------------------
    def ensure_track(self, mog_track):
        """Für Listen reicht der Pfad – VirtualDJ nimmt neue Titel selbst in seine Datenbank auf."""
        t = self.track_for_path(mog_track.path)
        if t is not None:
            return t
        tid = norm_path(mog_track.path)
        t = RBTrack(id=tid, path=mog_track.path, title=mog_track.display_title, artist=mog_track.artist,
                    album=mog_track.album, genre=mog_track.genre, label=mog_track.label,
                    comment=mog_track.comment, bpm=mog_track.bpm, key=mog_track.key,
                    length=int(mog_track.duration or 0), year=mog_track.year or "",
                    bitrate=round((mog_track.bitrate or 0) / 1000))
        t.in_db = False
        self.tracks[tid] = t
        self._path_index[norm_path(t.path)] = tid
        return t

    def key_name(self, musical, camelot):
        return musical or key_to_vdj(camelot)

    def update_track(self, track_id, **values):
        t = self.tracks[track_id]
        for k, v in values.items():
            if k in RBTrack.EDITABLE:
                setattr(t, k, v)
        ref = self.song_el.get(track_id)
        if ref is not None:
            db, song = ref
            tags = _child(song, "Tags", create=True)
            names = {"title": "Title", "artist": "Author", "album": "Album", "genre": "Genre",
                     "label": "Label", "year": "Year"}
            for k, attr in names.items():
                if k in values:
                    _set(tags, attr, values[k])
            if "rating" in values:
                _set(tags, "Stars", int(values["rating"] or 0) or "")
            if "bpm" in values:
                v = bpm_to_vdj(values["bpm"]) if values["bpm"] else ""
                _set(tags, "Bpm", v)
                scan = song.find("Scan")
                if scan is not None and v:
                    scan.set("Bpm", v)     # die Decks benutzen den Scan-Wert
            if "key" in values:
                v = key_to_vdj(values["key"])
                _set(tags, "Key", v)
                scan = song.find("Scan")
                if scan is not None and v:
                    scan.set("Key", v)
            if "comment" in values:
                c = song.find("Comment")
                if values["comment"]:
                    _child(song, "Comment", create=True).text = values["comment"]
                elif c is not None:
                    song.remove(c)
            db.dirty = True
        # zwischengespeicherte Angaben in den Listen mitziehen
        for n in self.root.walk():
            if n.kind != "playlist":
                continue
            for tid, e in zip(n.tracks, n.entries):
                if tid != track_id:
                    continue
                for k, attr in (("artist", "artist"), ("title", "title")):
                    if k in values and (attr in e or values[k]):
                        _set_dict(e, attr, values[k])
                if "bpm" in values and ("bpm" in e or values["bpm"]):
                    _set_dict(e, "bpm", f"{float(values['bpm']):.3f}".rstrip("0").rstrip(".")
                              if values["bpm"] else "")
                if "key" in values and ("key" in e or values["key"]):
                    _set_dict(e, "key", key_to_vdj(values["key"]))
                n.dirty = True
        self._touch()

    def update_path(self, old_path, new_path):
        t = self.track_for_path(old_path)
        if t is None:
            return False
        ref = self.song_el.get(t.id)
        if ref is not None:
            db, song = ref
            song.set("FilePath", db.to_raw(new_path, song.get("FilePath", "")))
            db.dirty = True
        for n in self.root.walk():
            if n.kind == "playlist" and t.id in n.tracks:
                for tid, e in zip(n.tracks, n.entries):
                    if tid == t.id:
                        e["path"] = new_path
                n.dirty = True
        self._path_index.pop(norm_path(t.path), None)
        t.path = new_path
        self._path_index[norm_path(new_path)] = t.id
        self._touch()
        return True

    def remove_track(self, track_id, from_collection=True):
        for n in self.root.walk():
            if n.kind == "playlist" and track_id in n.tracks:
                self.remove_from_playlist(n, [track_id])
        if from_collection:
            ref = self.song_el.pop(track_id, None)
            if ref is not None:
                db, song = ref
                db.tree.getroot().remove(song)
                db.dirty = True
            t = self.tracks.pop(track_id, None)
            if t is not None:
                self._path_index.pop(norm_path(t.path), None)
        self._touch()

    def missing_tracks(self):
        """Titel der Datenbanken, deren Datei fehlt – nur auf Laufwerken, die gerade angeschlossen sind."""
        out = []
        for tid, (db, _song) in self.song_el.items():
            t = self.tracks.get(tid)
            if t is None or not t.path:
                continue
            if sys.platform.startswith("win"):
                drive = _drive_of(t.path) if not t.path.startswith("\\\\") else ""
                if not drive or not os.path.exists(drive):
                    continue
            elif db.root and not os.path.isdir(db.root):
                continue
            if not os.path.exists(t.path):
                out.append(t)
        return out

    # --- Speichern -----------------------------------------------------------------
    def _list_plan(self):
        """[(node, relativer_pfad)] aller Listen und [rel] aller Ordner nach dem aktuellen Stand."""
        lists, dirs = [], []

        def walk(node, rel):
            used = set()
            for c in node.children:
                base = _clean_name(c.name)
                name, i = base, 2
                while name.lower() in used:
                    name, i = f"{base} ({i})", i + 1
                used.add(name.lower())
                if c.kind == "folder":
                    r = os.path.join(rel, name) if rel else name
                    dirs.append(r)
                    walk(c, r)
                elif c.kind == "playlist":
                    lists.append((c, os.path.join(rel, name + ".xml") if rel else name + ".xml"))

        walk(self.root, "")
        return lists, dirs

    def _list_xml(self, node):
        r = ET.Element("VirtualFolder", dict(getattr(node, "attrs", {}) or {}))
        ordered = (r.get("ordered", "") or "").lower() == "yes"
        for i, (tid, e) in enumerate(zip(node.tracks, node.entries)):
            a = dict(e)
            t = self.tracks.get(tid)
            if t is not None and t.path:
                a["path"] = t.path
            if ordered:
                a["idx"] = str(i)
            else:
                a.pop("idx", None)
            ET.SubElement(r, "song", a)
        for c in getattr(node, "extra_children", []):
            r.append(c)
        return serialize(r, getattr(node, "nl", "\r\n"))

    def _backup(self, dbs, lists_changed):
        if not self.backup_dir:
            return ""
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        target = os.path.join(self.backup_dir, f"virtualdj-{stamp}")
        n = 2
        while os.path.exists(target):          # zweimal in derselben Sekunde gespeichert
            target = os.path.join(self.backup_dir, f"virtualdj-{stamp}-{n}")
            n += 1
        os.makedirs(target)
        with open(os.path.join(target, "INHALT.txt"), "w", encoding="utf-8") as info:
            info.write("Sicherung von MOG vor dem Speichern in VirtualDJ\n\n")
            for i, db in enumerate(dbs, 1):
                name = f"database-{i}.xml"
                shutil.copy2(db.path, os.path.join(target, name))
                info.write(f"{name}  ←  {db.path}\n")
            if lists_changed and os.path.isdir(self.lists_dir()):
                shutil.copytree(self.lists_dir(), os.path.join(target, LISTS_DIR))
                info.write(f"{LISTS_DIR}  ←  {self.lists_dir()}\n")
        olds = sorted(d for d in os.listdir(self.backup_dir) if d.startswith("virtualdj-"))
        for d in olds[:-10]:
            shutil.rmtree(os.path.join(self.backup_dir, d), ignore_errors=True)
        return target

    def save(self, path=None):
        if virtualdj_running():
            raise VirtualDJError("VirtualDJ läuft gerade. Bitte VirtualDJ beenden und erneut speichern – "
                                 "VirtualDJ würde die Änderungen sonst beim Beenden überschreiben. "
                                 "Die Änderungen bleiben so lange vorgemerkt.")
        lists, dirs = self._list_plan()
        new_files = {rel for _n, rel in lists}
        lists_changed = any(getattr(n, "dirty", False) or rel != getattr(n, "orig", "") for n, rel in lists) \
            or bool(self._orig_files - new_files) or bool(set(dirs) ^ self._orig_dirs)
        dbs = [db for db in self.dbs if db.dirty]
        target = self._backup(dbs, lists_changed)
        for db in dbs:
            db.save()
        if lists_changed:
            base = self.lists_dir()
            os.makedirs(base, exist_ok=True)
            for d in dirs:
                os.makedirs(os.path.join(base, d), exist_ok=True)
            for n, rel in lists:
                if getattr(n, "dirty", False) or rel != getattr(n, "orig", ""):
                    _atomic_write(os.path.join(base, rel), self._list_xml(n), getattr(n, "bom", False))
            for rel in self._orig_files - new_files:
                try:
                    os.remove(os.path.join(base, rel))
                except OSError as e:
                    log.warning("Liste nicht entfernt: %s (%s)", rel, e)
            # nicht mehr benutzte Ordner entfernen, wenn leer (tiefste zuerst)
            for rel in sorted(self._orig_dirs - set(dirs), key=lambda r: -r.count(os.sep)):
                try:
                    os.rmdir(os.path.join(base, rel))
                except OSError:
                    pass
            for n, rel in lists:
                n.orig, n.dirty = rel, False
            self._orig_files, self._orig_dirs = new_files, set(dirs)
        self.changes = 0
        log.info("VirtualDJ gespeichert (%d Datenbank(en), Listen %s, Sicherung: %s)", len(dbs),
                 "geändert" if lists_changed else "unverändert", target or "keine")
        return target

    def discard(self):
        return VdjLibrary.load(self.home, self.backup_dir, self.roots_arg)


def _set_dict(d, k, v):
    if v in (None, ""):
        d.pop(k, None)
    else:
        d[k] = str(v)

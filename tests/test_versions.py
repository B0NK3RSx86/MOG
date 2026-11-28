"""Tests: andere Versionen in Duplikatgruppen erkennen (1.2.0)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mog.core import duplicates as D  # noqa: E402
from mog.core.track import Track  # noqa: E402

_n = [0]


def T(title, dur, artist="DJ Test", fmt="MP3", br=320000, size=None):
    _n[0] += 1
    return Track(id=_n[0], artist=artist, title=title, duration=dur, fmt=fmt, bitrate=br,
                 size=size or int(dur * br / 8), path=f"/m/{_n[0]}.mp3")


# 1) Fingerabdruck-Gruppe: Original, gleiche Datei als FLAC, Extended Mix, Radio Edit, Remix
a = T("Song", 360)
b = T("Song (Original Mix)", 361, fmt="FLAC", br=900000)
c = T("Song (Extended Mix)", 452)
d = T("Song - Radio Edit", 205)
e = T("Song [XY Remix]", 362)
g = D.classify_versions(D.DuplicateGroup("fingerprint", [a, b, c, d, e]))
assert set(t.id for t in g.real_tracks) == {a.id, b.id}, g.other_versions
assert "Extended Mix" in g.other_versions[c.id] and "Länge +1:31" in g.other_versions[c.id], g.other_versions
assert "Radio Edit" in g.other_versions[d.id] and "Länge −2:36" in g.other_versions[d.id]
assert g.other_versions[e.id] == "XY Remix"            # gleiche Länge, aber Remix
print("Fingerabdruck-Gruppe OK:", g.other_versions)

# 2) Nur Laufzeit unterschiedlich (keine Angabe im Titel)
x1, x2, x3 = T("Track", 300), T("Track", 301), T("Track", 420)
g = D.classify_versions(D.DuplicateGroup("fingerprint", [x1, x2, x3]))
assert list(g.other_versions) == [x3.id] and g.other_versions[x3.id].startswith("Länge +2:00"), g.other_versions
# Schwelle: 10 s bzw. 5 % – 12 s bei 6 min (3,3 %) zählt noch als gleich, 40 s nicht
y1, y2, y3 = T("Y", 360), T("Y", 372), T("Y", 400)
g = D.classify_versions(D.DuplicateGroup("tags", [y1, y2, y3]))
assert list(g.other_versions) == [y3.id], g.other_versions
g = D.classify_versions(D.DuplicateGroup("tags", [y1, y2, y3]), abs_s=45, pct=5)
assert not g.other_versions
print("Laufzeit-Schwelle OK")

# 3) Mehrheit entscheidet, was „echt“ ist: zwei Remixe + ein Original → Remixe sind die Duplikate
r1, r2, o = T("Song (XY Remix)", 400), T("Song - XY Remix", 401, fmt="FLAC", br=900000), T("Song", 300)
g = D.classify_versions(D.DuplicateGroup("fingerprint", [r1, r2, o]))
assert list(g.other_versions) == [o.id] and g.ref_version == "XY Remix", (g.other_versions, g.ref_version)
print("Mehrheit OK:", g.other_versions)

# 4) Byte-identische Dateien bleiben immer Duplikate (auch mit falschem Tag)
i1, i2 = T("Song", 300), T("Song (Extended Mix)", 300)
g = D.classify_versions(D.DuplicateGroup("identisch", [i1, i2]), identical_of={i1.id: 0, i2.id: 0})
assert not g.other_versions, g.other_versions
print("Identische Dateien OK")

# 5) Ganze Suche über Tags mit „Mix-Angaben ignorieren“
tracks = [T("Song (Extended Mix)", 452), T("Song (Extended Mix)", 452, fmt="WAV", br=1411000),
          T("Song (Radio Edit)", 205), T("Song", 360)]
gs = D.run_search(tracks, use_tags=True, use_identical=False, ignore_mix=True, duration_tol=400)
assert len(gs) == 1 and len(gs[0].real_tracks) == 2 and gs[0].ref_version == "Extended Mix", \
    [(gg.ref_version, gg.other_versions) for gg in gs]
print("Suche mit Mix-Angaben ignorieren OK:", gs[0].other_versions)
gs = D.run_search(tracks, use_tags=True, use_identical=False, ignore_mix=False)
assert len(gs) == 1 and not gs[0].other_versions       # nur die beiden Extended Mixe
print("Versions-Tests OK")

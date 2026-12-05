# MusicOrganizer (MOG)

Musikarchiv-Verwaltung für DJs – für **Windows 10/11 x64** und **macOS Sequoia** (Apple Silicon & Intel).

![MOG Logo](mog/resources/mog_icon_256.png)

## Funktionen (Version 1.5)

Alle Änderungen je Version: siehe [CHANGELOG.md](CHANGELOG.md).

| Bereich | Was MOG kann |
|---|---|
| **Einlesen** | Ganzen Datenträger (z. B. externe SSD), einzelne Ordner oder einzelne Dateien – auch per Drag & Drop. Unveränderte Dateien werden beim erneuten Einlesen übersprungen, abgesteckte Laufwerke werden als „nicht erreichbar“ markiert statt gelöscht. macOS-Hilfsdateien (`._*`) und Systemordner werden ignoriert. |
| **Formate** | MP3, FLAC, WAV, AIFF, M4A (AAC/ALAC), OGG, Opus, WMA, APE, WavPack, Musepack, DSD (DSF/DFF), TTA, MP2, Speex |
| **Liste** | Spalten Artist, Titel, BPM, Tonart (Camelot), Länge, Qualität (kbps, farbig: grün = verlustfrei, gelb = mittel, rot = < 160 kbps), Format-Badge. Alle Spalten auf-/absteigend sortierbar. Weitere Spalten (rekordbox, Album, Genre, Jahr, Label, Samplerate, Größe, Erstellt, Pfad) per Rechtsklick auf den Spaltenkopf einblendbar. |
| **Seitenleiste** | Alle Titel, Quellen (Laufwerke/Ordner), intelligente Ansichten: Verlustfrei, Niedrige Qualität, Ohne BPM, Fehlende Tags, Nicht erreichbar |
| **Duplikate** | Drei kombinierbare Methoden: gleiche Tags (Artist + Titel + Länge ±Toleranz), byte-identische Dateien, Audio-Fingerabdruck (Chromaprint – findet auch falsch getaggte Kopien, andere Formate und Kopien mit gekürztem Anfang; parallel berechnet und auf Wunsch im Hintergrund vorberechnet, Vergleich über einen Index auch bei Hunderttausenden Titeln schnell). Liste mit Artist, Titel, Länge, kbps, Erstellungsdatum, Format, rekordbox und Ordner. „Automatisch markieren“ nach wählbarer Regel (beste Qualität, älteste/neueste Datei, in rekordbox bevorzugen, bevorzugter Ordner). „Kein Duplikat“ blendet Gruppen dauerhaft aus. Andere Versionen (Remix, Extended, Radio Edit, Mashup … im Titel oder deutlich andere Länge) werden erkannt, in der Spalte „Version“ mit ≠ gekennzeichnet, nie automatisch zum Löschen markiert und lassen sich ausblenden. Titel direkt im Dialog anhören, pausieren und stoppen (Leertaste). Löschen von der SSD (Papierkorb oder endgültig) oder erst in einen Prüfordner verschieben. |
| **Tags** | Editor für einen oder viele Titel (Stapelbearbeitung), Cover laden/entfernen, „Aus Dateiname“, Artist ↔ Titel tauschen |
| **Online-Tags** | MusicBrainz, Discogs (ideal für Label/Genre/Stil), Spotify, AcoustID (Erkennung am Klang). Auswählbar, welche Felder übernommen werden; Cover-Übernahme. |
| **Analyse** | Lokale BPM-Analyse mit rekordbox-ähnlichen Bereichen (z. B. 78–155, 88–175) und Tonart-Erkennung – Anzeige wahlweise Camelot (8A), klassisch (Am) oder beides; Sortierung nach Camelot-Rad |
| **Lautstärke** | Lautheit messen nach EBU R128 (LUFS, True Peak; Spalte „Lautheit“) und alle Titel auf einen gemeinsamen Pegel bringen – Ziel automatisch („optimal für die Auswahl“) oder fest (z. B. −9, −14 LUFS), Peak-Grenze gegen Übersteuern, Vorschau je Titel. MP3 verlustfrei in 1,5-dB-Schritten (Prinzip mp3gain), WAV/AIFF direkt in der Datei, FLAC/ALAC verlustfrei neu kodiert, Opus über den Kopf; AAC/OGG/WMA nur auf Wunsch per Neukodierung. Alternativ nur ReplayGain-Tags. Tags, Cover, Cue-Punkte und Erstellungsdatum bleiben erhalten; verlustfreie Änderungen lassen sich zurücknehmen. |
| **rekordbox** | Zwei Varianten, umschaltbar: **XML** (offiziell, sicher – rekordbox liest die Datei als „rekordbox xml“ ein) oder **Datenbank** (direkt in rekordbox' `master.db`, inoffiziell; rekordbox muss beim Speichern geschlossen sein, vor jedem Speichern wird eine Sicherung angelegt). Playlists und Ordner anlegen, umbenennen, verschieben, löschen, Titel per Rechtsklick aus MOG hinzufügen, Reihenfolge ändern, Titel-Infos (Artist, Titel, BPM, Tonart, Bewertung, Kommentar …) bearbeiten. Umbenennen/Verschieben in MOG zieht die Pfade in rekordbox mit, beim Löschen warnt MOG vor Titeln, die in rekordbox-Playlists stecken. Titelliste mit Bitrate (kbps); markierte Titel per Knopf, Rechtsklick oder Ziehen in eine andere Playlist verschieben (mit Strg: kopieren). **BPM und Tonart direkt analysieren** (Knopf „Analysieren“): MOG ermittelt die Werte selbst und trägt sie in die Sammlung ein – die Analyse in rekordbox ist dafür nicht mehr nötig (Beatgrid, Wellenform und Phrasen erzeugt rekordbox weiterhin). |
| **VirtualDJ** | Datenbanken (`database.xml` im Home-Ordner und auf jedem Laufwerk) und Listen („My Lists“) von VirtualDJ 2024–2026 bearbeiten – gleiches Fenster wie bei rekordbox: Listen und Ordner anlegen, umbenennen, verschieben, löschen, Titel aus MOG hinzufügen, verschieben/kopieren (auch per Ziehen), Titel-Infos bearbeiten, BPM und Tonart analysieren, Einträge fehlender Dateien bereinigen. Umbenennen/Verschieben in MOG zieht die Pfade mit. Cue-Punkte, Beatgrid und alles Unbekannte bleiben unverändert; gespeichert wird nur bei geschlossenem VirtualDJ und nach automatischer Sicherung. |
| **Konvertieren** | ffmpeg ist eingebaut: MP3 320/V0/256/192, AAC, ALAC, FLAC, WAV/AIFF 16/24 Bit, Ogg, Opus. Tags & Cover werden übernommen, parallele Verarbeitung. |
| **Große Archive** | Schnell auch bei 350.000+ Titeln: Bibliothek lädt im Hintergrund, Sortieren und Suchen in Sekundenbruchteilen. „Bibliothek → Bibliothek leeren“ setzt alles zurück (Dateien bleiben unberührt). |
| **Ungespeicherte Änderungen** | Tag-, Online- und BPM-Änderungen werden vorgemerkt (orange), mit „Speichern“ (Strg+S) oder beim Beenden nach Rückfrage in die Dateien geschrieben – oder verworfen. |
| **Dateinamen** | Umbenennen (F2) einzeln oder per Muster aus den Tags, mit Vorschau und Prüfung |
| **Aktionen** | Massenbearbeitung wie in Mp3tag (Strg+Umschalt+E): Ersetzen (auch mit regulären Ausdrücken), Entfernen (Text, Zeichen, Klammerinhalte, doppelte Leerzeichen …), Groß-/Kleinschreibung mit Ausnahmen (DJ, feat., VIP …), Text einfügen, Felder formatieren/kopieren/zerlegen/leeren, „feat.“ in den Artist verschieben, automatisch nummerieren. Konverter: Dateiname → Tag, Tag → Dateiname, Tag → Tag, Textliste → Tag, Ordnerstruktur aus Tags. Mehrere Aktionen als Gruppe speichern, exportieren und mit einem Klick wiederholen; Live-Vorschau mit Konfliktprüfung; letzte Ausführung rückgängig machbar. |
| **Cover-Download** | Cover für viele Titel auf einmal suchen (Cover Art Archive, iTunes, Deezer, Discogs, Spotify): sichere Treffer automatisch, unsichere zur Prüfung mit Vorschau; ein Album wird nur einmal gesucht; Bilder auf Wunsch verkleinert; optional `cover.jpg` im Ordner. Nach dem Einlesen fragt MOG auf Wunsch gleich nach. Alles wird vorgemerkt und erst mit „Speichern“ geschrieben. |
| **Ordner umbenennen** | Ganze Ordner (mit Cover-Bildern und allen anderen Dateien) einzeln oder nach Tag-Muster umbenennen, z. B. `%albumartist% - %album% (%year%)`, dazu Ersetzen und Schreibweise; Vorschau mit Konfliktprüfung, rekordbox/VirtualDJ werden angepasst, rückgängig machbar (Umschalt+F2). |
| **Spalten** | Breite und Reihenfolge frei veränderbar (Drag & Drop oder Rechtsklick auf den Spaltenkopf) |
| **Darstellung** | Dunkel, Hell oder „Wie System“ (Extras → Darstellung) |
| **Updates** | Sucht automatisch nach neuen Versionen (beim Start und alle 6 Stunden, täglich oder wöchentlich – Extras → Einstellungen). Neue Versionen erscheinen als Hinweis „Update“ neben der Versionsnummer und als Systembenachrichtigung; Installation mit einem Klick. Manuell: Extras → Nach Updates suchen |
| **Player** | Integriert (Qt Multimedia/FFmpeg), spielt alle Formate. Farbige Wellenform (Bass/Mitten/Höhen) zum Spulen per Klick, wird zwischengespeichert. Leertaste = Play/Pause, Enter = Abspielen, Alt+←/→ = 10 s spulen. Ausgabegerät, Testton und Wiedergabe-Technik unter Extras → Einstellungen → Audio. |

**Tastenkürzel:** Strg/⌘+F Suche · Strg/⌘+E Tags · F2 Umbenennen · Strg/⌘+S Speichern · Strg/⌘+K Online-Tags · Strg/⌘+D Duplikate · Strg/⌘+R rekordbox · Strg/⌘+J VirtualDJ · Strg/⌘+Umschalt+E Aktionen · Umschalt+F2 Ordner umbenennen · Strg/⌘+O Ordner · Entf Löschen · Strg/⌘+Q Beenden

## Starten aus dem Quellcode

Voraussetzung: [Python 3.12](https://www.python.org/downloads/) (unter Windows bei der Installation „Add to PATH“ anhaken).

```bash
cd MusicOrganizer
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS:    source .venv/bin/activate
pip install -r requirements.txt
python -m mog
```

## Fertige Programme bauen

### Variante A – automatisch über GitHub (empfohlen)
1. Projekt in ein GitHub-Repository hochladen.
2. Unter **Actions → Build MusicOrganizer → Run workflow** starten – oder ein Tag `v0.1.0` pushen.
3. Nach ca. 10 Minuten liegen unter dem Lauf die Downloads bereit:
   - `MusicOrganizer-<Version>-Windows-x64-Setup.exe` (Installer) + portable ZIP
   - `MusicOrganizer-<Version>-macOS-arm64.dmg` (Macs mit Apple-Chip M1–M4; wird vom eigenen Ablauf `build-macos-arm64.yml` kurz nach den anderen Downloads angehängt)
   - `MusicOrganizer-<Version>-macOS-x86_64.dmg` (Intel; läuft per Rosetta auch auf Apple-Chip-Macs)

Bei einem Tag `v…` wird automatisch ein GitHub-Release mit allen Dateien erstellt.

### Variante B – lokal
- **Windows:** `packaging\build_windows.bat` (optional vorher [Inno Setup 6](https://jrsoftware.org/isinfo.php) installieren, dann entsteht auch ein Installer)
- **macOS:** `bash packaging/build_macos.sh` → `dist/MusicOrganizer.app` und eine `.dmg`

### Erster Start
- **Windows:** SmartScreen meldet evtl. „Unbekannter Herausgeber“ → *Weitere Informationen → Trotzdem ausführen*.
- **macOS Sequoia:** Die App ist nicht notariell beglaubigt. Beim ersten Öffnen blockiert macOS → *Systemeinstellungen → Datenschutz & Sicherheit → „Dennoch öffnen“*. macOS fragt außerdem einmalig nach Zugriff auf externe Laufwerke – bitte erlauben.

## Online-Datenbanken einrichten (Einstellungen → Online-Datenbanken)

| Dienst | Was nötig ist | Hinweis |
|---|---|---|
| MusicBrainz | nichts (Kontaktangabe empfohlen) | max. 1 Anfrage/Sekunde |
| Discogs | kostenloser persönlicher Token (discogs.com → Einstellungen → Entwickler) | beste Quelle für Label, Genre, Stil |
| Spotify | eigene App unter developer.spotify.com → Client-ID + Secret | Seit Feb. 2026 braucht der App-Inhaber Spotify Premium. BPM/Audio-Features gibt es für neue Apps seit Nov. 2024 nicht mehr, Album-Labels wurden entfernt – daher analysiert MOG BPM lokal. |
| AcoustID | kostenloser API-Key (acoustid.org/new-application) | erkennt Titel ohne Tags am Klang |

## Projektstruktur

```
mog/
  app.py               Start, Theme, Übersetzungen
  core/                ohne Oberfläche, separat testbar
    scanner.py         Einlesen (Laufwerk/Ordner/Dateien), Änderungserkennung
    tags.py            Tags lesen/schreiben für alle Formate (mutagen)
    library.py         Bibliothek (SQLite)
    duplicates.py      Duplikaterkennung (Tags, Hash, Fingerabdruck)
    encoder.py         ffmpeg-Konvertierung
    bpm.py             BPM-Analyse
    keydetect.py       Tonart-Erkennung, Camelot
    loudness.py        Lautheit messen (EBU R128) und angleichen (MP3 verlustfrei, WAV/AIFF, FLAC …)
    waveform.py        Wellenform berechnen und zwischenspeichern
    rekordbox.py       rekordbox-XML und -Datenbank (master.db)
    virtualdj.py       VirtualDJ-Datenbanken (database.xml) und Listen (My Lists)
    analysis.py        BPM + Tonart für viele Dateien parallel (für rekordbox/VirtualDJ)
    actions.py         Massenbearbeitung: Aktionen und Konverter (wie Mp3tag)
    covers.py          Cover-Download für viele Titel (Suche, Bewertung, Verkleinern)
    folders.py         Ordner umbenennen (Muster, Prüfung, Umbenennen)
    fingerprint.py     Chromaprint/fpcalc
    fileops.py         Löschen (Papierkorb/endgültig), im Finder/Explorer zeigen
  online/providers.py  MusicBrainz, Discogs, Spotify, AcoustID
  ui/                  Oberfläche (PySide6)
  resources/           Logo, Icons
packaging/             PyInstaller-Spec, Build-Skripte, Installer
tools/                 Logo-/Icon-Generator, fpcalc-Download
tests/                 Testdateien-Generator, Kern- und Oberflächentests
```

Bei Problemen (z. B. kein Ton) hilft das Diagnose-Protokoll `mog.log` (Extras → Diagnose-Protokoll zeigen). Die Bibliothek liegt unter `%APPDATA%\MOG\MusicOrganizer\library.sqlite` (Windows) bzw. `~/Library/Application Support/MOG/MusicOrganizer/` (macOS).

## Tests

```bash
python tests/make_samples.py /tmp/mog_samples      # erzeugt Testdateien in 9 Formaten inkl. Duplikaten
python tests/test_core.py /tmp/mog_samples         # Tags, Cover, Konvertierung, Löschen
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_smoke.py /tmp/mog_samples /tmp/shots
python tests/test_rekordbox.py /tmp/mog_samples [rekordbox.xml] [master.db-Ordner]
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v030.py /tmp/mog_samples /tmp/shots3 [master.db-Ordner]
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v110.py /tmp/mog_samples /tmp/shots4 [master.db-Ordner]
python tests/test_versions.py
python tests/test_security.py
python tests/test_v131.py /tmp/mog_samples <fpcalc>
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v130.py <testdateien> <fpcalc> /tmp/shots6
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v120.py /tmp/mog_samples /tmp/shots5
python tests/test_v140.py /tmp/mog_samples [master.db-Ordner]
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v140.py /tmp/mog_samples /tmp/shots7
QT_QPA_PLATFORM=offscreen python tests/test_v150.py /tmp/mog_samples
QT_QPA_PLATFORM=offscreen MOG_NO_AUDIO=1 python tests/ui_v150.py /tmp/mog_samples /tmp/shots8
```

Unter Linux ohne laufenden PipeWire-Dienst stürzt Qts Audio-Gerätesuche ab – dann `QT_AUDIO_BACKEND=pulseaudio` setzen.

Das fertig gebaute Programm hat einen Prüfmodus: `MOG_SELFTEST=selftest.txt MusicOrganizer` lädt alle Zusatzmodule und schreibt das Ergebnis in die Datei (läuft auch beim GitHub-Build).

## Lizenzen von Drittkomponenten
- Qt / PySide6 – LGPL v3
- FFmpeg (über imageio-ffmpeg) – GPL/LGPL; bei Weitergabe der fertigen App die FFmpeg-Lizenz beilegen
- Chromaprint / fpcalc – LGPL 2.1
- mutagen – GPL v2+
- pyrekordbox – MIT; SQLCipher (sqlcipher3) – BSD
- regex – Apache 2.0; psutil – BSD
- Logo-Schrift Sora – SIL Open Font License (nur zur Logo-Erzeugung, `tools/fonts/`)

## Ideen für die nächsten Schritte
- Cue-Punkte aus rekordbox im Player anzeigen
- Passende Titel nach Camelot-Rad und BPM vorschlagen

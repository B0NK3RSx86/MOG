# Änderungen

## 1.5.0
- **Cover-Download für viele Titel auf einmal** (neuer Knopf „Cover“, Rechtsklick → „Cover-Download …“):
  - Sucht Cover bei **Cover Art Archive (MusicBrainz)**, **iTunes**, **Deezer** (alle ohne Zugangsdaten), **Discogs** und **Spotify** (mit den Zugangsdaten aus den Einstellungen) – Quellen einzeln wählbar.
  - Jeder Treffer wird bewertet (Artist, Titel, Album, Länge). **Sichere Treffer werden automatisch übernommen**, unsichere zur Prüfung vorgelegt. „Anderes Cover …“ zeigt weitere Treffer als Vorschaubilder, „Eigenes Bild …“ nimmt eine Datei.
  - Titel desselben Albums im selben Ordner werden nur einmal gesucht und bekommen dasselbe Cover.
  - Wahlweise nur Titel ohne Cover oder alle. Große Bilder werden auf eine Höchstgröße verkleinert (Standard 1000 px), zu kleine (< 300 px) verworfen.
  - Optional zusätzlich `cover.jpg` in den Ordner legen.
  - Die Cover werden **vorgemerkt** wie jede Tag-Änderung – „Speichern“ schreibt sie in die Dateien, „Verwerfen“ nimmt sie zurück.
  - **Nach dem Einlesen** fragt MOG, ob für neu aufgenommene Titel ohne Cover gleich gesucht werden soll (abschaltbar mit „Nicht mehr fragen“).
- **Ordner umbenennen** (Rechtsklick → „Ordner umbenennen …“, Umschalt+F2):
  - Der ganze Ordner bekommt einen neuen Namen – Cover-Bilder, .cue, .nfo und alle anderen Dateien bleiben darin.
  - Einzeln oder viele auf einmal: Tabelle alt → neu, Namen direkt eintippen oder per **Muster aus Tags** bilden (z. B. `%albumartist% - %album% (%year%)`; fehlt der Album-Artist bei gemischten Artists, wird „Various Artists“ genommen). Dazu Ersetzen, Groß-/Kleinschreibung, Klammerinhalte oder doppelte Leerzeichen entfernen – auf alle oder nur die markierten Zeilen.
  - Wahlweise auch die Ordner eine oder zwei Ebenen höher (z. B. Artist-Ordner). Eingelesene Quellen selbst werden nicht angeboten.
  - Prüft vor dem Umbenennen auf doppelte oder schon vorhandene Namen, ungültige Zeichen und uneinheitliche Tag-Werte.
  - Bibliothek, Ansicht, rekordbox- und VirtualDJ-Pfade werden angepasst; Quellen innerhalb des Ordners werden mit umbenannt. Reine Änderungen der Groß-/Kleinschreibung funktionieren auch unter Windows und macOS.
  - **Rückgängig** über „Letzte Ausführung rückgängig“ in der Massenbearbeitung.
- Der Selbsttest beim Build prüft zusätzlich das Verkleinern von Bildern und das Umbenennen von Ordnern.

## 1.4.0
- **Massenbearbeitung wie in Mp3tag** (neuer Knopf „Aktionen“, Rechtsklick → „Massenbearbeitung“, Strg+Umschalt+E):
  - **Aktionen:** Ersetzen (wahlweise mit Groß-/Kleinschreibung oder nur ganze Wörter), Ersetzen mit regulären Ausdrücken (Rückverweise `$1`), Entfernen (Text, erste/letzte Zeichen, Klammerinhalte, einzelne Zeichen, alles ab/bis Text, doppelte Leerzeichen), Groß-/Kleinschreibung (Wortanfänge groß mit Ausnahmeliste wie DJ, feat., VIP, MC …, Satzanfang, GROSS, klein), Text einfügen, Feld formatieren, Feld zerlegen, Feld leeren, „feat. …“ aus dem Titel in den Artist verschieben, automatisch nummerieren (mit führenden Nullen, je Ordner neu, mit Gesamtzahl).
  - **Konverter:** Dateiname → Tag (z. B. `%track% - %artist% - %title%`, `%_dummy%` überspringt Teile), Tag → Dateiname, Tag → Tag, Textliste/Zwischenablage → Tags (zeilenweise), Ordnerstruktur aus Tags (Dateien z. B. nach `Genre/Artist` verschieben).
  - Jede Aktion wirkt auf ein Feld, den Dateinamen oder alle Text-Tags auf einmal.
  - **Aktionsgruppen:** mehrere Aktionen hintereinander, einzeln an-/abschaltbar, per Ziehen sortierbar, als Gruppe speichern, exportieren/importieren und mit einem Klick wiederholen. Vier fertige Gruppen sind dabei.
  - **Live-Vorschau** aller markierten Titel: geänderte Werte hervorgehoben, alter Wert im Tooltip, Probleme (doppelte oder schon vorhandene Dateinamen, leere Namen) markiert und beim Ausführen ausgelassen. Auch bei sehr großen Auswahlen flüssig.
  - Tag-Änderungen werden wie gewohnt vorgemerkt („Speichern“ schreibt sie in die Dateien), Dateien sofort umbenannt/verschoben. **„Letzte Ausführung rückgängig“** nimmt beides zurück. rekordbox- und VirtualDJ-Pfade werden mitgezogen.
  - Reguläre Ausdrücke laufen mit Zeitlimit – ein Muster, das „ewig“ rechnen würde, hängt das Programm nicht auf.
- **VirtualDJ-Datenbank bearbeiten** (neuer Knopf „VirtualDJ“, Strg+J):
  - Findet den Home-Ordner von VirtualDJ automatisch (Registry, `AppData\Local\VirtualDJ`, früher `Dokumente\VirtualDJ`; macOS `Library/Application Support/VirtualDJ`) oder per Auswahl, dazu die Datenbanken aller angeschlossenen Laufwerke (`<Laufwerk>:\VirtualDJ\database.xml`).
  - Gleiches Fenster wie bei rekordbox: Sammlung und Listen („My Lists“) mit BPM, Tonart, Bewertung, Länge, kbps, „In MOG“. Listen und Ordner anlegen, umbenennen, verschieben, löschen; Titel aus MOG hinzufügen (auch per Rechtsklick im Hauptfenster), zwischen Listen verschieben/kopieren (auch per Ziehen), Reihenfolge ändern; Titel-Infos bearbeiten.
  - BPM und Tonart werden so eingetragen, dass die Decks sie benutzen (auch der Analysewert von VirtualDJ).
  - „Fehlende Dateien“ zeigt Einträge ohne Datei (nur auf angeschlossenen Laufwerken) und entfernt sie auf Wunsch.
  - Umbenennen/Verschieben in MOG zieht die Pfade in Datenbank und Listen mit.
  - Sicher: Gespeichert wird nur bei geschlossenem VirtualDJ, vorher legt MOG eine Sicherung aller betroffenen Dateien an. Cue-Punkte, Beatgrid, Flags und alles Unbekannte bleiben unverändert; geschrieben wird im Format von VirtualDJ. Dateien mit eingebetteten Entitäten werden abgewiesen.
- **BPM und Tonart direkt in rekordbox (und VirtualDJ) analysieren:** Neuer Knopf „Analysieren“ im rekordbox- und im VirtualDJ-Fenster (auch per Rechtsklick). MOG analysiert die markierten Titel selbst – parallel auf mehreren Kernen, je Datei nur einmal dekodiert – und trägt die Werte direkt in die Sammlung ein; die Analyse in rekordbox ist dafür nicht mehr nötig. Wahlweise vorhandene Werte überschreiben und die Ergebnisse zusätzlich in die Datei-Tags schreiben. Die Tonart wird in der Schreibweise eingetragen, die die Sammlung schon benutzt (z. B. „8A“ oder „Am“); in der rekordbox-Datenbank wird keine doppelte Tonart mehr angelegt, wenn dieselbe schon unter anderem Namen existiert. Hinweis: Die Analyseverfahren von rekordbox sind nicht öffentlich, einzelne Werte können abweichen; Beatgrid, Wellenform und Phrasen erzeugt rekordbox weiterhin selbst.
- Neue Abhängigkeit `regex` (reguläre Ausdrücke mit Zeitlimit); der Selbsttest beim Build prüft die neuen Module.

## 1.3.2
- Beschriftung im Player und im Duplikat-Dialog: „Stop“ statt „Stopp“.

## 1.3.1 – Abschlussprüfung: Sicherheit und Aufräumen
Ergebnis einer abschließenden Prüfung des gesamten Programms (Sicherheits-Scanner, Fehleranalyse, Suche nach ungenutztem Code, Abhängigkeiten).
- **Fehler behoben – Fingerabdrücke und externe Laufwerke:** Wurde ein Laufwerk während der Fingerabdruck-Berechnung getrennt, merkte sich MOG die Titel dauerhaft als „nicht berechenbar“ – auch nach dem Wiedereinstecken. Jetzt werden nicht erreichbare Dateien ausgelassen und später erneut versucht; die Hintergrundberechnung pausiert bis zum nächsten Einlesen. Bereits betroffene Titel werden beim ersten Start einmalig wieder freigegeben.
- **Sicherheit:** Systemprogramme (Explorer, Finder, `open`) werden mit vollem Pfad gestartet – unter Windows hätte sonst ein gleichnamiges Programm im aktuellen Ordner untergeschoben werden können. Datenbank-Aktualisierungen lassen nur bekannte Feldnamen zu.
- **Aufräumen:** Update-Pakete früherer Updates (je ~100 MB) werden automatisch aus dem Temp-Ordner entfernt.
- **Ungenutzter Code entfernt:** zehn nie aufgerufene Funktionen, fünf ungenutzte Konstanten/Felder und 17 überflüssige Importe.
- Geprüft und ohne Befund: Abhängigkeiten (keine bekannten Schwachstellen), Datenbankbefehle, Programmaufrufe, Netzwerkzugriffe, Update-Weg.

## 1.3.0
- **Neues Zuhause:** MusicOrganizer liegt jetzt unter github.com/B0NK3RSx86/MOG; die Update-Funktion sucht dort nach neuen Versionen. Wer eine ältere Installation hat, installiert diese Version einmal von Hand – danach funktionieren automatische Updates wieder.
- **Duplikatsuche per Audio-Fingerabdruck deutlich schneller** (gemessen an echter Musik):
  - Fingerabdrücke werden **parallel** berechnet (mehrere Dateien gleichzeitig, je nach Prozessorkernen) – mit Fortschritt und Restzeit.
  - **Halbe Rechenzeit je Datei:** ausgewertet werden die ersten 60 statt 120 Sekunden. Gemessen: echte Duplikate bleiben bei 98,8–100 % Ähnlichkeit, verschiedene Titel bei höchstens 70 % – die Erkennung bleibt so zuverlässig wie vorher.
  - **Im Hintergrund vorberechnen** (Standard: an): MOG berechnet die Fingerabdrücke, wenn es nichts zu tun hat – mit niedriger Priorität, automatisch pausiert, solange Musik läuft, eingelesen wird oder ein Fenster arbeitet. Anzeige unten rechts („◐ Fingerabdrücke 45 %“, Klick = pausieren/fortsetzen). Danach startet die Suche praktisch ohne Wartezeit. Abschaltbar unter Extras → Einstellungen → Encoder.
  - **Neuer Vergleich** über einen Index mit Versatz-Erkennung: bleibt auch bei Hunderttausenden Titeln schnell (Test mit 350.000 Titeln: ~11 s) und braucht begrenzt Speicher.
  - Gespeicherte Fingerabdrücke werden gesammelt geladen und gebündelt gespeichert.
  - **Tags speichern behält die Fingerabdrücke** – bisher mussten sie nach jedem Speichern (z. B. nach BPM- oder Tonart-Analyse) neu berechnet werden. Ändert sich der Ton einer Datei, wird beim Einlesen weiterhin neu berechnet.
- **Fehler behoben:** Kopien, deren Anfang um mehr als ~1 Sekunde gekürzt ist (z. B. Stille am Anfang entfernt), wurden per Fingerabdruck nicht als Duplikat erkannt (nur ~75 % Ähnlichkeit). Jetzt wird der Versatz automatisch gefunden.
- Dateien, für die kein Fingerabdruck berechnet werden kann, werden gemerkt und nicht bei jeder Suche erneut versucht.

## 1.2.1 – Sicherheitsupdate
Ergebnis einer Sicherheitsprüfung des gesamten Programms. Empfohlen für alle.
- **Update-Funktion abgesichert:** Jedes heruntergeladene Update wird vor dem Start gegen die SHA-256-Prüfsumme geprüft, die GitHub für die Release-Datei angibt – eine beschädigte oder veränderte Datei wird verworfen und nie gestartet. Geladen wird nur von den Release-Adressen dieses Projekts über HTTPS; Dateinamen werden geprüft, der Download landet in einem privaten temporären Ordner und wird unmittelbar vor dem Start noch einmal geprüft.
- **Links in den Versionshinweisen** öffnen nur noch Webseiten (http/https) – keine lokalen Dateien oder Programme.
- **Zugangsdaten** (Discogs-Token, Spotify-Secret, AcoustID-Key) liegen jetzt im Schlüsselbund des Systems (Windows: Anmeldeinformationsverwaltung, macOS: Schlüsselbund) statt im Klartext in den Einstellungen. Vorhandene Werte werden beim ersten Start automatisch übernommen und aus den Einstellungen entfernt.
- **rekordbox-XML** wird mit einem abgesicherten Leser geöffnet: Dateien mit eingebetteten Entitäten oder externen Verweisen (Angriffe wie „Billion Laughs“ oder XXE) werden abgewiesen.
- Titel- und Artist-Anzeigen im Player stellen Inhalte aus den Dateien nur noch als reinen Text dar (kein HTML).
- Bibliothek: vorgemerkte Änderungen setzen nur noch bekannte Feldnamen in Datenbankbefehle ein (Schutz vor manipulierten Einträgen).
- Mindestversion von `requests` auf 2.32.4 angehoben (Sicherheitskorrekturen); alle Abhängigkeiten ohne bekannte Schwachstellen (pip-audit).
- Build: minimale Rechte für die Build-Schritte, externe Release-Action auf einen festen Commit gepinnt; der Selbsttest prüft jetzt auch Schlüsselbund und XML-Absicherung.

## 1.2.0
- **Duplikatsuche erkennt andere Versionen:**
  - Die Versionsangabe wird aus dem Titel gelesen – Remix, Extended/Club/Radio/Dub Mix, Edit, Mashup, Bootleg, Rework, VIP, Acapella, Instrumental, Live, Remaster usw., egal ob in Klammern oder nach einem Bindestrich („Titel - XY Remix“). „Original Mix“ und „Album Version“ zählen als keine Angabe.
  - Bei allen Suchverfahren (auch Audio-Fingerabdruck) wird die Länge geprüft: weicht sie um mehr als 10 s bzw. 5 % ab (einstellbar, der größere Wert zählt), ist es wahrscheinlich eine andere Version.
  - Solche Titel stehen in ihrer Gruppe mit „≠“ und der Begründung in der neuen Spalte „Version“ (z. B. „≠ Radio Edit · Länge −2:36“), werden nie automatisch zum Löschen markiert und lassen sich mit „Andere Versionen ausblenden“ ganz ausblenden. Gruppen, die nur aus verschiedenen Versionen bestehen, sind als „keine echten Duplikate“ gekennzeichnet.
  - Als „echt“ gilt die Version, die in der Gruppe am häufigsten vorkommt; byte-identische Dateien bleiben immer echte Duplikate.
  - Geänderte Schwellen wirken sofort, ohne neue Suche.
- **Anhören im Duplikat-Dialog:** Player-Leiste mit Abspielen/Pause, Stopp, Spulen und Zeit; „Anhören“ wird beim laufenden Titel zu „Pause“; Leertaste = Pause/Weiter; Doppelklick spielt eine Zeile. Am Titelende springt die Wiedergabe nicht mehr zum nächsten Titel der Hauptliste, beim Schließen des Dialogs stoppt sie.

## 1.1.0
- **Lautstärke angleichen** (Analyse → „Lautheit messen“ und „Lautstärke angleichen …“, auch per Rechtsklick):
  - Messung nach EBU R128: integrierte Lautheit (LUFS), True Peak und Dynamik – mehrere Titel parallel. Neue Spalte „Lautheit“.
  - Zielpegel automatisch („optimal für diese Auswahl“: so laut wie möglich, ohne dass mehr als 10 % der Titel die Peak-Grenze überschreiten würden) oder fest: −9 LUFS (Club), −11, −14 (Streaming), −18 (ReplayGain) oder eigener Wert. Peak-Grenze (Standard −1 dBTP) verhindert Übersteuern; Option „nur leiser machen“.
  - Vorschau je Titel mit Änderung in dB, Ergebnis und Hinweisen, bevor etwas geändert wird.
  - Je Format der schonendste Weg: MP3 verlustfrei in 1,5-dB-Schritten (Prinzip mp3gain), WAV/AIFF direkt in der Datei, FLAC/ALAC verlustfrei neu kodiert, Opus verlustfrei über den Kopf. AAC, OGG und WMA nur auf ausdrücklichen Wunsch per Neukodierung (Qualitätsverlust).
  - Tags, Cover, Cue-Punkte und Erstellungsdatum bleiben erhalten. Optional Sicherungskopien der Originale.
  - „Pegeländerung zurücknehmen“ für verlustfrei geänderte Titel.
  - Alternativ nur ReplayGain-Tags schreiben (Dateien bleiben unverändert).
  - Hinweis, wenn betroffene Titel in rekordbox stecken (dort neu analysieren lassen).
- **rekordbox-Fenster:**
  - Neue Spalte „kbps“ (Bitrate) in der Titelliste – aus rekordbox oder, falls dort leer, aus der MOG-Bibliothek; niedrige Bitraten farbig markiert.
  - Markierte Titel in eine andere Playlist **verschieben** oder **kopieren**: Knöpfe „Verschieben nach …“/„Kopieren nach …“, Rechtsklick oder per Ziehen auf eine Playlist links (mit Strg: kopieren). Titel, die im Ziel schon stehen, werden nicht doppelt angelegt. Funktioniert mit XML und Datenbank.
- **Updates:** automatische Prüfung jetzt beim Start und regelmäßig während MOG läuft (alle 6 Stunden, täglich oder wöchentlich – Extras → Einstellungen). Neue Versionen erscheinen als Hinweis „Update“ neben der Versionsnummer und als Systembenachrichtigung; beim Start öffnet sich einmalig der Update-Dialog.
- Macs mit Apple-Chip erhalten jetzt automatisch eine eigene Version (`…-macOS-arm64.dmg`); die Update-Funktion wählt sie selbst.

## 1.0.0
- **rekordbox-Anbindung** (Knopf „rekordbox“, Strg+R) in zwei umschaltbaren Varianten:
  - **XML (offiziell, sicher):** rekordbox-XML öffnen oder neu anlegen, bearbeiten und speichern. Einlesen in rekordbox über Einstellungen → Erweitert → Datenbank → „rekordbox xml“. Cue-Punkte, Beatgrid und alle anderen Inhalte der Datei bleiben erhalten.
  - **Datenbank (direkt, inoffiziell):** bearbeitet rekordbox' eigene Bibliothek (`master.db`, rekordbox 6/7). rekordbox muss beim Speichern geschlossen sein; vor jedem Speichern legt MOG eine Sicherung an (die letzten 10 werden aufbewahrt).
  - Playlists und Ordner anlegen, umbenennen, per Drag & Drop verschieben, löschen; Titel aus MOG per Rechtsklick „Zu rekordbox hinzufügen“; Reihenfolge ändern; Titel-Infos bearbeiten (Artist, Titel, Album, Genre, Label, BPM, Tonart, Bewertung, Kommentar …).
  - Neue Spalte „rekordbox“ zeigt, in wie vielen Playlists ein Titel steckt. Umbenennen in MOG zieht den Pfad in rekordbox mit, beim Löschen warnt MOG und entfernt die Titel auf Wunsch auch aus rekordbox.
- **Tonart-Erkennung:** Analyse → „Tonart analysieren“ (oder BPM + Tonart in einem Durchgang). Anzeige als Camelot (8A), klassisch (Am) oder beides (Extras → Einstellungen); die Spalte „Tonart“ sortiert nach dem Camelot-Rad.
- **Wellenform im Player:** farbige Wellenform (Bass/Mitten/Höhen) statt Schieberegler – Klick oder Ziehen spult, wird zwischengespeichert.
- **Hell/Dunkel:** Extras → Darstellung → Dunkel, Hell oder „Wie System“ (folgt dem Systemwechsel automatisch).
- **Duplikatsuche überarbeitet:**
  - Spalten Artist, Titel, Länge, kbps, Erstellt (Erstellungsdatum der Datei), Format, rekordbox, Ordner.
  - „Automatisch markieren“ nach wählbarer Regel: beste Qualität, älteste Datei behalten, neueste Datei behalten, Titel in rekordbox bevorzugen, bevorzugter Ordner.
  - „Kein Duplikat“ blendet eine Gruppe dauerhaft aus (zurücksetzbar).
  - „Markierte verschieben“ legt Duplikate erst in einen Prüfordner, statt sie zu löschen.
  - Jede Gruppe zeigt, wie viel Platz das Löschen frei macht.
- Neues Kürzel Strg+R öffnet rekordbox.

## 0.2.1
- **Behoben:** Der Knopf „Speichern“ (und „Alle Änderungen speichern“ in der Seitenleiste) hat vorgemerkte Tag-Änderungen nicht geschrieben, sondern einen Fehler ins Protokoll geschrieben. Speichern beim Beenden war nicht betroffen.
- **Behoben:** „Testton direkt“ meldete fälschlich einen Fehler, obwohl der Ton abgespielt wurde.

## 0.2.0
- **Deutlich schneller bei großen Archiven:** Laden und Sortieren von 350.000 Titeln dauert jetzt wenige Sekunden statt rund anderthalb Minuten. Die Bibliothek lädt im Hintergrund, beim Start wird nicht mehr jede Datei einzeln geprüft – nur, ob die Quelle (z. B. die SSD) angeschlossen ist.
- **Bibliothek leeren:** Bibliothek → „Bibliothek leeren …“ entfernt alle Titel und Quellen aus MOG (die Dateien bleiben unberührt). Optional lässt sich das automatische Laden beim Start abschalten (Extras → Einstellungen).
- **Tag-Änderungen werden vorgemerkt:** Änderungen aus Tag-Editor, Online-Suche und BPM-Analyse erscheinen sofort orange in der Liste und werden über „Speichern“ (Strg+S) oder beim Beenden – nach Rückfrage – in die Dateien geschrieben. Verwerfen ist jederzeit möglich.
- **Dateinamen bearbeiten (F2):** einzeln von Hand oder für viele Dateien nach Muster aus den Tags (z. B. `%artist% - %title%`), mit Vorschau und Prüfung auf ungültige Zeichen und doppelte Namen.
- **Spalten:** Breite aller Spalten frei veränderbar, Reihenfolge per Drag & Drop (z. B. Titel vor Artist) oder über das Rechtsklick-Menü im Spaltenkopf. Sortierung und Spalten werden gespeichert.
- **Beenden-Knopf** oben rechts (Strg+Q), **Versionsanzeige** neben dem Logo, „MOG by B0NK3RS“ unten rechts.
- **Update-Funktion:** MOG prüft beim Start (höchstens einmal täglich) auf neue Versionen und installiert sie auf Wunsch (Extras → Nach Updates suchen).
- **Audio-Diagnose:** Ausgabegerät wählbar, Testton, alternative Wiedergabe-Technik (Windows Media Foundation), Diagnose-Protokoll (Extras → Diagnose-Protokoll zeigen). MOG folgt jetzt auch einem Wechsel des Standard-Ausgabegeräts.

## 0.1.0
- Erste Version: Einlesen von Laufwerk/Ordner/Dateien, sortierbare Liste, Duplikatsuche mit Löschen, Tag-Editor, Online-Tags, BPM-Analyse, ffmpeg-Konverter, integrierter Player.

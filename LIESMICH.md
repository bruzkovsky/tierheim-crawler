# Tierheim-Crawler

Durchsucht 14 österreichische Tierheime und vier österreichische Vereine, die Hunde aus Ungarn vermitteln, und zeigt passende in `uebersicht.html`.

- **Suche anpassen:** `kriterien.toml` bearbeiten, speichern, `start.cmd` doppelklicken
- **Ergebnisse ansehen:** `uebersicht.html` öffnen
- **Tierheim ergänzen oder abschalten:** `tierheime.toml`
- **Täglicher Lauf:** Windows-Aufgabe „Tierheim-Crawler“, 8:00 Uhr. War der PC aus, wird der Lauf nachgeholt.
  Protokoll: `daten/protokoll.txt`

Der Ordner darf nicht verschoben werden, sonst findet die Windows-Aufgabe ihn nicht mehr.

Täglichen Lauf entfernen (PowerShell):

```powershell
Unregister-ScheduledTask -TaskName 'Tierheim-Crawler' -Confirm:$false
```

Nur neu bewerten, ohne die Websites abzurufen:

```powershell
python crawler.py --nur-auswerten
```

Der Crawler beachtet robots.txt, wartet eine Sekunde zwischen zwei Abrufen je Website und lädt
Detailseiten bekannter Tiere nur alle drei Tage neu. Alter, Größe und Verträglichkeit sind automatisch
aus den Texten erkannt. Es gilt immer, was auf der Seite des Tierheims steht.

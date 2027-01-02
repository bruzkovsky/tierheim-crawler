# Tierheim-Crawler

Durchsucht 14 österreichische Tierheime und vier österreichische Vereine, die Hunde aus Ungarn vermitteln, und zeigt passende in `uebersicht.html`.

- **Suche anpassen:** `kriterien.toml` bearbeiten, speichern, `start.cmd` doppelklicken
- **Ergebnisse ansehen:** `uebersicht.html` öffnen
- **Tierheim ergänzen oder abschalten:** `tierheime.toml`
- **Täglicher Lauf:** Windows-Aufgabe „Tierheim-Crawler“, 8:00 Uhr. War der PC aus, wird der Lauf nachgeholt.
  Protokoll: `daten/protokoll.txt`

Der Ordner darf nicht verschoben werden, sonst findet die Windows-Aufgabe ihn nicht mehr.

## Claude-Fotobewertung in GitHub Actions

Für die Anmeldung über Workload Identity Federation unter **Settings → Secrets and variables → Actions → Variables**
die Variablen `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` und
`ANTHROPIC_SERVICE_ACCOUNT_ID` anlegen. `ANTHROPIC_WORKSPACE_ID` ist optional.
Die Action hat bereits die nötige `id-token: write`-Berechtigung.

Alternativ kann unter **Secrets** ein `ANTHROPIC_API_KEY` angelegt werden. Wenn beides gesetzt ist,
wird der API-Key verwendet. Ohne vollständige Anmeldedaten bleiben neue Fotos unbewertet; im Action-Log
erscheint dann „keine Anmeldung bei Claude“.

Die Fotobewertung erfolgt zweistufig: Zuerst wird jedes Foto wie bisher bewertet.
Nur bei einem ersten Keksi-Wert ab 7 folgt eine zweite Bewertung mit Snoopy, Ida und
Zottel (Musketierchen) als 9er-, Bärli als 8er- und Lángos als 6er-Referenz.
Nur diese zweite Abfrage lädt und sendet die Referenzfotos; dadurch bleibt der
zusätzliche API-Verbrauch auf die zunächst hoch bewerteten Fotos begrenzt.
Beim Umstieg werden vorhandene Erstbewertungen übernommen: Werte unter 7 bleiben
unverändert, Werte ab 7 erhalten nur die Kalibrierungsabfrage. Neue oder nicht
wiederverwendbare Bewertungen durchlaufen beide Stufen wie beschrieben.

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

"""Sammelt Vergabetiere österreichischer Tierheime und schlägt passende vor.

Aufruf:
  python crawler.py                    alles abrufen und Übersicht erzeugen
  python crawler.py --nur-auswerten    nur neu bewerten (nach Änderung der Kriterien)
  python crawler.py --oeffnen          Übersicht danach im Browser öffnen
"""
import argparse
import datetime as dt
import json
import re
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import webbrowser
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bilder import bewerte_fotos
from auswertung import bewerte, erkenne, ist_suchmeldung, paare_beschriftungen, text_zeilen, bild_kandidaten, links

ORDNER = Path(__file__).resolve().parent
PUBLISH = ORDNER / "_site"
DATEN = ORDNER / "_daten" / "tiere.json"
UEBERSICHT = PUBLISH / "index.html"
KENNUNG = "TierheimCrawler/1.0 (privat, 1x taeglich)"
PAUSE = 1.0            # Sekunden zwischen zwei Abrufen bei derselben Website
DETAIL_TAGE = 3        # Detailseiten bekannter Tiere erst nach so vielen Tagen neu laden
MAX_BYTES = 5_000_000

_druck = threading.Lock()
_sperren = defaultdict(threading.Lock)   # je Website immer nur ein Abruf gleichzeitig ...
_zuletzt = defaultdict(float)            # ... und mit Pause, auch wenn mehrere Einträge sie nutzen


def melde(text):
    with _druck:
        print(text, flush=True)


class Abrufer:
    """Lädt Seiten einer Website: nacheinander, mit Pause und gemäß robots.txt."""

    def __init__(self):
        self.robots = {}

    def _roh(self, url, daten=None):
        rechner = urllib.parse.urlsplit(url).netloc
        with _sperren[rechner]:
            return self._laden(url, daten, rechner)

    def _laden(self, url, daten, rechner):
        warten = _zuletzt[rechner] + PAUSE - time.monotonic()
        if warten > 0:
            time.sleep(warten)
        kopf = {"User-Agent": KENNUNG, "Accept-Language": "de-AT,de;q=0.9"}
        if daten is not None:
            daten = json.dumps(daten).encode()
            kopf["Content-Type"] = "application/json"
        url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")   # Umlaute in Adressen
        try:
            with urllib.request.urlopen(urllib.request.Request(url, daten, kopf), timeout=25) as r:
                roh = r.read(MAX_BYTES)
                satz = r.headers.get_content_charset()
        finally:
            _zuletzt[rechner] = time.monotonic()
        if not satz:
            m = re.search(rb'charset=["\']?([\w-]+)', roh[:3000])
            satz = m.group(1).decode() if m else "utf-8"
        try:
            return roh.decode(satz, "replace")
        except LookupError:
            return roh.decode("utf-8", "replace")

    def erlaubt(self, url):
        teile = urllib.parse.urlsplit(url)
        wurzel = f"{teile.scheme}://{teile.netloc}"
        if wurzel not in self.robots:
            regeln = urllib.robotparser.RobotFileParser()
            try:
                regeln.parse(self._roh(wurzel + "/robots.txt").splitlines())
            except urllib.error.HTTPError as e:
                # Keine robots.txt (4xx) = keine Einschränkung; Serverfehler = lieber nicht
                regeln.parse([] if e.code < 500 else ["User-agent: *", "Disallow: /"])
            self.robots[wurzel] = regeln
        return self.robots[wurzel].can_fetch(KENNUNG, url)

    def hole(self, url, daten=None):
        if not self.erlaubt(url):
            raise PermissionError(f"robots.txt untersagt {url}")
        for versuch in (1, 2):
            try:
                return self._roh(url, daten)
            except urllib.error.HTTPError:
                raise
            except OSError:
                if versuch == 2:
                    raise
                time.sleep(3)


def startseiten(wert):
    return [wert] if isinstance(wert, str) else list(wert)


def hole_einseiter(heim, abrufer):
    """PfotenZukunft: alle Hunde stehen untereinander auf einer Seite, ohne eigene Detailseiten."""
    tiere = {}
    for groesse, seite in heim["seiten"].items():
        quelle = abrufer.hole(seite)
        for abschnitt in re.split(r"virtuelle Patenschaft übernehmen", quelle)[:-1]:
            zeilen = text_zeilen(abschnitt)
            erste = next((i for i, z in enumerate(zeilen) if z.startswith("- ")), None)
            if erste is None or erste < 2:
                continue
            name, rasse = zeilen[erste - 2], re.split(r"\s+-\s+", zeilen[erste - 1])[0]
            inhalt = [z.lstrip("- ") for z in zeilen[erste:] if not z.startswith("Info zu")]
            wert = r"(Verträglich|Nicht verträglich|Nicht bekannt|Nach Symp?h?p?athie|Größere Kinder|Einzelhund|Nein|Ja)"
            if inhalt and (m := re.fullmatch(rf"{wert} {wert} {wert}", inhalt[-1], re.I)):
                inhalt[-1:] = [f"Verträglich mit {wem}: {'ja' if w.lower() == 'verträglich' else w.replace('Symphatie', 'Sympathie')}"
                               for wem, w in zip(("Hunden", "Katzen", "Kindern"), m.groups())]
            bilder = [b for b in bild_kandidaten(seite, abschnitt) if "/fill/" in b]
            tiere[f"{seite}#{urllib.parse.quote(name)}"] = {
                "art": "Hund", "linktext": name, "titel": name, "bilder": bilder[-1:],
                "zeilen": [name, f"Rasse: {rasse}", f"Größe: {groesse}"] + inhalt}
    return tiere


def sammle_links(heim, abrufer):
    """Liefert {Tier-URL: (Tierart, Linktext)}."""
    muster = re.compile(heim["muster"])
    folge = re.compile(heim["folgeseiten"]) if heim.get("folgeseiten") else None
    ohne = re.compile(heim["ohne"], re.I) if heim.get("ohne") else None
    menue = {u for start in heim["listen"].values() for u in startseiten(start)}
    for seite in heim.get("kontrollseiten", []):
        menue |= set(links(seite, abrufer.hole(seite)))
    gefunden = {}
    for art, start in heim["listen"].items():
        offen, besucht = startseiten(start), set()
        while offen and len(besucht) < 25:
            seite = offen.pop(0)
            if seite in besucht:
                continue
            besucht.add(seite)
            for url, text in links(seite, abrufer.hole(seite)).items():
                if folge and folge.search(url):
                    offen.append(url)
                    continue
                url = re.sub(r"(\.htm)\?.*$", r"\1", url)
                if url in menue or not muster.search(url) or (ohne and ohne.search(url)):
                    continue
                if "detail.asp?id=" in url:   # Name im Link kann sich ändern, die Nummer nicht
                    url = re.sub(r"&tit=.*$", "", url)
                alt = gefunden.get(url)
                gefunden[url] = (alt[0] if alt else art, (alt and alt[1]) or text)
            if heim.get("nachladen") and not offen and len(gefunden) >= 24 * len(besucht):
                offen.append(heim["nachladen"].replace("{skip}", str(24 * len(besucht))))   # "Mehr laden"
    return gefunden


def hole_petfinder(heim, abrufer):
    """Arche Noah: offene Schnittstelle, die auch die Website selbst benutzt."""
    nummern = {"Hund": 1, "Katze": 2}
    tiere = {}
    for art, basis in heim["listen"].items():
        seite, anzahl = 1, 1
        while seite <= min(anzahl, 20):
            antwort = abrufer.hole(heim["schnittstelle"], {
                "species": [nummern[art]], "sex": [], "place": [], "illness": [],
                "mediatedYear": [], "attributes": [], "page": seite, "pageSize": 30})
            d = json.loads(antwort)
            if not isinstance(d, dict):
                break
            anzahl = d.get("pageCount") or 1
            for t in d.get("petsPage") or []:
                zeilen = [f"{k}: {t[f]}" for k, f in (
                    ("Rasse", "Rasse"), ("Geschlecht", "Geschlecht"), ("Geburtsdatum", "Geburtsdatum"),
                    ("Größe", "Groesse"), ("Gewicht", "Gewicht"))
                    if t.get(f) and t[f] not in ("0.00", "0000-00-00")]
                merkmale = [e.get("Name") or e.get("Bezeichnung") or "" if isinstance(e, dict) else str(e)
                            for e in t.get("Eigenschaften") or []]
                zeilen += [m for m in merkmale if m]
                zeilen += text_zeilen(t.get("Beschreibung") or "")
                bilder = [heim["bilder"] + urllib.parse.quote(b.lstrip("/")) for b in (t.get("Bilder") or [])[:1]]
                tiere[f"{basis}?kwm_pf_v=details&kwm_pf_id={t['Id']}"] = {
                    "art": art, "linktext": t.get("Name") or "", "titel": t.get("Name") or "",
                    "zeilen": zeilen, "bilder": bilder,
                    "reserviert": str(t.get("Reserviert") or "0") != "0"}
            seite += 1
    return tiere


def crawle(heim, alt, heute, max_details):
    """Gibt (Tiere, Statusmeldung, ok) für ein Tierheim zurück."""
    abrufer = Abrufer()
    name = heim["name"]
    beginn = time.monotonic()
    try:
        if heim.get("typ") == "petfinder":
            neu, fehler = hole_petfinder(heim, abrufer), 0
        elif heim.get("typ") == "einseiter":
            neu, fehler = hole_einseiter(heim, abrufer), 0
        else:
            neu, fehler, geladen = {}, 0, 0
            for url, (art, linktext) in sammle_links(heim, abrufer).items():
                vorher = alt.get(url, {})
                tier = {k: vorher[k] for k in ("titel", "zeilen", "bilder", "detail_am") if k in vorher}
                tier |= {"art": art, "linktext": linktext}
                stand = tier.get("detail_am")
                faellig = not stand or (heute - dt.date.fromisoformat(stand)).days >= DETAIL_TAGE
                if faellig and (max_details is None or geladen < max_details):
                    geladen += 1
                    try:
                        html = abrufer.hole(url)
                        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
                        tier |= {"titel": " ".join(text_zeilen(m.group(1))) if m else "",
                                 "zeilen": paare_beschriftungen(text_zeilen(html)), "bilder": bild_kandidaten(url, html),
                                 "detail_am": heute.isoformat()}
                        if ist_suchmeldung(tier["zeilen"]):   # enthält private Kontaktdaten: nicht speichern
                            tier |= {"zeilen": ["Vermisst"], "bilder": [], "titel": ""}
                    except (OSError, PermissionError) as e:
                        if isinstance(e, urllib.error.HTTPError) and e.code in (404, 410):
                            continue        # steht noch in der Liste, Seite ist aber schon weg
                        fehler += 1
                neu[url] = tier
    except Exception as e:  # ein defektes Tierheim darf die anderen nicht stoppen
        melde(f"  FEHLER {name}: {type(e).__name__}: {e}")
        return alt, f"Abruf fehlgeschlagen ({type(e).__name__}), alter Stand", False
    if not neu:
        melde(f"  FEHLER {name}: keine Tiere gefunden")
        return alt, "Keine Tiere gefunden, evtl. wurde die Website umgebaut", False
    for url, tier in neu.items():
        tier["erstmals"] = alt.get(url, {}).get("erstmals", heute.isoformat())
        # Beim allerersten Abruf eines Tierheims ist nicht alles "neu"
        tier["basis"] = alt[url].get("basis", False) if url in alt else not alt
    melde(f"  {name}: {len(neu)} Tiere ({time.monotonic() - beginn:.0f} s)"
          + (f", {fehler} Detailseiten nicht ladbar" if fehler else ""))
    return neu, f"{fehler} Detailseiten nicht ladbar" if fehler else "", True


def ohne_seitengeruest(tiere):
    """Entfernt Zeilen und Bilder, die auf fast allen Seiten eines Tierheims stehen (Menü, Fußzeile)."""
    seiten = [t for t in tiere.values() if t.get("zeilen")]
    zeilen = Counter(z for t in seiten for z in set(t["zeilen"]))
    bilder = Counter(b for t in seiten for b in set(t.get("bilder", [])))
    titel = Counter(t.get("titel") for t in seiten)   # überall derselbe Titel = Name des Vereins
    n = len(seiten)
    angabe = re.compile(r"verträglich|artgenossen|kinder|geschlecht|kastriert|^alter|größe|höhe|rasse|geb|gewicht"
                        r"|kategorie|^aufenthaltsort|^(ja|nein)\b|männlich|weiblich|hündin|rüde|kater", re.I)
    for url, t in tiere.items():
        genug = n >= 4
        yield url, t | {
            "titel": "" if genug and titel[t.get("titel")] >= 0.8 * n else t.get("titel"),
            "zeilen": [z for z in t.get("zeilen", [])
                       if not (genug and zeilen[z] >= 0.8 * n and not (angabe.search(z) and len(z) < 60))],
            "bilder": [b for b in t.get("bilder", []) if not (genug and bilder[b] > 2)]}


def schreibe(pfad, inhalt):
    """Erst vollständig schreiben, dann ersetzen: ein Abbruch hinterlässt keine halbe Datei."""
    pfad.parent.mkdir(exist_ok=True)
    tmp = pfad.with_suffix(".tmp")
    tmp.write_text(inhalt, encoding="utf-8")
    tmp.replace(pfad)


def startseite(heim):
    url = startseiten(next(iter((heim.get("listen") or heim["seiten"]).values())))[0]
    return "https://" + urllib.parse.urlsplit(url).netloc if url.endswith(".xml") else url


def hundefotos(daten, heime, heute):
    for heim in heime:
        for _, t in ohne_seitengeruest(daten["tiere"].get(heim["name"], {})):
            tier = erkenne(t, heute)
            if tier and tier["art"] == "Hund" and tier["bild"]:
                yield tier["bild"]


def erzeuge_uebersicht(daten, heime, nur_links, kriterien, heute):
    tage = kriterien.get("anzeige", {}).get("neu_tage", 3)
    ausgabe = []
    for heim in heime:
        for url, t in ohne_seitengeruest(daten["tiere"].get(heim["name"], {})):
            tier = erkenne(t, heute)
            if tier is None:
                continue
            tier |= {"url": url, "heim": heim["name"], "land": heim["land"]}
            tier["neu"] = not t.get("basis") and (heute - dt.date.fromisoformat(t["erstmals"])).days < tage
            tier["punkte"], tier["gruende"], tier["passt"] = bewerte(tier, kriterien)
            tier.pop("volltext")
            foto = daten.get("bilder", {}).get(tier["bild"], {})
            if tier["art"] == "Hund" and foto.get("erkennbar"):
                tier |= {k: foto[k] for k in ("keksi", "zottelig", "liebes_gesicht")}
            ausgabe.append(tier)
    ausgabe.sort(key=lambda t: (not t["passt"], -t["punkte"], not t["neu"], t["name"].lower()))
    paket = {"stand": daten["stand"], "tiere": ausgabe,
             "status": [{"name": h["name"], "land": h["land"], "hinweis": h.get("hinweis", ""),
                         "anzahl": sum(t["heim"] == h["name"] for t in ausgabe),
                         "url": startseite(h),
                         **daten["status"].get(h["name"], {"text": "Noch nicht abgerufen", "ok": False})}
                        for h in heime],
             "nur_link": nur_links}
    # "<" maskieren, damit fremder Text das script-Element nicht beenden kann
    js = json.dumps(paket, ensure_ascii=False).replace("<", "\\u003c")
    vorlage = (ORDNER / "vorlage.html").read_text(encoding="utf-8")
    schreibe(UEBERSICHT, vorlage.replace("/*DATEN*/null", js))
    return ausgabe


def main():
    if sys.stdout is None:   # Start über pythonw (täglicher Lauf): Protokoll statt Fenster
        (DATEN).mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(DATEN / "protokoll.txt", "w", encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Vergabetiere österreichischer Tierheime suchen")
    ap.add_argument("--nur-auswerten", action="store_true", help="nichts abrufen, nur neu bewerten")
    ap.add_argument("--oeffnen", action="store_true", help="Übersicht im Browser öffnen")
    ap.add_argument("--max-details", type=int, help="höchstens so viele Detailseiten je Tierheim (Test)")
    arg = ap.parse_args()

    try:
        kriterien = tomllib.loads((ORDNER / "kriterien.toml").read_text(encoding="utf-8-sig"))
        quellen = tomllib.loads((ORDNER / "tierheime.toml").read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"Tippfehler in einer .toml-Datei: {e}")
    heime = [h for h in quellen["tierheim"] if h.get("aktiv", True)]
    heute = dt.date.today()
    daten = json.loads(DATEN.read_text(encoding="utf-8")) if DATEN.exists() else {"tiere": {}, "status": {}, "stand": ""}

    if not arg.nur_auswerten:
        melde(f"Rufe {len(heime)} Tierheime ab (der erste Lauf dauert ein paar Minuten) ...")
        with ThreadPoolExecutor(len(heime)) as pool:
            laeufe = {h["name"]: pool.submit(crawle, h, daten["tiere"].get(h["name"], {}), heute, arg.max_details)
                      for h in heime}
        for name, lauf in laeufe.items():
            daten["tiere"][name], text, ok = lauf.result()
            daten["status"][name] = {"text": text, "ok": ok}
        daten["stand"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
        schreibe(DATEN, json.dumps(daten, ensure_ascii=False))   # Crawl sichern, dann erst die Fotos
        bewerte_fotos(daten.setdefault("bilder", {}), hundefotos(daten, heime, heute), Abrufer(), KENNUNG, melde)
        schreibe(DATEN, json.dumps(daten, ensure_ascii=False))

    tiere = erzeuge_uebersicht(daten, heime, quellen.get("nur_link", []), kriterien, heute)
    melde(f"{len(tiere)} Tiere, davon {sum(t['passt'] for t in tiere)} passend, "
          f"{sum(t['passt'] and t['neu'] for t in tiere)} neu.\nÜbersicht: {UEBERSICHT}")
    if arg.oeffnen:
        webbrowser.open(UEBERSICHT.as_uri())


if __name__ == "__main__":
    main()

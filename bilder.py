"""Bewertet Hundefotos nach Keksi-Ähnlichkeit (Claude). Jedes Foto wird nur einmal bewertet.

Anmeldung: in GitHub Actions über Workload Identity Federation, sonst ANTHROPIC_API_KEY.
Ohne beides werden nur die schon gespeicherten Bewertungen angezeigt.
"""
import base64, hashlib, json, os, re, time, urllib.error, urllib.parse, urllib.request

MODELL = "claude-haiku-5-5"
API = "https://api.anthropic.com/v1/"
REFERENZEN = (
    ("Snoopy", 9, "http://static1.squarespace.com/static/68de5de94fdec306a99b6b3e/68e3d615ace6616aa279970d/6ad35a6f8b2e341775a94973/1795777954465/WhatsApp%2BImage%2B2026-10-16%2Bat%2B22.18.33%2B%25282%2529.jpg?format=1500w"),
    ("Ida", 9, "http://static1.squarespace.com/static/68de5de94fdec306a99b6b3e/68e3d615ace6616aa279970d/6b33b8b6c47c64612530af60/1798553880884/982397824_10217242575612967_3392283891198178765_n.jpg?format=1500w"),
    ("Zottel", 9, "http://static1.squarespace.com/static/68de5de94fdec306a99b6b3e/68e3d615ace6616aa279970d/6aaaa1372a1243472119276e/1792858486472/755246680_10216079226169958_7505108586282454531_n.jpg?format=1500w"),
    ("Bärli", 8, "http://static1.squarespace.com/static/68de5de94fdec306a99b6b3e/68e3d615ace6616aa279970d/6ad35386eb58496547cb3d33/1796203058085/WhatsApp+Image+2026-10-16+at+21.56.23.jpg?format=1500w"),
    ("Lángos", 6, "https://image.jimcdn.com/app/cms/image/transf/dimension=4096x4096:format=jpg/path/s95abc0de69f2d911/image/i367271effce1dbec/version/1794515655/image.jpg"),
)
FRAGE = """Beurteile den Hund auf diesem Foto. Antworte nur mit JSON:
{"erkennbar": true/false, "keksi": 0-10, "zottelig": 0-3, "liebes_gesicht": 0-3}
keksi: Wie ähnlich sieht der Hund diesem Vorbild? 10 = sehr ähnlich, 0 = gar nicht.
Vorbild: kleiner, zotteliger Mischling, leicht gewelltes und zerzaustes Fell, Strubbelschopf, Bart und Schnauzer,
fransige Augenbrauen, Klappohren, runder Kopf, dunkle sanfte Augen, große schwarze Nase, creme bis sandfarben.
Bei keksi zählen Fell, Gesicht und Ausdruck am meisten, dann Statur. Die Farbe zählt nur wenig.
zottelig: 0 = glattes kurzes Fell, 3 = richtig struppig. liebes_gesicht: 0 = ernst oder angespannt,
3 = sehr herzig. erkennbar = false, wenn kein einzelner Hund mit sichtbarem Gesicht zu sehen ist."""
FRAGE_KALIBRIERUNG = """Bewerte nur die Keksi-Ähnlichkeit des zuletzt gezeigten Kandidatenfotos.
Die vorherigen Fotos sind visuelle Beispiele mit festgelegten Zielwerten:
Snoopy, Ida und Zottel = 9; Bärli = 8; Lángos = 6.
Nutze sie als Skalenanker, nicht zur Identifikation. Vergleiche Fellstruktur und Gesicht
am stärksten, danach Statur; Fellfarbe zählt nur wenig. Beurteile sichtbare Merkmale,
erfinde keine und bewerte den Kandidaten unabhängig von seinem Namen.
10 = nahezu dasselbe Erscheinungsbild wie Keksi; 9 = sehr starke Ähnlichkeit;
8 = klar ähnlich mit merklichen Abweichungen; 6 = einige passende Merkmale, insgesamt
aber deutlich anders; 0-5 = kaum bis mäßig ähnlich. Werte zwischen den Ankern sind möglich.
Keksi: kleiner, zotteliger Mischling mit leicht gewelltem, zerzaustem Fell, Strubbelschopf,
Bart und Schnauzer, fransigen Augenbrauen, Klappohren, rundem Kopf, dunklen sanften Augen
und großer schwarzer Nase.
Antworte nur mit JSON: {"keksi": 0-10}"""
VORIGE_STAND = hashlib.sha256((MODELL + FRAGE).encode()).hexdigest()[:8]
STAND = hashlib.sha256((MODELL + FRAGE + FRAGE_KALIBRIERUNG + repr(REFERENZEN)).encode()).hexdigest()[:8]
WIF = ("ANTHROPIC_FEDERATION_RULE_ID", "ANTHROPIC_ORGANIZATION_ID", "ANTHROPIC_SERVICE_ACCOUNT_ID",
       "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN")
_token = {"wert": "", "bis": 0.0}


def kann_anmelden():
    return bool(os.environ.get("ANTHROPIC_API_KEY")) or all(os.environ.get(n) for n in WIF)


def _json(url, koerper=None, kopf=None):
    daten = None if koerper is None else json.dumps(koerper).encode()
    with urllib.request.urlopen(urllib.request.Request(url, daten, kopf or {}), timeout=90) as r:
        return json.load(r)


def _anmeldung():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {"x-api-key": os.environ["ANTHROPIC_API_KEY"]}
    if time.monotonic() >= _token["bis"]:
        # Jedes GitHub-Token gilt nur kurz und nur einmal, deshalb jedes Mal ein neues holen
        jwt = _json(os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=https://api.anthropic.com",
                    kopf={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})["value"]
        anfrage = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt,
                   "federation_rule_id": os.environ["ANTHROPIC_FEDERATION_RULE_ID"],
                   "organization_id": os.environ["ANTHROPIC_ORGANIZATION_ID"],
                   "service_account_id": os.environ["ANTHROPIC_SERVICE_ACCOUNT_ID"]}
        if os.environ.get("ANTHROPIC_WORKSPACE_ID"):
            anfrage["workspace_id"] = os.environ["ANTHROPIC_WORKSPACE_ID"]
        antwort = _json(API + "oauth/token", anfrage, {"content-type": "application/json"})
        _token.update(wert=antwort["access_token"], bis=time.monotonic() + antwort["expires_in"] - 60)
    return {"authorization": "Bearer " + _token["wert"]}


def _lade_bild(url, abrufer, kennung):
    if not abrufer.erlaubt(url):
        raise PermissionError("robots.txt untersagt das Bild")
    url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": kennung}), timeout=25) as r:
        roh = r.read(3_500_001)
    if len(roh) > 3_500_000:
        raise ValueError("Bild zu groß")
    for anfang, typ in ((b"\xff\xd8", "image/jpeg"), (b"\x89PNG", "image/png"), (b"RIFF", "image/webp")):
        if roh.startswith(anfang):
            return {"type": "base64", "media_type": typ, "data": base64.b64encode(roh).decode()}
    raise ValueError("kein unterstütztes Bildformat")


def _sende(inhalt, max_tokens):
    anfrage = {"model": MODELL, "max_tokens": max_tokens, "messages": [{"role": "user", "content": inhalt}]}
    for versuch in range(4):
        try:
            antwort = _json(API + "messages", anfrage, _anmeldung() | {
                "anthropic-version": "2023-06-01", "content-type": "application/json"})
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 529) or versuch == 3:
                raise
            time.sleep(int(e.headers.get("retry-after") or 20))
    text = "".join(b.get("text", "") for b in antwort["content"] if b["type"] == "text")
    return json.loads(re.search(r"\{.*\}", text, re.S).group())


def _frage(bild):
    w = _sende([{"type": "image", "source": bild}, {"type": "text", "text": FRAGE}], 2000)
    return {"stand": STAND, "erkennbar": bool(w["erkennbar"]), "keksi": int(w["keksi"]),
            "zottelig": int(w["zottelig"]), "liebes_gesicht": int(w["liebes_gesicht"])}


def _frage_kalibriert(bild, referenzen):
    inhalt = []
    for name, wert, referenz in referenzen:
        inhalt.extend((
            {"type": "text", "text": f"Kalibrierungsfoto {name}, Zielwert {wert}/10:"},
            {"type": "image", "source": referenz},
        ))
    inhalt.extend(({"type": "text", "text": FRAGE_KALIBRIERUNG}, {"type": "image", "source": bild}))
    return int(_sende(inhalt, 2000)["keksi"])


def _alte_bewertung(bewertung):
    if not isinstance(bewertung, dict) or bewertung.get("stand") != VORIGE_STAND:
        return None
    if type(bewertung.get("erkennbar")) is not bool:
        return None
    for feld, maximum in (("keksi", 10), ("zottelig", 3), ("liebes_gesicht", 3)):
        if type(bewertung.get(feld)) is not int or not 0 <= bewertung[feld] <= maximum:
            return None
    return bewertung.copy()


def bewerte_fotos(gespeichert, urls, abrufer, kennung, melde):
    """Ergänzt gespeichert = {Bild-URL: Bewertung}. Fehler halten den Lauf nicht auf."""
    offen = [u for u in dict.fromkeys(urls) if gespeichert.get(u, {}).get("stand") != STAND]
    if not offen:
        return
    if not kann_anmelden():
        melde(f"{len(offen)} Fotos unbewertet (keine Anmeldung bei Claude)")
        return
    melde(f"Bewerte {len(offen)} Fotos ...")
    referenzen = None
    in_folge = fehler = 0
    for i, url in enumerate(offen, 1):
        bewertung = _alte_bewertung(gespeichert.get(url))
        if bewertung and bewertung["keksi"] < 7:
            bewertung["stand"] = STAND
            gespeichert[url] = bewertung
            in_folge = 0
            continue
        try:
            bild = _lade_bild(url, abrufer, kennung)
        except Exception as e:      # Problem beim Tierheim, beim nächsten Lauf wieder versuchen
            fehler += 1
            melde(f"  Bild nicht ladbar ({e}): {url}")
            continue
        try:
            if bewertung is None:
                bewertung = _frage(bild)
            if bewertung["keksi"] >= 7:
                if referenzen is None:
                    geladene_referenzen = []
                    for name, wert, referenz_url in REFERENZEN:
                        referenz_bild = _lade_bild(referenz_url, abrufer, kennung)
                        geladene_referenzen.append((name, wert, referenz_bild))
                    referenzen = geladene_referenzen
                bewertung["keksi"] = _frage_kalibriert(bild, referenzen)
            bewertung["stand"] = STAND
            gespeichert[url] = bewertung
            in_folge = 0
        except Exception as e:
            fehler, in_folge = fehler + 1, in_folge + 1
            melde(f"  Bewertung fehlgeschlagen ({e}): {url}")
            if referenzen is None:
                melde("::warning::Fotobewertung abgebrochen, Kalibrierungsfoto nicht ladbar.")
                break
            if in_folge == 5:
                melde("::warning::Fotobewertung abgebrochen, 5 Fehler in Folge. Anmeldung prüfen.")
                break
        if i % 100 == 0:
            melde(f"  {i}/{len(offen)}")
        time.sleep(0.5)
    melde(f"Fotobewertung beendet, {fehler} Fehler")

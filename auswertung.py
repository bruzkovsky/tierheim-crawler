"""Text aus HTML lösen, Angaben zum Tier erkennen und gegen die Kriterien prüfen."""
import datetime as dt
import html
import re
import urllib.parse

# ---------- HTML ----------

_WEG = re.compile(r"<!--.*?-->|<(script|style|nav|header|footer|form|noscript|textarea|svg|select)\b.*?</\1\s*>", re.S | re.I)
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr|td|th|table|section|article|dt|dd|dl|figure|title)\b[^>]*>", re.I)


def text_zeilen(quelle):
    # Zeilenumbrüche im Quelltext sind in HTML nur Leerzeichen
    t = _BLOCK.sub("\n", re.sub(r"\s+", " ", _WEG.sub("<br>", quelle)))
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return putze(t.split("\n"))


def putze(zeilen):
    """Unsichtbare Zeichen und überflüssige Leerzeichen entfernen."""
    return [z for z in (" ".join(re.sub("[\xad\u200b-\u200d\ufeff]", "", zeile).split()) for zeile in zeilen) if z]


def paare_beschriftungen(zeilen):
    """Tabellen, die erst alle Beschriftungen und dann alle Werte liefern: "Alter:", "Rasse:", "2 J.", "Mix"."""
    aus, i = [], 0
    while i < len(zeilen):
        n = 0
        while i + n < len(zeilen) and re.fullmatch(r"[A-ZÄÖÜ][^:]{2,25}:", zeilen[i + n]):
            n += 1
        werte = zeilen[i + n:i + 2 * n]
        if n >= 3 and len(werte) == n and all(len(w) < 80 for w in werte):
            aus += [f"{b} {w}" for b, w in zip(zeilen[i:i + n], werte)]
            i += 2 * n
        else:
            aus.append(zeilen[i])
            i += 1
    return aus


def links(basis, quelle):
    """{absolute URL: Linktext} für HTML-Seiten und XML-Sitemaps, nur dieselbe Website."""
    ziel = {}
    if "<urlset" in quelle[:3000]:
        paare = [(u, "") for u in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", quelle)]
    else:
        paare = re.findall(r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', quelle, re.S | re.I)
    rechner = urllib.parse.urlsplit(basis).netloc.removeprefix("www.")
    for adresse, text in paare:
        try:
            url = urllib.parse.urljoin(basis, html.unescape(adresse).strip()).split("#")[0]
            teile = urllib.parse.urlsplit(url)
        except ValueError:
            continue
        if teile.scheme not in ("http", "https") or teile.netloc.removeprefix("www.") != rechner or "{" in url:
            continue
        text = " ".join(text_zeilen(text))[:120]
        ziel[url] = ziel.get(url) or text
    return ziel


def bild_kandidaten(basis, quelle):
    funde = re.findall(r'<meta[^>]*property=["\']og:image["\'][^>]*content=["\']([^"\']+)', quelle, re.I)
    for img in re.findall(r"<img\b[^>]*>", quelle, re.I):
        for attribut in ("data-src", "data-lazy-src", "data-orig-file", "src"):
            m = re.search(rf'\s{attribut}=["\']([^"\']+)', img)
            if m and not m.group(1).startswith("data:"):
                funde.append(m.group(1))
                break
    # Bildergalerien, die Fotos nur verlinken oder als Hintergrund setzen
    funde += re.findall(r'(?:href=|url\()["\']?([^"\')\s]+\.(?:jpe?g|webp))', quelle, re.I)
    aus = []
    for f in funde:
        try:
            url = urllib.parse.urljoin(basis, html.unescape(f).strip())
        except ValueError:
            continue
        if (url.startswith("http") and url not in aus
                and not re.search(r"\.svg|\.gif|logo|icon|emoji|platzhalter|placeholder|spenden|banner", url, re.I)):
            aus.append(url)
    return aus[:20]


# ---------- Angaben erkennen ----------

MONATE = {m: i for i, m in enumerate(
    "januar februar märz april mai juni juli august september oktober november dezember".split(), 1)} | {
    "jänner": 1, "jän": 1, "jan": 1, "feber": 2, "feb": 2, "mär": 3, "apr": 4, "jun": 6, "jul": 7,
    "aug": 8, "sep": 9, "sept": 9, "okt": 10, "nov": 11, "dez": 12}
_MONAT = "|".join(sorted(MONATE, key=len, reverse=True))
_JAHR = r"(?:19|20)\d\d"


def _zahl(s):
    return float(s.replace(",", "."))


def _datum(text, heute):
    """Erstes Datum im Text als Alter in Jahren."""
    m = (re.search(rf"\b(?P<j>{_JAHR})-(?P<m>\d\d)-\d\d", text)
         or re.search(rf"\b\d{{1,2}}\.\s?(?P<m>\d{{1,2}})\.\s?(?P<j>{_JAHR}|\d\d)\b", text)
         or re.search(rf"\b(?P<m>\d{{1,2}})\s?[/.]\s?(?P<j>{_JAHR})\b", text)
         or re.search(rf"\b(?P<n>{_MONAT})\.?\s*(?P<j>{_JAHR})\b", text, re.I)
         or re.search(rf"\b(?P<j>{_JAHR})\b", text))
    if not m:
        return None
    g = m.groupdict()
    jahr = int(g["j"]) + (2000 if len(g["j"]) == 2 else 0)
    monat = MONATE[g["n"].lower()] if g.get("n") else int(g.get("m") or 7)
    if not 1 <= monat <= 12:
        return None
    alter = (heute.year - jahr) + (heute.month - monat) / 12
    if -0.6 <= alter <= 60:
        return max(alter, 0.0)
    return None


def alter_jahre(text, heute):
    # "Alter: November 2024", aber nicht "Alter: 2 Jahre (Stand 2026)"
    m = re.search(r"^alter:\s*(.{4,28})", text, re.I | re.M)
    if m and not re.search(r"\d\s*(?:jahr|monat|woche)", m.group(1), re.I) and (a := _datum(m.group(1), heute)) is not None:
        return a
    m = re.search(r"\b(geburtsdatum|geburtstag|geb\.|geboren|gebohren|geburtsjahr|jahrgang)\W*(?:am|im|ca\.?|ungefähr|etwa|um|\s|:)*", text, re.I)
    if m and (a := _datum(text[m.end():m.end() + 28], heute)) is not None:
        return a
    m = re.search(rf"({_JAHR})\s+gebor", text, re.I)
    if m and (a := _datum(m.group(1), heute)) is not None:
        return a
    m = re.search(r"\bgeb(?:oren|\.)", text, re.I)
    if m and (a := _datum(text[max(0, m.start() - 45):m.start()][::1], heute)) is not None:
        return a
    m = re.search(r"(\d{1,2}(?:[,.]\d)?)\s*(?:-\s*\d{1,2}\s*)?(jahre?n?|monate?n?|wochen)\b(?:\s+(?:alt|jung))?", text, re.I)
    if m:
        davor = text[max(0, m.start() - 22):m.start()].lower()
        if not re.search(r"\b(ab|seit|vor|über|unter|nach)\s*(ca\.?\s*)?$", davor):
            teiler = {"j": 1, "m": 12, "w": 52}[m.group(2)[0].lower()]
            a = _zahl(m.group(1)) / teiler
            return a if a <= 60 else None
    return None


def geschlecht(text):
    m = re.search(r"\b(männlich|männchen|rüden?|\w*rüde|kater|kastrierter|männl\.?)\b"
                  r"|\b(weiblich|weibchen|\w*hündin|kätzin|kastrierte|weibl\.?|\w*dame)\b", text, re.I)
    return "" if not m else "männlich" if m.group(1) else "weiblich"


def hoehe_cm(text):
    m = (re.search(r"(?:schulterhöhe|widerristhöhe|ausgewachsen|größe|höhe|\bsh)\W{0,3}(?:ca\.?|etwa|von|\s)*(\d{2,3})\s*(?:(?:-|–|bis)\s*\d+\s*)?cm", text, re.I)
         or re.search(r"größe\W{0,3}[^\n\d]{0,25}\(?(?:ca\.?\s*)?(\d{2,3})\s*(?:(?:-|–|bis)\s*\d+\s*)?cm", text, re.I)
         or re.search(r"\b(\d{2,3})\s*cm\s*(?:hoch|groß|schulterhöhe)", text, re.I))
    return int(m.group(1)) if m and 10 <= int(m.group(1)) <= 110 else None


# Geschätzte Schulterhöhe für "kniehoch" & Co. und für Rassen mit eindeutiger Größe
_KNIE = [(r"(?:knapp|etwas)\s+unter\s+knie", 45), (r"unter\s+knie", 40), (r"(?:knapp|etwas)\s+über\s+knie", 54),
         (r"über\s+knie", 59), (r"hüfthoch", 70), (r"kniehoch", 50)]
_GROSSE_RASSEN = (r"kangal|cane corso|dobermann|rottweiler|schäfer|malino|husky|wolfsh|dogge\b|mastiff|mastino|akita|herdenschutz"
                  r"|labrador|retriever|ridgeback|weimaraner|bernhardiner|berner|setter|leonberger|neufundländer|owtscharka|dogo")
_KLEINE_RASSEN = r"malteser|chihuahua|yorkshire|zwerg|rehpinscher|pekinese|havaneser|bolonka|papillon"


def hoehe_geschaetzt(text, rasse):
    """(cm, Grundlage) oder (None, ""), wenn keine Zentimeter angegeben sind."""
    m = re.search(r"^gewicht:\s*(?:ca\.?\s*)?(\d{1,2}(?:[.,]\d+)?)\s*(?:kg|kilo)", text, re.I | re.M)
    if m and 0 < _zahl(m.group(1)) <= 6:   # so leichte Hunde sind deutlich unter Keksis Größe
        return 28, "nach Gewicht"
    if m := re.search(r"(?:größe|höhe)\s*:?[^\n]{0,40}", text, re.I):
        for muster, cm in _KNIE:
            if re.search(muster, m.group(0), re.I):
                return cm, "laut Text"
    if re.search(_KLEINE_RASSEN, rasse, re.I):
        return 25, "laut Rasse"
    if re.search(_GROSSE_RASSEN, rasse, re.I):
        return 62, "laut Rasse"
    return None, ""


def groesse(text):
    if cm := hoehe_cm(text):
        return "klein" if cm < 40 else "groß" if cm >= 56 else "mittel"
    m = re.search(r"größe\W{0,3}[^.\n]{0,20}?\b(klein|mittel|groß|kniehoch)", text, re.I)
    if m:
        w = m.group(1).lower()
        return "mittel" if w == "kniehoch" else w
    m = re.search(r"(?:gewicht|wiegt)\W{0,3}(?:ca\.?|etwa|derzeit|\s)*(\d{1,2}(?:[.,]\d+)?)\s*(?:-\s*\d+\s*)?(?:kg|kilo|$)", text, re.I | re.M)
    if m and _zahl(m.group(1)) > 0:
        kg = _zahl(m.group(1))
        return "klein" if kg < 12 else "groß" if kg >= 26 else "mittel"
    m = re.search(r"\b(klein|mittelgroß|groß)(?:er|e|es)\s+(?:\w+\s+){0,2}\w*(?:hund|hündin|rüde|mischling)", text, re.I)
    if m:
        return {"klein": "klein", "mittelgroß": "mittel", "groß": "groß"}[m.group(1).lower()]
    return ""


_THEMEN = {
    "kinder": r"\bkind(?:er|ern|erhaushalt|erfreundlich)?\b|kleinkind|kinderhaushalt|teenager",
    "hunde": r"artgenossen|\b(?:mit|andere[nr]?|zu)\s+(?:\w+\s+)?hunden?\b|^hunde\b|hunde\s*:|zweithund|ersthund|\bkeine\s+(?:anderen\s+)?hunde\b",
    "katzen": r"\bkatzen?\b|\bsamtpfoten\b",
}
_UNKLAR = re.compile(r"unbekannt|nicht bekannt|nicht getestet|siehe|keine (?:info|angabe|erfahrung)|wissen wir nicht|\?", re.I)
_NEIN = re.compile(r"\bnein\b|\bnicht\b|\bkeine[nrms]?\b|\bohne\b|unverträglich|unfreundlich|jagdtrieb|einzel(?:hund|katze|haltung|prinz)", re.I)
_BEDINGT = re.compile(r"sympathie|bedingt|\bab\s+(?:ca\.?\s*)?\d+|größere|ältere|standfest|teilweise|teenager|jugendlich|kennenlern|gewöhnung|manche|je nach", re.I)
_JA = re.compile(r"\bja\b|verträg|versteh|\bmag\b|\bliebt?\b|möglich|geeignet|freundlich|\bkennt\b|problemlos|gerne?\b|\bgut\b|gewöhnt|kein problem", re.I)


# "freut sich wie ein kleines Kind", "einer von vielen Hunden", "zwischen all den anderen Hunden": keine Verträglichkeit
_REDENSART = re.compile(r"\bwie (?:ein|eine|bei) (?:\w+ )?kind(?:er|ern)?\b|\b(?:von (?:so )?vielen|gehört (?:nicht )?zu den)\b[^,.]*\bhunden"
                        r"|\bzwischen\b[^,.]*\bhunden", re.I)
_PAAR = r"(?:kinder|kindern|hunde|hunden|katzen|artgenossen|anderen (?:hunden|katzen|tieren))"
_BESCHRIFTUNG = re.compile(rf"^(?:verträglich(?:keit)? mit {_PAAR}|mit {_PAAR} verträglich|{_PAAR}(?: im (?:selben )?haushalt)?(?: möglich)?)", re.I)


def _aussagen(zeilen):
    """Zerlegt in Satzteile; eine Beschriftung ohne Wert wird mit der Folgezeile verbunden."""
    for i, z in enumerate(zeilen):
        if len(z) < 80 and (m := _BESCHRIFTUNG.match(z)):
            wert = z[m.end():].strip(" :")
            if not wert and i + 1 < len(zeilen) and len(zeilen[i + 1]) < 60:
                yield f"{z} {zeilen[i + 1]}", True
                continue
            if wert and ":" not in z and "," not in z and "|" not in z:
                yield z, True
                continue
        for teil in re.split(r"(?<=[a-zäöüß)])[.!]\s|[|;•]|,\s(?=\w+\s*(?:ab|nach|nicht|:|ja|nein))", z):
            yield teil, bool(re.match(r"^[^.]{3,45}:\s*\S", teil))


def vertraeglich(zeilen, thema, art):
    """'ja', 'nein', 'bedingt' oder '' (keine klare Angabe). Steckbrief-Angaben gehen vor Fließtext."""
    muster = _THEMEN[thema]
    if thema == "katzen" and art == "Katze":
        muster = r"artgenossen|\bandere[nr]?\s+katzen?\b|zweitkatze|einzelkatze|einzelhaltung"
    elif thema == "hunde" and art == "Katze":
        muster = muster.replace("artgenossen|", "")
    muster = re.compile(muster, re.I)
    im_text = []
    for aussage, steckbrief in _aussagen(zeilen):
        m = muster.search(aussage)
        if not m or len(aussage) > 400 or _REDENSART.search(aussage):
            continue
        umfeld = aussage[max(0, m.start() - 70):m.end() + 60]
        wert = ("" if _UNKLAR.search(umfeld) else
                "ja" if re.search(r"(?:kein problem|:\s*ja\b)", umfeld, re.I) and not _BEDINGT.search(umfeld) else
                "nein" if _NEIN.search(umfeld) else
                "bedingt" if _BEDINGT.search(umfeld) else
                "ja" if _JA.search(umfeld) else None)
        if wert is None:
            continue
        if steckbrief:
            return wert
        im_text.append(wert)
    for wert in ("nein", "bedingt", "ja"):   # im Zweifel die vorsichtigere Aussage
        if wert in im_text:
            return wert
    return ""


_ARTEN = {
    "Kleintier": r"kaninchen|hase\b|meerschwein|hamster|ratte|\bmaus\b|frettchen|sittich|papagei|vogel|vögel|taube|schildkröte|schlange|degu|chinchilla|gecko|huhn|hühner|ziege|schaf\b|pferd|kleintier|bartagame|kornnatter",
    "Hund": r"\bhunde?\b|hündin|rüde|welpe|terrier|schäfer|retriever|pinscher|dackel|husky|malteser|chihuahua|labrador|pudel|spitz\b",
    "Katze": r"\bkatzen?\b|\bkater|kätz|kurzhaar|langhaar|\bekh\b|\behk\b|wohnungskatze|freigang|freigänger",
}


def tierart(text):
    """Für Tierheime ohne getrennte Listen: die am häufigsten genannte Tierart."""
    treffer = {a: len(re.findall(m, text, re.I)) for a, m in _ARTEN.items()}
    beste = max(treffer, key=treffer.get)
    return beste if treffer[beste] else "Unbekannt"


def ist_suchmeldung(zeilen):
    """Vermisst- und Fundmeldungen von Privatpersonen sind keine Vergabetiere."""
    return any(re.match(r"(?:kategorie\s*)?(?:fund- & verlusttiere|vermisst|zugelaufen|fundtiere?$|verlusttiere?$)", z, re.I)
               for z in zeilen[:12]) or any(
        a == "Kategorie" and b.startswith("Fund- & Verlust") for a, b in zip(zeilen, zeilen[1:]))


def erkenne(tier, heute):
    """Macht aus den Rohdaten eines Tiers strukturierte Angaben. None = nicht (mehr) zu vergeben."""
    titel = re.split(r"\s+[|»–-]\s+(?=[^|»–]*(?:tier|arche|pfoten|animal care|hung\(a\)ry))", tier.get("titel") or "", maxsplit=1, flags=re.I)[0].strip()
    linktext = re.sub(r"^lerne\s+|\s+kennen$", "", tier.get("linktext") or "", flags=re.I)
    zeilen = putze(tier.get("zeilen", []))
    ende = next((i for i, z in enumerate(zeilen) if re.match(r"weitere \w+anzeigen", z, re.I)), None)
    zeilen = zeilen[:ende]
    kopf = f"{titel} {linktext[:60]}"
    volltext = "\n".join(zeilen)

    if re.search(r"\b(vermittelt|vergeben|verstorben|adoptiert)\b", kopf, re.I) or \
            re.search(r"(?:bereits|schon)\s+(?:vergeben|vermittelt)|vermittlung (?:ausgesetzt|pausiert)", volltext, re.I):
        return None
    if re.search(r"\b(vermisst|entlaufen|zugelaufen|zugeflogen)\b", kopf, re.I) or \
            ist_suchmeldung(zeilen):
        return None

    name = linktext if "tier_detail" in (tier.get("titel") or "").lower() else titel or linktext
    name = re.sub(r"\s*[–-]\s*(privatvermittlung|in vermittlung|pflegestelle|reserviert).*$", "", name, flags=re.I).strip()
    name = (name or "Ohne Namen")[:70]
    if name.isupper() or name.islower():
        name = name.title()

    art = tier.get("art") or "Unbekannt"
    if art == "Unbekannt":
        kat = re.search(r"\bKategorie\s+(Hund|Katze|Kleintier)", volltext, re.I)
        art = kat.group(1).capitalize() if kat else tierart(volltext)

    # Vorspann bis zum Namen überspringen, damit die Kurzbeschreibung beim Tier beginnt
    saetze = [z for z in zeilen[1:] if len(z) > 60 and not re.search(r"cookie|öffnungszeiten|datenschutz|newsletter|@"
                                                          r"|bei interesse|vergabezeiten|bereits vor der übernahme|●|verträglich|^bewegungsbedürfnis|^für genauere daten", z, re.I)]
    kurz = re.sub(r"^(?:charakter|beschreibung:?)\s+(?=[A-ZÄÖÜ])", "", saetze[0], flags=re.I) if saetze else ""
    if len(kurz) > 260:
        kurz = kurz[:260].rsplit(" ", 1)[0] + " …"

    m = re.search(r"^rasse\s*:?\s*(.{0,60})$", volltext, re.I | re.M)
    rasse = ""
    if m:
        rasse = m.group(1).strip()
        if not rasse:
            i = next(i for i, z in enumerate(zeilen) if re.match(r"^rasse\s*:?\s*$", z, re.I))
            rasse = zeilen[i + 1][:60] if i + 1 < len(zeilen) else ""

    if not rasse and len(zeilen) > 2 and zeilen[2] == titel != zeilen[1] and len(zeilen[1]) < 60:   # TierQuarTier
        rasse = zeilen[1]
    if re.fullmatch(r"\d+ von \d+", rasse):   # Animal Care: Blätterleiste, Name, Rasse
        rasse = re.split(r"\s+(?:Rüde|Hündin|geb\.)", zeilen[3])[0][:60] if len(zeilen) > 3 else ""
    if not rasse and (m := re.search(r"^(?:Art:\s*(.{3,50})|(.{3,50}?),\s*[\d,]+\s*(?:Jahre?|J\.?|Monate?)\b.*)$", volltext, re.M)):
        rasse = (m.group(1) or m.group(2)).strip()
        rasse = "" if re.search(r"\d", rasse) else rasse

    m = re.search(r"^(?:aufenthaltsort|herkunft & betreuung):\s*(.{3,60})$", volltext, re.I | re.M)
    ort = re.sub(r"\s*Online seit.*$", "", m.group(1)).strip() if m else ""
    suchtext = f"{kopf}\n{volltext}"
    return {
        "name": name, "ort": ort, "art": art, "rasse": rasse,
        "geschlecht": geschlecht(suchtext),
        "alter": None if (a := alter_jahre(volltext, heute)) is None else round(a, 1),
        "groesse": groesse(volltext) if art == "Hund" else "",
        "cm": hoehe_cm(volltext) if art == "Hund" else None,
        "cm_ca": hoehe_geschaetzt(volltext, f"{rasse} {name}") if art == "Hund" else (None, ""),
        "kinder": vertraeglich(zeilen, "kinder", art),
        "hunde": vertraeglich(zeilen, "hunde", art),
        "katzen": vertraeglich(zeilen, "katzen", art),
        "privat": bool(re.search(r"privatvermittlung|vermittlungshilfe|\bprivat\b", suchtext[:600], re.I)),
        "reserviert": bool(tier.get("reserviert") or re.search(r"reserviert|in vermittlung", kopf, re.I)),
        "bild": (tier.get("bilder") or [""])[0], "kurz": kurz, "volltext": suchtext,
    }


# ---------- Bewertung ----------

def bewerte(tier, kriterien):
    """(Punkte 0-100, Begründungen, passt?). Unbekannte Angaben zählen halb."""
    s, w = kriterien.get("suche", {}), kriterien.get("stichwoerter", {})
    gruende, werte, passt = [], [], True

    def pruefe(bezeichnung, erfuellt):
        nonlocal passt
        if erfuellt is None:
            werte.append(0.5)
            gruende.append(["?", f"{bezeichnung}: keine Angabe"])
            passt = passt and not s.get("nur_eindeutige")
        else:
            werte.append(float(erfuellt))
            gruende.append(["+" if erfuellt >= 1 else "~" if erfuellt else "-", bezeichnung])
            passt = passt and erfuellt > 0

    if arten := s.get("tierarten"):
        pruefe(f"Tierart {tier['art']}", None if tier["art"] == "Unbekannt" else tier["art"] in arten)
    if laender := s.get("bundeslaender"):
        pruefe(tier["land"], tier["land"] in laender)
    if (g := s.get("geschlecht", "egal")) != "egal":
        pruefe(tier["geschlecht"] or "Geschlecht", tier["geschlecht"] == g if tier["geschlecht"] else None)
    unten, oben = s.get("alter_min") or 0, s.get("alter_max") or 0
    if unten or oben:
        a = tier["alter"]
        pruefe("Alter", None if a is None else a >= unten and (not oben or a <= oben))
    if (gr := s.get("groessen")) and tier["art"] == "Hund":
        pruefe(f"Größe {tier['groesse']}".strip(), tier["groesse"] in gr if tier["groesse"] else None)
    cm_min, cm_max = s.get("groesse_cm_min") or 0, s.get("groesse_cm_max") or 0
    if (cm_min or cm_max) and tier["art"] == "Hund":
        if tier["cm"]:
            pruefe(f"{tier['cm']} cm", tier["cm"] >= cm_min and (not cm_max or tier["cm"] <= cm_max))
        elif tier["cm_ca"][0]:   # Schätzung: knapp daneben zählt halb, weit daneben schließt aus
            cm, quelle = tier["cm_ca"]
            daneben = max(cm_min - cm, cm - cm_max if cm_max else 0, 0)
            pruefe(f"ca. {cm} cm ({quelle})", 1 if not daneben else 0.5 if daneben <= 3 else 0)
        else:   # ohne Zentimeter nur ausschließen, was als Größenklasse sicher nicht passt
            zu_gross = tier["groesse"] == "groß" and cm_max and cm_max < 56
            zu_klein = tier["groesse"] == "klein" and cm_min >= 40
            pruefe("Größe in cm", False if zu_gross or zu_klein else None)
    for feld, wem in (("kinder", "Kindern"), ("hunde", "Hunden"), ("katzen", "Katzen")):
        if s.get(f"mit_{wem.lower()}"):
            pruefe(f"Verträglich mit {wem}"
                   + (" (bedingt)" if tier[feld] == "bedingt" else ""),
                   {"ja": 1, "bedingt": 0.6, "nein": 0, "": None}[tier[feld]])
    if tier["privat"] and not s.get("privatvermittlung", True):
        passt = False
        gruende.append(["-", "Privatvermittlung"])

    text = tier["volltext"].lower()
    for wort in w.get("ausschluss", []):
        if wort.lower() in text:
            passt = False
            gruende.append(["-", f"enthält „{wort}“"])
    grund = sum(werte) / len(werte) if werte else 1.0
    if bonus := w.get("bonus", []):
        treffer = [t for b in bonus if (t := next((x for x in b.split("|") if x.lower() in text), None))]
        gruende += [["+", f"„{b}“"] for b in treffer]
        grund = 0.7 * grund + 0.3 * len(treffer) / len(bonus)
    for eintrag in w.get("malus", []):
        if t := next((x for x in eintrag.split("|") if x.lower() in text), None):
            grund -= 0.1
            gruende.append(["~", f"Abzug: „{t}“"])
    grund = max(grund, 0)
    if tier["reserviert"]:
        grund *= 0.6
        gruende.append(["~", "reserviert / in Vermittlung"])
    return round(100 * grund), gruende, passt

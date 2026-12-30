"""Prüft die Texterkennung an typischen Formulierungen: python test_auswertung.py"""
import datetime as dt
import unittest

from auswertung import alter_jahre, bewerte, erkenne, geschlecht, groesse, hoehe_cm, links, paare_beschriftungen, text_zeilen, vertraeglich

H = dt.date(2026, 12, 29)


class Erkennung(unittest.TestCase):
    def test_alter(self):
        for text, soll in [("Geburtsdatum: Mai 2023", 3.6), ("Geburtsdatum: 01.09.2024", 2.25), ("Geburtsdatum: 04/2019", 7.7),
                           ("geboren wurde ich ca. 2013", 13.4), ("kastrierter Rüde, geb. 2016", 10.4), ("Alter\nca. 3 Jahre", 3),
                           ("Europäische Kurzhaar, 1,5 Jahre", 1.5), ("Zabu ist ein Anfang 2014 geborener Rüde", 12.4),
                           ("der am 13. Mai 2013 zur Welt kam", None), ("Geburtsdatum: 2026-02-25", 0.8), ("Kinder ab 12 Jahren", None)]:
            ist = alter_jahre(text, H)
            if soll is None:
                self.assertIsNone(ist, text)
            else:
                self.assertIsNotNone(ist, text)
                self.assertAlmostEqual(ist, soll, delta=0.6, msg=text)

    def test_geschlecht(self):
        for text, soll in [("Mischling (männlich, kastriert)", "männlich"), ("kleine Mischlingshündin", "weiblich"),
                           ("Mischlingsrüde", "männlich"), ("kastrierter Kater", "männlich"), ("weiblich", "weiblich")]:
            self.assertEqual(geschlecht(text), soll, text)

    def test_groesse(self):
        for text, soll in [("Schulterhöhe\n40 cm", "mittel"), ("Höhe: 40 cm | Gewicht: ca. 15 kg", "mittel"), ("Gewicht: ca. 28 kg", "groß"),
                           ("Größe: knapp über kniehoch", "mittel"), ("Ich bin eine kleine Mischlingshündin", "klein"), ("ein Hund", "")]:
            self.assertEqual(groesse(text), soll, text)

    def test_vertraeglich(self):
        tq = ["Verträglich mit Artgenossen", "Nein", "Verträglich mit Katzen", "Katzen nicht möglich", "Kinder im Haushalt möglich", "Kinder nicht möglich"]
        tirol = ["Wichtige Infos: Katzen nicht bekannt, Kinder ab 12, Hunde nach Sympathie"]
        dech = ["Kinder: siehe Text| Katzen: unbekannt | Hunde: ja"]
        pfote = ["Verträglich mit Kindern: ja", "Verträglich mit Artgenossen: ja"]
        tsa = ["Mit Hunden verträglich: ja, nach Kennenlernphase", "Kinder im selben Haushalt: nein"]
        for zeilen, soll in [(tq, ("nein", "nein", "nein")), (tirol, ("bedingt", "bedingt", "")), (dech, ("", "ja", "")),
                             (pfote, ("ja", "ja", "")), (tsa, ("nein", "bedingt", ""))]:
            ist = tuple(vertraeglich(zeilen, t, "Hund") for t in ("kinder", "hunde", "katzen"))
            self.assertEqual(ist, soll, zeilen)

    def test_steckbrief_in_einer_zeile(self):
        z = ["Verträglich mit Artgenossen Ja", "Verträglich mit Katzen Katzen nicht möglich", "Kinder im Haushalt möglich Kinder je nach Erfahrung"]
        self.assertEqual([vertraeglich(z, t, "Hund") for t in ("hunde", "katzen", "kinder")], ["ja", "nein", "bedingt"])

    def test_unfreundlich_ist_nicht_freundlich(self):
        self.assertEqual(vertraeglich(["Rex begegnet anderen Hunden an der Leine noch sehr unfreundlich."], "hunde", "Hund"), "nein")

    def test_suchmeldung_und_name(self):
        self.assertIsNone(erkenne({"titel": "Pippi", "zeilen": ["Pippi", "Kategorie", "Fund- & Verlusttiere", "Beschreibung"]}, H))
        t = erkenne({"titel": "Tierschutzverein Wiener Neustadt - Tier_detail", "linktext": "CHICCO",
                     "zeilen": ["CHICCO", "Franz. Bulldogge- Yorki Mix, 4 Jahre"]}, H)
        self.assertEqual((t["name"], t["rasse"], t["alter"]), ("Chicco", "Franz. Bulldogge- Yorki Mix", 4))

    def test_vergebene_fallen_weg(self):
        self.assertIsNone(erkenne({"titel": "KLAUS - Tierheim Krems", "linktext": "KLAUS – vermittelt", "zeilen": []}, H))
        self.assertIsNone(erkenne({"titel": "x", "zeilen": ["Achtung! CHEESY ist bereits vergeben !"]}, H))
        # "vermittelt" im Fließtext heißt nicht, dass das Tier vergeben ist
        self.assertIsNotNone(erkenne({"titel": "JUSSI - Tierheim Krems", "art": "Hund", "zeilen": ["Jussi wurde von einem Züchter vermittelt."]}, H))

    def test_bewertung(self):
        t = erkenne({"titel": "Rex", "art": "Hund", "zeilen": ["Verträglich mit Kindern: nein", "Geburtsdatum: 2016"]}, H) | {"land": "Wien"}
        self.assertTrue(bewerte(t, {"suche": {"tierarten": ["Hund"]}})[2])
        self.assertFalse(bewerte(t, {"suche": {"tierarten": ["Katze"]}})[2])
        self.assertFalse(bewerte(t, {"suche": {"mit_kindern": True}})[2])
        t2 = t | {"hunde": "nein", "katzen": "nein"}
        self.assertFalse(bewerte(t2, {"suche": {"mit_hunden": True}})[2])
        self.assertFalse(bewerte(t2, {"suche": {"mit_katzen": True}})[2])
        self.assertFalse(bewerte(t, {"suche": {"alter_max": 5}})[2])
        self.assertTrue(bewerte(t, {"suche": {"mit_katzen": True}})[2])
        self.assertFalse(bewerte(t, {"suche": {"mit_katzen": True, "nur_eindeutige": True}})[2])

    def test_groesse_in_cm(self):
        k = {"suche": {"groesse_cm_min": 33, "groesse_cm_max": 49}}
        for text, soll in [("Schulterhöhe 41 cm", True), ("Schulterhöhe 38 cm", True), ("Schulterhöhe 55 cm", False),
                           ("Gewicht: ca. 35 kg", False), ("Gewicht: ca. 9 kg", True), ("keine Angabe", True),
                           ("Größe: unter kniehoch", True), ("Größe: kniehoch", True), ("Größe: über kniehoch", False), ("Rasse: Kangal", False)]:
            t = erkenne({"titel": "Rex", "art": "Hund", "zeilen": [text]}, H) | {"land": "Wien"}
            self.assertEqual(bewerte(t, k)[2], soll, text)

    def test_malus_zieht_ab_schliesst_nicht_aus(self):
        k = {"stichwoerter": {"malus": ["schüchtern|ängstlich"]}}
        t = erkenne({"titel": "Rex", "art": "Hund", "zeilen": ["Rex", "Ein schüchterner Rüde"]}, H) | {"land": "Wien"}
        self.assertEqual((bewerte(t, k)[0], bewerte(t, k)[2]), (90, True))

    def test_ungarn_steckbriefe(self):
        z = paare_beschriftungen(["Milo", "Geschlecht:", "Alter:", "Größe:", "Rüde", "geb. ca. 11/2024", "mittel (ca. 43cm)", "Text"])
        self.assertEqual(z, ["Milo", "Geschlecht: Rüde", "Alter: geb. ca. 11/2024", "Größe: mittel (ca. 43cm)", "Text"])
        self.assertEqual([hoehe_cm(t) for t in (z[3], "Ausgewachsen: 27 cm und 7 kg", "Größe: 42 cm")], [43, 27, 42])

    def test_html(self):
        self.assertEqual(text_zeilen("<script>x</script><p>A&amp;B</p><p>C</p>"), ["A&B", "C"])
        self.assertEqual(list(links("https://a.at/x/", '<a href="../y/">Y</a><a href="https://b.at/">Z</a><a href="javascript:1">J</a>')), ["https://a.at/y/"])


if __name__ == "__main__":
    unittest.main()

"""Prüft die zweistufige Keksi-Fotobewertung."""
import unittest
from unittest.mock import patch

import bilder


class Fotobewertung(unittest.TestCase):
    def test_erste_abfrage_ist_unveraendert_und_ohne_referenzbilder(self):
        kandidat = {"type": "base64", "media_type": "image/jpeg", "data": "kandidat"}
        antwort = {"erkennbar": True, "keksi": 7, "zottelig": 3, "liebes_gesicht": 2}

        with patch.object(bilder, "_sende", return_value=antwort) as sende:
            bewertung = bilder._frage(kandidat)

        self.assertEqual(bewertung["keksi"], 7)
        inhalt = sende.call_args.args[0]
        self.assertEqual([teil["type"] for teil in inhalt], ["image", "text"])
        self.assertEqual(inhalt[0]["source"], kandidat)
        self.assertEqual(inhalt[1]["text"], bilder.FRAGE)

    def test_kalibrierte_abfrage_enthält_alle_beispiele_und_zielwerte(self):
        referenzen = [(name, wert, {"type": "base64", "media_type": "image/jpeg", "data": name})
                      for name, wert, _ in bilder.REFERENZEN]
        kandidat = {"type": "base64", "media_type": "image/jpeg", "data": "kandidat"}

        with patch.object(bilder, "_sende", return_value={"keksi": 9}) as sende:
            wert = bilder._frage_kalibriert(kandidat, referenzen)

        inhalt = sende.call_args.args[0]
        texte = [element["text"] for element in inhalt if element["type"] == "text"]
        bilder_im_prompt = [element["source"] for element in inhalt if element["type"] == "image"]
        for name, zielwert, _ in bilder.REFERENZEN:
            self.assertIn(f"Kalibrierungsfoto {name}, Zielwert {zielwert}/10:", texte)
        self.assertEqual(len(bilder_im_prompt), 6)
        self.assertEqual(bilder_im_prompt[-1], kandidat)
        self.assertEqual(wert, 9)

    def _bewerte_mit_erstwert(self, erstwert):
        gespeichert = {}
        melde = []

        def lade(url, *_):
            return {"url": url}

        erste_bewertung = {"stand": bilder.STAND, "erkennbar": True, "keksi": erstwert,
                           "zottelig": 2, "liebes_gesicht": 1}
        with patch.dict(bilder.os.environ, {"ANTHROPIC_API_KEY": "test"}, clear=True), \
                patch.object(bilder, "_lade_bild", side_effect=lade) as lade_bild, \
                patch.object(bilder, "_frage", return_value=erste_bewertung.copy()) as frage, \
                patch.object(bilder, "_frage_kalibriert", return_value=9) as kalibriere, \
                patch.object(bilder.time, "sleep"):
            bilder.bewerte_fotos(gespeichert, ["hund"], None, "test", melde.append)
        return gespeichert["hund"], lade_bild, frage, kalibriere

    def test_wert_unter_sieben_ueberspringt_referenzbilder(self):
        bewertung, lade_bild, frage, kalibriere = self._bewerte_mit_erstwert(6)

        self.assertEqual(bewertung["keksi"], 6)
        self.assertEqual(lade_bild.call_count, 1)
        frage.assert_called_once()
        kalibriere.assert_not_called()

    def test_wert_ab_sieben_laedt_referenzen_und_ueberschreibt_nur_keksi(self):
        bewertung, lade_bild, frage, kalibriere = self._bewerte_mit_erstwert(7)

        self.assertEqual(bewertung, {"stand": bilder.STAND, "erkennbar": True, "keksi": 9,
                                     "zottelig": 2, "liebes_gesicht": 1})
        self.assertEqual(lade_bild.call_count, 1 + len(bilder.REFERENZEN))
        frage.assert_called_once()
        kalibriere.assert_called_once()

    def _bewerte_mit_altwert(self, keksi):
        gespeichert = {"hund": {"stand": bilder.VORIGE_STAND, "erkennbar": True, "keksi": keksi,
                                "zottelig": 2, "liebes_gesicht": 1}}
        melde = []

        def lade(url, *_):
            return {"url": url}

        with patch.dict(bilder.os.environ, {"ANTHROPIC_API_KEY": "test"}, clear=True), \
                patch.object(bilder, "_lade_bild", side_effect=lade) as lade_bild, \
                patch.object(bilder, "_frage") as frage, \
                patch.object(bilder, "_frage_kalibriert", return_value=9) as kalibriere, \
                patch.object(bilder.time, "sleep"):
            bilder.bewerte_fotos(gespeichert, ["hund"], None, "test", melde.append)
        return gespeichert["hund"], lade_bild, frage, kalibriere

    def test_bisheriger_wert_unter_sieben_wird_ohne_neubewertung_uebernommen(self):
        bewertung, lade_bild, frage, kalibriere = self._bewerte_mit_altwert(6)

        self.assertEqual(bewertung, {"stand": bilder.STAND, "erkennbar": True, "keksi": 6,
                                     "zottelig": 2, "liebes_gesicht": 1})
        lade_bild.assert_not_called()
        frage.assert_not_called()
        kalibriere.assert_not_called()

    def test_bisheriger_wert_ab_sieben_bekommt_nur_die_kalibrierung(self):
        bewertung, lade_bild, frage, kalibriere = self._bewerte_mit_altwert(8)

        self.assertEqual(bewertung, {"stand": bilder.STAND, "erkennbar": True, "keksi": 9,
                                     "zottelig": 2, "liebes_gesicht": 1})
        self.assertEqual(lade_bild.call_count, len(bilder.REFERENZEN) + 1)
        frage.assert_not_called()
        kalibriere.assert_called_once()


if __name__ == "__main__":
    unittest.main()

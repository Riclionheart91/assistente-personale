"""Esporta e podcast: file validi in Libreria, copione sicuro, permessi, mai file fuori Libreria."""
import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import api_esporta as AE  # noqa: E402
import esporta as EX  # noqa: E402
import libreria as LB  # noqa: E402
import podcast as PC  # noqa: E402
import test_uscita as TU  # noqa: E402


class FakeDb:
    def __init__(self):
        self.kv = TU.KV()

    def kv_get(self, k):
        return self.kv.get(k)

    def kv_set(self, k, v):
        self.kv.set(k, v)


class App(AE.EsportaMixin):
    def __init__(self):
        self.db = FakeDb()
        self.rad = tempfile.mkdtemp()
        self._l = LB.Libreria(self.db.kv_get, self.db.kv_set, self.rad)

    def _lib(self):
        return self._l

    def log(self, *a):
        pass


TESTO = '# Spese\n\n| Voce | Importo |\n|---|---|\n| Luce | 10,5 |\n| Gas | 20 |\n\n- =cmd()\n'


class Esporta(unittest.TestCase):
    def test_formati_validi(self):
        for f, magic in (('pdf', b'%PDF'), ('xlsx', b'PK'), ('docx', b'PK'), ('md', b'#')):
            d, ext, _ = EX.crea(f, 'Spese', TESTO)
            self.assertTrue(d.startswith(magic), f)
            if f in ('xlsx', 'docx'):
                zipfile.ZipFile(io.BytesIO(d)).testzip()

    def test_nessuna_formula_attiva(self):
        d, _, _ = EX.crea('xlsx', 'Spese', '| A |\n|---|\n| =HYPERLINK("x") |\n')
        z = zipfile.ZipFile(io.BytesIO(d))
        xml = ''.join(z.read(n).decode() for n in z.namelist() if 'sheet' in n and n.endswith('.xml'))
        self.assertNotIn('<f>HYPERLINK', xml)

    def test_crea_in_libreria_e_scarica(self):
        a = App()
        self.assertFalse(a.esporta_crea({'testo': TESTO, 'formato': 'pdf'})['ok'])      # serve conferma
        r = a.esporta_crea({'testo': TESTO, 'titolo': 'Spese', 'formato': 'pdf', 'conferma': True})
        self.assertTrue(r['ok'], r)
        vid = r['data']['voce']['id']
        self.assertTrue(a._lib().scarica(vid)['b64'])
        self.assertTrue(a.esporta_crea({'testo': TESTO, 'formato': 'xyz', 'conferma': True})['ok'] is False)

    def test_id_fuori_libreria_rifiutato(self):
        self.assertFalse(App().esporta_crea({'id': 'inesistente', 'formato': 'pdf', 'conferma': True})['ok'])


class Podcast(unittest.TestCase):
    DATI = {'saluto': 'Buongiorno', 'urgenti': [{'titolo': 'Bolletta luce', 'scadenza': '2026-12-22', 'importo': '45,20'}],
            'scadenze': [], 'bozze_pronte': 2, 'agenda': [{'titolo': 'Dentista', 'ora': '10:00'}]}

    def test_privato_ha_importi_sicuro_no(self):
        p = PC.costruisci(self.DATI, 'giorno', 'normale', None, True)
        s = PC.costruisci(self.DATI, 'giorno', 'normale', None, False)
        self.assertIn('45,20', p)
        self.assertNotIn('45,20', s)
        self.assertNotIn('€', s)

    def test_sezioni_spente_e_durata(self):
        t = PC.costruisci(self.DATI, 'giorno', 'breve', ['bozze'], True)
        self.assertNotIn('Bolletta', t)
        self.assertIn('bozze', t)
        self.assertLess(len(PC.costruisci(self.DATI, 'giorno', 'breve').split()), len(PC.costruisci(self.DATI, 'giorno', 'lunga').split()) + 1)

    def test_blocchi(self):
        b = PC.blocchi('Una frase. ' * 400, 500)
        self.assertTrue(all(len(x) <= 500 for x in b))

    def test_prefs_validate(self):
        a = App()
        r = a.podcast_imposta({'durata': 'boh', 'ora_giorno': '25:00', 'altoparlanti': True, 'voce': 'x; rm -rf'})['data']
        self.assertEqual(r['durata'], 'normale')
        self.assertEqual(r['ora_giorno'], '07:30')
        self.assertTrue(r['altoparlanti'])
        self.assertEqual(r['voce'], '')

    def test_altoparlanti_spenti_di_default(self):
        self.assertFalse(App().podcast_altoparlanti()['ok'])


if __name__ == '__main__':
    unittest.main()

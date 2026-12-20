"""Centro permessi (punto 3): livelli per collegamento, controllo unico, registro, profili separati."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import permessi as PM  # noqa: E402
from moduli import Registro  # noqa: E402
import api_permessi as AP  # noqa: E402
sys.path.insert(0, os.path.dirname(__file__))
import test_uscita as TU  # noqa: E402


def _p():
    kv = TU.KV()
    return PM.Permessi(kv.get, kv.set), kv


class Mappa(unittest.TestCase):
    def test_comandi_ai_collegamenti(self):
        for c, k in (('cloud_cerca', 'cloud'), ('mega_stato', 'cloud'), ('archivio_smb_leggi', 'archivio'), ('casa_elenco', 'casa'),
                     ('wallet_cerca', 'soldi'), ('bollette', 'soldi'), ('mail_archivia', 'posta'), ('pratica', 'posta'), ('promemoria', 'calendario'),
                     ('evento', 'calendario')):
            self.assertEqual(PM.connessione_di(c), k, c)
        self.assertIsNone(PM.connessione_di('settings_get'))
        self.assertIsNone(PM.connessione_di('chat'))

    def test_tipi(self):
        self.assertEqual(PM.tipo_di('wallet_cerca'), 'lettura')
        self.assertEqual(PM.tipo_di('mail_cestina'), 'scrittura')
        self.assertEqual(PM.tipo_di('sposta_proponi'), 'proposta')
        self.assertEqual(PM.tipo_di('x_boh', 'lettura'), 'lettura')


class Livelli(unittest.TestCase):
    def test_predefiniti_prudenti_lio_non_scrive(self):
        p, _ = _p()
        p.controlla('wallet_cerca', 'lettura', 'lio')
        with self.assertRaises(PM.NonPermesso):
            p.controlla('wallet_ricategorizza', 'scrittura', 'lio')
        self.assertEqual(p.livello('esterne'), 'lettura')

    def test_nessuno_ferma_tutto_anche_il_pannello(self):
        p, _ = _p()
        p.imposta('posta', 'nessuno')
        for att in ('lio', 'utente'):
            with self.assertRaises(PM.NonPermesso):
                p.controlla('mail', 'lettura', att)

    def test_solo_lettura_ferma_le_scritture_anche_dal_pannello(self):
        p, _ = _p()
        p.imposta('casa', 'lettura')
        p.controlla('casa_elenco', 'lettura', 'utente')
        with self.assertRaises(PM.NonPermesso):
            p.controlla('casa_luce', 'scrittura', 'utente')

    def test_scrittura_con_conferma_permette_a_lio_di_chiedere_scritture(self):
        p, _ = _p()
        p.imposta('soldi', 'scrittura_conferma')
        self.assertEqual(p.controlla('wallet_ricategorizza', 'scrittura', 'lio'), 'soldi')

    def test_valori_non_validi_e_comando_libero(self):
        p, _ = _p()
        with self.assertRaises(ValueError):
            p.imposta('boh', 'lettura')
        with self.assertRaises(ValueError):
            p.imposta('posta', 'tutto')
        self.assertIsNone(p.controlla('settings_get', None, 'lio'))

    def test_registro_con_filtro_e_senza_rumore_di_letture(self):
        p, _ = _p()
        p.controlla('mail', 'lettura', 'lio')
        with self.assertRaises(PM.NonPermesso):
            p.controlla('mail_cestina', 'scrittura', 'lio')
        r = p.registro()
        self.assertEqual([x['esito'] for x in r], ['negato'])
        self.assertEqual(p.registro(conn='casa'), [])
        self.assertEqual(len(p.registro(esito='negato')), 1)


class App(unittest.TestCase):
    def _app(self, kv=None):
        a = TU._App(kv)
        return a

    def test_comandi_e_conferma(self):
        a = self._app()
        self.assertFalse(a.permessi_imposta({'connessione': 'posta', 'livello': 'nessuno'})['ok'])
        self.assertTrue(a.permessi_imposta({'connessione': 'posta', 'livello': 'nessuno', 'conferma': True})['ok'])
        self.assertFalse(a.permessi_imposta({'connessione': 'x', 'livello': 'nessuno', 'conferma': True})['ok'])
        st = a.permessi_stato()['data']['connessioni']
        self.assertEqual({c['id']: c['livello'] for c in st}['posta'], 'nessuno')

    def test_proporre_richiede_lettura_e_proposta(self):
        a = self._app()
        self.assertTrue(a._perm_proponi('mail_archivia'))
        a.permessi_imposta({'connessione': 'posta', 'livello': 'lettura', 'conferma': True})
        self.assertFalse(a._perm_proponi('mail_archivia'))
        self.assertEqual(a.permessi_registro({})['data']['voci'][0]['esito'], 'negato')

    def test_profili_separati(self):
        a, b = self._app(), self._app()
        a.permessi_imposta({'connessione': 'soldi', 'livello': 'nessuno', 'conferma': True})
        self.assertEqual(b._perm().livello('soldi'), 'lettura_proposta')

    def test_senza_esterne_niente_esce(self):
        a = self._app()
        a.permessi_imposta({'connessione': 'esterne', 'livello': 'nessuno', 'conferma': True})
        self.assertEqual(a._ag_gate('openai', 'OpenAI', ['posta'], 'x', '', None), 'no')

    def test_i_comandi_dei_permessi_non_si_bloccano_da_soli(self):
        a = self._app()
        self.assertIsNone(a._perm_controlla('permessi_imposta', 'lio'))
        self.assertIsNone(a._perm_controlla('uscita_rispondi', 'lio'))


if __name__ == '__main__':
    unittest.main()

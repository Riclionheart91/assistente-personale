"""«Cosa so di te»: categorie, dati sensibili, esclusioni, proposte, cancellazione vera, specchio Markdown, comandi."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import memoria as M  # noqa: E402
import api_memoria as AM  # noqa: E402
from anonimizza import classifica  # noqa: E402


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k, dflt=None):
        return self.d.get(k, dflt)

    def set(self, k, v):
        self.d[k] = v


def nuova(kv=None, ripulisci=None, radice=None):
    kv = kv or KV()
    return M.Memoria(kv.get, kv.set, radice, lambda: datetime(2026, 12, 20, 10, 0), classifica, ripulisci), kv


class Motore(unittest.TestCase):
    def test_salva_e_non_duplica(self):
        m, _ = nuova()
        v, _ = m.aggiungi('Mio fratello si chiama Luca', 'persone')
        v2, r = m.aggiungi('mio fratello si chiama luca')
        self.assertEqual(v['id'], v2['id'])
        self.assertEqual(r['esito'], 'esiste')
        self.assertEqual(len(m.voci()), 1)

    def test_password_e_pin_mai_salvati(self):
        m, _ = nuova()
        for t in ('La mia password del wifi e\' abc123', 'il PIN della carta e\' 4821'):
            v, r = m.aggiungi(t)
            self.assertIsNone(v)
            self.assertEqual(r['esito'], 'segreto')
        self.assertEqual(m.voci(), [])

    def test_dato_sensibile_non_in_chiaro(self):
        m, _ = nuova()
        v, r = m.aggiungi('Il mio IBAN e\' IT60X0542811101000000123456')
        self.assertIsNone(v)
        self.assertEqual(r['esito'], 'generica')
        self.assertNotIn('IT60', json.dumps(r))
        self.assertEqual(m.voci(), [])

    def test_personale_segnalato_per_anteprima(self):
        m, _ = nuova()
        self.assertTrue(m.valuta('Il numero di Marco e\' 333 1234567')['personale'])
        self.assertFalse(m.valuta('Preferisco i treni al mattino')['personale'])

    def test_esclusione_toglie_e_blocca(self):
        puliti = []
        m, _ = nuova(ripulisci=puliti.append)
        m.aggiungi('Vado spesso da Zara')
        m.aggiungi('Mi piace il caffe')
        r = m.escludi('zara')
        self.assertEqual(r['tolte'], 1)
        self.assertEqual([v['testo'] for v in m.voci()], ['Mi piace il caffe'])
        self.assertEqual(m.valuta('Compro da Zara')['esito'], 'escluso')
        self.assertTrue(puliti and any('Zara' in x for x in puliti[0]))
        self.assertTrue(m.togli_esclusione('ZARA'))
        self.assertEqual(m.valuta('Compro da Zara')['esito'], 'ok')

    def test_i_prompt_non_vedono_gli_esclusi(self):
        m, kv = nuova()
        m.aggiungi('Vado da Zara')
        kv.set('mem_esclusi', json.dumps(['zara']))      # divieto arrivato dopo
        self.assertEqual(m.testo_prompt(), [])

    def test_proposte_non_si_salvano_da_sole(self):
        m, _ = nuova()
        p = m.proponi('Di solito fai la spesa il sabato', 'abitudini', 'visto 4 volte')
        self.assertEqual(m.voci(), [])
        self.assertIsNone(m.proponi('Di solito fai la spesa il sabato'))
        v = m.proposta_accetta(p['id'])
        self.assertEqual(v['cat'], 'abitudini')
        self.assertEqual(m.proposte(), [])
        p2 = m.proponi('Ti piace il blu')
        self.assertTrue(m.proposta_ignora(p2['id']))
        self.assertEqual(len(m.voci()), 1)

    def test_modifica_e_dimentica_con_dati_derivati(self):
        puliti = []
        m, _ = nuova(ripulisci=puliti.append)
        v, _ = m.aggiungi('Lavoro a Torino')
        m.modifica(v['id'], 'Lavoro a Milano', 'luoghi')
        self.assertEqual(m.voci()[0]['testo'], 'Lavoro a Milano')
        self.assertEqual(m.voci()[0]['cat'], 'luoghi')
        self.assertTrue(m.dimentica(v['id']))
        self.assertEqual(puliti, [['Lavoro a Milano']])
        self.assertFalse(m.dimentica(v['id']))

    def test_migrazione_dal_vecchio_elenco_una_volta(self):
        kv = KV()
        kv.set('memoria_fatti', json.dumps([{'id': 'a1', 'testo': 'Ho un gatto', 'creato': '2026-01-01'}, {'id': 'a2', 'testo': 'la password e\' x', 'creato': ''}]))
        m, _ = nuova(kv)
        self.assertEqual([v['testo'] for v in m.voci()], ['Ho un gatto'])
        m.dimentica('a1')
        m2, _ = nuova(kv)
        self.assertEqual(m2.voci(), [])      # non rientra: la migrazione e' una volta sola

    def test_dimentica_tutto_e_esporta(self):
        puliti = []
        m, kv = nuova(ripulisci=puliti.append)
        m.aggiungi('Ho un gatto', 'abitudini')
        m.escludi('zara')
        md = m.esporta()
        self.assertIn('## Abitudini', md)
        self.assertIn('- Ho un gatto', md)
        self.assertIn('zara', md)
        self.assertEqual(m.dimentica_tutto(), 1)
        self.assertEqual(m.voci(), [])
        self.assertEqual(json.loads(kv.get('memoria_fatti')), [])

    def test_specchio_markdown(self):
        d = tempfile.mkdtemp()
        m, _ = nuova(radice=d)
        v, _ = m.aggiungi('Ho un gatto', 'abitudini')
        p = os.path.join(d, 'memoria', 'abitudini.md')
        self.assertIn('Ho un gatto', open(p, encoding='utf-8').read())
        self.assertIn('abitudini.md', open(os.path.join(d, 'memoria', 'indice.md'), encoding='utf-8').read())
        m.dimentica(v['id'])
        self.assertFalse(os.path.exists(p))

    def test_radice_non_scrivibile_non_rompe(self):
        m, _ = nuova(radice='/proc/niente/qui')
        self.assertIsNotNone(m.aggiungi('Ho un gatto')[0])


class Assist:
    def __init__(self, kv, d):
        self._kv, self._d = kv, d
        self._m = M.Memoria(kv.get, kv.set, d, lambda: datetime(2026, 12, 20, 10, 0), classifica)

    def _mem(self):
        return self._m


class App(AM.MemoriaMixin):
    def __init__(self):
        kv = KV()
        self.db = type('DB', (), {'kv_get': kv.get, 'kv_set': kv.set, 'all': lambda s, q: []})()
        self.assistant = Assist(kv, tempfile.mkdtemp())
        self.log = []

    def registra(self, *a):
        self.log.append(a)


class Comandi(unittest.TestCase):
    def test_serve_conferma_e_anteprima(self):
        a = App()
        self.assertFalse(a.memoria_aggiungi({'testo': 'Ho un gatto'})['ok'])
        self.assertEqual(a.memoria_aggiungi({'testo': 'Ho un gatto', 'anteprima': True})['data']['anteprima']['esito'], 'ok')
        self.assertEqual(a._m().voci(), [])
        self.assertTrue(a.memoria_aggiungi({'testo': 'Ho un gatto', 'cat': 'abitudini', 'conferma': True})['ok'])

    def test_dati_personali_vogliono_conferma_dopo_anteprima(self):
        a = App()
        r = a.memoria_aggiungi({'testo': 'Marco: 333 1234567', 'conferma': True})
        self.assertFalse(r['ok'])
        self.assertTrue(a.memoria_aggiungi({'testo': 'Marco: 333 1234567', 'conferma': True, 'personale_ok': True})['ok'])

    def test_sensibile_salva_solo_nota_generica(self):
        a = App()
        t = 'Il mio IBAN e\' IT60X0542811101000000123456'
        self.assertFalse(a.memoria_aggiungi({'testo': t, 'conferma': True})['ok'])
        r = a.memoria_aggiungi({'testo': t, 'conferma': True, 'solo_generica': True})
        self.assertTrue(r['ok'])
        self.assertNotIn('IT60', json.dumps(a._m().voci()))
        self.assertFalse(a.memoria_aggiungi({'testo': 'la mia password e\' 1234', 'conferma': True, 'solo_generica': True})['ok'])

    def test_elenco_con_voci_derivate_in_sola_lettura(self):
        a = App()
        a.db.kv_set('memorie', json.dumps([{'id': 'm1', 'ambito': 'x', 'regola': 'Firma sempre con Riccardo'}]))
        a._m().aggiungi('Ho un gatto')
        d = a.memoria_elenco()['data']
        nomi = {c['cat']: c['voci'] for c in d['categorie']}
        self.assertTrue(nomi['regole'][0]['sola_lettura'])
        self.assertEqual(d['totale'], 1)

    def test_dimentica_tutto_vuole_due_conferme(self):
        a = App()
        a._m().aggiungi('Ho un gatto')
        self.assertFalse(a.memoria_dimentica_tutto({'conferma': True})['ok'])
        self.assertEqual(len(a._m().voci()), 1)
        self.assertTrue(a.memoria_dimentica_tutto({'conferma': True, 'conferma2': True})['ok'])
        self.assertEqual(a._m().voci(), [])

    def test_escludi_e_proposte(self):
        a = App()
        a._m().aggiungi('Vado da Zara')
        self.assertFalse(a.memoria_escludi({'cosa': 'zara'})['ok'])
        self.assertEqual(a.memoria_escludi({'cosa': 'zara', 'conferma': True})['data']['tolte'], 1)
        p = a._m().proponi('Ti piace il blu')
        self.assertFalse(a.memoria_proposta_accetta({'id': p['id']})['ok'])
        self.assertTrue(a.memoria_proposta_accetta({'id': p['id'], 'conferma': True})['ok'])

    def test_registro_moduli(self):
        mod = AM.modulo_memoria(App())
        nomi = {c.nome for c in mod.comandi}
        self.assertIn('memoria_dimentica_tutto', nomi)
        import moduli
        for n in nomi:
            c = next(x for x in mod.comandi if x.nome == n)
            if c.tipo == moduli.SCRITTURA and c.conferma:
                self.assertIn(n, moduli.CONFERMA_VINCOLANTE)


if __name__ == '__main__':
    unittest.main()

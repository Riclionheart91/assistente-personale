"""Libreria (punto 2): elenco dei file di Lio, anteprima, ricerca, eliminazione sicura (mai file dell'utente)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import libreria as LB  # noqa: E402
import test_uscita as TU  # noqa: E402


def _lib():
    kv = TU.KV()
    rad = tempfile.mkdtemp()
    return LB.Libreria(kv.get, kv.set, rad), rad, kv


def _file(rad, rel, testo='ciao'):
    p = os.path.join(rad, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(testo)
    return rel


class Indice(unittest.TestCase):
    def test_registra_elenca_cerca_e_anteprima(self):
        l, rad, _ = _lib()
        v = l.registra('Bollette luce', 'report', 'ricerca', 'j1', _file(rad, 'salvati/a.md', '# Luce\nconsumo alto'))
        l.registra('Bozza lettera', 'bozza', 'compito', 'j2', _file(rad, 'j2/b.md', 'Gentile fornitore'))
        self.assertEqual(len(l.elenco()), 2)
        self.assertEqual([x['titolo'] for x in l.elenco(q='fornitore')], ['Bozza lettera'])   # cerca anche nel testo
        self.assertEqual([x['titolo'] for x in l.elenco(tipo='report')], ['Bollette luce'])
        self.assertIn('consumo', l.anteprima(v['id'])['testo'])
        self.assertEqual(l.scarica(v['id'])['nome'], 'a.md')

    def test_non_duplica_con_la_stessa_chiave_o_lo_stesso_file(self):
        l, rad, _ = _lib()
        r = _file(rad, 'x/a.md')
        a = l.registra('A', 'report', 'ricerca', 'j', r, chiave='k')
        b = l.registra('A bis', 'report', 'ricerca', 'j', r, chiave='k')
        self.assertEqual(a['id'], b['id'])
        self.assertEqual(len(l.elenco()), 1)

    def test_file_spariti_non_si_mostrano(self):
        l, rad, _ = _lib()
        l.registra('A', 'report', 'ricerca', 'j', _file(rad, 'a.md'))
        os.remove(os.path.join(rad, 'a.md'))
        self.assertEqual(l.elenco(), [])


class Sicurezza(unittest.TestCase):
    def test_non_registra_file_fuori_dalla_cartella(self):
        l, rad, _ = _lib()
        fuori = tempfile.mkdtemp()
        _file(fuori, 'segreto.md', 'dati miei')
        self.assertIsNone(l.registra('X', 'report', 'ricerca', 'j', os.path.join('..', os.path.basename(fuori), 'segreto.md')))
        self.assertIsNone(l.registra('X', 'report', 'ricerca', 'j', os.path.join(fuori, 'segreto.md')))   # assoluto
        self.assertEqual(l.elenco(), [])

    def test_symlink_verso_file_dell_utente_non_si_legge_ne_si_cancella(self):
        l, rad, kv = _lib()
        fuori = tempfile.mkdtemp()
        mio = os.path.join(fuori, 'mio.md')
        open(mio, 'w').write('privato')
        os.symlink(mio, os.path.join(rad, 'link.md'))
        self.assertIsNone(l.registra('L', 'report', 'ricerca', 'j', 'link.md'))
        # anche se una voce manomessa punta fuori, non si legge e non si cancella
        import json
        kv.set(LB.KV_VOCI, json.dumps([{'id': 'l1', 'titolo': 'T', 'tipo': 'nota', 'origine': 'x', 'file': '../mio.md', 'creata': ''}]))
        self.assertEqual(l.anteprima('l1')['testo'], '')
        l.elimina('l1')
        self.assertTrue(os.path.exists(mio))

    def test_elimina_toglie_file_e_voce(self):
        l, rad, _ = _lib()
        v = l.registra('A', 'report', 'ricerca', 'j', _file(rad, 'a.md'))
        self.assertTrue(l.elimina(v['id']))
        self.assertFalse(os.path.exists(os.path.join(rad, 'a.md')))
        self.assertFalse(l.elimina(v['id']))


class App(unittest.TestCase):
    def test_lavori_finiti_entrano_da_soli_e_salva_non_duplica(self):
        a = TU._App()
        j = a._ag_lavori().crea('ricerca', 'Contratto gas', {'domanda': 'x'})
        a._ag_lavori().aggiorna(j['id'], stato='finito', risultato={'testo': 'Il gas costa troppo', 'tipo': 'ricerca'})
        v = a.libreria_elenco({})['data']['voci']
        self.assertEqual([x['titolo'] for x in v], ['Contratto gas'])
        self.assertEqual(len(a.libreria_elenco({})['data']['voci']), 1)          # nessun doppione
        a.agente_salva({'id': j['id']})
        self.assertEqual(len(a.libreria_elenco({})['data']['voci']), 1)
        self.assertIn('gas costa', a.libreria_anteprima({'id': v[0]['id']})['data']['testo'])

    def test_elimina_chiede_conferma_e_i_profili_sono_separati(self):
        a, b = TU._App(), TU._App()
        j = a._ag_lavori().crea('analisi', 'Spese', {})
        a._ag_lavori().aggiorna(j['id'], stato='finito', risultato={'testo': 'ok', 'tipo': 'analisi'})
        vid = a.libreria_elenco({})['data']['voci'][0]['id']
        self.assertEqual(b.libreria_elenco({})['data']['voci'], [])
        self.assertFalse(a.libreria_elimina({'id': vid})['ok'])
        self.assertTrue(a.libreria_elimina({'id': vid, 'conferma': True})['ok'])
        self.assertEqual(a.libreria_elenco({})['data']['voci'], [])


if __name__ == '__main__':
    unittest.main()

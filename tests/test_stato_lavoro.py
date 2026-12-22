"""Stato a livelli e narrazione dei lavori (stato_lavoro.py): livelli, transizioni, mascheramento, limitazione di frequenza, narrazione."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'appdaemon', 'apps', 'mail_assistant'))
import stato_lavoro as SL  # noqa: E402


def job(**k):
    j = {'id': 'j1', 'tipo': 'ricerca', 'titolo': 'Prezzi lavatrici', 'stato': 'in_corso', 'passo_corrente': 'Cerco le offerte migliori oggi', 'progresso': 40}
    j.update(k)
    return j


class Orologio:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class TestLivelli(unittest.TestCase):
    def test_tre_livelli_in_lavoro(self):
        v = SL.livelli(job())
        self.assertEqual(v['stato'], 'lavoro')
        self.assertTrue(v['l1'].startswith('🔎 '))
        self.assertLessEqual(len(v['l1'].split(' ', 1)[1].split()), 4)
        self.assertIn('40%', v['l2'])
        self.assertEqual(v['l3'][-1]['s'], 'corso')
        self.assertEqual([a['id'] for a in v['azioni']], ['annulla'])

    def test_tutti_gli_stati(self):
        att = {'in_coda': 'coda', 'in_corso': 'lavoro', 'serve_te': 'attesa', 'in_pausa': 'pausa', 'finito': 'finito', 'errore': 'errore', 'annullato': 'finito'}
        for raw, atteso in att.items():
            v = SL.livelli(job(stato=raw, errore='boh'))
            self.assertEqual(v['stato'], atteso, raw)
            self.assertTrue(v['l1'] and v['l2'] and v['l3'])
        self.assertIsNone(SL.livelli(None))
        self.assertIsNone(SL.livelli(job(stato='x')))

    def test_attesa_ha_azioni_chiare(self):
        v = SL.livelli(job(stato='serve_te'))
        self.assertEqual([a['id'] for a in v['azioni']], ['apri', 'annulla'])
        self.assertEqual(v['l3'][-1]['s'], 'attesa')

    def test_pausa_solo_per_compiti(self):
        self.assertEqual([a['id'] for a in SL.livelli(job(tipo='compito'))['azioni']], ['pausa', 'annulla'])
        self.assertEqual([a['id'] for a in SL.livelli(job(tipo='compito', stato='in_pausa'))['azioni']], ['riprendi', 'annulla'])
        self.assertEqual(SL.livelli(job(stato='finito'))['azioni'], [])

    def test_annullato_non_e_un_errore(self):
        v = SL.livelli(job(stato='annullato'))
        self.assertEqual(v['stato'], 'finito')
        self.assertIn('Fermato', v['l1'])

    def test_errore_mostra_motivo_mascherato(self):
        v = SL.livelli(job(stato='errore', errore='Fallito su https://shop.it/x?token=ABC123 per a@b.it'))
        self.assertIn('shop.it', v['l2'])
        self.assertNotIn('token', v['l2'])
        self.assertNotIn('a@b.it', v['l2'])
        self.assertLessEqual(len(v['l2']), 80)

    def test_log_da_narrazione(self):
        v = SL.livelli(job(narrazione=[{'t': 'Apro la pagina', 'p': 10}, {'t': 'Leggo la pagina', 'p': 45}], passo_corrente='Riassumo'))
        self.assertEqual([x['t'] for x in v['l3']], ['Apro la pagina', 'Leggo la pagina', 'Riassumo'])
        self.assertEqual([x['s'] for x in v['l3']], ['fatto', 'fatto', 'corso'])


class TestMascheramento(unittest.TestCase):
    def test_url_solo_dominio(self):
        t = SL.maschera('Apro https://www.Esselunga.it/area-personale/ordini?sid=abcdef&x=1 ora')
        self.assertIn('www.esselunga.it/…', t)
        self.assertNotIn('sid', t)
        self.assertNotIn('area-personale', t)

    def test_dati_sensibili(self):
        for sporco, vietato in (('mail a mario@rossi.it', 'mario'), ('IBAN IT60X0542811101000000123456', 'IT60'),
                                ('carta 4111 1111 1111 1111', '4111'), ('password: Segreta1!', 'Segreta'),
                                ('codice a1b2c3d4e5f6a1b2c3d4e5f6a1b2', 'a1b2c3d4e5')):
            self.assertNotIn(vietato, SL.maschera(sporco), sporco)

    def test_testo_normale_resta(self):
        self.assertEqual(SL.maschera('Confronto 12 prodotti a 4,50 €'), 'Confronto 12 prodotti a 4,50 €')
        self.assertEqual(SL.maschera(None), '')

    def test_taglio(self):
        t = SL.maschera('parola ' * 50, 40)
        self.assertLessEqual(len(t), 40)
        self.assertTrue(t.endswith('…'))

    def test_livelli_non_perdono_dati(self):
        v = SL.livelli(job(passo_corrente='Leggo https://x.it/a?k=SEGRETO', frase_progresso='mail a z@y.it'))
        blob = repr(v)
        self.assertNotIn('SEGRETO', blob)
        self.assertNotIn('z@y.it', blob)


class TestFrequenza(unittest.TestCase):
    def test_al_massimo_uno_ogni_due_secondi_e_accorpa(self):
        o = Orologio()
        n = SL.Narratore(o)
        self.assertEqual(len(n.passo(5, 'Apro la pagina')['narrazione']), 1)
        o.t += 0.5
        self.assertEqual(n.passo(10, 'Passo A'), {})
        o.t += 0.5
        self.assertEqual(n.passo(20, 'Passo B'), {})          # accorpato
        o.t += 1.1
        r = n.passo(30, 'Passo C')
        self.assertEqual([x['t'] for x in r['narrazione']], ['Apro la pagina', 'Passo C'])   # A e B accorpati
        self.assertEqual(n.passo(30, 'Passo C'), {})          # stesso testo: niente

    def test_chiudi_scrive_il_sospeso(self):
        o = Orologio()
        n = SL.Narratore(o)
        n.passo(1, 'Uno')
        o.t += 0.1
        n.passo(2, 'Due')
        self.assertEqual(n.chiudi()['narrazione'][-1]['t'], 'Due')
        self.assertEqual(n.chiudi(), {})

    def test_tetto_del_log_e_passo_vuoto(self):
        o = Orologio()
        n = SL.Narratore(o)
        for i in range(60):
            o.t += 3
            n.passo(i, 'Passo %d' % i)
        self.assertEqual(len(n.log), SL.MAX_LOG)
        self.assertEqual(n.passo(1, ''), {})
        self.assertEqual(n.passo(1, None), {})

    def test_il_contesto_dei_lavori_usa_il_narratore(self):
        import agente as AG
        mem = {}
        lav = AG.Lavori(lambda k: mem.get(k), lambda k, v: mem.__setitem__(k, v))
        j = lav.crea('ricerca', 'Prova', {})
        o = Orologio()
        ctx = AG.Contesto(lav, j['id'], 'ricerca', None, orologio=o)
        ctx.avanza(10, 'Apro https://a.it/x?s=1')
        for i in range(5):
            o.t += 0.2
            ctx.avanza(20 + i, 'Passo rapido %d' % i)
        g = lav.get(j['id'])
        self.assertEqual(len(g['narrazione']), 1)
        self.assertNotIn('s=1', repr(g['narrazione']))
        self.assertEqual(g['progresso'], 24)       # il progresso numerico non e' limitato


class TestNarrazione(unittest.TestCase):
    def test_eventi_brevi_e_in_italiano(self):
        j = job(titolo='Confronto lavatrici da incasso con classe energetica A e tante altre parole per allungare')
        for ev, dati in (('inizio', {}), ('avanzamento', {'passo': 'Leggo la pagina', 'pct': 50}), ('scelta', {}), ('pausa', {}),
                         ('fine', {}), ('errore', {'motivo': 'rete assente'})):
            f = SL.narra(j, ev, **dati)
            self.assertTrue(f, ev)
            self.assertLessEqual(len(f), 80, ev)
            self.assertNotIn('\n', f)
        self.assertEqual(SL.narra(j, 'boh'), '')

    def test_avanzamento_con_percentuale_solo_se_utile(self):
        self.assertEqual(SL.narra(job(), 'avanzamento', passo='Leggo', pct=50), 'Leggo · 50%')
        self.assertEqual(SL.narra(job(), 'avanzamento', passo='Leggo', pct=100), 'Leggo')
        self.assertEqual(SL.narra(job(passo_corrente=''), 'avanzamento', passo='', pct=0), 'Vado avanti')

    def test_narrazione_non_porta_dati_grezzi(self):
        f = SL.narra(job(), 'errore', motivo='Errore su https://a.it/p?token=XYZ per x@y.it')
        self.assertNotIn('XYZ', f)
        self.assertNotIn('x@y.it', f)

    def test_naviga_non_cita_la_pagina(self):
        self.assertEqual(SL.narra({'tipo': 'naviga', 'titolo': 'Pagina x.it'}, 'inizio'), 'Apro la pagina e la leggo')


class TestSpesa(unittest.TestCase):
    def vista(self, **k):
        v = {'stato': 'lavoro', 'fase': 'confronto', 'fase_n': 3, 'fasi_tot': 5, 'riga_stato': 'Confronto i prezzi · 3/5', 'errore': '',
             'voci': [{'id': 'v%d' % i, 'stato': 'da_cercare' if i >= 4 else 'da_scegliere'} for i in range(12)],
             'carrello': {'pezzi': 2, 'totale': 62.4, 'totale_txt': '62,40 €'}}
        v.update(k)
        return v

    def test_progresso_come_da_esempio(self):
        j = SL.da_spesa(self.vista())
        v = SL.livelli(j)
        self.assertEqual(v['stato'], 'lavoro')
        self.assertEqual(v['l2'], 'Controllo 4 prodotti su 12 · totale parziale 62,40 €')
        self.assertTrue(v['l1'].startswith('🛒 '))
        self.assertEqual(v['l3'][0]['t'], "Leggo l'inventario")

    def test_scelta_attesa_e_finito(self):
        self.assertEqual(SL.livelli(SL.da_spesa(self.vista(stato='scelta', fase=None, fase_n=0)))['stato'], 'attesa')
        f = SL.livelli(SL.da_spesa(self.vista(stato='riepilogo', fase=None, fase_n=0)))
        self.assertEqual(f['stato'], 'finito')
        self.assertIn('lo paghi tu', f['l2'])
        self.assertEqual(SL.livelli(SL.da_spesa(self.vista(errore='Il negozio non risponde')))['stato'], 'errore')
        self.assertIsNone(SL.da_spesa({'stato': None}))


if __name__ == '__main__':
    unittest.main()

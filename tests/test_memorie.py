"""Test di cronologia con il mittente, memoria dalle correzioni e stato della conversazione. Senza rete."""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import assistant_core as ac  # noqa: E402
from test_panel_api import mail  # noqa: E402

NOW = datetime(2026, 11, 18, 10, 0)


class LLM:
    """IA finta: registra le chiamate e risponde con il testo o il JSON che gli si imposta."""
    def __init__(self):
        self.calls = []
        self.testo = 'Ciao Mario, ok. Riccardo'
        self.json = None

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.calls.append({'system': system, 'prompt': prompt, 'json': want_json})
        if want_json:
            return json.dumps(self.json) if self.json is not None else None
        return self.testo


class Base(unittest.TestCase):
    def setUp(self):
        self.llm = LLM()
        self.t = NOW
        self.sent = []
        self.a = ac.Assistant(ac.DB(':memory:'), self.llm, {'nome': 'Riccardo', 'firma': 'Riccardo'},
                              {'outlook': lambda *x: self.sent.append(x)}, {}, now=lambda: self.t, log=lambda *x: None)
        # prima due mail vecchie (nessuna bozza automatica: l'IA e' ancora muta), poi quella da trattare
        self.llm_off = True
        ids = self.a.ingest('outlook', [
            mail('1', 'Preventivo cucina', 'Ti mando il preventivo.', date='2026-11-02T09:00:00'),
            mail('2', 'Misure', 'Mi servono le misure.', date='2026-11-09T09:00:00'),
            mail('3', 'Sopralluogo', 'Quando possiamo vederci?', date='2026-11-17T09:00:00'),
        ])
        self.pid = ids[-1]
        self.a.ricorda_inviata('mario@esempio.it', 'Re: Preventivo cucina', 'Grazie Mario, ti rispondo giovedi.')
        self.llm.calls.clear()

    def chiavi(self):
        return [m['regola'] for m in self.a._memorie()]


class TestContesto(Base):
    def test_ricevute_e_inviate_senza_la_mail_corrente(self):
        msg = self.a.db.one('SELECT key FROM messaggi WHERE oggetto=?', ('Sopralluogo',))
        c = self.a.contesto_mittente('Mario@Esempio.it', msg['key'])
        self.assertIn('Ultime mail ricevute', c)
        self.assertIn('Preventivo cucina', c)
        self.assertIn('Misure', c)
        self.assertNotIn('Sopralluogo', c)
        self.assertIn('Come hai risposto', c)
        self.assertIn('ti rispondo giovedi', c)

    def test_vuoto_e_altri_indirizzi(self):
        self.assertEqual(self.a.contesto_mittente(''), '')
        self.assertEqual(self.a.contesto_mittente('sconosciuto@altro.it'), '')

    def test_storico_escluso(self):
        self.a.db.q("UPDATE messaggi SET categoria='storico' WHERE oggetto='Misure'")
        self.assertNotIn('Misure', self.a.contesto_mittente('mario@esempio.it'))

    def test_ricorda_inviata_limite_e_indirizzi(self):
        self.a.ricorda_inviata('Mario <mario@esempio.it>, anna@x.it', 'Oggetto', 'Testo')
        n = self.a.db.one("SELECT COUNT(*) n FROM inviate WHERE addr='anna@x.it'")['n']
        self.assertEqual(n, 1)
        self.a.ricorda_inviata('a@b.it', 'x', '   ')  # testo vuoto: niente
        self.assertEqual(self.a.db.one("SELECT COUNT(*) n FROM inviate WHERE addr='a@b.it'")['n'], 0)


class TestBozza(Base):
    def setUp(self):
        super().setUp()
        self.a.db.kv_set('memorie', json.dumps([
            {'id': 'm1', 'ambito': 'globale', 'chiave': '', 'regola': 'REGOLA_GLOBALE'},
            {'id': 'm2', 'ambito': 'mittente', 'chiave': 'mario@esempio.it', 'regola': 'REGOLA_MARIO'},
            {'id': 'm3', 'ambito': 'dominio', 'chiave': 'esempio.it', 'regola': 'REGOLA_DOMINIO'},
            {'id': 'm4', 'ambito': 'mittente', 'chiave': 'altro@x.it', 'regola': 'REGOLA_ALTRO'},
            {'id': 'm5', 'ambito': 'dominio', 'chiave': 'x.it', 'regola': 'REGOLA_ALTRO_DOMINIO'}]))

    def test_bozza_include_contesto_e_regole_giuste(self):
        self.assertTrue(self.a.make_draft(self.pid))
        c = self.llm.calls[-1]
        self.assertIn('Ultime mail ricevute', c['prompt'])
        self.assertIn('Come hai risposto', c['prompt'])
        for r in ('REGOLA_GLOBALE', 'REGOLA_MARIO', 'REGOLA_DOMINIO'):
            self.assertIn(r, c['system'])
        for r in ('REGOLA_ALTRO', 'REGOLA_ALTRO_DOMINIO'):
            self.assertNotIn(r, c['system'])

    def test_regole_per_altro_mittente(self):
        t = self.a._memorie_testo('anna@x.it')
        self.assertIn('REGOLA_GLOBALE', t)
        self.assertIn('REGOLA_ALTRO_DOMINIO', t)
        self.assertNotIn('REGOLA_MARIO', t)
        self.assertNotIn('REGOLA_ALTRO,', t)
        self.assertEqual(self.a._memorie_testo('')[:0], '')
        self.assertIn('REGOLA_GLOBALE', self.a._memorie_testo(''))
        self.assertNotIn('REGOLA_DOMINIO', self.a._memorie_testo(''))

    def test_memorie_corrotte(self):
        self.a.db.kv_set('memorie', 'non json')
        self.assertEqual(self.a._memorie(), [])
        self.a.db.kv_set('memorie', '{"a":1}')
        self.assertEqual(self.a._memorie_testo('a@b.it'), '')

    def test_revise_registra_la_revisione(self):
        bid = self.a.make_draft(self.pid)
        nuova = self.a.revise_draft(bid, 'meno formale')
        self.assertTrue(nuova)
        r = json.loads(self.a.db.kv_get('revisioni:%d' % self.pid))
        self.assertEqual(r['istruzioni'], ['meno formale'])
        self.assertEqual(r['prima'], 'Ciao Mario, ok. Riccardo')
        self.a.revise_draft(nuova, 'piu breve')
        r = json.loads(self.a.db.kv_get('revisioni:%d' % self.pid))
        self.assertEqual(r['istruzioni'], ['meno formale', 'piu breve'])
        self.assertEqual(r['prima'], 'Ciao Mario, ok. Riccardo')  # resta la bozza iniziale

    def test_revise_fallita_non_registra(self):
        bid = self.a.make_draft(self.pid)
        self.llm.testo = ''
        self.assertIsNone(self.a.revise_draft(bid, 'x'))
        self.assertFalse(self.a.db.kv_get('revisioni:%d' % self.pid))

    def test_revisioni_massimo_cinque(self):
        for i in range(7):
            self.a._nota_revisione(self.pid, 'b', 'istr %d' % i)
        r = json.loads(self.a.db.kv_get('revisioni:%d' % self.pid))
        self.assertEqual(len(r['istruzioni']), 5)
        self.assertEqual(r['istruzioni'][-1], 'istr 6')


class TestImpara(Base):
    def _corregge_e_invia(self):
        bid = self.a.make_draft(self.pid)
        nuova = self.a.revise_draft(bid, 'dagli del tu e firma solo con il nome')
        self.llm.calls.clear()
        return nuova, self.a.handle_action('SEND_%d' % nuova)

    def test_invio_impara_al_massimo_tre_regole(self):
        self.llm.json = {'regole': [
            {'ambito': 'globale', 'regola': 'Dai sempre del tu'},
            {'ambito': 'mittente', 'regola': 'Firma solo con il nome'},
            {'ambito': 'dominio', 'regola': 'Chiudi con cordiali saluti'},
            {'ambito': 'globale', 'regola': 'Questa e la quarta'}]}
        _, res = self._corregge_e_invia()
        self.assertTrue(res['ok'])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.llm.calls), 1)
        self.assertIn('dagli del tu', self.llm.calls[0]['prompt'])
        mem = self.a._memorie()
        self.assertEqual(len(mem), 3)
        per = {m['regola']: m for m in mem}
        self.assertEqual(per['Dai sempre del tu']['chiave'], '')
        self.assertEqual(per['Firma solo con il nome']['chiave'], 'mario@esempio.it')
        self.assertEqual(per['Chiudi con cordiali saluti']['chiave'], 'esempio.it')
        self.assertEqual(len({m['id'] for m in mem}), 3)
        # la revisione e' consumata: un secondo invio non richiama l'IA
        self.assertFalse(self.a.db.kv_get('revisioni:%d' % self.pid))
        self.assertEqual(self.a.impara_dalle_modifiche(self.pid, 'mario@esempio.it', 'x'), [])

    def test_nessun_duplicato(self):
        self.a.db.kv_set('memorie', json.dumps([{'id': 'm0', 'ambito': 'globale', 'chiave': '', 'regola': 'dai sempre del tu'}]))
        self.llm.json = {'regole': [{'ambito': 'globale', 'regola': 'Dai sempre del tu'},
                                    {'ambito': 'mittente', 'regola': 'Ciao e basta'},
                                    {'ambito': 'mittente', 'regola': 'ciao e basta'}]}
        self._corregge_e_invia()
        self.assertEqual(sorted(m['regola'] for m in self.a._memorie()), ['Ciao e basta', 'dai sempre del tu'])

    def test_nessuna_revisione_nessuna_chiamata(self):
        bid = self.a.make_draft(self.pid)
        self.llm.calls.clear()
        self.assertTrue(self.a.handle_action('SEND_%d' % bid)['ok'])
        self.assertEqual(self.llm.calls, [])
        self.assertEqual(self.a._memorie(), [])

    def test_risposta_ia_non_valida_o_lista_vuota(self):
        for j in (None, {'regole': []}, {'regole': 'boh'}, {'regole': [{'ambito': 'globale', 'regola': '  '}, 'x']}):
            self.a._nota_revisione(self.pid, 'prima', 'cambia')
            self.llm.json = j
            self.assertEqual(self.a.impara_dalle_modifiche(self.pid, 'mario@esempio.it', 'testo'), [])
        self.assertEqual(self.a._memorie(), [])

    def test_ambito_strano_diventa_mittente_e_senza_indirizzo_globale(self):
        self.a._nota_revisione(self.pid, 'prima', 'cambia')
        self.llm.json = {'regole': [{'ambito': 'boh', 'regola': 'Regola A'}]}
        n = self.a.impara_dalle_modifiche(self.pid, 'Mario Rossi <mario@esempio.it>', 'testo')
        self.assertEqual((n[0]['ambito'], n[0]['chiave']), ('mittente', 'mario@esempio.it'))
        self.a._nota_revisione(self.pid, 'prima', 'cambia')
        self.llm.json = {'regole': [{'ambito': 'mittente', 'regola': 'Regola B'}]}
        n = self.a.impara_dalle_modifiche(self.pid, '', 'testo')
        self.assertEqual((n[0]['ambito'], n[0]['chiave']), ('globale', ''))

    def test_un_errore_nell_imparare_non_blocca_l_invio(self):
        bid = self.a.make_draft(self.pid)
        self.a.impara_dalle_modifiche = lambda *x: 1 / 0
        self.assertTrue(self.a.handle_action('SEND_%d' % bid)['ok'])
        self.assertEqual(len(self.sent), 1)

    def test_invio_ricorda_la_inviata(self):
        bid = self.a.make_draft(self.pid)
        self.a.handle_action('SEND_%d' % bid)
        self.assertEqual(self.a.db.one("SELECT COUNT(*) n FROM inviate WHERE addr='mario@esempio.it'")['n'], 2)

    def test_memorie_massimo_quaranta(self):
        self.a.db.kv_set('memorie', json.dumps([{'id': 'm%d' % i, 'ambito': 'globale', 'chiave': '', 'regola': 'r%d' % i} for i in range(40)]))
        self.a._nota_revisione(self.pid, 'prima', 'cambia')
        self.llm.json = {'regole': [{'ambito': 'globale', 'regola': 'nuova'}]}
        self.a.impara_dalle_modifiche(self.pid, 'mario@esempio.it', 't')
        mem = self.a._memorie()
        self.assertEqual(len(mem), 40)
        self.assertEqual(mem[-1]['regola'], 'nuova')


class TestApiMemorie(Base):
    def setUp(self):
        super().setUp()
        self.a.db.kv_set('memorie', json.dumps([
            {'id': 'm1', 'ambito': 'globale', 'chiave': '', 'regola': 'Prima'},
            {'id': 'm2', 'ambito': 'mittente', 'chiave': 'mario@esempio.it', 'regola': 'Seconda'}]))

    def test_elenco_dal_piu_recente(self):
        r = self.a.api('memorie', {})
        self.assertTrue(r['ok'])
        self.assertEqual([m['id'] for m in r['data']], ['m2', 'm1'])

    def test_elimina_richiede_conferma(self):
        for args in ({'id': 'm1'}, {'id': 'm1', 'conferma': 'true'}, {'id': 'm1', 'conferma': False}):
            self.assertFalse(self.a.api('memoria_elimina', args)['ok'])
        self.assertEqual(len(self.a._memorie()), 2)
        self.assertTrue(self.a.api('memoria_elimina', {'id': 'm1', 'conferma': True})['ok'])
        self.assertEqual([m['id'] for m in self.a._memorie()], ['m2'])
        self.assertTrue(self.a.api('memoria_elimina', {'id': 'inesistente', 'conferma': True})['ok'])
        self.assertEqual(len(self.a._memorie()), 1)


class TestStato(Base):
    def setUp(self):
        super().setUp()
        self.llm.json = {'stato': 'in_attesa', 'motivo': 'Hai risposto, aspetti lui.',
                         'domande_aperte': ['Quando ci vediamo?'], 'promesse': ['Rispondere giovedi']}

    def test_stato_con_ia_e_dati(self):
        r = self.a.api('pratica_stato', {'id': self.pid})
        self.assertTrue(r['ok'])
        self.assertEqual(r['data']['stato'], 'in_attesa')
        self.assertEqual(r['data']['domande_aperte'], ['Quando ci vediamo?'])
        self.assertEqual(r['data']['promesse'], ['Rispondere giovedi'])
        p = self.llm.calls[-1]['prompt']
        self.assertIn('RICEVUTA', p)
        self.assertIn('INVIATA DA RICCARDO', p)
        self.assertIn('ti rispondo giovedi', p)

    def test_cache_oraria(self):
        self.a.stato_conversazione(self.pid)
        self.a.stato_conversazione(self.pid)
        self.assertEqual(len(self.llm.calls), 1)
        self.t = NOW + timedelta(minutes=30)  # stessa ora
        self.a.stato_conversazione(self.pid)
        self.assertEqual(len(self.llm.calls), 1)
        self.a.api('pratica_stato', {'id': self.pid, 'forza': True})
        self.assertEqual(len(self.llm.calls), 2)
        self.t = NOW + timedelta(hours=2)  # ora dopo: ricalcola
        self.a.stato_conversazione(self.pid)
        self.assertEqual(len(self.llm.calls), 3)

    def test_stati_non_validi(self):
        for j in ({'stato': 'boh'}, {'motivo': 'x'}, [1, 2], None):
            self.llm.json = j
            self.assertIsNone(self.a.stato_conversazione(self.pid, True))
            self.assertFalse(self.a.api('pratica_stato', {'id': self.pid, 'forza': True})['ok'])
        self.assertFalse(self.a.db.kv_get('statoconv:%d' % self.pid))  # niente in cache

    def test_id_non_validi_e_pratica_inesistente(self):
        self.assertFalse(self.a.api('pratica_stato', {'id': 'abc'})['ok'])
        self.assertFalse(self.a.api('pratica_stato', {})['ok'])
        self.assertFalse(self.a.api('pratica_stato', {'id': 9999})['ok'])

    def test_ia_spenta(self):
        self.a.settings['usa_ia'] = False
        self.a.db.kv_set('setting:usa_ia', '0')
        self.assertFalse(self.a.api('pratica_stato', {'id': self.pid, 'forza': True})['ok'])

    def test_limiti_liste(self):
        self.llm.json = {'stato': 'concluso', 'motivo': 'x' * 500, 'domande_aperte': ['d'] * 9, 'promesse': ['p'] * 9}
        c = self.a.stato_conversazione(self.pid, True)
        self.assertEqual((len(c['domande_aperte']), len(c['promesse']), len(c['motivo'])), (4, 4, 200))


if __name__ == '__main__':
    unittest.main()

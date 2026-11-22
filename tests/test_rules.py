"""Test delle regole dell'utente: funzioni pure (rules.py), API, ingest e chat. Senza rete."""
import json
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import rules  # noqa: E402
import assistant_core as ac  # noqa: E402
import test_panel_api as tp  # noqa: E402

OGGI = date(2026, 11, 18)


def reg(cond, az, id=1, attiva=True, auto=False, testo='t'):
    return {'id': id, 'testo': testo, 'struttura': {'condizioni': cond, 'azione': az}, 'attiva': attiva, 'auto': auto}


MAIL = {'from_name': 'Mario Rossi', 'from_addr': 'mario@studio.esempio.it', 'subject': 'Fattura n. 12',
        'body': 'Gentile cliente, in allegato la fattura.'}


class TestValida(unittest.TestCase):
    def test_whitelist_scarta_il_resto(self):
        st = rules.valida({'condizioni': {'mittente_contiene': ' Mario Rossi ', 'cosa': 'x', 'dominio': 'non valido'},
                           'azione': {'priorita': 'ALTA', 'invia': True, 'elimina': True, 'cestina': 1}, 'extra': 1})
        self.assertEqual(st, {'condizioni': {'mittente_contiene': 'Mario Rossi'}, 'azione': {'priorita': 'alta'}})

    def test_serve_condizione_e_azione(self):
        self.assertIsNone(rules.valida({'condizioni': {}, 'azione': {'priorita': 'alta'}}))
        self.assertIsNone(rules.valida({'condizioni': {'dominio': 'a.it'}, 'azione': {'invia': True}}))
        self.assertIsNone(rules.valida({'condizioni': {'dominio': 'a.it'}, 'azione': {'priorita': 'urgentissima'}}))
        for x in (None, 'x', [], 3):
            self.assertIsNone(rules.valida(x))

    def test_valori(self):
        a = rules.valida({'condizioni': {'dominio': '@WWW.Esempio.IT'},
                          'azione': {'scadenza_giorni': '7', 'categoria': 'info', 'sposta_in': ' Bollette/ '}})['azione']
        self.assertEqual(a, {'scadenza_giorni': 7, 'categoria': 'info', 'sposta_in': 'Bollette'})
        for sg in (0, 366, True, -3, 'x', 2.5):
            self.assertIsNone(rules.valida({'condizioni': {'dominio': 'a.it'}, 'azione': {'scadenza_giorni': sg}}))
        for c in ('../x', 'a:b', '', 'a/b/c/d/e', 'x' * 130, 'a/../b'):
            self.assertIsNone(rules.valida({'condizioni': {'dominio': 'a.it'}, 'azione': {'sposta_in': c}}))
        self.assertIsNone(rules.valida({'condizioni': {'dominio': 'a.it'}, 'azione': {'ignora': 'true'}}))

    def test_ignora_esclude_il_resto(self):
        a = rules.valida({'condizioni': {'dominio': 'a.it'},
                          'azione': {'ignora': True, 'priorita': 'alta', 'scadenza_giorni': 3, 'sposta_in': 'X'}})['azione']
        self.assertEqual(a, {'ignora': True, 'sposta_in': 'X'})


class TestCorrisponde(unittest.TestCase):
    def test_condizioni_in_and_senza_accenti(self):
        r = reg({'mittente_contiene': 'mario', 'oggetto_contiene': 'FATTURA'}, {'priorita': 'alta'})
        self.assertTrue(rules.corrisponde(r, MAIL))
        r2 = reg({'mittente_contiene': 'mario', 'oggetto_contiene': 'bolletta'}, {'priorita': 'alta'})
        self.assertFalse(rules.corrisponde(r2, MAIL))
        self.assertTrue(rules.corrisponde(reg({'testo_contiene': 'GENTILE'}, {'priorita': 'alta'}), MAIL))
        self.assertTrue(rules.corrisponde(reg({'oggetto_contiene': 'Citta'}, {'priorita': 'alta'}), {'subject': 'La città'}))

    def test_dominio_non_confonde_suffissi(self):
        r = reg({'dominio': 'esempio.it'}, {'priorita': 'alta'})
        self.assertTrue(rules.corrisponde(r, MAIL))
        self.assertFalse(rules.corrisponde(r, {'from_addr': 'a@finto-esempio.it'}))
        self.assertFalse(rules.corrisponde(r, {'from_addr': 'a@esempio.it.truffa.com'}))
        self.assertTrue(rules.corrisponde(r, {'mittente_addr': 'a@esempio.it'}))

    def test_regola_non_valida_non_corrisponde(self):
        self.assertFalse(rules.corrisponde({'condizioni': {}, 'azione': {}}, MAIL))
        self.assertFalse(rules.corrisponde(None, MAIL))


class TestApplica(unittest.TestCase):
    BASE = {'categoria': 'info', 'richiede_risposta': False, 'scadenza': None, 'importo': None, 'score': 0}

    def test_priorita_promuove_a_pratica_e_non_tocca_input(self):
        r = reg({'mittente_contiene': 'mario'}, {'priorita': 'alta'}, testo='la posta di Mario e\' urgente')
        out = rules.applica([r], self.BASE, MAIL, OGGI)
        self.assertEqual((out['priorita'], out['categoria']), ('alta', 'pratica'))
        self.assertEqual(out['etichette'], ["regola: la posta di Mario e' urgente"])
        self.assertEqual(self.BASE, {'categoria': 'info', 'richiede_risposta': False, 'scadenza': None, 'importo': None, 'score': 0})

    def test_scadenza_entro_n_giorni(self):
        r = reg({'testo_contiene': 'fattura'}, {'scadenza_giorni': 7})
        base = dict(self.BASE, categoria='pratica')
        self.assertEqual(rules.applica([r], base, MAIL, OGGI)['scadenza'], date(2026, 11, 25))
        base['scadenza'] = date(2026, 11, 20)  # gia' prima: resta la piu' vicina
        self.assertEqual(rules.applica([r], base, MAIL, OGGI)['scadenza'], date(2026, 11, 20))
        base['scadenza'] = date(2027, 1, 1)
        self.assertEqual(rules.applica([r], base, MAIL, OGGI)['scadenza'], date(2026, 11, 25))

    def test_ignora(self):
        r = reg({'dominio': 'esempio.it'}, {'ignora': True})
        out = rules.applica([r], dict(self.BASE, categoria='pratica', richiede_risposta=True, scadenza=OGGI), MAIL, OGGI)
        self.assertEqual((out['categoria'], out['ignora'], out['scadenza'], out['richiede_risposta']), ('newsletter', True, None, False))

    def test_sposta_solo_indicazione_e_auto(self):
        r = reg({'dominio': 'esempio.it'}, {'sposta_in': 'Bollette'})
        out = rules.applica([r], self.BASE, MAIL, OGGI)
        self.assertEqual((out['sposta_in'], out['sposta_auto']), ('Bollette', False))
        r['auto'] = True
        self.assertTrue(rules.applica([r], self.BASE, MAIL, OGGI)['sposta_auto'])

    def test_regole_spente_o_non_corrispondenti(self):
        off = reg({'dominio': 'esempio.it'}, {'priorita': 'alta'}, attiva=False)
        altra = reg({'dominio': 'altro.it'}, {'priorita': 'alta'}, id=2)
        out = rules.applica([off, altra], self.BASE, MAIL, OGGI)
        self.assertEqual((out['etichette'], out.get('priorita'), out['categoria']), ([], None, 'info'))

    def test_prima_regola_vince(self):
        a = reg({'dominio': 'esempio.it'}, {'priorita': 'bassa'}, id=1)
        b = reg({'dominio': 'esempio.it'}, {'priorita': 'alta'}, id=2)
        self.assertEqual(rules.applica([b, a], self.BASE, MAIL, OGGI)['priorita'], 'bassa')

    def test_descrivi(self):
        d = rules.descrivi({'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'priorita': 'alta', 'sposta_in': 'X'}})
        self.assertIn('Mario', d)
        self.assertIn('alta', d)
        self.assertEqual(rules.descrivi({}), 'Regola non valida.')


RISPOSTA_REGOLA = json.dumps({'condizioni': {'mittente_contiene': 'Mario Rossi'},
                              'azione': {'priorita': 'alta', 'invia': True, 'sposta_in': 'Importanti'}})


class RegolaLLM:
    def __init__(self, regola=RISPOSTA_REGOLA, planner=None):
        self.regola, self.planner, self.visti = regola, planner, []

    def generate(self, system, prompt, want_json=False, purpose='analisi'):
        self.visti.append((system, prompt))
        if 'Trasformi' in system:
            return self.regola
        if purpose == 'chat' and self.planner:
            return self.planner
        return None


def nuova(llm=None):
    a, sent = tp.make(llm or RegolaLLM())
    return a


def salva(a, auto=False, raw=None):
    r = a.api('regola_proponi', {'testo': 'la posta di Mario Rossi e sempre urgente'})
    d = r['data']
    r = a.api('regola_salva', {'testo': d['testo'], 'struttura': raw or d['struttura'], 'conferma': True})
    assert r['ok'], r
    return r['data']['id']


class TestApi(unittest.TestCase):
    def test_proponi_non_salva_e_conta(self):
        a = nuova()
        a.ingest('outlook', [tp.mail('1', 'Ciao', 'Come stai?'), tp.mail('2', 'Altro', 'x', frm='Anna Verdi <a@x.it>')])
        r = a.api('regola_proponi', {'testo': 'la posta di Mario Rossi e sempre urgente'})
        self.assertTrue(r['ok'])
        d = r['data']
        self.assertEqual(d['corrispondenti'], 1)
        self.assertEqual(d['struttura']['azione'], {'priorita': 'alta', 'sposta_in': 'Importanti'})  # 'invia' scartato
        self.assertTrue(d['puo_spostare'])
        self.assertEqual(a.api('regole')['data'], [])

    def test_proponi_senza_ia_o_frase_incomprensibile(self):
        a, _ = tp.make(None)
        self.assertFalse(a.api('regola_proponi', {'testo': 'la posta di Mario e urgente'})['ok'])
        a = nuova(RegolaLLM(regola='{"azione": {"invia": true}}'))
        self.assertIn('Non ho capito', a.api('regola_proponi', {'testo': 'manda una mail a Mario'})['error'])
        self.assertFalse(a.api('regola_proponi', {'testo': 'x'})['ok'])

    def test_dati_sensibili_mascherati_verso_ia(self):
        llm = RegolaLLM()
        a = nuova(llm)
        a.api('regola_proponi', {'testo': 'le mail di mario@esempio.it e IBAN IT60X0542811101000000123456 sono urgenti'})
        sistema, prompt = llm.visti[-1]
        self.assertNotIn('mario@esempio.it', prompt)
        self.assertNotIn('IT60X0542811101000000123456', prompt)

    def test_salva_richiede_conferma_e_valida(self):
        a = nuova()
        st = a.api('regola_proponi', {'testo': 'la posta di Mario Rossi e sempre urgente'})['data']['struttura']
        self.assertFalse(a.api('regola_salva', {'testo': 't', 'struttura': st})['ok'])
        self.assertFalse(a.api('regola_salva', {'testo': 't', 'struttura': st, 'conferma': 'true'})['ok'])
        self.assertFalse(a.api('regola_salva', {'testo': 't', 'struttura': {'azione': {'invia': True}}, 'conferma': True})['ok'])
        self.assertEqual(a.api('regole')['data'], [])
        rid = salva(a)
        r = a.api('regole')['data']
        self.assertEqual((r[0]['id'], r[0]['attiva'], r[0]['auto']), (rid, True, False))

    def test_salva_riscarta_campi_extra(self):
        a = nuova()
        rid = salva(a, raw={'condizioni': {'dominio': 'a.it'}, 'azione': {'priorita': 'alta', 'cancella': True}})
        self.assertEqual(a.api('regole')['data'][0]['struttura']['azione'], {'priorita': 'alta'})

    def test_attiva_auto_elimina_con_conferma(self):
        a = nuova()
        rid = salva(a)
        self.assertFalse(a.api('regola_attiva', {'id': rid, 'attiva': False})['ok'])
        self.assertFalse(a.api('regola_attiva', {'id': rid, 'auto': True})['ok'])
        self.assertFalse(a.api('regola_attiva', {'id': rid, 'conferma': True})['ok'])
        self.assertFalse(a.api('regola_attiva', {'id': rid, 'auto': 'si', 'conferma': True})['ok'])
        r = a.api('regola_attiva', {'id': rid, 'auto': True, 'conferma': True})
        self.assertTrue(r['data']['regole'][0]['auto'])
        r = a.api('regola_attiva', {'id': rid, 'attiva': False, 'conferma': True})
        self.assertFalse(r['data']['regole'][0]['attiva'])
        self.assertFalse(a.api('regola_elimina', {'id': rid})['ok'])
        self.assertEqual(len(a.api('regole')['data']), 1)
        self.assertTrue(a.api('regola_elimina', {'id': rid, 'conferma': True})['ok'])
        self.assertEqual(a.api('regole')['data'], [])
        self.assertFalse(a.api('regola_elimina', {'id': 99, 'conferma': True})['ok'])

    def test_auto_non_ammessa_senza_cartella(self):
        a = nuova()
        rid = salva(a, raw={'condizioni': {'dominio': 'a.it'}, 'azione': {'priorita': 'alta'}})
        self.assertFalse(a.api('regola_attiva', {'id': rid, 'auto': True, 'conferma': True})['ok'])

    def test_comandi_di_sola_lettura(self):
        with open(os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant', 'mail_assistant.py')) as f:
            src = f.read()
        riga = [l for l in src.splitlines() if '"regola_proponi"' in l][0]
        self.assertIn('"regole"', riga)
        self.assertNotIn('regola_salva', src.split('READ_CMDS = ')[1].split('\n\n')[0])


class TestIngest(unittest.TestCase):
    def test_priorita_e_scadenza_da_regola(self):
        a = nuova()
        rid = salva(a, raw={'condizioni': {'mittente_contiene': 'Mario Rossi'}, 'azione': {'priorita': 'alta', 'scadenza_giorni': 7}})
        nuove = a.ingest('outlook', [tp.mail('1', 'Una cosa qualsiasi', 'Ti scrivo per salutarti.')])
        self.assertEqual(len(nuove), 1)  # senza regola sarebbe solo info
        p = a.db.one('SELECT * FROM pratiche WHERE id=?', (nuove[0],))
        self.assertEqual((p['priorita'], p['scadenza']), ('alta', '2026-11-25'))
        card = a.api('pratica', {'id': nuove[0]})['data']['card']
        self.assertTrue(card['regole'][0].startswith('regola: '))

    def test_regola_spenta_non_si_applica(self):
        a = nuova()
        rid = salva(a)
        a.api('regola_attiva', {'id': rid, 'attiva': False, 'conferma': True})
        self.assertEqual(a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti.')]), [])

    def test_ignora_non_crea_pratica(self):
        a = nuova()
        salva(a, raw={'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'ignora': True}})
        n = a.ingest('outlook', [tp.mail('1', 'Fattura in scadenza', 'Pagamento entro il 20/11/2026, puoi confermare?')])
        self.assertEqual(n, [])
        self.assertEqual(a.db.one('SELECT categoria FROM messaggi')['categoria'], 'newsletter')
        self.assertEqual(a.graph.calls, [])  # ignorare non sposta ne' cancella

    def test_sposta_solo_proposta_senza_auto(self):
        a = nuova()
        salva(a, raw={'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'priorita': 'alta', 'sposta_in': 'Bollette'}})
        n = a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti.')])
        self.assertEqual(a.graph.calls, [])
        p = a.db.one('SELECT * FROM pratiche WHERE id=?', (n[0],))
        self.assertEqual(a.api('sposta_proponi', {'id': n[0]})['data']['cartella'], 'Bollette')

    def test_sposta_da_sola_solo_con_auto(self):
        a = nuova()
        rid = salva(a, raw={'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'priorita': 'alta', 'sposta_in': 'Bollette'}})
        a.api('regola_attiva', {'id': rid, 'auto': True, 'conferma': True})
        a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti.')])
        self.assertEqual(a.graph.calls, [('ensure', 'Bollette'), ('move', 'G1', 'F1')])
        self.assertFalse([c for c in a.graph.calls if c[0] == 'trash'])

    def test_auto_con_errore_graph_non_blocca_ingest(self):
        a = nuova()
        rid = salva(a, raw={'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'sposta_in': 'Bollette'}})
        a.api('regola_attiva', {'id': rid, 'auto': True, 'conferma': True})

        def boom(*x):
            raise RuntimeError('rete')
        a.graph.move_message = boom
        a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti.')])
        self.assertEqual(a.db.one('SELECT COUNT(*) n FROM messaggi')['n'], 1)

    def test_mai_invio(self):
        a, sent = tp.make(RegolaLLM())
        salva(a, raw={'condizioni': {'mittente_contiene': 'Mario'}, 'azione': {'priorita': 'alta', 'invia': True}})
        a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti, mi puoi rispondere?')])
        self.assertEqual(sent, [])


class TestChat(unittest.TestCase):
    def _app(self, llm):
        import test_app
        app = test_app.make_app()
        app.refresh_flags = lambda: None
        app.publish_status = lambda: None
        a, _ = tp.make(llm)
        app.assistant, app.db = a, a.db
        app.calls = []
        app.call_service = lambda svc, **kw: app.calls.append((svc, kw))
        app.todo_entity, app.calendar_entity, app.other_calendars = 'todo.p', 'calendar.p', []
        return app, a

    def test_regola_da_chat_anteprima_poi_conferma(self):
        llm = RegolaLLM(planner='{"azione":"regola","testo":"la posta di Mario Rossi e sempre urgente"}')
        app, a = self._app(llm)
        a.ingest('outlook', [tp.mail('1', 'Ciao', 'Ti scrivo per salutarti.')])
        r = app.chat({'text': 'la posta di Mario Rossi e sempre urgente'})['data']['testo']
        self.assertIn('si applicherebbe a 1 mail', r)
        self.assertIn('Rispondi sì', r)
        self.assertEqual(a.api('regole')['data'], [])  # niente salvato prima della conferma
        self.assertEqual(json.loads(a.db.kv_get('chat_pending'))['tipo'], 'regola')
        r = app.chat({'text': 'sì'})['data']['testo']
        self.assertIn('regola salvata', r)
        reg_ = a.api('regole')['data']
        self.assertEqual(len(reg_), 1)
        self.assertFalse(reg_[0]['auto'])
        self.assertEqual(reg_[0]['struttura']['azione'], {'priorita': 'alta', 'sposta_in': 'Importanti'})

    def test_chat_annulla_non_salva(self):
        llm = RegolaLLM(planner='{"azione":"regola","testo":"la posta di Mario Rossi e sempre urgente"}')
        app, a = self._app(llm)
        app.chat({'text': 'la posta di Mario Rossi e sempre urgente'})
        app.chat({'text': 'no'})
        self.assertEqual(a.api('regole')['data'], [])
        self.assertIn("Non c'è niente", app.chat({'text': 'sì'})['data']['testo'])

    def test_chat_invia_non_conferma_una_regola(self):
        llm = RegolaLLM(planner='{"azione":"regola","testo":"la posta di Mario Rossi e sempre urgente"}')
        app, a = self._app(llm)
        app.chat({'text': 'la posta di Mario Rossi e sempre urgente'})
        app._chat_conferma(True)
        self.assertEqual(a.api('regole')['data'], [])

    def test_chat_regola_incomprensibile(self):
        llm = RegolaLLM(regola='{}', planner='{"azione":"regola","testo":"fai qualcosa di vago ma lungo"}')
        app, a = self._app(llm)
        r = app.chat({'text': 'fai qualcosa di vago ma lungo'})['data']['testo']
        self.assertIn('Non ho capito', r)
        self.assertEqual(a.db.kv_get('chat_pending') or '', '')


if __name__ == '__main__':
    unittest.main()

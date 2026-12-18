"""Ricevute di pagamento, dedup delle schede, pulizia veloce delle proposte (correzioni del 17-18 dicembre)."""
import json
import os
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import vita_pratiche as VP  # noqa: E402
from proposte import Proposte  # noqa: E402
import api_controlli as AC  # noqa: E402


class Ricevute(unittest.TestCase):
    def test_pagamenti_in_uscita_sono_ricevute(self):
        for t in ('Pagamento inviato a Roberta Vergani', 'Hai inviato un pagamento di 14,90 €', 'Payment sent to Mario',
                  'Bonifico eseguito', 'Transazione completata', 'Hai pagato 20 €', 'Conferma del pagamento',
                  'Ricevuta di pagamento', 'You sent a payment to Anna'):
            self.assertTrue(VP.e_ricevuta_pagamento(t), t)

    def test_richieste_di_pagare_non_lo_sono(self):
        for t in ('Sollecito di pagamento', 'Bolletta in scadenza', 'Fattura disponibile', 'Pagamento da effettuare: scaduto',
                  'Ricevuta di ritorno', 'Promemoria: pagamento entro venerdi'):
            self.assertFalse(VP.e_ricevuta_pagamento(t), t)

    def test_ricevuta_con_scadenza_di_oggi_si_chiude_con_prova_alta(self):
        p = {'importo': 14.9, 'scadenza': '2026-12-17', 'creata': '2026-12-17T09:00:00', 'titolo': 'x', 'richiede_risposta': 0}
        pr = VP.prova_completamento(p, date(2026, 12, 17), proprio_ricevuta=True)
        self.assertEqual(pr['livello'], 'alta')
        self.assertEqual(pr['codice'], 'solo_ricevuta')

    def test_scadenza_futura_vera_non_si_chiude(self):
        p = {'importo': 14.9, 'scadenza': '2026-12-30', 'creata': '2026-12-17T09:00:00', 'titolo': 'x', 'richiede_risposta': 0}
        self.assertIsNone(VP.prova_completamento(p, date(2026, 12, 17), proprio_ricevuta=True))


def _app(voci_extra=()):
    kv = {}
    adesso = datetime(2026, 12, 18, 10, 0)
    P = Proposte(lambda k: kv.get(k), lambda k, v: kv.__setitem__(k, v), lambda: adesso)

    cls = [v for v in AC.__dict__.values() if isinstance(v, type) and hasattr(v, 'proposte_gruppi')][0]

    class App(cls):
        def __init__(self):
            self._P = P
            self.registrati = []

        def proposte(self):
            return self._P

        def now(self):
            return adesso

        def registra(self, tipo, dettaglio, esito='ok'):
            self.registrati.append((tipo, dettaglio))
    return App(), P, kv


class Pulizia(unittest.TestCase):
    def _riempi(self, P):
        for i in range(6):
            P.crea('casa', 'filtro', 'Filtro %d' % i, 'm', 'f', 'probabile', {'comando': 'x'}, scade_ore=24 * 90)
        P.crea('posta', 'rispondere', 'Pagamento inviato a Roberta Vergani', 'ricevuta', 'f', 'incerto', None, scade_ore=24 * 90)
        P.crea('posta', 'rispondere', 'Rispondi a Anna', 'm', 'f', 'certo', None, scade_ore=24 * 90)

    def test_gruppi(self):
        app, P, kv = _app()
        self._riempi(P)
        g = {x['id']: x for x in app.proposte_gruppi()['data']['gruppi']}
        self.assertEqual(g['ricevute']['n'], 1)
        self.assertEqual(g['tipo:casa|filtro']['n'], 6)
        self.assertNotIn('vecchie', g)

    def test_ignora_richiede_conferma_e_numero(self):
        app, P, kv = _app()
        self._riempi(P)
        self.assertFalse(app.proposte_ignora_gruppo({'id': 'ricevute', 'attese': 1})['ok'])
        self.assertFalse(app.proposte_ignora_gruppo({'id': 'ricevute', 'attese': 5, 'conferma': True})['ok'])
        self.assertFalse(app.proposte_ignora_gruppo({'id': 'boh', 'attese': 1, 'conferma': True})['ok'])
        self.assertEqual(len(P.aperte()), 8)

    def test_ignora_scarta_solo_il_gruppo_e_non_esegue(self):
        app, P, kv = _app()
        self._riempi(P)
        r = app.proposte_ignora_gruppo({'id': 'tipo:casa|filtro', 'attese': 6, 'conferma': True})
        self.assertTrue(r['ok'])
        self.assertEqual(r['data']['ignorate'], 6)
        resto = {v['titolo'] for v in P.aperte()}
        self.assertEqual(resto, {'Pagamento inviato a Roberta Vergani', 'Rispondi a Anna'})
        self.assertTrue(all(v['stato'] == 'rifiutata' for v in P._carica()['voci'] if v['dominio'] == 'casa'))
        self.assertNotIn('da_eseguire', r['data'])

    def test_vecchie(self):
        app, P, kv = _app()
        P.crea('posta', 'a', 'Vecchia', 'm', 'f', 'incerto', None, scade_ore=24 * 90)
        d = json.loads(kv['proposte'])
        d['voci'][0]['creata'] = (datetime(2026, 12, 18, 10) - timedelta(days=40)).isoformat()
        kv['proposte'] = json.dumps(d)
        g = {x['id']: x for x in app.proposte_gruppi()['data']['gruppi']}
        self.assertEqual(g['vecchie']['n'], 1)


class Dedup(unittest.TestCase):
    def _app(self):
        import persona
        cls = [v for v in persona.__dict__.values() if isinstance(v, type) and hasattr(v, '_api_lio_suggerimenti')][0]

        class App(cls):
            def __init__(self):
                pass

            def now(self):
                return datetime(2026, 12, 18, 12, 0)

            def log(self, *a, **k):
                pass

            def _lio_snoozati(self):
                return {}

            def _ok(self, d):
                return {'ok': True, 'data': d}

            def _err(self, m):
                return {'ok': False, 'error': m}

            def _lio_schede_scadenze(self, oggi):
                return [dict(self._lio_scheda('scad:1', 'scadenza', 'Bolletta luce', 't', [], pratica_id=1), urgenza=95)]

            def _lio_schede_risposte(self):
                return [self._lio_scheda('risp:1', 'risposta', 'Bolletta luce', 'bozza', [], pratica_id=1),
                        self._lio_scheda('risp:2', 'risposta', 'Mario', 'bozza', [], pratica_id=2)]
        return App()

    def test_una_pratica_una_volta(self):
        r = self._app()._api_lio_suggerimenti({'tab': 'oggi'})
        pid = [s.get('pratica_id') for s in r['data']['schede']]
        self.assertEqual(sorted(pid), [1, 2])
        sc1 = [s for s in r['data']['schede'] if s['pratica_id'] == 1][0]
        self.assertEqual(sc1['tipo'], 'scadenza')   # vince la piu' urgente

    def test_escludi_pratiche(self):
        r = self._app()._api_lio_suggerimenti({'tab': 'oggi', 'escludi_pratiche': [1]})
        self.assertEqual([s['pratica_id'] for s in r['data']['schede']], [2])

    def test_ricevuta_non_e_una_cosa_da_fare(self):
        import persona
        cls = [v for v in persona.__dict__.values() if isinstance(v, type) and hasattr(v, '_lio_e_ricevuta')][0]
        self.assertTrue(cls._lio_e_ricevuta({'titolo': 'Pagamento inviato a Roberta Vergani'}))
        self.assertFalse(cls._lio_e_ricevuta({'titolo': 'Bolletta luce'}))


if __name__ == '__main__':
    unittest.main()

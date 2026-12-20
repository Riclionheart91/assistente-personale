"""Controllo di uscita (punto 4): consenso prima di ogni uscita, fail-closed, regole, lavori che si fermano e riprendono."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import agente as AG  # noqa: E402
import provider_ai as PA  # noqa: E402
import uscita as US  # noqa: E402


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k, dflt=None):
        return self.d.get(k, dflt)

    def set(self, k, v):
        self.d[k] = v


def _us(kv=None, ora=None, notifica=None):
    kv = kv or KV()
    t = ora or [datetime(2026, 12, 20, 10, 0)]
    return US.Uscite(kv.get, kv.set, adesso=lambda: t[0], notifica=notifica), kv, t


class Regole(unittest.TestCase):
    def test_senza_regole_serve_il_consenso_e_arriva_la_notifica(self):
        visti = []
        u, _, _ = _us(notifica=visti.append)
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['posta'], 'testo anonimo [PERSONA_1]', 'sintesi', 'j1', 'Ricerca bollette')
        self.assertEqual(len(visti), 1)
        self.assertEqual(visti[0]['id'], cm.exception.rid)
        self.assertIn('[PERSONA_1]', visti[0]['anteprima'])

    def test_la_stessa_richiesta_non_si_duplica_e_non_rinotifica(self):
        visti = []
        u, _, _ = _us(notifica=visti.append)
        ids = set()
        for _ in range(3):
            with self.assertRaises(US.ServeConsenso) as cm:
                u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1')
            ids.add(cm.exception.rid)
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(visti), 1)

    def test_una_volta_vale_per_quel_compito_non_per_gli_altri(self):
        u, _, _ = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1')
        u.rispondi(cm.exception.rid, 'una_volta')
        self.assertEqual(u.valuta('openai', 'OpenAI', ['posta'], 'altro testo', '', 'j1'), 'ok')
        with self.assertRaises(US.ServeConsenso):
            u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j2')
        self.assertEqual(u.regole(), [])

    def test_sempre_crea_la_regola_per_servizio_e_categoria(self):
        u, _, _ = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['posta', 'soldi'], 'x', '', 'j1')
        u.rispondi(cm.exception.rid, 'sempre')
        self.assertEqual({r['categoria'] for r in u.regole()}, {'posta', 'soldi'})
        self.assertEqual(u.valuta('openai', 'OpenAI', ['posta'], 'y', '', 'j9'), 'ok')
        with self.assertRaises(US.ServeConsenso):      # un'altra categoria non e' coperta
            u.valuta('openai', 'OpenAI', ['casa'], 'y', '', 'j9')
        with self.assertRaises(US.ServeConsenso):      # un altro servizio nemmeno
            u.valuta('gemini', 'Gemini', ['posta'], 'y', '', 'j9')

    def test_mai_vieta_sempre_e_si_puo_togliere(self):
        u, _, _ = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['soldi'], 'x', '', 'j1')
        u.rispondi(cm.exception.rid, 'mai')
        self.assertEqual(u.valuta('openai', 'OpenAI', ['soldi'], 'z', '', 'j7'), 'no')
        self.assertEqual(u.valuta('openai', 'OpenAI', ['soldi', 'posta'], 'z', '', 'j7'), 'no')
        self.assertTrue(u.togli_regola(u.regole()[0]['id']))
        with self.assertRaises(US.ServeConsenso):
            u.valuta('openai', 'OpenAI', ['soldi'], 'z', '', 'j7')

    def test_no_solo_questa_volta_non_crea_regole(self):
        u, _, _ = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1')
        u.rispondi(cm.exception.rid, 'no_una_volta')
        self.assertEqual(u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1'), 'no')
        self.assertEqual(u.regole(), [])

    def test_fuori_da_un_lavoro_il_permesso_vale_una_sola_uscita(self):
        u, _, _ = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('brave', 'Brave', ['web'], 'meteo', '', None)
        u.rispondi(cm.exception.rid, 'una_volta')
        self.assertEqual(u.valuta('brave', 'Brave', ['web'], 'meteo', '', None), 'ok')
        with self.assertRaises(US.ServeConsenso):
            u.valuta('brave', 'Brave', ['web'], 'meteo', '', None)

    def test_richiesta_scaduta_e_risposta_invalida(self):
        u, _, t = _us()
        with self.assertRaises(US.ServeConsenso) as cm:
            u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1')
        t[0] += timedelta(hours=25)
        self.assertEqual(u.richieste(solo_attesa=True), [])
        self.assertEqual(u.rispondi(cm.exception.rid, 'una_volta')['stato'], 'scaduta')
        with self.assertRaises(ValueError):
            u.rispondi(cm.exception.rid, 'forse')
        self.assertIsNone(u.rispondi('nonesiste', 'una_volta'))

    def test_interruttore_spento_lascia_passare(self):
        u, _, _ = _us()
        u.imposta(False)
        self.assertEqual(u.valuta('openai', 'OpenAI', ['posta'], 'x', '', 'j1'), 'ok')

    def test_anteprima_troncata_e_kv_corrotti(self):
        u, kv, _ = _us()
        with self.assertRaises(US.ServeConsenso):
            u.valuta('openai', 'OpenAI', ['posta'], 'a' * 5000, '', 'j1')
        self.assertLessEqual(len(u.richieste()[0]['anteprima']), US.ANTEPRIMA_MAX)
        kv.d[US.KV_RICHIESTE] = '{non json'
        kv.d[US.KV_REGOLE] = '42'
        self.assertEqual(u.richieste(), [])
        self.assertEqual(u.regole(), [])


class RouterConGate(unittest.TestCase):
    def _router(self, gate):
        kv = KV()
        imp = PA.Impostazioni(kv.get, kv.set)
        c = imp.leggi()
        c['attivi'] = {'openai': True}
        imp.salva(c)
        d = tempfile.mkdtemp()
        ch = PA.Chiavi(os.path.join(d, 'k.json'))
        ch.metti('openai', 'sk-prova-1234567890')
        chiamate = []

        def post(url, hdr, body, timeout=60):
            chiamate.append((url, body))
            return 200, {'choices': [{'message': {'content': 'risposta'}}], 'usage': {'prompt_tokens': 5, 'completion_tokens': 3}}
        r = PA.Router(imp, PA.Consumi(kv.get, kv.set), ch, [], post=post, audit_kv=(kv.get, kv.set), gate=gate)
        return r, chiamate, kv

    def test_senza_consenso_non_esce_niente_e_l_anteprima_e_anonima(self):
        u, _, _ = _us()
        r, chiamate, _ = self._router(lambda s, n, c, a, m, j: u.valuta(s, n, c, a, m, j))
        with self.assertRaises(US.ServeConsenso) as cm:
            r.chiedi('sintesi', 'Sei Lio.', 'Scrivi a mario.rossi@example.com della bolletta', ['posta'], jid='j1')
        self.assertEqual(chiamate, [])      # fail-closed: nessuna richiesta di rete
        anteprima = u.richiesta(cm.exception.rid)['anteprima']
        self.assertNotIn('mario.rossi@example.com', anteprima)

    def test_con_consenso_esce_e_si_vede_nel_registro(self):
        u, _, _ = _us()
        r, chiamate, _ = self._router(lambda s, n, c, a, m, j: u.valuta(s, n, c, a, m, j))
        with self.assertRaises(US.ServeConsenso) as cm:
            r.chiedi('sintesi', 'Sei Lio.', 'riassumi', ['posta'], jid='j1')
        u.rispondi(cm.exception.rid, 'una_volta')
        self.assertEqual(r.chiedi('sintesi', 'Sei Lio.', 'riassumi', ['posta'], jid='j1'), 'risposta')
        self.assertEqual(len(chiamate), 1)

    def test_vietato_non_esce_e_non_alza(self):
        r, chiamate, _ = self._router(lambda *a: 'no')
        self.assertIsNone(r.chiedi('sintesi', 'Sei Lio.', 'riassumi', ['posta'], jid='j1'))
        self.assertEqual(chiamate, [])
        self.assertEqual(r.uscite(1)[0]['esito'], 'vietato_da_te')

    def test_senza_gate_si_comporta_come_prima(self):
        r, chiamate, _ = self._router(None)
        self.assertEqual(r.chiedi('sintesi', 'Sei Lio.', 'riassumi', ['posta']), 'risposta')
        self.assertEqual(len(chiamate), 1)


class WebConGate(unittest.TestCase):
    def test_la_ricerca_web_aspetta_il_consenso(self):
        kv = KV()
        imp = PA.Impostazioni(kv.get, kv.set)
        c = imp.leggi()
        c.update(web=True, web_provider='duckduckgo')
        imp.salva(c)
        u, _, _ = _us()
        chiamate = []
        w = PA.Web(imp, PA.Chiavi(os.path.join(tempfile.mkdtemp(), 'k.json')), {}, get_json=lambda *a: (chiamate.append(a) or (200, {})),
                   gate=lambda s, n, c_, a, m, j: u.valuta(s, n, c_, a, m, j))
        with self.assertRaises(US.ServeConsenso) as cm:
            w.cerca('orari biblioteca comunale', jid='j1')
        self.assertEqual(chiamate, [])
        self.assertEqual(u.richiesta(cm.exception.rid)['anteprima'], 'orari biblioteca comunale')
        u.rispondi(cm.exception.rid, 'mai')
        with self.assertRaises(PA.ErroreWeb):
            w.cerca('orari biblioteca comunale', jid='j1')
        self.assertEqual(chiamate, [])


class LavoroFermoInAttesa(unittest.TestCase):
    def test_il_lavoro_va_in_serve_te_e_dopo_il_consenso_finisce(self):
        kv = KV()
        lav = AG.Lavori(kv.get, kv.set)
        j = lav.crea('analisi', 'Prova', {'dataset': 'soldi'})
        stato = {'consentito': False}

        def fabbrica(jid, tipo):
            ctx = AG.Contesto(lav, jid, tipo, [])

            def llm(compito, sistema, prompt, categorie=(), in_json=False):
                if not stato['consentito']:
                    raise US.ServeConsenso('u1')
                return 'ok'
            ctx.llm = llm
            return ctx

        def motore(ctx, inp):
            r = ctx.chiedi('sintesi', 's', 'p', ('soldi',))
            return {'tipo': 'analisi', 'testo': r or 'senza modello'}
        AG.MOTORI['analisi'], originale = motore, AG.MOTORI['analisi']
        try:
            fin = AG.esegui_lavoro(lav, j['id'], fabbrica)
            self.assertEqual(fin['stato'], 'serve_te')
            self.assertIn('ok', fin['passo_corrente'].lower())
            self.assertEqual(lav.attivi(), [])      # non occupa la coda
            stato['consentito'] = True
            lav.aggiorna(j['id'], stato='in_coda')
            fin = AG.esegui_lavoro(lav, j['id'], fabbrica)
            self.assertEqual(fin['stato'], 'finito')
            self.assertEqual(fin['risultato']['testo'], 'ok')
        finally:
            AG.MOTORI['analisi'] = originale

    def test_corsie_leggeri_e_pesanti_separate(self):
        kv = KV()
        lav = AG.Lavori(kv.get, kv.set)
        a = lav.crea('ricerca', 'R', {})
        b = lav.crea('analisi', 'A', {})
        self.assertEqual(lav.prossimo(solo_pesanti=True)['id'], a['id'])
        self.assertEqual(lav.prossimo(solo_leggeri=True)['id'], b['id'])
        self.assertEqual(lav.prossimo()['id'], a['id'])


import api_agente as AA  # noqa: E402


class _DB:
    def __init__(self, kv):
        self.kv_get, self.kv_set = kv.get, kv.set


import api_permessi as _AP  # noqa: E402


class _App(AA.AgenteMixin, _AP.PermessiMixin):
    def __init__(self, kv=None):
        self.db = _DB(kv or KV())
        self.data_dir = tempfile.mkdtemp()
        self.svegliato = 0
        self.notifiche = []

    def _ag_sveglia(self):
        self.svegliato += 1

    def notify(self, titolo, testo, **k):
        self.notifiche.append((titolo, testo, k))


class ComandiApp(unittest.TestCase):
    def test_rispondere_fa_ripartire_il_lavoro_e_la_notifica_parte_una_volta(self):
        app = _App()
        j = app._ag_lavori().crea('ricerca', 'Bollette luce', {'domanda': 'x'})
        app._ag_lavori().aggiorna(j['id'], stato='serve_te')
        with self.assertRaises(US.ServeConsenso) as cm:
            app._ag_gate('openai', 'OpenAI', ['posta'], 'testo anonimo', 'sintesi', j['id'])
        self.assertEqual(len(app.notifiche), 1)
        self.assertIn('Bollette luce', app.notifiche[0][1])
        sched = app._ag_scheda(app._ag_lavori().get(j['id']))
        self.assertEqual(sched['uscita']['anteprima'], 'testo anonimo')
        self.assertNotIn('firma', sched['uscita'])
        r = app.uscita_rispondi({'id': cm.exception.rid, 'modo': 'una_volta'})
        self.assertTrue(r['ok'])
        self.assertEqual(app._ag_lavori().get(j['id'])['stato'], 'in_coda')
        self.assertEqual(app.svegliato, 1)

    def test_modo_sbagliato_e_conferma_obbligatoria(self):
        app = _App()
        self.assertFalse(app.uscita_rispondi({'id': 'x', 'modo': 'boh'})['ok'])
        self.assertFalse(app.uscita_rispondi({'id': 'nonesiste', 'modo': 'mai'})['ok'])
        self.assertFalse(app.uscita_regola_togli({'id': 'r1'})['ok'])
        self.assertFalse(app.uscita_config({'attiva': False})['ok'])
        self.assertTrue(app.uscita_config({'attiva': False, 'conferma': True})['ok'])
        self.assertFalse(app.uscita_stato()['data']['attiva'])

    def test_profili_separati_ognuno_con_le_sue_richieste_e_regole(self):
        a, b = _App(), _App()
        with self.assertRaises(US.ServeConsenso) as cm:
            a._ag_gate('openai', 'OpenAI', ['posta'], 'x', 'm', 'j1')
        a.uscita_rispondi({'id': cm.exception.rid, 'modo': 'sempre'})
        self.assertEqual(len(a.uscita_stato()['data']['regole']), 1)
        self.assertEqual(b.uscita_stato()['data']['regole'], [])
        with self.assertRaises(US.ServeConsenso):
            b._ag_gate('openai', 'OpenAI', ['posta'], 'x', 'm', 'j1')

    def test_i_comandi_di_consenso_non_li_vede_l_assistente(self):
        import api_orchestratore as AO
        from moduli import Registro
        app = _App()
        r = Registro()
        r.aggiungi(AA.modulo_uscita(app))
        r.aggiungi(AA.modulo_agente(app))
        visti = {s['nome'] for s in AO.registro_filtrato(r).strumenti()}
        self.assertFalse({n for n in visti if n.startswith('uscita_') or n.startswith('agente_')})
        from moduli import CONFERMA_VINCOLANTE
        self.assertTrue({'uscita_regola_togli', 'uscita_config'} <= CONFERMA_VINCOLANTE)


if __name__ == '__main__':
    unittest.main()

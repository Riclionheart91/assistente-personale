"""Benessere (salute e sonno), luoghi, timer, sveglie: motore, rotta /salute, isolamento, mai fuori."""
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import anonimizza as AN  # noqa: E402
import api_orchestratore as AO  # noqa: E402
import api_salute as AS  # noqa: E402
import luoghi as LU  # noqa: E402
import permessi as PM  # noqa: E402
import salute as SA  # noqa: E402
import server_persone as SP  # noqa: E402
import uscita as US  # noqa: E402
sys.path.insert(0, os.path.dirname(__file__))
from test_uscita import KV  # noqa: E402

T = [datetime(2026, 12, 20, 9, 0)]


def _s(d=None):
    d = d or tempfile.mkdtemp()
    return SA.Salute(SA.Archivio(d), adesso=lambda: T[0]), d


def _pronto(cons=('sonno', 'attivita', 'cuore')):
    s, d = _s()
    s.imposta(attivo=True, consensi={c: True for c in cons})
    tok = s.nuovo_dispositivo('iPhone')['token']
    return s, d, tok


class Motore(unittest.TestCase):
    def test_spento_di_default_e_rifiuta(self):
        s, _ = _s()
        self.assertFalse(s.stato()['attivo'])
        tok = s.nuovo_dispositivo('iPhone')['token']
        r, st = s.ricevi({'token': tok, 'sonno_ore': 7}, '1.1.1.1')
        self.assertEqual(st, 403)

    def test_ricezione_valida_e_file_0600(self):
        s, d, tok = _pronto()
        r, st = s.ricevi({'token': tok, 'sonno_ore': 7.5, 'passi': 8000, 'fc_riposo': 58, 'fonte': 'Comandi'}, '1.1.1.1')
        self.assertEqual(st, 200, r)
        self.assertEqual(s.serie(1)[0]['sonno_ore'], 7.5)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(d, 'salute.json')).st_mode), 0o600)

    def test_schema_rigido(self):
        s, _, tok = _pronto()
        for corpo in ({'sonno_ore': 30}, {'sonno_ore': -1}, {'sonno_ore': 'sette'}, {'sonno_ore': True}, {'passi': 7, 'sconosciuto': 1},
                      {'giorno': '2026-12-25', 'passi': 1}, {'giorno': '2026-10-01', 'passi': 1}, {'giorno': 'ieri', 'passi': 1}, {'fonte': 'x'}, {},
                      {'fc_riposo': 400}):
            r, st = s.ricevi(dict(corpo, token=tok), '2.2.2.2')
            self.assertEqual(st, 400, corpo)
            self.assertFalse(any(ch.isdigit() for ch in (r['error'] or '')), 'nessun dato nei messaggi di errore')
        self.assertEqual(s.stato()['giorni'], 0, 'un solo campo sbagliato = niente salvato')

    def test_categoria_senza_consenso(self):
        s, _, tok = _pronto(cons=('sonno',))
        r, st = s.ricevi({'token': tok, 'passi': 100}, '3.3.3.3')
        self.assertEqual(st, 400)
        r, st = s.ricevi({'token': tok, 'sonno_ore': 6}, '3.3.3.3')
        self.assertEqual(st, 200)

    def test_togliere_il_consenso_cancella_quella_categoria(self):
        s, _, tok = _pronto()
        s.ricevi({'token': tok, 'sonno_ore': 6, 'passi': 100}, '4.4.4.4')
        s.imposta(consensi={'passi': False, 'attivita': False})
        g = s.serie(1)[0]
        self.assertNotIn('passi', g)
        self.assertEqual(g['sonno_ore'], 6)

    def test_token_sbagliato_blocco_e_rate_limit(self):
        s, _, tok = _pronto()
        for _ in range(SA.BLOCCO_ERRORI):
            self.assertEqual(s.ricevi({'token': 'd0.x'}, '5.5.5.5')[1], 401)
        self.assertEqual(s.ricevi({'token': tok, 'passi': 1}, '5.5.5.5')[1], 429, 'indirizzo bloccato anche col token giusto')
        self.assertEqual(s.ricevi({'token': tok, 'passi': 1}, '6.6.6.6')[1], 200)
        for _ in range(SA.RATE_MAX):
            s.ricevi({'token': tok, 'passi': 1}, '7.7.7.7')
        self.assertEqual(s.ricevi({'token': tok, 'passi': 1}, '7.7.7.7')[1], 429)

    def test_token_in_chiaro_mai_salvato_e_rotazione(self):
        s, d, tok = _pronto()
        self.assertNotIn(tok.split('.', 1)[1], open(os.path.join(d, 'salute.json')).read())
        nuovo = s.nuovo_dispositivo('iPhone')['token']     # stesso nome: sostituisce
        self.assertEqual(s.ricevi({'token': tok, 'passi': 1}, '8.8.8.8')[1], 401)
        self.assertEqual(s.ricevi({'token': nuovo, 'passi': 1}, '8.8.8.8')[1], 200)
        self.assertEqual(len(s.stato()['dispositivi']), 1)
        self.assertNotIn('hash', json.dumps(s.stato()))

    def test_ritenzione_e_cancella_tutto(self):
        s, d, tok = _pronto()
        s.ricevi({'token': tok, 'passi': 5}, '9.9.9.9')
        s.ricevi({'token': tok, 'passi': 5, 'giorno': '2026-12-01'}, '9.9.9.9')
        s.imposta(ritenzione=7)
        self.assertEqual(s.stato()['giorni'], 1)
        self.assertEqual(s.imposta(ritenzione=1)['ritenzione'], SA.RITENZIONE_MIN)
        s.cancella_tutto()
        self.assertFalse(os.path.exists(os.path.join(d, 'salute.json')))
        self.assertFalse(s.stato()['attivo'])

    def test_riepilogo_consigli_con_avviso(self):
        s, _, tok = _pronto()
        for i in range(7):
            s.ricevi({'token': tok, 'sonno_ore': 5.5, 'giorno': (T[0].date() - timedelta(days=i)).isoformat()}, '10.0.0.%d' % i)
        r = s.riepilogo()
        self.assertEqual(r['sonno_ore']['media7'], 5.5)
        self.assertTrue(any(x['id'] == 'sonno_poco' for x in r['suggerimenti']))
        self.assertIn('non è un consiglio medico', r['avviso'])
        self.assertNotIn('diagnos', json.dumps(r['suggerimenti']).lower())

    def test_profili_separati(self):
        a, _, tok_a = _pronto()
        b, _, _ = _pronto()
        a.ricevi({'token': tok_a, 'passi': 9}, '11.0.0.1')
        self.assertEqual(b.stato()['giorni'], 0)
        self.assertEqual(b.ricevi({'token': tok_a, 'passi': 9}, '11.0.0.2')[1], 401, 'il token di un profilo non apre l\'altro')


class Mai_fuori(unittest.TestCase):
    def test_uscita_rifiuta_benessere_sempre(self):
        kv = KV()
        u = US.Uscite(kv.get, kv.set, adesso=lambda: T[0])
        self.assertEqual(u.valuta('openai', 'OpenAI', ['benessere'], 'x', '', 'j'), 'no')
        u.metti_regola('openai', 'benessere', 'sempre')
        self.assertEqual(u.valuta('openai', 'OpenAI', ['posta', 'benessere'], 'x', '', 'j'), 'no')
        u.imposta(False)
        self.assertEqual(u.valuta('openai', 'OpenAI', ['benessere'], 'x', '', 'j'), 'no', 'anche con il controllo spento')

    def test_anonimizzatore_blocca_testo_di_salute(self):
        for t in ('la mia frequenza cardiaca a riposo è 58', 'ho dormito poco: 5 ore di sonno', 'dati HealthKit di oggi', 'qualità del sonno bassa'):
            self.assertIn('salute', AN.classifica(t), t)

    def test_comandi_salute_esclusi_dall_orchestratore(self):
        for c in ('salute_stato', 'salute_riepilogo', 'salute_cancella_tutto', 'salute_dispositivo_nuovo'):
            self.assertTrue(AO.e_escluso(c), c)

    def test_permessi_mappa_luoghi_timer(self):
        for c, k in (('timer_crea', 'calendario'), ('luoghi_stato', 'calendario'), ('promemoria_luogo_crea', 'calendario'), ('sveglia_chiedi', 'calendario')):
            self.assertEqual(PM.connessione_di(c), k, c)
        self.assertIsNone(PM.connessione_di('salute_stato'))


class App(AS.SaluteMixin):
    """Ospite minimo del mixin."""

    def __init__(self, base):
        self.kv = KV()
        self.db = type('D', (), {'kv_get': self.kv.get, 'kv_set': self.kv.set})()
        self._base = base
        self.inviati = []

    def _dir_dati(self):
        return self._base

    def notify(self, *a, **k):
        self.inviati.append((a, k))
        return True

    def get_state(self, e):
        return self.stato_ha.get(e)

    def log(self, *_a):
        pass

    stato_ha = {}


class Mixin(unittest.TestCase):
    def test_rotta_con_sveglie_e_schema(self):
        app = App(tempfile.mkdtemp())
        s = app._sal()
        s.imposta(attivo=True, consensi={'sonno': True})
        tok = s.nuovo_dispositivo('iPhone')['token']
        r, st = app.salute_rotta({'token': tok, 'sonno_ore': 7}, {}, '1.2.3.4')
        self.assertEqual(st, 200)
        app.sveglia_chiedi({'ora': '06:45', 'etichetta': 'Palestra', 'conferma': True})
        r, st = app.salute_rotta({'token': tok, 'coda': 'sveglie'}, {}, '1.2.3.4')
        self.assertEqual((st, r['data']['sveglie'][0]['ora']), (200, '06:45'))
        sid = r['data']['sveglie'][0]['id']
        r, st = app.salute_rotta({'token': tok, 'coda': 'sveglie', 'fatte': [sid]}, {}, '1.2.3.4')
        self.assertEqual(r['data']['sveglie'], [])
        self.assertEqual(app.salute_rotta({'token': tok, 'coda': 'altro'}, {}, '1.2.3.4')[1], 400)
        self.assertEqual(app.salute_rotta({'token': 'no.no', 'coda': 'sveglie'}, {}, '1.2.3.5')[1], 401)

    def test_comandi_chiedono_conferma(self):
        app = App(tempfile.mkdtemp())
        for f in (app.salute_imposta, app.salute_cancella_tutto, app.salute_dispositivo_nuovo, app.sveglia_chiedi, app.luoghi_zona_metti):
            self.assertFalse(f({})['ok'], f.__name__)
        self.assertFalse(app.salute_riepilogo({})['ok'], 'spento: niente riepilogo')

    def test_profili_isolati_nel_mixin(self):
        a, b = App(tempfile.mkdtemp()), App(tempfile.mkdtemp())
        a._sal().imposta(attivo=True, consensi={'sonno': True})
        self.assertTrue(a.salute_stato({})['data']['attivo'])
        self.assertFalse(b.salute_stato({})['data']['attivo'])

    def test_giro_timer_luogo_e_sensori_ha(self):
        app = App(tempfile.mkdtemp())
        app._luo().timer_crea(0.5, 'Pasta')
        app._luo().zona_metti('Casa', 'zone.home')
        app.promemoria_luogo_crea({'testo': 'Prendi il pacco', 'luogo': 'Casa', 'conferma': True})
        app.luoghi_tracker_imposta({'entita': 'person.riccardo', 'conferma': True})
        app.stato_ha = {'person.riccardo': 'not_home'}
        app.salute_giro()
        self.assertEqual(app.inviati, [])
        app.stato_ha = {'person.riccardo': 'home'}
        app.salute_giro()
        self.assertEqual(len(app.inviati), 1)
        app.salute_giro()
        self.assertEqual(len(app.inviati), 1, 'scatta una volta sola')
        self.assertEqual(app._luo().prom(), [])
        # nessuna cronologia degli spostamenti: un solo valore per persona
        chiavi = [k for k in app.kv.d if 'luoghi' in k]
        self.assertTrue(all(len(str(app.kv.d[k])) < 300 for k in chiavi))
        # sensore passi dell'app HA solo con consenso
        app._sal().imposta(attivo=True, consensi={'attivita': True})
        app.salute_sorgenti_imposta({'sorgenti': {'passi': 'sensor.iphone_steps', 'x': 'sensor.altro'}, 'conferma': True})
        app.stato_ha['sensor.iphone_steps'] = '4321'
        app.salute_giro()
        self.assertEqual(app._sal().serie(1)[0]['passi'], 4321)

    def test_chat_luogo_e_timer(self):
        app = App(tempfile.mkdtemp())
        app._luo().zona_metti('Ufficio', 'zone.ufficio')
        r = app._chat_luogo_timer('imposta un timer di 10 minuti per la pasta')
        self.assertIn('Timer partito', r)
        self.assertEqual(len(app._luo().timer()), 1)
        r = app._chat_luogo_timer('avvisami tra 2 ore di chiamare Marco')
        self.assertIn('2 h', r)
        r = app._chat_luogo_timer("quando arrivo a casa ricordami di spegnere il forno")
        self.assertIn('Rispondi sì', r)
        self.assertEqual(json.loads(app.kv.d['chat_pending'])['tipo'], 'luogo')
        self.assertEqual(app._luo().prom(), [], 'prima della conferma non salva nulla')
        r = app._chat_luogo_timer('quando arrivo a Marte ricordami di salutare')
        self.assertIn('Non conosco', r)
        self.assertIsNone(app._chat_luogo_timer('che tempo fa domani'))
        self.assertIsNone(app._chat_luogo_timer('come ho dormito'), 'la salute non passa dalla chat')


class Luoghi(unittest.TestCase):
    def test_minuti(self):
        for t, m in (('10 minuti', 10), ('mezz\'ora', 30), ('2 ore', 120), ('1 ora e 30', 90), ('45 secondi', 0.75)):
            self.assertAlmostEqual(LU.minuti_da_testo(t), m, msg=t)
        self.assertIsNone(LU.minuti_da_testo('presto'))

    def test_limiti_e_scatto(self):
        kv = KV()
        l = LU.Luoghi(kv.get, kv.set, lambda: T[0])
        with self.assertRaises(LU.ErroreLuoghi):
            l.timer_crea(0, 'x')
        with self.assertRaises(LU.ErroreLuoghi):
            l.zona_metti('Casa', 'light.salotto')
        l.zona_metti('Palestra', 'zone.palestra')
        l.prom_crea(l.prom_proponi('Borsa', 'Palestra', 'partenza'))
        self.assertEqual(l.valuta('person.a', 'palestra'), [], 'primo stato: nessun scatto')
        self.assertEqual(len(l.valuta('person.a', 'not_home')), 1)
        self.assertEqual(l.valuta('person.b', 'home'), [])

    def test_persone_separate(self):
        k1, k2 = KV(), KV()
        l1, l2 = LU.Luoghi(k1.get, k1.set), LU.Luoghi(k2.get, k2.set)
        l1.zona_metti('Casa', 'zone.home')
        self.assertEqual(l2.zone(), [])


class Rete(unittest.TestCase):
    def test_rotta_esterna_solo_senza_origin_e_percorsi_chiusi(self):
        visti = []
        srv = SP.crea_server(0, lambda d, ip: ({'ok': True, 'data': 'lio', 'error': None}, 200), [], lambda *_: None,
                             rotte_esterne={'/salute': lambda d, h, ip: (visti.append(d) or {'ok': True, 'data': None, 'error': None}, 200)})
        porta = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def post(path, corpo, origin=None):
                rq = urllib.request.Request('http://127.0.0.1:%d%s' % (porta, path), json.dumps(corpo).encode(), {'Content-Type': 'application/json'})
                if origin:
                    rq.add_header('Origin', origin)
                try:
                    return urllib.request.urlopen(rq, timeout=3).status
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(post('/salute', {'a': 1}), 200)
            self.assertEqual(post('/salute', {'a': 1}, 'https://sito.example'), 404, 'mai da un browser')
            self.assertEqual(post('/altro', {'a': 1}), 404)
            self.assertEqual(len(visti), 1)
        finally:
            srv.shutdown()


if __name__ == '__main__':
    unittest.main()

import json, os, sys, types, unittest
from datetime import datetime
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "appdaemon", "apps", "mail_assistant"))

# Stub di AppDaemon e dei moduli fratelli (il test non dipende dalla loro implementazione).
class _Hass:
    def __init__(self):
        self.calls, self.logs = [], []
    def call_service(self, svc, **kw):
        self.calls.append((svc, kw))
    def log(self, m, *a, **k):
        self.logs.append(m)

for name in ("appdaemon", "appdaemon.plugins", "appdaemon.plugins.hass"):
    sys.modules.setdefault(name, types.ModuleType(name))
hassapi = types.ModuleType("appdaemon.plugins.hass.hassapi")
hassapi.Hass = _Hass
sys.modules["appdaemon.plugins.hass.hassapi"] = hassapi

_prima = set(sys.modules)
core = types.ModuleType("assistant_core")
core.can_notify = lambda now: not (now.hour >= 22 or (now.hour, now.minute) < (7, 30))
core.brief_due = lambda now, last: last != now.date() and (now.hour, now.minute) >= (7, 30)
sys.modules["assistant_core"] = core
sys.modules["sources"] = types.ModuleType("sources")

import importlib.util as _iu  # noqa: E402
_sp = _iu.spec_from_file_location("ac_reale", os.path.join(ROOT, "appdaemon", "apps", "mail_assistant", "assistant_core.py"))
_reale = _iu.module_from_spec(_sp)
_sp.loader.exec_module(_reale)
core.chat_intent, core.sanitize = _reale.chat_intent, _reale.sanitize

import mail_assistant as ma  # noqa: E402

# Tolgo i moduli finti, cosi' gli altri test importano quelli veri.
for _n in ("assistant_core", "sources", "mail_assistant", *[m for m in set(sys.modules) - _prima if getattr(sys.modules[m], "__file__", "") and "mail_assistant" in (sys.modules[m].__file__ or "")]):
    sys.modules.pop(_n, None)


class FakeAssistant:
    def __init__(self):
        self.queue, self.briefs = [], 0
        self.db = object()
    def queue_notification(self, t, x): self.queue.append((t, x))
    def brief_enabled(self): return True
    def build_brief(self, now): return {"title": "B", "text": "t", "due_ids": []}
    def mark_brief_sent(self, now, ids, avvisi_keys=None): self.briefs += 1
    def pending_drafts(self, n): return []
    def pending_events(self, n): return []
    def setting(self, k): return k != 'agente_chat' and getattr(self, '_ia', False)


class FakeDB:
    def __init__(self): self.kv = {}
    def kv_get(self, k, d=None): return self.kv.get(k, d)
    def kv_set(self, k, v): self.kv[k] = v
    def one(self, sql, params=()): return {"testo": "Ciao, ok. Riccardo"}


def make_app():
    app = ma.MailAssistant()
    app.assistant, app.db = FakeAssistant(), FakeDB()
    app.max_proposals = 3
    app._last_brief_date = None
    app.graph = None
    app._login = None
    return app


class T(unittest.TestCase):
    def test_brief_once_per_day(self):
        app = make_app()
        with mock.patch.object(ma, "datetime") as dt, mock.patch.object(ma.push, "invia_ora", return_value="webpush"):
            dt.now.return_value = datetime(2026, 11, 18, 7, 31)
            app.tick(); app.tick()
        self.assertEqual(app.assistant.briefs, 1)

    def test_brief_passa_dal_web_push_di_lio(self):
        app = make_app()
        with mock.patch.object(ma, "datetime") as dt, mock.patch.object(ma.push, "invia_ora", return_value="webpush") as w:
            dt.now.return_value = datetime(2026, 11, 18, 7, 31)
            app.tick()
        self.assertEqual(w.call_args[0][1], "scadenze")                       # categoria: web push con icona Lio
        self.assertFalse([c for c in app.calls if "notify" in c[0]] if hasattr(app, "calls") else [])

    def test_brief_non_parte_nel_silenzio_push_e_riprova_dopo_10_minuti(self):
        app = make_app()
        with mock.patch.object(ma, "datetime") as dt, mock.patch.object(ma.push, "invia_ora", return_value="silenzio") as w, \
                mock.patch.object(ma.push, "prefs", return_value={"categorie": {"scadenze": True}}):
            dt.now.return_value = datetime(2026, 11, 18, 7, 31)
            app.tick(); app.tick()
        self.assertEqual(app.assistant.briefs, 0)
        self.assertEqual(w.call_count, 1)                                     # non ritenta ogni minuto

    def test_riepilogo_sera_dal_web_push_senza_bottoni(self):
        app = make_app()
        app.assistant._ia = True
        app.assistant.build_sera = lambda now: {"title": "Per domani", "text": "x"}
        app.assistant._sera_pids = [7]
        app.assistant.vita_ho_avvisato = lambda: None
        with mock.patch.object(ma.push, "invia_ora", return_value="webpush") as w:
            app._riepilogo_sera(datetime(2026, 11, 18, 21, 0))
        self.assertEqual(w.call_args[0][1], "scadenze")                       # web push di Lio, non l'app HA coi bottoni

    def test_brief_con_categoria_spenta_non_si_ritenta(self):
        app = make_app()
        with mock.patch.object(ma, "datetime") as dt, mock.patch.object(ma.push, "invia_ora", return_value="spento"), \
                mock.patch.object(ma.push, "prefs", return_value={"categorie": {"scadenze": False}}):
            dt.now.return_value = datetime(2026, 11, 18, 7, 31)
            app.tick(); app.tick()
        self.assertEqual(app.assistant.briefs, 1)

    def test_quiet_hours_queue(self):
        app = make_app()
        sent = app.notify("x", "y", now=datetime(2026, 11, 18, 23, 0))
        self.assertFalse(sent)
        self.assertEqual(app.calls, [])
        self.assertEqual(len(app.assistant.queue), 1)

    def test_target_fixed(self):
        app = make_app()
        app.notify("x", "y", now=datetime(2026, 11, 18, 12, 0))
        self.assertEqual(app.calls[0][0], "notify/mobile_app_rics_iphone")

    def test_extract_items(self):
        a = [{"summary": "a"}]
        self.assertEqual(ma.extract_items({"items": a}), a)
        self.assertEqual(ma.extract_items({"todo.promemoria": {"items": a}}), a)
        self.assertEqual(ma.extract_items({"response": {"todo.promemoria": {"items": a}}}), a)
        self.assertEqual(ma.extract_items([{"x": {"items": a}}]), a)
        self.assertIsNone(ma.extract_items({"foo": 1}))

    def _app_http(self):
        app = make_app()
        app.refresh_flags = lambda: None
        app.publish_status = lambda: None
        app.args = {"api_token": "k" * 20}
        app.calendar_entity = "calendar.personale"
        app.other_calendars = ["calendar.home"]
        app.assistant.api = lambda cmd, args: {"ok": True, "data": {"cmd": cmd}, "error": None}
        return app

    def test_http_comando_non_valido(self):
        app = self._app_http()
        for bad in ("", "../x", "A B", "x" * 50):
            r, code = app.on_http({"key": "k" * 20, "cmd": bad})
            self.assertEqual(code, 400)
        r, code = app.on_http("non un dict")
        self.assertEqual(code, 401)

    def test_http_senza_chiave_o_sbagliata(self):
        app = self._app_http()
        for d in ({"cmd": "status"}, {"cmd": "status", "key": "sbagliata"}, {"cmd": "status", "key": ""}):
            self.assertEqual(app.on_http(d)[1], 401)
        app.args = {}  # nessuna chiave configurata: chiuso
        self.assertEqual(app.on_http({"cmd": "status", "key": ""})[1], 401)

    def test_http_comando_valido(self):
        app = self._app_http()
        r, code = app.on_http({"key": "k" * 20, "cmd": "status", "args": {}})
        self.assertEqual((code, r["ok"], r["data"]["cmd"]), (200, True, "status"))

    def test_http_agenda_solo_calendari_noti(self):
        app = self._app_http()
        r, code = app.on_http({"key": "k" * 20, "cmd": "ha_agenda", "args": {
            "entities": ["calendar.personale", "calendar.segreto", "light.sala"],
            "start": "2026-11-18T00:00:00", "end": "2026-12-02T00:00:00"}})
        self.assertTrue(r["ok"])
        self.assertEqual(app.calls[-1][1]["entity_id"], ["calendar.personale"])
        r, _ = app.on_http({"key": "k" * 20, "cmd": "ha_agenda", "args": {"start": "ieri", "end": "2026-12-02"}})
        self.assertFalse(r["ok"])

    def test_http_chat(self):
        app = self._app_http()
        r, _ = app.on_http({"key": "k" * 20, "cmd": "ha_chat", "args": {"text": "  "}})
        self.assertFalse(r["ok"])
        r, _ = app.on_http({"key": "k" * 20, "cmd": "ha_chat", "args": {"text": "ciao"}})
        self.assertTrue(r["ok"])
        self.assertEqual(app.calls[-1][0], "conversation/process")

    def _app_chat(self):
        app = self._app_http()
        app.todo_entity = "todo.promemoria"
        app.assistant.api = lambda cmd, args: {"ok": True, "data": [], "error": None}
        app.assistant._gen = lambda *a, **k: None
        return app

    def test_chat_promemoria(self):
        app = self._app_chat()
        r = app.chat({"text": "ricordami di rispondere a Valentina domani alle 18"})
        self.assertTrue(r["ok"])
        svc, kw = app.calls[-1]
        self.assertEqual(svc, "todo/add_item")
        self.assertEqual(kw["item"], "Rispondere a Valentina")
        self.assertTrue(kw["due_datetime"].endswith("18:00:00"))

    def test_chat_agenda(self):
        app = self._app_chat()
        app.call_service = lambda svc, **kw: {"result": {"calendar.personale": {"events": [
            {"start": "2026-11-20T09:30:00+01:00", "summary": "Dentista"}]}}}
        r = app.chat({"text": "che appuntamenti ho domani"})
        self.assertIn("09:30 Dentista", r["data"]["testo"])

    def test_chat_evento_con_conferma(self):
        app = self._app_chat()
        r = app.chat({"text": "metti un appuntamento dal dentista sabato alle 10"})
        self.assertIn("Rispondi sì", r["data"]["testo"])
        self.assertFalse([c for c in app.calls if c[0] == "calendar/create_event"])
        r = app.chat({"text": "sì"})
        c = [c for c in app.calls if c[0] == "calendar/create_event"][0]
        self.assertIn("Dal dentista", c[1]["summary"])
        self.assertIn("10:00:00", c[1]["start_date_time"])
        self.assertIn("Non c'è niente", app.chat({"text": "sì"})["data"]["testo"])

    def _app_nuova(self, trovati):
        app = self._app_chat()
        invii = []
        app.assistant.trova_destinatari = lambda q: trovati
        app.assistant.bozza_nuova = lambda nome, arg, istr=None, att=None, addr=None: {
            "oggetto": "Novità sui lavori", "testo": ("Ciao, novità? Riccardo" if not istr else "Ciao, " + istr)}
        app.assistant.invia_nuova = lambda to, o, t: invii.append((to, o, t))
        return app, invii

    def test_chat_scrivi_mail_nuova_con_conferma(self):
        app, invii = self._app_nuova([{"nome": "Studio Montagna", "addr": "montagna@studio.it"}])
        t = app.chat({"text": "Devi scrivere all'architetto montagna per avere novità sulla ristrutturazione della casa"})["data"]["testo"]
        self.assertIn("montagna@studio.it", t)
        self.assertIn("Oggetto: Novità sui lavori", t)
        self.assertEqual(invii, [])  # non parte senza conferma
        t = app.chat({"text": "aggiungi che ci vediamo giovedì"})["data"]["testo"]
        self.assertIn("giovedì", t)
        self.assertEqual(invii, [])
        self.assertIn("Inviata a montagna@studio.it", app.chat({"text": "invia"})["data"]["testo"])
        self.assertEqual(invii[0][0], "montagna@studio.it")
        self.assertIn("Non c'è niente", app.chat({"text": "invia"})["data"]["testo"])

    def test_chat_scrivi_senza_indirizzo(self):
        app, invii = self._app_nuova([])
        t = app.chat({"text": "scrivi a Montagna per chiedere novità"})["data"]["testo"]
        self.assertIn("Non trovo l'indirizzo", t)
        t = app.chat({"text": "è montagna@studio.it"})["data"]["testo"]
        self.assertIn("montagna@studio.it", t)
        app.chat({"text": "sì"})
        self.assertEqual(invii[0][0], "montagna@studio.it")

    def test_chat_bozza_senza_pratica_non_chiede_a_chi_rispondere(self):
        app = self._app_chat()
        t = app.chat({"text": "prepara la risposta per Rossi"})["data"]["testo"]
        self.assertIn("Non trovo una mail di", t)

    def test_chat_non_capisce(self):
        app = self._app_chat()
        self.assertIn("Non ero sicuro", app.chat({"text": "fammi un tuffo nel passato remoto"})["data"]["testo"])

    def test_chat_riassumi_con_allegati(self):
        app = self._app_chat()
        chiamate = []
        def api(cmd, args):
            chiamate.append((cmd, args))
            if cmd == "pratiche":
                return {"ok": True, "data": [{"id": 7, "titolo": "Fattura Enel", "mittente": "Enel"}], "error": None}
            if cmd == "pratica":
                return {"ok": True, "data": {"card": {"id": 7, "titolo": "Fattura Enel", "mittente": "Enel"}}, "error": None}
            if cmd == "riassunto":
                return {"ok": True, "error": None, "data": {"testo": "Fattura da 80 euro entro il 30.", "ia": True,
                        "allegati": [{"nome": "f.pdf", "letto": True}, {"nome": "s.pdf", "letto": False}]}}
        app.assistant.api = api
        t = app.chat({"text": "riassumi la mail di Enel"})["data"]["testo"]
        self.assertIn("Fattura da 80 euro", t)
        self.assertIn("Allegati letti: f.pdf", t)
        self.assertIn("Non riesco a leggere: s.pdf", t)
        self.assertEqual(chiamate[0][1]["q"], "Enel")
        # "e l'allegato?" senza nome usa l'ultima pratica
        t2 = app.chat({"text": "cosa dice l'allegato?"})["data"]["testo"]
        self.assertIn("Fattura Enel", t2)
        self.assertEqual(chiamate[-2], ("pratica", {"id": 7}))

    def test_chat_chiudi_chiede_conferma(self):
        app = self._app_chat()
        chiuse = []
        def api(cmd, args):
            if cmd == "pratiche":
                return {"ok": True, "data": [{"id": 3, "titolo": "Bolletta gas"}], "error": None}
            if cmd == "chiudi":
                chiuse.append(args["id"]); return {"ok": True, "data": {}, "error": None}
        app.assistant.api = api
        self.assertIn("Rispondi sì", app.chat({"text": "chiudi la pratica di gas"})["data"]["testo"])
        self.assertEqual(chiuse, [])
        self.assertIn("pratica chiusa", app.chat({"text": "sì"})["data"]["testo"])
        self.assertEqual(chiuse, [3])

    def test_chat_bozza_modifica_e_invio(self):
        app = self._app_chat()
        inviate = []
        def api(cmd, args):
            if cmd == "pratiche":
                return {"ok": True, "data": [{"id": 5, "titolo": "Da Valentina"}], "error": None}
            if cmd == "bozza":
                inviate.append(args); return {"ok": True, "data": {"msg": "Inviata."}, "error": None}
        app.assistant.api = api
        app.assistant.make_draft = lambda pid: 11
        app.assistant.revise_draft = lambda bid, ist: 12
        self.assertIn("Scrivi «invia»", app.chat({"text": "prepara una risposta per Valentina"})["data"]["testo"])
        self.assertIn("nuova versione", app.chat({"text": "più breve e più formale"})["data"]["testo"])
        self.assertEqual(inviate, [])
        self.assertEqual(app.chat({"text": "invia"})["data"]["testo"], "Inviata.")
        self.assertEqual(inviate, [{"azione": "send", "id": 12, "conferma": True}])

    def test_chat_seguito_e_dopodomani(self):
        app = self._app_chat()
        app.call_service = lambda svc, **kw: {"result": {"calendar.personale": {"events": []}}}
        app.chat({"text": "che appuntamenti ho domani"})
        r = app.chat({"text": "e dopodomani?"})["data"]["testo"]
        self.assertIn("Nessun appuntamento", r)

    def test_chat_importi(self):
        app = self._app_chat()
        app.assistant.api = lambda cmd, args: {"ok": True, "error": None, "data": {"voci": [
            {"titolo": "Luce", "importo": 50.0, "scadenza": "2026-11-30"}, {"titolo": "Gas", "importo": 30.5, "scadenza": None}], "n": 2, "totale": 80.5}}
        r = app.chat({"text": "quanto devo pagare?"})["data"]["testo"]
        self.assertIn("80,50", r)

    def test_chat_pianificatore_ia(self):
        app = self._app_chat()
        app.assistant._ia = True
        app.assistant._gen = lambda *a, **k: '{"azione":"agenda","data":"2026-11-21","giorni":1}'
        app.call_service = lambda svc, **kw: {"result": {"calendar.personale": {"events": []}}}
        self.assertIn("sabato 21 novembre", app.chat({"text": "il weekend sono libero?"})["data"]["testo"])
        app.assistant._gen = lambda *a, **k: '{"azione":"risposta","testo":"Bevi acqua."}'
        self.assertEqual(app.chat({"text": "consigli"})["data"]["testo"], "Bevi acqua.")

    def test_chat_agente_cerca_nella_posta_e_risponde(self):
        app = self._app_chat()
        app.assistant._ia = True
        app.assistant.cerca_posta = lambda q, limit=6: [
            {"data": "2026-11-20", "da": "Studio Rossi", "oggetto": "Preventivo", "estratto": "totale 1200 euro"}]
        app.assistant.log = lambda *a: None
        visti = []
        def gen(sistema, prompt, *a, **k):
            visti.append(prompt)
            if "Risultato" not in prompt:
                return '{"azione":"cerca_posta","q":"architetto preventivo"}'
            return '{"azione":"risposta","testo":"Lo studio Rossi ti ha scritto: 1200 euro."}'
        app.assistant._gen = gen
        r = app.chat({"text": "cosa mi ha scritto l'architetto?"})["data"]["testo"]
        self.assertIn("1200", r)
        self.assertEqual(len(visti), 2)
        self.assertIn("Studio Rossi", visti[1])

    def _api_stato(self, stato, chiamate=None):
        def api(cmd, args):
            if chiamate is not None:
                chiamate.append((cmd, args))
            if cmd == "pratiche":
                return {"ok": True, "data": [{"id": 5, "titolo": "Preventivo cucina"}], "error": None}
            if cmd == "pratica_stato":
                return {"ok": True, "error": None, "data": {"stato": stato, "motivo": "Hai gia' risposto.",
                        "domande_aperte": ["Quando ci vediamo?"], "promesse": ["Mandare le misure"]}}
        return api

    def test_chat_stato_pratica_in_attesa(self):
        app = self._app_chat()
        app.assistant._ia = True
        chiamate = []
        app.assistant.api = self._api_stato("in_attesa", chiamate)
        app.assistant._gen = lambda *a, **k: '{"azione":"stato_pratica","q":"Mario"}'
        t = app.chat({"text": "a che punto siamo con Mario?"})["data"]["testo"]
        self.assertIn("Preventivo cucina", t)
        self.assertIn("aspettando", t)
        self.assertIn("Quando ci vediamo?", t)
        self.assertIn("Mandare le misure", t)
        self.assertNotIn("Rispondi sì", t)
        self.assertEqual(app.db.kv.get("chat_pending", ""), "")
        self.assertIn(("pratica_stato", {"id": 5}), chiamate)

    def test_chat_stato_pratica_concluso_propone_la_chiusura(self):
        app = self._app_chat()
        app.assistant._ia = True
        chiuse = []
        base = self._api_stato("concluso")
        def api(cmd, args):
            if cmd == "chiudi":
                chiuse.append(args["id"]); return {"ok": True, "data": {}, "error": None}
            return base(cmd, args)
        app.assistant.api = api
        app.assistant._gen = lambda *a, **k: '{"azione":"stato_pratica","q":"Mario"}'
        t = app.chat({"text": "e' finita con Mario?"})["data"]["testo"]
        self.assertIn("Rispondi sì", t)
        self.assertEqual(json.loads(app.db.kv["chat_pending"])["tipo"], "chiudi")
        self.assertEqual(chiuse, [])  # nessuna chiusura senza conferma
        app.assistant._gen = lambda *a, **k: None
        self.assertIn("pratica chiusa", app.chat({"text": "sì"})["data"]["testo"])
        self.assertEqual(chiuse, [5])

    def test_chat_stato_pratica_non_trovata_o_ia_ko(self):
        app = self._app_chat()
        app.assistant._ia = True
        app.assistant.api = lambda cmd, args: {"ok": True, "data": [], "error": None}
        app.assistant._gen = lambda *a, **k: '{"azione":"stato_pratica","q":"Zeta"}'
        self.assertIn("Non trovo una pratica di Zeta", app.chat({"text": "a che punto e' Zeta?"})["data"]["testo"])
        base = self._api_stato("concluso")
        app.assistant.api = lambda cmd, args: ({"ok": False, "data": None, "error": "x"} if cmd == "pratica_stato" else base(cmd, args))
        self.assertIn("Non riesco a capire", app.chat({"text": "a che punto e' Mario?"})["data"]["testo"])
        self.assertEqual(app.db.kv.get("chat_pending", ""), "")

    def test_chat_agente_non_cicla_all_infinito(self):
        app = self._app_chat()
        app.assistant._ia = True
        app.assistant.cerca_posta = lambda q, limit=6: []
        app.assistant.log = lambda *a: None
        n = []
        app.assistant._gen = lambda *a, **k: (n.append(1), '{"azione":"cerca_posta","q":"x"}')[1]
        r = app.chat({"text": "cerca qualcosa di strano"})["data"]["testo"]
        self.assertLessEqual(len(n), 4)
        self.assertTrue(r)

    def test_find_dict_forme_diverse(self):
        a = {"calendar.personale": {"events": []}}
        for forma in (a, {"result": a}, {"result": {"response": a}}, [{"x": a}]):
            self.assertEqual(ma.find_dict(forma, lambda d: "calendar.personale" in d), a)
        self.assertIsNone(ma.find_dict({"x": 1}, lambda d: "y" in d))

    def test_map_action(self):
        self.assertEqual(ma.map_action("SEND_12"), ("send", 12))
        self.assertEqual(ma.map_action("EDIT_3"), ("edit", 3))
        self.assertEqual(ma.map_action("DISCARD_4"), ("discard", 4))
        self.assertEqual(ma.map_action("EVENT_5"), ("event_add", 5))
        self.assertEqual(ma.map_action("IGNORE_6"), ("event_ignore", 6))
        self.assertIsNone(ma.map_action("OTHER"))
        self.assertIsNone(ma.map_action(None))


if __name__ == "__main__":
    unittest.main()


class TestVelocita(unittest.TestCase):
    def _app(self):
        app = make_app()
        app.args = {}
        app.calls_flags = 0
        app.calls_pub = 0
        app.refresh_flags = lambda: setattr(app, "calls_flags", app.calls_flags + 1)
        app.publish_status = lambda: setattr(app, "calls_pub", app.calls_pub + 1)
        app.assistant.api = lambda cmd, args: {"ok": True, "data": {}, "error": None}
        return app

    def test_comandi_di_lettura_non_aggiornano_il_sensore(self):
        app = self._app()
        for _ in range(3):
            app.run_cmd("pratiche", {})
        self.assertEqual(app.calls_pub, 0)
        self.assertEqual(app.calls_flags, 1)  # stato dei servizi rinnovato una sola volta
        app.run_cmd("chiudi", {"id": 1})
        self.assertEqual(app.calls_pub, 1)

    def test_home_e_status_rinnovano_lo_stato(self):
        app = self._app()
        app.run_cmd("home", {})
        app.run_cmd("home", {})
        self.assertEqual(app.calls_flags, 2)

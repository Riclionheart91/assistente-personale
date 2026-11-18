import os, sys, types, unittest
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

core = types.ModuleType("assistant_core")
core.can_notify = lambda now: not (now.hour >= 22 or (now.hour, now.minute) < (7, 30))
core.brief_due = lambda now, last: last != now.date() and (now.hour, now.minute) >= (7, 30)
sys.modules["assistant_core"] = core
sys.modules["sources"] = types.ModuleType("sources")

import mail_assistant as ma  # noqa: E402

# Tolgo i moduli finti, cosi' gli altri test importano quelli veri.
for _n in ("assistant_core", "sources", "mail_assistant"):
    sys.modules.pop(_n, None)


class FakeAssistant:
    def __init__(self):
        self.queue, self.briefs = [], 0
    def queue_notification(self, t, x): self.queue.append((t, x))
    def brief_enabled(self): return True
    def build_brief(self, now): return {"title": "B", "text": "t", "due_ids": []}
    def mark_brief_sent(self, now, ids): self.briefs += 1
    def pending_drafts(self, n): return []
    def pending_events(self, n): return []


class FakeDB:
    def kv_get(self, k): return None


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
        with mock.patch.object(ma, "datetime") as dt:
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

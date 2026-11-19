"""Test di sources.py: nessuna rete, tutti i trasporti sono finti."""
import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import date
from email.message import EmailMessage

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "appdaemon", "apps", "mail_assistant"))
import sources as S  # noqa: E402


def mail_semplice(subject="Ciao", body="Testo", extra=None):
    m = EmailMessage()
    m["From"] = "Mario Rossi <Mario@Example.com>"
    m["To"] = "me@example.com"
    m["Subject"] = subject
    m["Date"] = "Tue, 17 Nov 2026 10:00:00 +0100"
    m["Message-ID"] = "<abc@example.com>"
    for k, v in (extra or {}).items():
        m[k] = v
    m.set_content(body)
    return m


class TestParse(unittest.TestCase):
    def test_semplice(self):
        d = S.parse_email_bytes(mail_semplice().as_bytes(), uid="7")
        self.assertEqual(d["uid"], "7")
        self.assertEqual(d["from_addr"], "mario@example.com")
        self.assertEqual(d["from_name"], "Mario Rossi")
        self.assertEqual(d["body"], "Testo")
        self.assertEqual(d["message_id"], "<abc@example.com>")
        self.assertFalse(d["list_unsubscribe"])
        self.assertIsNone(d["graph_id"])
        self.assertEqual(d["attachments"], [])
        self.assertNotIn("+", d["date"])  # naive

    def test_multipart_preferisce_testo_e_allegato(self):
        m = mail_semplice(body="versione testo",
                          extra={"List-Unsubscribe": "<mailto:x@y.z>"})
        m.add_alternative("<p>versione <b>html</b></p>", subtype="html")
        m.add_attachment(b"%PDF", maintype="application", subtype="pdf",
                         filename="fattura.pdf")
        d = S.parse_email_bytes(m.as_bytes())
        self.assertEqual(d["body"], "versione testo")
        self.assertEqual(d["attachments"], ["fattura.pdf"])
        self.assertTrue(d["list_unsubscribe"])

    def test_solo_html(self):
        m = EmailMessage()
        m["From"] = "a@b.it"
        m["Subject"] = "x"
        m.set_content("<html><style>p{}</style><body><p>Ciao</p><p>Mondo &amp; co</p>"
                      "<script>evil()</script></body></html>", subtype="html")
        d = S.parse_email_bytes(m.as_bytes())
        self.assertEqual(d["body"], "Ciao\n\nMondo & co")

    def test_intestazione_codificata(self):
        raw = (b"From: =?utf-8?q?Caff=C3=A8_Bar?= <bar@x.it>\r\n"
               b"Subject: =?utf-8?B?QsO2bGxldHRhIGx1Y2U=?=\r\n"
               b"Reply-To: Altro <Altro@x.it>\r\n\r\ncorpo")
        d = S.parse_email_bytes(raw)
        self.assertEqual(d["from_name"], "Caffè Bar")
        self.assertEqual(d["subject"], "Bölletta luce")
        self.assertEqual(d["reply_to"], "altro@x.it")

    def test_data_rotta(self):
        d = S.parse_email_bytes(b"From: a@b.it\r\nDate: ieri sera\r\nSubject: s\r\n\r\nx")
        self.assertRegex(d["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_strip_html_vuoto(self):
        self.assertEqual(S.strip_html(""), "")


class FakeImap:
    def __init__(self, messaggi):
        self.messaggi = messaggi  # {uid: bytes}
        self.chiamate = []
        self.logout_fatto = False

    def login(self, u, p):
        self.chiamate.append(("login",))

    def select(self, folder, readonly=False):
        self.chiamate.append(("select", folder, readonly))
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        self.chiamate.append((cmd,) + args)
        if cmd == "SEARCH":
            if args[1] == "UID":
                n = int(args[2].split(":")[0])
                ids = [u for u in self.messaggi if u >= n] or [max(self.messaggi)]
            else:
                ids = list(self.messaggi)
            return "OK", [" ".join(str(i) for i in ids).encode()]
        u = int(args[0])
        return "OK", [(b"%d (BODY[] {10}" % u, self.messaggi[u]), b")"]

    def logout(self):
        self.logout_fatto = True


class TestGmail(unittest.TestCase):
    def setUp(self):
        self.msgs = {i: mail_semplice(subject=f"m{i}").as_bytes() for i in range(1, 6)}

    def _gm(self, fake):
        return S.GmailImap("u@gmail.com", "pw", imap_factory=lambda h: fake)

    def test_primo_avvio(self):
        fake = FakeImap(self.msgs)
        out = self._gm(fake).fetch_new(0, since_days=30, limit=3)
        self.assertEqual([m["uid"] for m in out], ["3", "4", "5"])
        self.assertIn(("select", "INBOX", True), fake.chiamate)
        ricerca = [c for c in fake.chiamate if c[0] == "SEARCH"][0]
        self.assertEqual(ricerca[2], "SINCE")
        self.assertRegex(ricerca[3], r"^\d\d-(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{4}$")
        self.assertTrue(all(c[2] == "(BODY.PEEK[])" for c in fake.chiamate if c[0] == "FETCH"))
        self.assertTrue(fake.logout_fatto)

    def test_incrementale_e_ultimo_uid(self):
        fake = FakeImap(self.msgs)
        self.assertEqual([m["uid"] for m in self._gm(fake).fetch_new(3)], ["4", "5"])
        # nessun nuovo messaggio: il server restituisce comunque l'ultimo, va filtrato
        fake2 = FakeImap(self.msgs)
        self.assertEqual(self._gm(fake2).fetch_new(5), [])
        self.assertTrue(fake2.logout_fatto)

    def test_logout_con_errore(self):
        fake = FakeImap(self.msgs)
        fake.select = lambda *a, **k: (_ for _ in ()).throw(imaplib_error())
        with self.assertRaises(Exception):
            self._gm(fake).fetch_new(0)
        self.assertTrue(fake.logout_fatto)

    def test_data_imap(self):
        self.assertEqual(S.GmailImap._data_imap(date(2026, 3, 5)), "05-Mar-2026")


def imaplib_error():
    import imaplib
    return imaplib.IMAP4.error("boom")


class TestReply(unittest.TestCase):
    META = {"message_id": "<m2@x>", "references": "<m1@x>", "reply_to": "",
            "from_addr": "mario@example.com", "subject": "Fattura"}

    def test_thread(self):
        r = S.build_reply(self.META, "Grazie", "me@gmail.com")
        self.assertEqual(r["Subject"], "Re: Fattura")
        self.assertEqual(r["To"], "mario@example.com")
        self.assertEqual(r["In-Reply-To"], "<m2@x>")
        self.assertEqual(r["References"], "<m1@x> <m2@x>")
        self.assertEqual(r["From"], "me@gmail.com")
        self.assertTrue(r["Message-ID"] and r["Date"])
        self.assertIn("Grazie", r.get_content())

    def test_re_non_duplicato_e_reply_to(self):
        meta = dict(self.META, subject="RE: Fattura", reply_to="altro@x.it", references="")
        r = S.build_reply(meta, "ok", "me@gmail.com")
        self.assertEqual(r["Subject"], "RE: Fattura")
        self.assertEqual(r["To"], "altro@x.it")
        self.assertEqual(r["References"], "<m2@x>")

    def test_smtp_send(self):
        class Smtp:
            def __init__(self):
                self.v = []

            def login(self, u, p):
                self.v.append("login")

            def send_message(self, m):
                self.v.append("send")

            def quit(self):
                self.v.append("quit")
        s = Smtp()
        args = []
        S.smtp_send(S.build_reply(self.META, "x", "me@gmail.com"), "me@gmail.com", "pw",
                    smtp_factory=lambda h, p: (args.append((h, p)), s)[1])
        self.assertEqual(s.v, ["login", "send", "quit"])
        self.assertEqual(args, [("smtp.gmail.com", 465)])


class FakeHttp:
    """Risponde in base a una sottostringa dell'URL; registra le chiamate."""

    def __init__(self):
        self.code = {}
        self.chiamate = []

    def metti(self, sottostringa, *risposte):
        self.code.setdefault(sottostringa, []).extend(risposte)

    def __call__(self, method, url, headers=None, data=None, form=None, json_body=None):
        self.chiamate.append({"method": method, "url": url, "headers": headers or {},
                              "form": form, "json": json_body})
        for k, lst in self.code.items():
            if k in url:
                return lst.pop(0) if len(lst) > 1 else lst[0]
        raise AssertionError("URL inatteso " + url)


class TestGraph(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "tok.json")
        self.t = [1000.0]
        self.http = FakeHttp()
        self.g = S.GraphClient("cid", self.path, http=self.http, now=lambda: self.t[0])

    def tearDown(self):
        self.dir.cleanup()

    def _login(self):
        self.http.metti("/token", (200, {"access_token": "AT1", "refresh_token": "RT1",
                                        "expires_in": 3600}))
        self.assertTrue(self.g.poll_device_login("dc"))

    def test_device_login(self):
        self.assertFalse(self.g.has_token())
        self.http.metti("/devicecode", (200, {"user_code": "ABC", "device_code": "dc",
                                              "verification_uri": "https://microsoft.com/devicelogin",
                                              "interval": 5, "expires_in": 900}))
        r = self.g.start_device_login()
        self.assertEqual(r["user_code"], "ABC")
        self.assertIn("/consumers/", self.http.chiamate[0]["url"])
        self.assertIn("Mail.Send", self.http.chiamate[0]["form"]["scope"])
        self.assertNotIn("client_secret", self.http.chiamate[0]["form"])
        self.http.metti("/token",
                        (400, {"error": "authorization_pending"}),
                        (400, {"error": "slow_down"}),
                        (200, {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600}))
        self.assertFalse(self.g.poll_device_login("dc"))
        self.assertFalse(self.g.poll_device_login("dc"))
        self.assertTrue(self.g.poll_device_login("dc"))
        self.assertTrue(self.g.has_token())
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_errore_vero(self):
        self.http.metti("/token", (400, {"error": "expired_token"}))
        with self.assertRaises(RuntimeError):
            self.g.poll_device_login("dc")

    def test_refresh(self):
        self._login()
        self.http.metti("/me/calendarView", (200, {"value": []}))
        self.g.calendar_view("2026-11-18T00:00:00", "2026-11-19T00:00:00")
        self.assertEqual(self.http.chiamate[-1]["headers"]["Authorization"], "Bearer AT1")
        # scade: margine di 120 s
        self.t[0] += 3600 - 100
        self.http.code["/token"] = [(200, {"access_token": "AT2", "expires_in": 3600})]
        self.g.calendar_view("2026-11-18T00:00:00", "2026-11-19T00:00:00")
        self.assertEqual(self.http.chiamate[-1]["headers"]["Authorization"], "Bearer AT2")
        rinnovo = [c for c in self.http.chiamate if c["form"] and c["form"].get("grant_type") == "refresh_token"]
        self.assertEqual(len(rinnovo), 1)
        self.assertEqual(rinnovo[0]["form"]["refresh_token"], "RT1")
        # il refresh token vecchio resta se il server non ne manda uno nuovo
        with open(self.path) as f:
            self.assertEqual(json.load(f)["refresh_token"], "RT1")

    def test_refresh_nuovo_token_salvato(self):
        self._login()
        self.t[0] += 4000
        self.http.code["/token"] = [(200, {"access_token": "AT2", "refresh_token": "RT2",
                                           "expires_in": 3600})]
        self.http.metti("/me/calendarView", (200, {"value": []}))
        self.g.calendar_view("2026-11-18T00:00:00", "2026-11-19T00:00:00")
        with open(self.path) as f:
            self.assertEqual(json.load(f)["refresh_token"], "RT2")

    def test_cartella_inviata(self):
        self._login()
        self.http.metti("/me/mailFolders/sentitems/messages", (200, {"value": []}))
        self.assertEqual(self.g.inbox_since("2026-11-10T08:00:00", folder="sentitems"), [])
        self.assertIn("/me/mailFolders/sentitems/messages", self.http.chiamate[-1]["url"])

    def test_cestino_non_e_cancellazione_definitiva(self):
        self._login()
        self.http.metti("/me/messages/AAA%3D/move", (201, {"id": "BBB"}))
        self.g.trash_message("AAA=")
        c = self.http.chiamate[-1]
        self.assertEqual(c["method"], "POST")
        self.assertEqual(c["json"], {"destinationId": "deleteditems"})
        self.assertNotIn("DELETE", [x["method"] for x in self.http.chiamate])

    def test_ensure_folder_crea_il_percorso(self):
        self._login()
        self.http.metti("/me/mailFolders?", (200, {"value": [{"id": "P1", "displayName": "Pratiche"}]}))
        self.http.metti("/me/mailFolders/P1/childFolders?", (200, {"value": []}))
        self.http.metti("/me/mailFolders/P1/childFolders", (201, {"id": "Y1", "displayName": "2026"}))
        self.assertEqual(self.g.ensure_folder("Pratiche/2026"), "Y1")

    def test_inbox_since(self):
        self._login()
        self.http.metti("/me/mailFolders/inbox/messages", (200, {"value": [{
            "id": "AAA=", "internetMessageId": "<g1@outlook>", "subject": "Bolletta",
            "from": {"emailAddress": {"name": "Dolomiti", "address": "Info@Dolomiti.it"}},
            "replyTo": [], "toRecipients": [{"emailAddress": {"address": "me@outlook.it"}}],
            "receivedDateTime": "2026-11-17T09:00:00Z",
            "body": {"contentType": "text", "content": "Importo 50 euro"},
            "internetMessageHeaders": [{"name": "List-Unsubscribe", "value": "<x>"},
                                       {"name": "References", "value": "<r1>"}],
            "attachments": [{"name": "bolletta.pdf"}]}]}))
        out = self.g.inbox_since("2026-11-10T08:00:00", top=20)
        c = self.http.chiamate[-1]
        self.assertEqual(c["headers"]["Prefer"], 'outlook.body-content-type="text"')
        self.assertIn("receivedDateTime%20ge", c["url"])
        self.assertIn("%24top=20", c["url"].replace("$", "%24"))
        self.assertIn("internetMessageHeaders", c["url"])
        m = out[0]
        self.assertEqual((m["uid"], m["graph_id"]), ("AAA=", "AAA="))
        self.assertEqual(m["message_id"], "<g1@outlook>")
        self.assertEqual(m["from_addr"], "info@dolomiti.it")
        self.assertTrue(m["list_unsubscribe"])
        self.assertEqual(m["references"], "<r1>")
        self.assertEqual(m["attachments"], ["bolletta.pdf"])
        self.assertEqual(m["body"], "Importo 50 euro")
        self.assertEqual(m["to"], "me@outlook.it")

    def test_reply(self):
        self._login()
        self.http.metti("/reply", (202, {}))
        self.g.reply("AAA=", "ciao")
        c = self.http.chiamate[-1]
        self.assertEqual(c["method"], "POST")
        self.assertEqual(c["json"], {"comment": "ciao"})
        self.http.code["/reply"] = [(403, {"error": "x"})]
        with self.assertRaises(RuntimeError):
            self.g.reply("AAA=", "ciao")

    def test_calendario(self):
        self._login()
        self.http.metti("/me/calendarView", (200, {"value": [
            {"subject": "Dentista", "isAllDay": False,
             "start": {"dateTime": "2026-11-18T09:00:00.0000000"},
             "end": {"dateTime": "2026-11-18T10:00:00.0000000"}},
            {"subject": "Ferie", "isAllDay": True,
             "start": {"dateTime": "2026-11-20T00:00:00.0000000"},
             "end": {"dateTime": "2026-11-21T00:00:00.0000000"}}]}))
        ev = self.g.calendar_view("2026-11-18T00:00:00", "2026-11-25T00:00:00")
        self.assertEqual(ev[0]["titolo"], "Dentista")
        self.assertFalse(ev[0]["tutto_il_giorno"])
        self.assertTrue(ev[1]["tutto_il_giorno"])
        self.assertEqual(ev[1]["inizio"], "2026-11-20T00:00:00")

    def test_senza_token(self):
        with self.assertRaises(RuntimeError):
            self.g.inbox_since("2026-11-10T00:00:00")


class FakeDb:
    def __init__(self):
        self.c = {}

    def llm_count(self, giorno, name):
        return self.c.get((giorno, name), 0)

    def llm_inc(self, giorno, name):
        self.c[(giorno, name)] = self.c.get((giorno, name), 0) + 1


def gem_ok(testo):
    return 200, {"candidates": [{"content": {"parts": [{"text": testo}]}}]}


def oa_ok(testo):
    return 200, {"choices": [{"message": {"content": testo}}]}


GEM = {"name": "gem", "kind": "gemini", "model": "m-g", "api_key": "SECRET-G", "daily_limit": 10}
GRQ = {"name": "groq", "kind": "openai", "model": "m-o", "api_key": "SECRET-O",
       "base_url": "https://api.groq.com/openai/v1/", "daily_limit": 10}


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.db = FakeDb()
        self.chiamate = []
        self.risposte = []

    def post(self, url, headers, body):
        self.chiamate.append((url, headers, body))
        r = self.risposte.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def router(self, provs):
        return S.LLMRouter(provs, self.db, today=lambda: date(2026, 11, 18),
                           http_post=self.post, log=lambda *a: None)

    def test_gemini_chiave_nell_header(self):
        self.risposte = [gem_ok("ciao")]
        self.assertEqual(self.router([GEM]).generate("sys", "p", want_json=False), "ciao")
        url, hdr, body = self.chiamate[0]
        self.assertNotIn("SECRET", url)
        self.assertEqual(hdr["x-goog-api-key"], "SECRET-G")
        self.assertIn("m-g:generateContent", url)
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], "sys")
        self.assertEqual(body["generationConfig"]["temperature"], 0.3)
        self.assertNotIn("responseMimeType", body["generationConfig"])
        self.assertEqual(self.db.llm_count("2026-11-18", "gem"), 1)

    def test_openai_e_json_con_fence(self):
        self.risposte = [oa_ok('```json\n{"a": 1}\n```')]
        out = self.router([GRQ]).generate("s", "p", want_json=True)
        self.assertEqual(json.loads(out), {"a": 1})
        url, hdr, body = self.chiamate[0]
        self.assertEqual(url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(hdr["Authorization"], "Bearer SECRET-O")
        self.assertEqual(body["response_format"], {"type": "json_object"})

    def test_gemini_json_mime(self):
        self.risposte = [gem_ok("{}")]
        self.router([GEM]).generate("s", "p", want_json=True)
        self.assertEqual(self.chiamate[0][2]["generationConfig"]["responseMimeType"],
                         "application/json")

    def test_quote_per_scopo(self):
        # limite 10: analisi 6, bozza 9, chat 10
        self.risposte = [gem_ok("x")] * 30
        r = self.router([dict(GEM, daily_limit=10)])
        for _ in range(6):
            self.assertEqual(r.generate("s", "p", purpose="analisi"), "x")
        self.assertIsNone(r.generate("s", "p", purpose="analisi"))
        for _ in range(3):
            self.assertEqual(r.generate("s", "p", purpose="bozza"), "x")
        self.assertIsNone(r.generate("s", "p", purpose="bozza"))
        self.assertEqual(r.generate("s", "p", purpose="chat"), "x")
        self.assertIsNone(r.generate("s", "p", purpose="chat"))
        self.assertEqual(self.db.llm_count("2026-11-18", "gem"), 10)

    def test_fallback_su_429_e_rete(self):
        self.risposte = [(429, {}), oa_ok("dal secondo")]
        self.assertEqual(self.router([GEM, GRQ]).generate("s", "p"), "dal secondo")
        self.assertEqual(self.db.llm_count("2026-11-18", "gem"), 1)  # la richiesta era partita
        self.risposte = [TimeoutError(), oa_ok("ancora")]
        self.assertEqual(self.router([GEM, GRQ]).generate("s", "p"), "ancora")

    def test_esaurito_salta_senza_contare(self):
        self.db.c[("2026-11-18", "gem")] = 6
        self.risposte = [oa_ok("solo groq")]
        self.assertEqual(self.router([GEM, GRQ]).generate("s", "p"), "solo groq")
        self.assertEqual(self.db.llm_count("2026-11-18", "gem"), 6)

    def test_json_strano_e_risposta_vuota(self):
        self.risposte = [gem_ok("non json"), oa_ok('{"ok": true}')]
        out = self.router([GEM, GRQ]).generate("s", "p", want_json=True)
        self.assertEqual(json.loads(out), {"ok": True})
        self.risposte = [(200, {"strano": 1}), (500, {})]
        self.assertIsNone(self.router([GEM, GRQ]).generate("s", "p"))

    def test_nessun_provider(self):
        self.assertIsNone(self.router([]).generate("s", "p"))


if __name__ == "__main__":
    unittest.main()


class TestAllegati(unittest.TestCase):
    def test_formati_e_ocr(self):
        import io
        import zipfile
        from unittest import mock
        import sources as s
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('word/document.xml', '<w:p><w:t>Ciao</w:t></w:p>')
        self.assertIn('Ciao', s.estrai_testo('a.docx', '', b.getvalue()))
        self.assertIsNone(s.estrai_testo('a.zip', '', b'x'))
        with mock.patch.object(s, '_ocr_disponibile', return_value=False):
            self.assertIsNone(s.estrai_testo('foto.jpg', 'image/jpeg', b'x'))
        with mock.patch.object(s, '_ocr_disponibile', return_value=True), \
                mock.patch.object(s, '_tesseract', return_value='Fattura 80 euro entro il 30'):
            self.assertIn('Fattura', s.estrai_testo('scan.png', 'image/png', b'x'))

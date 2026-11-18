"""App AppDaemon: assistente personale (Fase 1). Wrapper sottile sul core."""
import hmac
import json
import os
import re
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import appdaemon.plugins.hass.hassapi as hass  # noqa: E402
import assistant_core as core  # noqa: E402
import sources  # noqa: E402

# Unico destinatario ammesso per le notifiche (iPhone di Riccardo).
NOTIFY_TARGET = "notify/mobile_app_rics_iphone"


def extract_items(obj):
    """Cerca ricorsivamente la chiave 'items' (forma di todo/get_items variabile)."""
    if isinstance(obj, dict):
        if "items" in obj and isinstance(obj["items"], list):
            return obj["items"]
        for v in obj.values():
            r = extract_items(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = extract_items(v)
            if r is not None:
                return r
    return None


def map_action(action):
    """Da id azione della notifica a (tipo, id). Es. 'SEND_12' -> ('send', 12)."""
    if not action or "_" not in str(action):
        return None
    prefix, _, rest = str(action).rpartition("_")
    kinds = {"SEND": "send", "EDIT": "edit", "DISCARD": "discard",
             "EVENT": "event_add", "IGNORE": "event_ignore",
             "MOVE": "move", "KEEP": "keep", "TRASH": "trash"}
    if prefix in kinds and rest.isdigit():
        return kinds[prefix], int(rest)
    return None


def find_dict(obj, pred, depth=0):
    """Primo dizionario annidato che soddisfa pred (la forma della risposta dei servizi varia)."""
    if depth > 6:
        return None
    if isinstance(obj, dict):
        if pred(obj):
            return obj
        for v in obj.values():
            r = find_dict(v, pred, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_dict(v, pred, depth + 1)
            if r is not None:
                return r
    return None


class MailAssistant(hass.Hass):

    def initialize(self):
        a = self.args
        self.todo_entity = a.get("todo_entity", "todo.promemoria")
        self.calendar_entity = a.get("calendar_entity", "calendar.personale")
        self.other_calendars = a.get("other_calendars", [])  # sola lettura
        self.max_proposals = int(a.get("max_proposals_per_brief", 3))
        self.ingest_minutes = int(a.get("ingest_minutes", 10))
        data_dir = a.get("data_dir", "/config/mail_assistant")
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.db = core.DB(os.path.join(data_dir, "assistente.db"))
        profile = {}
        try:
            import yaml
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   a.get("profile_file", "profilo.yaml"))) as f:
                profile = yaml.safe_load(f) or {}
        except Exception as e:
            self.log("Profilo non letto: %s" % e)
        self.profile = profile
        self.gmail_user = a.get("gmail_user")
        self.gmail_pw = a.get("gmail_app_password")
        self.gmail = (sources.GmailImap(self.gmail_user, self.gmail_pw)
                      if self.gmail_user and self.gmail_pw else None)
        cid = a.get("outlook_client_id")
        self.graph = (sources.GraphClient(cid, os.path.join(data_dir, "token_outlook.json"))
                      if cid else None)
        provs = [p for p in (a.get("providers") or [])
                 if p.get("api_key") and not str(p["api_key"]).startswith("CHIAVE_")]
        self.llm = sources.LLMRouter(provs, self.db)
        self.assistant = core.Assistant(
            self.db, self.llm, self.profile, self.make_senders(), dict(a), now=datetime.now, log=self.log)
        self._last_brief_date = None
        self._login = None
        self._outlook_error = False
        self.assistant.graph = self.graph
        self.refresh_flags()
        self.listen_event(self.on_action, "mobile_app_notification_action")
        self.listen_event(self.on_cmd, "assistente_cmd")  # comandi dal pannello in Home Assistant
        self.register_endpoint(self.on_http, "assistente")  # comandi dalla pagina standalone
        self.run_every(self.tick, "now+5", 60)
        self.run_every(self.sync_mail, "now+30", self.ingest_minutes * 60)
        self.run_every(self.sync_todo, "now+60", int(a.get("todo_sync_minutes", 10)) * 60)
        self.publish_status()
        self.log("MailAssistant avviato")

    def make_senders(self):
        """Invio risposte: usato dal core SOLO dopo la conferma dalla notifica."""
        senders = {}
        if self.gmail:
            def send_gmail(meta, subject, to, body):
                msg = sources.build_reply(meta, body, self.gmail_user)
                sources.smtp_send(msg, self.gmail_user, self.gmail_pw)
            senders["gmail"] = send_gmail
        if self.graph:
            def send_outlook(meta, subject, to, body):
                if not meta.get("graph_id"):
                    raise RuntimeError("id messaggio Outlook mancante")
                self.graph.reply(meta["graph_id"], body)
            senders["outlook"] = send_outlook
        return senders

    # --- notifiche -------------------------------------------------------
    def notify(self, title, text, actions=None, tag=None, now=None):
        """Invia solo se fuori dal silenzio; altrimenti in coda. Ritorna True se inviata."""
        now = now or datetime.now()
        if not core.can_notify(now):
            self.assistant.queue_notification(title, text)
            return False
        data = {"push": {"interruption-level": "active"}}
        if actions:
            data["actions"] = actions
        if tag:
            data["tag"] = tag
        # Il target e' fisso: nessun altro dispositivo.
        self.call_service(NOTIFY_TARGET, title=title, message=text, data=data)
        return True

    # --- ciclo principale ------------------------------------------------
    def tick(self, kwargs=None):
        try:
            now = datetime.now()
            last = self._last_brief_date or self.db.kv_get("last_brief_date")
            if isinstance(last, str):
                last = datetime.strptime(last[:10], "%Y-%m-%d").date()
            if self.assistant.brief_enabled() and core.brief_due(now, last):
                brief = self.assistant.build_brief(now)
                if self.notify(brief["title"], brief["text"], tag="brief", now=now):
                    self.assistant.mark_brief_sent(now, brief.get("due_ids", []))
                    self._last_brief_date = now.date()
                    self.send_proposals(now)
            self.poll_login()
            self.assistant.auto_move_pending()
        except Exception as e:
            self.log("Errore tick: %s" % e)

    def send_proposals(self, now):
        left = self.max_proposals
        for d in self.assistant.pending_drafts(left):
            if left <= 0:
                break
            acts = [
                {"action": "SEND_%d" % d["id"], "title": "Invia"},
                {"action": "EDIT_%d" % d["id"], "title": "Modifica",
                 "behavior": "textInput"},
                {"action": "DISCARD_%d" % d["id"], "title": "Scarta",
                 "destructive": True},
            ]
            if self.notify("Bozza: %s" % d["titolo"], d["testo"], acts,
                           tag="draft_%d" % d["id"], now=now):
                self.assistant.mark_draft_notified(d["id"])
                left -= 1
        for e in self.assistant.pending_events(max(left, 0)):
            acts = [
                {"action": "EVENT_%d" % e["pratica_id"], "title": "Aggiungi al calendario"},
                {"action": "IGNORE_%d" % e["pratica_id"], "title": "Ignora"},
            ]
            if self.notify("Scadenza: %s" % e["titolo"], str(e["scadenza"]), acts,
                           tag="event_%d" % e["pratica_id"], now=now):
                self.assistant.mark_event_proposed(e["pratica_id"])

        for m in self.assistant.pending_moves(2):
            acts = [
                {"action": "MOVE_%d" % m["pratica_id"], "title": "Sposta"},
                {"action": "KEEP_%d" % m["pratica_id"], "title": "Lascia dov'e'"},
            ]
            if self.notify("Archivia: %s" % m["titolo"], "Propongo la cartella %s" % m["cartella"], acts,
                           tag="move_%d" % m["pratica_id"], now=now):
                self.assistant.mark_move_proposed(m["pratica_id"])

    # --- sync posta ------------------------------------------------------
    def sync_mail(self, kwargs=None):
        if self.gmail:
            try:
                last_uid = int(self.db.kv_get("gmail_last_uid") or 0)
                mails = self.gmail.fetch_new(last_uid, since_days=30, limit=100)
                if mails:
                    self.assistant.ingest("gmail", mails)
                    self.db.kv_set("gmail_last_uid", str(max(int(m["uid"]) for m in mails)))
            except Exception as e:
                self.log("Errore sync Gmail: %s" % type(e).__name__)
        if self.graph:
            try:
                if not self.graph.has_token():
                    self.start_login()
                else:
                    since = self.db.kv_get("outlook_since") or \
                        (datetime.now() - timedelta(days=30)).isoformat(timespec="seconds")
                    now_iso = datetime.now().isoformat(timespec="seconds")
                    mails = self.graph.inbox_since(since, 100)
                    if mails:
                        self.assistant.ingest("outlook", mails)
                    self.db.kv_set("outlook_since", now_iso)
                    self._outlook_error = False
            except Exception as e:
                self._outlook_error = True
                self.log("Errore sync Outlook: %s" % type(e).__name__)
        self.publish_status()

    # --- login Outlook ---------------------------------------------------
    def start_login(self):
        if self._login:
            return
        r = self.graph.start_device_login()
        self._login = {"device_code": r["device_code"],
                       "interval": int(r.get("interval", 5)),
                       "next": datetime.now(),
                       "expires": datetime.now() + timedelta(seconds=int(r.get("expires_in", 900)))}
        # Il codice non e' un segreto.
        self.notify("Collega Outlook",
                    "Vai su %s e inserisci il codice %s" % (r["verification_uri"], r["user_code"]),
                    tag="outlook_login")

    def poll_login(self):
        l = self._login
        if not l:
            return
        now = datetime.now()
        if now > l["expires"]:
            self._login = None
            return
        if now < l["next"]:
            return
        l["next"] = now + timedelta(seconds=l["interval"])
        try:
            if self.graph.poll_device_login(l["device_code"]):
                self._login = None
                self.log("Outlook collegato")
        except Exception as e:
            self.log("Errore login Outlook: %s" % type(e).__name__)

    # --- sync lista attivita' -------------------------------------------
    def sync_todo(self, kwargs=None):
        try:
            res = self.call_service("todo/get_items", entity_id=self.todo_entity,
                                    status=["needs_action", "completed"])
            items = extract_items(res) or []
            existing = {str(i.get("summary")) for i in items if isinstance(i, dict)}
            for i in items:
                if isinstance(i, dict) and i.get("status") == "completed":
                    self.assistant.close_by_summary(i.get("summary"))
            for p in self.assistant.open_pratiche():
                s = self.assistant.todo_summary(p)
                if s in existing:
                    continue
                kw = {"entity_id": self.todo_entity, "item": s}
                if p.get("scadenza"):
                    kw["due_date"] = str(p["scadenza"])[:10]
                self.call_service("todo/add_item", **kw)
        except Exception as e:
            self.log("Errore sync todo: %s" % type(e).__name__)

    # --- comandi dal pannello --------------------------------------------
    def refresh_flags(self):
        """Stato dei servizi mostrato nel pannello (nessun segreto)."""
        try:
            if self.graph is None:
                outlook = "da_collegare"
            elif self._outlook_error:
                outlook = "errore"
            else:
                outlook = "collegato" if self.graph.has_token() else "da_collegare"
            try:
                cal = self.get_state(self.calendar_entity)
                icloud = "errore" if cal in (None, "unavailable", "unknown") else "collegato"
            except Exception:
                icloud = "errore"
            self.assistant.flags = {"outlook": outlook, "icloud": icloud, "wallet": "non_configurato",
                                    "ia_attiva": bool(self.llm.providers)}
        except Exception as e:
            self.log("Errore stato servizi: %s" % type(e).__name__)

    def run_cmd(self, cmd, args):
        """Esegue un comando del pannello (da evento HA o da richiesta HTTP). Ritorna {ok,data,error}."""
        args = args if isinstance(args, dict) else {}
        try:
            self.refresh_flags()
            if cmd == "chat":
                res = self.chat(args)
            elif cmd == "ha_agenda":
                res = self.ha_agenda(args)
            elif cmd == "ha_chat":
                res = self.ha_chat(args)
            else:
                res = self.assistant.api(cmd, args)
                if cmd == "evento" and res.get("ok") and (res.get("data") or {}).get("event"):
                    self.create_event(res["data"]["event"])
        except Exception as e:
            self.log("Errore comando %s: %s" % (cmd, type(e).__name__))
            res = {"ok": False, "data": None, "error": "Errore interno."}
        self.publish_status()
        return res

    # --- chat: capisce a regole le richieste comuni, poi (se attiva) l'IA ----
    GIORNI_IT = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    MESI_IT = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
               "settembre", "ottobre", "novembre", "dicembre"]

    def _data_it(self, d):
        return "%s %d %s" % (self.GIORNI_IT[d.weekday()], d.day, self.MESI_IT[d.month - 1])

    def _ok_testo(self, testo):
        return {"ok": True, "data": {"testo": testo}, "error": None}

    def chat(self, args):
        text = str(args.get("text", "")).strip()[:500]
        if not text:
            return {"ok": False, "data": None, "error": "Messaggio vuoto."}
        now = datetime.now()
        it = core.chat_intent(text, now)
        tipo = it["tipo"]
        if tipo == "annulla":
            self.db.kv_set("chat_pending", "")
            return self._ok_testo("Ok, lascio stare.")
        if tipo == "conferma":
            return self._ok_testo(self._chat_conferma())
        if tipo == "promemoria":
            return self._ok_testo(self._chat_promemoria(it))
        if tipo == "evento":
            return self._ok_testo(self._chat_evento(it))
        if tipo == "agenda":
            return self._ok_testo(self._chat_agenda(it))
        if tipo == "sospeso":
            return self._ok_testo(self._chat_sospeso())
        return self._ok_testo(self._chat_libera(text))

    def _quando(self, d, ora):
        if not d:
            return ""
        return " per %s%s" % (self._data_it(d), (" alle %s" % ora.strftime("%H:%M")) if ora else "")

    def _chat_promemoria(self, it):
        titolo = it["titolo"] or "Promemoria"
        kw = {"entity_id": self.todo_entity, "item": titolo[:200]}
        if it["data"] and it["ora"]:
            kw["due_datetime"] = "%s %s" % (it["data"].isoformat(), it["ora"].strftime("%H:%M:%S"))
        elif it["data"]:
            kw["due_date"] = it["data"].isoformat()
        self.call_service("todo/add_item", **kw)
        msg = "Fatto: «%s» in Promemoria%s." % (titolo, self._quando(it["data"], it["ora"]))
        m = re.search(r"\ba\s+([A-Za-zÀ-ú]{3,})\s*$", titolo)
        if m:
            r = self.assistant.api("pratiche", {"filtro": "aperte", "q": m.group(1), "limit": 3})
            trovate = (r.get("data") or []) if r.get("ok") else []
            if trovate:
                msg += " C'è anche una pratica aperta: «%s»." % trovate[0]["titolo"]
        return msg

    def _chat_evento(self, it):
        if not it["data"]:
            return "Per quando lo metto? Scrivimi il giorno, per esempio «sabato alle 10»."
        titolo = it["titolo"] or "Appuntamento"
        self.db.kv_set("chat_pending", json.dumps({"titolo": titolo[:120], "data": it["data"].isoformat(),
                                                  "ora": it["ora"].strftime("%H:%M") if it["ora"] else None}))
        return "Aggiungo «%s» al calendario%s? Rispondi sì per confermare." % (
            titolo, self._quando(it["data"], it["ora"]) or " (tutto il giorno)")

    def _chat_conferma(self):
        raw = self.db.kv_get("chat_pending")
        if not raw:
            return "Non c'è niente da confermare."
        self.db.kv_set("chat_pending", "")
        p = json.loads(raw)
        d = datetime.strptime(p["data"], "%Y-%m-%d").date()
        if p.get("ora"):
            inizio = datetime.strptime("%s %s" % (p["data"], p["ora"]), "%Y-%m-%d %H:%M")
            self.call_service("calendar/create_event", entity_id=self.calendar_entity, summary=p["titolo"],
                              start_date_time=inizio.strftime("%Y-%m-%d %H:%M:%S"),
                              end_date_time=(inizio + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"))
        else:
            self.call_service("calendar/create_event", entity_id=self.calendar_entity, summary=p["titolo"],
                              start_date=d.isoformat(), end_date=(d + timedelta(days=1)).isoformat())
        return "Fatto: «%s» è nel calendario." % p["titolo"]

    def _chat_agenda(self, it):
        d0 = it["data"]
        d1 = d0 + timedelta(days=it["giorni"])
        cal = [self.calendar_entity] + list(self.other_calendars or [])
        r = self.ha_agenda({"entities": cal, "start": d0.isoformat() + "T00:00:00", "end": d1.isoformat() + "T00:00:00"})
        per = (r.get("data") or {}) if r.get("ok") else {}
        eventi = []
        for ent, v in per.items():
            for e in (v or {}).get("events", []):
                st = str(e.get("start", ""))
                eventi.append((st, e.get("summary") or "(senza titolo)", ent != self.calendar_entity))
        eventi.sort()
        if it["giorni"] == 1:
            testa = self._data_it(d0)
        else:
            testa = "da %s a %s" % (self._data_it(d0), self._data_it(d1 - timedelta(days=1)))
        if not eventi:
            return "Nessun appuntamento %s." % ("il " + testa if it["giorni"] == 1 else testa)
        righe = []
        for st, titolo, altro in eventi:
            quando = st[11:16] if len(st) > 10 else "tutto il giorno"
            giorno = "" if it["giorni"] == 1 else st[8:10] + "/" + st[5:7] + " "
            righe.append("%s%s %s%s" % (giorno, quando, titolo, " (altro calendario)" if altro else ""))
        return "%s:\n%s" % (testa[:1].upper() + testa[1:], "\n".join(righe[:15]))

    def _chat_sospeso(self):
        r = self.assistant.api("pratiche", {"filtro": "aperte", "limit": 8})
        lista = (r.get("data") or []) if r.get("ok") else []
        if not lista:
            return "Non hai niente in sospeso."
        righe = []
        for c in lista:
            scad = (" entro %s" % c["scadenza"]) if c.get("scadenza") else ""
            righe.append("%s%s" % (c["titolo"], scad))
        return "Hai %d pratiche aperte:\n%s" % (len(lista), "\n".join(righe))

    def _chat_libera(self, text):
        sistema = ("Sei l'assistente personale di Riccardo. Rispondi in italiano, in modo breve, con tono informale e senza emoji. "
                   "Non puoi eseguire azioni e non puoi controllare la casa: se te lo chiede, dillo. "
                   "Puoi solo rispondere a domande. Non inventare appuntamenti, email o pratiche.")
        out = self.assistant._gen(sistema, core.sanitize(text), False, "chat")
        if out:
            return str(out).strip()[:800]
        return ("Non ho capito. Posso dirti gli appuntamenti («che appuntamenti ho domani»), "
                "ricordarti qualcosa («ricordami di chiamare Luca domani alle 18») o dirti cosa hai in sospeso.")

    def ha_agenda(self, args):
        # solo i calendari noti, in sola lettura
        consentiti = [self.calendar_entity] + list(self.other_calendars or [])
        ent = [e for e in (args.get("entities") or []) if e in consentiti] or [self.calendar_entity]
        rx = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")
        a, b = str(args.get("start", "")), str(args.get("end", ""))
        if not (rx.match(a) and rx.match(b)):
            return {"ok": False, "data": None, "error": "Date non valide."}
        r = self.call_service("calendar/get_events", entity_id=ent, start_date_time=a, end_date_time=b)
        per = find_dict(r, lambda d: any(e in d for e in ent)) or {}
        return {"ok": True, "data": {e: per[e] for e in ent if e in per}, "error": None}

    def ha_chat(self, args):
        text = str(args.get("text", "")).strip()[:1000]
        if not text:
            return {"ok": False, "data": None, "error": "Messaggio vuoto."}
        kw = {"text": text, "language": "it"}
        if args.get("conversation_id"):
            kw["conversation_id"] = str(args["conversation_id"])[:64]
        r = self.call_service("conversation/process", **kw)
        ris = find_dict(r, lambda d: "response" in d and "conversation_id" in d) or find_dict(r, lambda d: "speech" in d)
        if ris is not None and "response" not in ris:
            ris = {"response": {"speech": ris["speech"]}}
        return {"ok": True, "data": ris or {}, "error": None}

    def on_cmd(self, event_name, data, kwargs=None):
        data = data or {}
        req_id = str(data.get("req_id", ""))
        res = self.run_cmd(str(data.get("cmd", "")), data.get("args"))
        self.fire_event("assistente_reply", req_id=req_id, ok=bool(res.get("ok")),
                        data=res.get("data"), error=res.get("error"))

    def on_http(self, data, **kwargs):
        """Endpoint REST /api/appdaemon/assistente (protetto da api_key di AppDaemon)."""
        data = data if isinstance(data, dict) else {}
        # La chiave viene controllata qui (non ci si affida solo ad AppDaemon): senza chiave configurata, chiuso.
        atteso = str(self.args.get("api_token") or "")
        dato = str(data.get("key") or "")
        if len(atteso) < 16 or not hmac.compare_digest(dato.encode(), atteso.encode()):
            return {"ok": False, "data": None, "error": "Accesso negato."}, 401
        cmd = str(data.get("cmd", ""))
        if not re.match(r"^[a-z_]{1,40}$", cmd):
            return {"ok": False, "data": None, "error": "Comando non valido."}, 400
        return self.run_cmd(cmd, data.get("args")), 200

    # --- azioni dalle notifiche -----------------------------------------
    def on_action(self, event_name, data, kwargs=None):
        try:
            action = (data or {}).get("action")
            if not map_action(action):
                return
            res = self.assistant.handle_action(action, (data or {}).get("reply_text"))
            if res.get("event"):
                self.create_event(res["event"])
            if res.get("draft"):
                self.propose_draft(res["draft"])
            self.publish_status()
        except Exception as e:
            self.log("Errore azione: %s" % type(e).__name__)

    def create_event(self, ev):
        day = datetime.strptime(str(ev["scadenza"])[:10], "%Y-%m-%d").date()
        self.call_service("calendar/create_event", entity_id=self.calendar_entity,
                          summary=ev["titolo"], start_date=day.isoformat(),
                          end_date=(day + timedelta(days=1)).isoformat())

    def propose_draft(self, d):
        """Dopo 'Modifica': rimanda la bozza rifatta con gli stessi pulsanti."""
        acts = [
            {"action": "SEND_%d" % d["id"], "title": "Invia"},
            {"action": "EDIT_%d" % d["id"], "title": "Modifica", "behavior": "textInput"},
            {"action": "DISCARD_%d" % d["id"], "title": "Scarta", "destructive": True},
        ]
        if self.notify("Bozza: %s" % d["titolo"], d["testo"], acts, tag="draft_%d" % d["id"]):
            self.assistant.mark_draft_notified(d["id"])

    def publish_status(self):
        try:
            st = self.assistant.status()
            self.set_state("sensor.assistente_riepilogo", state=str(st.get("aperte", 0)),
                           attributes=st)
        except Exception as e:
            self.log("Errore stato: %s" % type(e).__name__)

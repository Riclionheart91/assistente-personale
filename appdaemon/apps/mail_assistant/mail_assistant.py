"""App AppDaemon: assistente personale (Fase 1). Wrapper sottile sul core."""
import hmac
import json
import os
import re
import time
import sys
from datetime import date, datetime, timedelta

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
        self.assistant.data_dir = data_dir
        tok = str(self.args.get("wallet_token") or "").strip()
        stok = str(self.args.get("splitwise_token") or "").strip()
        self.assistant.splitwise = sources.SplitwiseClient(stok) if (len(stok) >= 20 and not stok.startswith("CHIAVE_")) else None
        self.assistant.wallet = sources.WalletClient(tok) if (len(tok) >= 20 and not tok.startswith("CHIAVE_")) else None
        self.refresh_flags()
        self.listen_event(self.on_action, "mobile_app_notification_action")
        self.listen_event(self.on_cmd, "assistente_cmd")  # comandi dal pannello in Home Assistant
        self.register_endpoint(self.on_http, "assistente")  # comandi dalla pagina standalone
        self.run_every(self.tick, "now+5", 60)
        self.run_every(self.sync_mail, "now+30", self.ingest_minutes * 60)
        self.run_daily(self.notte, "03:30:00")
        self.run_every(self.sync_todo, "now+60", int(a.get("todo_sync_minutes", 10)) * 60)
        self.publish_status()
        self.log("MailAssistant avviato")

    def notte(self, kwargs=None):
        try:
            self.assistant.backup_notte()
        except Exception as e:
            self.log("Errore copia notturna: %s" % type(e).__name__)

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
                    self.assistant.mark_brief_sent(now, brief.get("due_ids", []), brief.get("avvisi_keys", []))
                    self._last_brief_date = now.date()
                    self.send_proposals(now)
            self.poll_login()
            self.assistant.auto_move_pending()
            getattr(self.assistant, "prepara_solleciti", lambda: None)()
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
                    self.assistant.controlla_sparite()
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
            self.assistant.flags = {"outlook": outlook, "icloud": icloud, "wallet": "collegato" if self.assistant.wallet else "non_configurato",
                                    "splitwise": "collegato" if self.assistant.splitwise else "non_configurato",
                                    "ia_attiva": bool(self.llm.providers)}
        except Exception as e:
            self.log("Errore stato servizi: %s" % type(e).__name__)

    # comandi di sola lettura: niente aggiornamento del sensore in Home Assistant
    READ_CMDS = frozenset(("status", "today", "home", "pratiche", "pratica", "mail", "mail_dettaglio", "riassunto",
                           "settings_get", "servizio_stato", "ha_agenda", "wallet", "bollette", "bollette_confronta", "stile_stato", "wallet_scheda", "wallet_verifica", "wallet_categorie", "wallet_categorie_elenco", "wallet_cerca", "splitwise",
                           "sposta_proponi", "storico_stato", "memorie", "pratica_stato", "registro", "regole", "regola_proponi", "contratti", "decisioni", "sparite", "mega_stato"))

    def run_cmd(self, cmd, args):
        """Esegue un comando del pannello (da evento HA o da richiesta HTTP). Ritorna {ok,data,error}."""
        args = args if isinstance(args, dict) else {}
        t0 = time.monotonic()
        try:
            # lo stato dei servizi costa una chiamata a Home Assistant: lo rinnovo al massimo ogni 30 secondi
            if cmd in ("status", "home", "servizio_stato") or t0 - getattr(self, "_flags_t", 0) > 30:
                self.refresh_flags()
                self._flags_t = t0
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
        if cmd not in self.READ_CMDS:
            self.publish_status()
        ms = int((time.monotonic() - t0) * 1000)
        if ms >= 400:
            self.log("Comando %s: %d ms" % (cmd, ms))
        return res

    # --- chat: capisce a regole le richieste comuni, poi (se attiva) l'IA ----
    GIORNI_IT = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    MESI_IT = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
               "settembre", "ottobre", "novembre", "dicembre"]

    def _data_it(self, d):
        return "%s %d %s" % (self.GIORNI_IT[d.weekday()], d.day, self.MESI_IT[d.month - 1])

    def _ok_testo(self, testo):
        return {"ok": True, "data": {"testo": testo}, "error": None}

    # contesto breve della conversazione (ultima pratica, ultima data, ultimi scambi)
    def _ctx(self):
        try:
            return json.loads(self.db.kv_get("chat_ctx") or "{}")
        except ValueError:
            return {}

    def _ctx_set(self, **kw):
        c = self._ctx()
        c.update(kw)
        self.db.kv_set("chat_ctx", json.dumps(c))

    def _storia(self, u, a):
        try:
            h = json.loads(self.db.kv_get("chat_hist") or "[]")
        except ValueError:
            h = []
        h.append([u[:200], a[:300]])
        self.db.kv_set("chat_hist", json.dumps(h[-6:]))

    def chat(self, args):
        text = str(args.get("text", "")).strip()[:500]
        if not text:
            return {"ok": False, "data": None, "error": "Messaggio vuoto."}
        now = datetime.now()
        it = core.chat_intent(text, now)
        out = self._chat_esegui(it, text, now)
        self._storia(text, out)
        return self._ok_testo(out)

    def _chat_esegui(self, it, text, now):
        tipo = it["tipo"]
        pend = self._pending()
        if tipo == "altro" and pend and pend.get("tipo") == "invia":
            return self._chat_modifica_bozza(pend, text)
        if tipo == "altro" and pend and pend.get("tipo") == "invia_nuova":
            return self._chat_modifica_nuova(pend, text)
        if pend and pend.get("tipo") == "dest":
            em = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
            if em:
                return self._chat_nuova_bozza(pend.get("dest", ""), em.group(0).lower(), pend.get("argomento", ""))
        if tipo == "altro" and pend and pend.get("tipo") == "categorie":
            r = self._chat_categorie_modifica(text)
            if r:
                return r
        # con l'IA attiva e' lei a capire cosa chiedi; le regole restano come ripiego
        if tipo not in ("conferma", "annulla") and len(text) > 3:
            p = self._chat_pianifica(text, now)
            if p:
                it, tipo = p, p["tipo"]
        if tipo == "annulla":
            self.db.kv_set("chat_pending", "")
            return "Ok, lascio stare."
        if tipo == "conferma":
            return self._chat_conferma(it.get("invio"))
        if tipo == "promemoria":
            return self._chat_promemoria(it)
        if tipo == "evento":
            return self._chat_evento(it)
        if tipo in ("agenda", "seguito"):
            self._ctx_set(data=it["data"].isoformat(), giorni=it["giorni"])
            return self._chat_agenda({"data": it["data"], "giorni": it["giorni"]})
        if tipo == "sospeso":
            return self._chat_sospeso()
        if tipo == "importi":
            return self._chat_importi()
        if tipo == "categorizza":
            return self._chat_categorizza()
        if tipo == "spese":
            return self._chat_spese(it)
        if tipo == "condominio":
            return self._chat_condominio()
        if tipo == "splitwise":
            return self._chat_splitwise(it)
        if tipo == "bollette":
            return self._chat_bollette()
        if tipo == "scrivi":
            return self._chat_scrivi(it.get("dest", ""), it.get("argomento", ""))
        if tipo == "regola":
            return self._chat_regola(it.get("testo") or text)
        if tipo == "riassumi":
            return self._chat_riassumi(it.get("q"))
        if tipo == "chiudi":
            return self._chat_chiudi(it.get("q"))
        if tipo == "bozza":
            return self._chat_bozza(it.get("q"))
        if tipo == "risposta" and it.get("testo"):
            return str(it["testo"]).strip()[:800]
        return self._chat_libera(text)

    def _chat_categorizza(self):
        if not self.assistant.wallet:
            return "Wallet non è ancora collegato."
        r = self.assistant.api("wallet_categorie", {})
        if not r.get("ok"):
            return r.get("error") or "Non riesco a leggere Wallet."
        el = r["data"]
        if not el:
            return "No: negli ultimi 120 giorni tutti i movimenti hanno già una categoria."
        righe = []
        for i, e in enumerate(el[:12], 1):
            dove = ("%s (%s)" % (e["cat_nome"], "già vista" if e["fonte"] == "storia" else "proposta IA")) if e["cat_id"] else "non so, dimmelo tu"
            righe.append("%d) %s/%s %s %s → %s" % (i, e["data"][8:10], e["data"][5:7], self._eur(abs(e["importo"])), e["desc"] or "senza descrizione", dove))
        pronte = sum(1 for e in el if e["cat_id"])
        self.db.kv_set("chat_pending", json.dumps({"tipo": "categorie"}))
        coda = ("\nRispondi sì per applicare le %d proposte, oppure «1 Groceries» per cambiare la categoria del numero 1." % pronte
                if pronte else "\nScrivi per esempio «1 Groceries» per assegnare la categoria al numero 1.")
        return "Hai %d movimenti senza categoria:\n%s%s" % (len(el), "\n".join(righe), coda)

    def _chat_categorie_modifica(self, text):
        m = re.match(r"^\s*(\d{1,2})\s+(.+?)\s*$", text)
        if not m:
            return None
        try:
            prop = json.loads(self.db.kv_get("wcat_prop") or "[]")
            cats = json.loads(self.db.kv_get("wcache:categorie") or "{}").get("d") or []
        except ValueError:
            return None
        i = int(m.group(1)) - 1
        nome = m.group(2).strip().lower()
        c = next((x for x in cats if x["nome"].lower() == nome), None) or next((x for x in cats if nome in x["nome"].lower()), None)
        if not (0 <= i < len(prop)) or not c:
            return "Non trovo quella categoria o quel numero. Scrivi per esempio «1 Groceries»."
        prop[i].update(cat_id=c["id"], cat_nome=c["nome"], fonte="tu")
        self.db.kv_set("wcat_prop", json.dumps(prop))
        return "Ok: il numero %d va in «%s». Rispondi sì per applicare." % (i + 1, c["nome"])

    def _pending(self):
        try:
            return json.loads(self.db.kv_get("chat_pending") or "{}") or {}
        except ValueError:
            return {}

    # --- trova la pratica di cui si parla (per nome, oppure l'ultima citata)
    def _trova_pratica(self, q):
        if q:
            for filtro in ("aperte", "attesa", "tutte"):
                r = self.assistant.api("pratiche", {"filtro": filtro, "q": q, "limit": 4})
                lista = (r.get("data") or []) if r.get("ok") else []
                if lista:
                    self._ctx_set(pid=lista[0]["id"])
                    return lista[0], lista[1:]
            return None, []
        pid = self._ctx().get("pid")
        if pid:
            r = self.assistant.api("pratica", {"id": pid})
            if r.get("ok"):
                return r["data"]["card"], []
        return None, []

    def _chat_riassumi(self, q):
        c, altre = self._trova_pratica(q)
        if not c:
            return ("Non trovo la mail di %s tra le pratiche." % q) if q else "Di quale mail parli? Dimmi il nome del mittente."
        r = self.assistant.api("riassunto", {"id": c["id"]})
        if not r.get("ok"):
            return "Non riesco a leggere quella mail."
        d = r["data"]
        out = "«%s» (%s):\n%s" % (c["titolo"], c.get("mittente") or "mittente ignoto", d["testo"])
        if d.get("allegati"):
            letti = [a["nome"] for a in d["allegati"] if a["letto"]]
            nonletti = [a["nome"] for a in d["allegati"] if not a["letto"]]
            if letti:
                out += "\nAllegati letti: %s." % ", ".join(letti)
            if nonletti:
                out += "\nNon riesco a leggere: %s." % ", ".join(nonletti)
        if not d.get("ia"):
            out += "\n(IA non disponibile: questo è solo l'inizio della mail.)"
        if altre:
            out += "\nHo trovato anche: %s." % "; ".join(a["titolo"] for a in altre[:3])
        return out

    _STATI_IT = {"da_rispondere": "tocca a te rispondere", "in_attesa": "stai aspettando una risposta dell'altra persona",
                 "solo_info": "e' solo informativa, non c'e' niente da fare", "concluso": "sembra conclusa"}

    def _chat_stato_pratica(self, q):
        c, _ = self._trova_pratica(q)
        if not c:
            return ("Non trovo una pratica di %s." % q) if q else "Di quale pratica parli? Dimmi il nome del mittente."
        r = self.assistant.api("pratica_stato", {"id": c["id"]})
        if not r.get("ok"):
            return "Non riesco a capire a che punto e' «%s» adesso." % c["titolo"]
        d = r["data"]
        out = "«%s»: %s." % (c["titolo"], self._STATI_IT.get(d.get("stato"), d.get("stato", "")))
        if d.get("motivo"):
            out += " " + d["motivo"].rstrip(".") + "."
        if d.get("domande_aperte"):
            out += "\nDomande aperte: %s." % "; ".join(d["domande_aperte"])
        if d.get("promesse"):
            out += "\nPromesse tue: %s." % "; ".join(d["promesse"])
        if d.get("stato") == "concluso":
            self.db.kv_set("chat_pending", json.dumps({"tipo": "chiudi", "id": c["id"], "titolo": c["titolo"]}))
            out += "\nLa chiudo? Rispondi sì per confermare."
        return out

    def _chat_chiudi(self, q):
        c, _ = self._trova_pratica(q)
        if not c:
            return "Quale pratica chiudo? Dimmi il nome."
        self.db.kv_set("chat_pending", json.dumps({"tipo": "chiudi", "id": c["id"], "titolo": c["titolo"]}))
        return "Chiudo la pratica «%s»? Rispondi sì per confermare." % c["titolo"]

    def _chat_bozza(self, q):
        c, _ = self._trova_pratica(q)
        if not c:
            if q:
                return ("Non trovo una mail di %s a cui rispondere. Se vuoi scrivergli una mail nuova, dimmi: «scrivi a %s per…»." % (q, q))
            return "A chi devo rispondere? Dimmi il nome del mittente."
        bid = self.assistant.make_draft(c["id"])
        if not bid:
            return "Non riesco a scrivere la bozza adesso (IA non disponibile)."
        b = self.db.one("SELECT testo FROM bozze WHERE id=?", (bid,))
        self.db.kv_set("chat_pending", json.dumps({"tipo": "invia", "bozza": bid, "titolo": c["titolo"]}))
        return ("Bozza per «%s»:\n\n%s\n\nScrivi «invia» per mandarla, oppure dimmi cosa cambiare." % (
            c["titolo"], b["testo"]))

    def _chat_scrivi(self, dest, argomento):
        cand = self.assistant.trova_destinatari(dest)
        if not cand:
            self.db.kv_set("chat_pending", json.dumps({"tipo": "dest", "dest": dest, "argomento": argomento}))
            return ("Non trovo l'indirizzo di %s nella tua posta. Scrivimelo (anche solo incollando l'email) e preparo la bozza." % dest)
        return self._chat_nuova_bozza(dest, cand[0]["addr"], argomento, cand[0].get("nome") or dest)

    def _chat_nuova_bozza(self, dest, addr, argomento, nome=None):
        b = self.assistant.bozza_nuova(nome or dest, argomento)
        if not b:
            return "Non riesco a scrivere la bozza adesso (IA non disponibile)."
        self.db.kv_set("chat_pending", json.dumps({"tipo": "invia_nuova", "to": addr, "nome": nome or dest, "argomento": argomento,
                                                   "oggetto": b["oggetto"], "testo": b["testo"]}))
        return ("Nuova mail a %s <%s>\nOggetto: %s\n\n%s\n\nScrivi «invia» per mandarla, oppure dimmi cosa cambiare. "
                "Se l'indirizzo non è quello giusto, scrivimi quello corretto." % (nome or dest, addr, b["oggetto"], b["testo"]))

    def _chat_modifica_nuova(self, pend, text):
        em = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
        if em and len(text.split()) <= 3:
            pend["to"] = em.group(0).lower()
            self.db.kv_set("chat_pending", json.dumps(pend))
            return "Ok, la mando a %s. Scrivi «invia» per mandarla." % pend["to"]
        b = self.assistant.bozza_nuova(pend.get("nome"), pend.get("argomento"), text,
                                       {"oggetto": pend.get("oggetto"), "testo": pend.get("testo")})
        if not b:
            return "Non riesco a modificarla adesso. Scrivi «invia» per mandarla così com'è, oppure «no»."
        pend.update(oggetto=b["oggetto"], testo=b["testo"])
        self.db.kv_set("chat_pending", json.dumps(pend))
        return "Ecco la nuova versione:\nOggetto: %s\n\n%s\n\nScrivi «invia» per mandarla a %s." % (b["oggetto"], b["testo"], pend["to"])

    def _chat_modifica_bozza(self, pend, text):
        nuovo = self.assistant.revise_draft(int(pend["bozza"]), text)
        if not nuovo:
            return "Non riesco a modificarla adesso. Scrivi «invia» per mandarla così com'è, oppure «no»."
        b = self.db.one("SELECT testo FROM bozze WHERE id=?", (nuovo,))
        self.db.kv_set("chat_pending", json.dumps({"tipo": "invia", "bozza": nuovo, "titolo": pend.get("titolo", "")}))
        return "Ecco la nuova versione:\n\n%s\n\nScrivi «invia» per mandarla, oppure dimmi altro da cambiare." % b["testo"]

    @staticmethod
    def _eur(v):
        return ("%.2f" % v).replace(".", ",") + " €"

    def _chat_spese(self, it):
        if not self.assistant.wallet:
            return "Wallet non è ancora collegato."
        oggi = datetime.now().date()
        args = {"mese": "scorso"} if it.get("scorso") else {}
        if it.get("mese_n"):
            anno = oggi.year if it["mese_n"] <= oggi.month else oggi.year - 1
            args = {"mese": "%04d-%02d" % (anno, it["mese_n"])}
        r = self.assistant.api("wallet", args)
        if not r.get("ok"):
            return r.get("error") or "Non riesco a leggere Wallet."
        d = r["data"]
        da, a = date.fromisoformat(d["dal"]), date.fromisoformat(d["al"])
        nome = "%d %s – %d %s" % (da.day, self.MESI_IT[da.month - 1][:3], a.day, self.MESI_IT[a.month - 1][:3])
        if not d["n"]:
            return "Nessuna spesa dal %s." % nome
        righe = ["%s: %s" % (c["nome"], self._eur(c["importo"])) for c in d["categorie"][:6]]
        return "Spese %s: %s in %d movimenti.\n%s" % (nome, self._eur(d["totale"]), d["n"], "\n".join(righe))

    def _chat_bollette(self):
        r = self.assistant.api("bollette", {})
        if not r.get("ok"):
            return r.get("error") or "Non riesco a leggere le bollette."
        d = r["data"]
        da_pagare = [b for b in d["bollette"] if b["stato"] == "da_pagare"]
        if not da_pagare:
            if d["scansione"].get("stato") in (None, "mai"):
                return "Non ho ancora cercato le bollette nella posta: dalla scheda Wallet puoi avviare la ricerca."
            return "Nessuna bolletta da pagare."
        righe = []
        for b in sorted(da_pagare, key=lambda x: x["scadenza"] or "9999")[:8]:
            sc = (" entro il %s" % self._data_it(date.fromisoformat(b["scadenza"]))) if b["scadenza"] else ""
            righe.append("%s %s: %s%s" % (b["tipo"].capitalize(), b["fornitore"], self._eur(b["importo"] or 0), sc))
        rie = d["riepilogo"]
        testa = "Da pagare %s in %d bollette" % (self._eur(rie["da_pagare"]), rie["n_da_pagare"])
        if rie["scadute"]:
            testa += " (%d già scadute)" % rie["scadute"]
        return testa + ":\n" + "\n".join(righe)

    def _chat_splitwise(self, it):
        if it.get("tricount"):
            return "Tricount non ha un collegamento: per ora lo gestisci a mano."
        if not self.assistant.splitwise and not self.assistant.wallet:
            return "Splitwise non è ancora collegato."
        r = self.assistant.api("splitwise", {})
        if not r.get("ok"):
            return r.get("error") or "Non riesco a leggere Splitwise."
        d = r["data"]
        if d.get("fonte") == "wallet":
            out = "Il conto Splitwise in Wallet ha un saldo di %s." % self._eur(d["saldo"] or 0)
            if d.get("ultimi"):
                out += "\nUltimi movimenti:\n" + "\n".join(
                    "%s/%s %s %s" % (x["data"][8:10], x["data"][5:7], self._eur(x["importo"] or 0), x["nota"]) for x in d["ultimi"])
            return out
        if not d["ti_devono"] and not d["devi"]:
            return "Su Splitwise sei in pari con tutti."
        out = []
        if d["ti_devono"]:
            out.append("Ti devono %s:\n%s" % (self._eur(d["totale_credito"]),
                       "\n".join("%s: %s" % (x["nome"], self._eur(x["importo"])) for x in d["ti_devono"][:8])))
        if d["devi"]:
            out.append("Devi %s:\n%s" % (self._eur(d["totale_debito"]),
                       "\n".join("%s: %s" % (x["nome"], self._eur(x["importo"])) for x in d["devi"][:8])))
        return "\n\n".join(out)

    def _chat_condominio(self):
        if not self.assistant.wallet:
            return "Wallet non è ancora collegato."
        r = self.assistant.api("wallet", {"cosa": "condominio"})
        if not r.get("ok"):
            return r.get("error") or "Non riesco a leggere Wallet."
        d = r["data"]
        if not d:
            return "Non trovo il salvadanaio «Home - Condominio»."
        out = "Nel salvadanaio condominio hai %s." % self._eur(d["accantonato"])
        if d.get("versamento_mensile"):
            out += " Versi %s al mese." % self._eur(d["versamento_mensile"])
        if d.get("ultimo_rilascio"):
            u = d["ultimo_rilascio"]
            out += " Ultima rata rilasciata: %s il %s." % (self._eur(u["importo"]), u["data"][8:10] + "/" + u["data"][5:7])
        for p in d.get("da_rilasciare", []):
            out += ("\nHai pagato %s il %s da %s e non l'ho trovata nel salvadanaio: va rilasciata."
                    % (self._eur(p["importo"]), p["data"][8:10] + "/" + p["data"][5:7], p["conto"]))
        return out

    def _chat_importi(self):
        r = self.assistant.api("pratiche", {"filtro": "aperte", "limit": 100})
        lista = [c for c in ((r.get("data") or []) if r.get("ok") else []) if c.get("importo")]
        if not lista:
            return "Non risultano importi da pagare nelle pratiche aperte."
        lista.sort(key=lambda c: (c.get("scadenza") is None, c.get("scadenza") or ""))
        tot = sum(c["importo"] for c in lista)
        righe = ["%s: %.2f €%s" % (c["titolo"], c["importo"], (" entro %s" % c["scadenza"]) if c.get("scadenza") else "")
                 for c in lista[:8]]
        return "Da pagare in tutto %.2f €:\n%s" % (tot, "\n".join(righe))

    # --- l'IA, se attiva, capisce le frasi che le regole non riconoscono
    _STRUMENTI = ("cerca_posta", "leggi_mail", "stato_pratica", "pratiche", "agenda", "spese", "bollette", "splitwise", "condominio", "importi")

    _DIRETTI = ("pratiche", "agenda", "spese", "bollette", "splitwise", "condominio", "importi")

    def _strumento(self, nome, j, now):
        """Esegue uno strumento di SOLA LETTURA e restituisce il testo del risultato."""
        try:
            if nome == "cerca_posta":
                el = self.assistant.cerca_posta(str(j.get("q") or ""))
                if not el:
                    return "Nessuna mail trovata."
                return "\n".join("%s | %s | %s | %s" % (e["data"], e["da"], e["oggetto"], e["estratto"]) for e in el)
            if nome == "leggi_mail":
                return self._chat_riassumi(str(j.get("q") or ""))
            if nome == "stato_pratica":
                return self._chat_stato_pratica(str(j.get("q") or ""))
            if nome == "pratiche":
                return self._chat_sospeso()
            if nome == "agenda":
                try:
                    d = datetime.strptime(str(j.get("data", "")), "%Y-%m-%d").date()
                except ValueError:
                    d = now.date()
                return self._chat_agenda({"data": d, "giorni": 7 if j.get("giorni") == 7 else 1})
            if nome == "spese":
                mm = str(j.get("mese") or "")
                return self._chat_spese({"tipo": "spese", "scorso": False,
                                         "mese_n": int(mm[5:7]) if re.match(r"^\d{4}-(0[1-9]|1[0-2])$", mm) else None})
            if nome == "bollette":
                return self._chat_bollette()
            if nome == "splitwise":
                return self._chat_splitwise({"tipo": "splitwise"})
            if nome == "condominio":
                return self._chat_condominio()
            if nome == "importi":
                return self._chat_importi()
        except Exception as e:  # uno strumento rotto non deve fermare la chat
            self.assistant.log("chat strumento %s: %s" % (nome, e))
        return "Non riesco a leggere questo dato."

    def _chat_pianifica(self, text, now):
        if not self.assistant.setting("usa_ia"):
            return None
        r = self.assistant.api("pratiche", {"filtro": "aperte", "limit": 12})
        prat = "\n".join("- %s%s" % (c["titolo"], (" (scad. %s)" % c["scadenza"]) if c.get("scadenza") else "")
                         for c in ((r.get("data") or []) if r.get("ok") else []))
        try:
            hist = json.loads(self.db.kv_get("chat_hist") or "[]")
        except ValueError:
            hist = []
        storia = "\n".join("Utente: %s\nAssistente: %s" % (u, a) for u, a in hist[-3:])
        sistema = (
            "Sei l'assistente personale di Riccardo. Oggi è %s, %s. Lavori a passi e a ogni passo rispondi SOLO con un oggetto JSON.\n"
            "STRUMENTI DI LETTURA (usali per cercare i dati prima di rispondere; vedrai il risultato e potrai usarne un altro):\n"
            "- {\"azione\":\"cerca_posta\",\"q\":\"parole chiave\"}: cerca nella posta già letta (mittente, oggetto, testo)\n"
            "- {\"azione\":\"leggi_mail\",\"q\":\"mittente\"}: riassunto di una mail e dei suoi allegati\n"
            "- {\"azione\":\"stato_pratica\",\"q\":\"nome mittente\"}: a che punto è la conversazione con una persona (domande aperte, promesse, se è conclusa)\n"
            "- {\"azione\":\"pratiche\"}, {\"azione\":\"agenda\",\"data\":\"YYYY-MM-DD\",\"giorni\":1 o 7}, "
            "{\"azione\":\"spese\",\"mese\":\"YYYY-MM\" o vuoto}, {\"azione\":\"bollette\"}, {\"azione\":\"splitwise\"}, "
            "{\"azione\":\"condominio\"}, {\"azione\":\"importi\"}\n"
            "AZIONI FINALI (chiudono il ragionamento; quelle che scrivono chiedono comunque conferma a Riccardo): "
            "promemoria (titolo, data, ora HH:MM), evento (titolo, data, ora), sospeso, chiudi (q), "
            "bozza (q = risposta a una mail GIA' ricevuta), scrivi (dest = a chi, argomento = di cosa: mail NUOVA a qualcuno, anche per novità o solleciti), "
            "categorizza (movimenti Wallet senza categoria da proporre), "
            "regola (testo = la frase con cui Riccardo detta una regola permanente sulla posta, es. «le mail di X sono sempre urgenti», «ignora le newsletter di Y»), "
            "risposta (testo = risposta finale breve in italiano, informale, senza emoji, costruita sui risultati degli strumenti).\n"
            "Scegli dal significato della frase, non dalle singole parole. Per domande sui dati (\"cosa mi ha scritto…\", \"quanto…\", "
            "\"quando…\") usa prima uno strumento e poi risposta. Basati solo sui dati visti; non puoi controllare la casa. Non inventare.\n"
            "Pratiche aperte:\n%s\nUltimi scambi:\n%s" % (self._data_it(now.date()), now.date().isoformat(), prat or "(nessuna)", storia))
        prompt = core.sanitize(text)
        for passo in range(4):
            out = self.assistant._gen(sistema, prompt, True, "chat")
            try:
                j = json.loads(out) if out else None
            except ValueError:
                j = None
            if not isinstance(j, dict):
                return None
            az = str(j.get("azione", ""))
            if passo == 0 and az in self._DIRETTI:  # visualizzazioni semplici: nessun passo in piu'
                return self._chat_parse(j, now) or {"tipo": "risposta", "testo": str(self._strumento(az, j, now))[:800]}
            if az == "stato_pratica":  # risposta gia' completa (puo' proporre la chiusura): niente altri passi
                return {"tipo": "risposta", "testo": str(self._strumento(az, j, now))[:800]}
            if az in self._STRUMENTI and passo < 3:
                ris = str(self._strumento(az, j, now))[:1800]
                prompt += "\n\n[Strumento %s %s]\nRisultato:\n%s\n\nOra rispondi o usa un altro strumento." % (
                    az, json.dumps({k: v for k, v in j.items() if k != "azione"}, ensure_ascii=False)[:150], ris)
                continue
            if az in self._STRUMENTI:  # troppi passi: mostra l'ultimo risultato
                return {"tipo": "risposta", "testo": str(self._strumento(az, j, now))[:800]}
            return self._chat_parse(j, now)
        return None

    def _chat_parse(self, j, now):
        az = str(j.get("azione", ""))
        try:
            d = datetime.strptime(str(j.get("data", "")), "%Y-%m-%d").date() if j.get("data") else None
        except ValueError:
            d = None
        try:
            ora = datetime.strptime(str(j.get("ora", "")), "%H:%M").time() if j.get("ora") else None
        except ValueError:
            ora = None
        if az == "agenda":
            return {"tipo": "agenda", "data": d or now.date(), "giorni": 7 if j.get("giorni") == 7 else 1}
        if az in ("promemoria", "evento") and j.get("titolo"):
            return {"tipo": az, "titolo": str(j["titolo"])[:150], "data": d, "ora": ora}
        if az == "pratiche":
            return {"tipo": "sospeso"}
        if az in ("sospeso", "importi", "categorizza", "condominio", "splitwise", "bollette"):
            return {"tipo": az}
        if az == "spese":
            mm = str(j.get("mese") or "")
            return {"tipo": "spese", "scorso": False, "mese_n": int(mm[5:7]) if re.match(r"^\d{4}-(0[1-9]|1[0-2])$", mm) else None}
        if az == "scrivi" and j.get("dest"):
            return {"tipo": "scrivi", "dest": str(j["dest"])[:60], "argomento": str(j.get("argomento") or "")[:300]}
        if az in ("riassumi", "chiudi", "bozza"):
            return {"tipo": az, "q": str(j.get("q") or "")[:60]}
        if az == "regola" and j.get("testo"):
            return {"tipo": "regola", "testo": str(j["testo"])[:300]}
        if az == "risposta" and j.get("testo"):
            return {"tipo": "risposta", "testo": str(j["testo"])}
        return None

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

    def _chat_regola(self, testo):
        r = self.assistant.api("regola_proponi", {"testo": testo})
        if not r.get("ok"):
            return r.get("error") or "Non sono riuscito a capire la regola."
        d = r["data"]
        self.db.kv_set("chat_pending", json.dumps({"tipo": "regola", "testo": d["testo"], "struttura": d["struttura"]}))
        n = d.get("corrispondenti", 0)
        quante = "non corrisponde a nessuna mail già letta" if not n else (
            "si applicherebbe a 1 mail già letta" if n == 1 else "si applicherebbe a %d mail già lette" % n)
        return "%s Questa regola %s. Resta una proposta: non sposta, non archivia, non invia e non cancella niente da sola. Rispondi sì per salvarla." % (
            d["descrizione"], quante)

    def _chat_conferma(self, invio=False):
        p = self._pending()
        if not p:
            return "Non c'è niente da confermare."
        self.db.kv_set("chat_pending", "")
        tipo = p.get("tipo", "evento")
        if tipo == "chiudi":
            r = self.assistant.api("chiudi", {"id": p["id"]})
            return "Fatto, pratica chiusa." if r.get("ok") else "Non sono riuscito a chiuderla."
        if tipo == "regola":
            if invio:
                return "Non c'è niente da inviare."
            r = self.assistant.api("regola_salva", {"testo": p.get("testo"), "struttura": p.get("struttura"), "conferma": True})
            return ("Fatto, regola salvata. Ti propone soltanto: lo spostamento automatico lo accendi tu da Impostazioni."
                    if r.get("ok") else (r.get("error") or "Non sono riuscito a salvarla."))
        if tipo == "categorie":
            r = self.assistant.api("wallet_categorie_applica", {"conferma": True})
            return ("Fatto: ho categorizzato %d movimenti in Wallet." % r["data"]["applicate"]) if r.get("ok") else (r.get("error") or "Non sono riuscito ad applicarle.")
        if tipo == "invia_nuova":
            try:
                self.assistant.invia_nuova(p["to"], p["oggetto"], p["testo"])
            except Exception as e:
                self.log("invio nuova mail: %s" % type(e).__name__)
                self.db.kv_set("chat_pending", json.dumps(p))
                return "Non sono riuscito a inviarla. La bozza è ancora qui: scrivi «invia» per riprovare."
            return "Inviata a %s." % p["to"]
        if tipo == "invia":
            r = self.assistant.api("bozza", {"azione": "send", "id": p["bozza"]})
            return (r["data"]["msg"] if r.get("ok") else (r.get("error") or "Invio non riuscito."))
        if invio:
            return "Non c'è niente da inviare."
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

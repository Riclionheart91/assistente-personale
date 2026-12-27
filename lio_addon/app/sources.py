"""Fonti dati dell'assistente posta: IMAP Gmail, SMTP, Microsoft Graph e router IA.

Solo libreria standard. Nessun segreto nel codice: le credenziali arrivano dal chiamante.
Tutti i trasporti di rete sono iniettabili, così i test non toccano la rete.
"""
from __future__ import annotations

import html as html_mod
import imaplib
import inspect
import json
import os
import re
import smtplib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr, parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser

import chat_nativo

# ---------------------------------------------------------------------------
# Parsing email
# ---------------------------------------------------------------------------

_MESI = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class _HtmlText(HTMLParser):
    """Estrae il testo da HTML ignorando script e stile."""

    _BLOCCHI = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5",
                "h6", "table", "ul", "ol", "blockquote", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parti: list[str] = []
        self._salta = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._salta += 1
        elif tag in self._BLOCCHI:
            self.parti.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._salta = max(0, self._salta - 1)
        elif tag in self._BLOCCHI:
            self.parti.append("\n")

    def handle_data(self, data):
        if not self._salta:
            self.parti.append(data)


_RE_HTML = re.compile(r"<\s*(!doctype|html|head|body|div|p|br|table|tr|td|span|a|b|i|u|strong|em|style|script|img|ul|li|h[1-6])\b", re.I)
_INVISIBILI = re.compile("[\u034f\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u2064\ufeff\u00ad\u180e]")


def corpo_leggibile(testo: str) -> str:
    """Testo da mostrare di una mail: se contiene HTML lo converte, toglie i caratteri invisibili (quelli dei
    preheader delle newsletter) e le righe vuote in eccesso. Se non resta niente di leggibile ritorna ''."""
    t = testo or ""
    if _RE_HTML.search(t):
        t = strip_html(t)
    t = _INVISIBILI.sub("", t).replace("\xa0", " ").replace("\r", "")
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t if len(re.findall(r"[A-Za-z0-9\u00C0-\u024F]", t)) >= 3 else ""


def strip_html(html: str) -> str:
    """Converte HTML in testo semplice, con righe compattate."""
    if not html:
        return ""
    p = _HtmlText()
    try:
        p.feed(html)
        p.close()
        testo = "".join(p.parti)
    except Exception:
        testo = re.sub(r"<[^>]+>", " ", html)
    testo = unescape(testo).replace("\xa0", " ")
    righe = [re.sub(r"[ \t]+", " ", r).strip() for r in testo.splitlines()]
    out = "\n".join(righe)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def decode_hdr(valore) -> str:
    """Decodifica un'intestazione MIME senza mai sollevare eccezioni."""
    if valore is None:
        return ""
    try:
        return str(make_header(decode_header(str(valore)))).strip()
    except Exception:
        return str(valore).strip()


def _decodifica_parte(parte) -> str:
    payload = parte.get_payload(decode=True)
    if payload is None:
        return ""
    for cs in (parte.get_content_charset(), "utf-8", "latin-1"):
        if not cs:
            continue
        try:
            return payload.decode(cs, errors="replace")
        except (LookupError, UnicodeError):
            continue
    return payload.decode("utf-8", errors="replace")


def _data_locale_iso(valore) -> str:
    """Data in ISO naive, ora locale. Se non valida usa l'ora corrente."""
    try:
        dt = parsedate_to_datetime(str(valore))
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.isoformat(timespec="seconds")
    except Exception:
        return datetime.now().isoformat(timespec="seconds")


def parse_email_bytes(raw: bytes, uid: str = "") -> dict:
    """Trasforma una email grezza nel dict standard dell'assistente."""
    msg = message_from_bytes(raw)
    testo, html, allegati = [], [], []
    for parte in msg.walk():
        if parte.is_multipart():
            continue
        nome = parte.get_filename()
        disp = (parte.get_content_disposition() or "").lower()
        if nome or disp == "attachment":
            allegati.append(decode_hdr(nome) if nome else "(senza nome)")
            continue
        tipo = parte.get_content_type()
        if tipo == "text/plain":
            testo.append(_decodifica_parte(parte))
        elif tipo == "text/html":
            html.append(_decodifica_parte(parte))
    if testo and "".join(testo).strip():
        corpo = "\n".join(testo).strip()
    else:
        corpo = strip_html("\n".join(html))
    nome_da, ind_da = parseaddr(decode_hdr(msg.get("From")))
    _, ind_rp = parseaddr(decode_hdr(msg.get("Reply-To")))
    return {
        "uid": str(uid),
        "message_id": decode_hdr(msg.get("Message-ID")),
        "from_name": nome_da,
        "from_addr": ind_da.lower(),
        "reply_to": ind_rp.lower(),
        "subject": decode_hdr(msg.get("Subject")),
        "date": _data_locale_iso(msg.get("Date")),
        "body": corpo,
        "list_unsubscribe": msg.get("List-Unsubscribe") is not None,
        "references": decode_hdr(msg.get("References")),
        "in_reply_to": decode_hdr(msg.get("In-Reply-To")),
        "to": decode_hdr(msg.get("To")),
        "attachments": allegati,
        "graph_id": None,
    }


# ---------------------------------------------------------------------------
# Gmail via IMAP
# ---------------------------------------------------------------------------

class GmailImap:
    """Lettura sola lettura della casella Gmail (non marca le email come lette)."""

    def __init__(self, user, app_password, host="imap.gmail.com",
                 folder="INBOX", imap_factory=None):
        self.user = user
        self._pwd = app_password
        self.host = host
        self.folder = folder
        self.uidvalidity = None
        # imap_factory(host) -> oggetto con interfaccia imaplib
        self._factory = imap_factory or (lambda h: imaplib.IMAP4_SSL(h))

    @staticmethod
    def _data_imap(d: date) -> str:
        # Nomi dei mesi scritti a mano: niente dipendenza dal locale
        return f"{d.day:02d}-{_MESI[d.month - 1]}-{d.year}"

    def fetch_new(self, last_uid: int, since_days: int = 30, limit: int = 100) -> list[dict]:
        imap = self._factory(self.host)
        try:
            imap.login(self.user, self._pwd)
            imap.select(self.folder, readonly=True)
            self.uidvalidity = None
            try:  # se cambia, gli UID di prima non valgono piu'
                _t, _d = imap.response("UIDVALIDITY")
                if _d and _d[0]:
                    self.uidvalidity = int(_d[0])
            except Exception:
                pass
            if last_uid <= 0:
                da = date.today() - timedelta(days=since_days)
                crit = ("SINCE", self._data_imap(da))
            else:
                crit = ("UID", f"{last_uid + 1}:*")
            stato, dati = imap.uid("SEARCH", None, *crit)
            if stato != "OK" or not dati or not dati[0]:
                return []
            uids = sorted(int(x) for x in dati[0].split())
            # "n:*" restituisce sempre almeno l'ultimo messaggio: filtro esplicito
            # dalle piu' vecchie: il cursore avanza fino all'ultima letta e le altre arrivano al giro dopo
            uids = [u for u in uids if u > last_uid][:limit]
            risultato = []
            for u in uids:
                stato, parti = imap.uid("FETCH", str(u), "(BODY.PEEK[])")
                if stato != "OK" or not parti:
                    continue
                raw = None
                for p in parti:
                    if isinstance(p, tuple) and len(p) >= 2:
                        raw = p[1]
                        break
                if raw:
                    risultato.append(parse_email_bytes(raw, uid=str(u)))
            return risultato
        finally:
            try:
                imap.logout()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Risposta e invio SMTP
# ---------------------------------------------------------------------------

def build_reply(meta: dict, body: str, from_addr: str) -> EmailMessage:
    """Costruisce la risposta mantenendo il thread."""
    msg = EmailMessage()
    oggetto = (meta.get("subject") or "").strip()
    if not re.match(r"(?i)^re:\s*", oggetto):
        oggetto = "Re: " + oggetto
    msg["Subject"] = oggetto
    msg["From"] = from_addr
    msg["To"] = meta.get("reply_to") or meta.get("from_addr") or ""
    mid = meta.get("message_id") or ""
    if mid:
        msg["In-Reply-To"] = mid
    refs = " ".join(x for x in ((meta.get("references") or "").strip(), mid) if x)
    if refs:
        msg["References"] = refs
    msg["Date"] = formatdate(localtime=True)
    dominio = from_addr.split("@")[-1] if "@" in from_addr else None
    msg["Message-ID"] = make_msgid(domain=dominio)
    msg.set_content(body)
    return msg


def smtp_send(msg, user, app_password, host="smtp.gmail.com", port=465,
              smtp_factory=None) -> None:
    """Invia il messaggio via SMTP SSL. smtp_factory(host, port) per i test."""
    fabbrica = smtp_factory or (lambda h, p: smtplib.SMTP_SSL(h, p, timeout=30))
    smtp = fabbrica(host, port)
    try:
        smtp.login(user, app_password)
        smtp.send_message(msg)
    finally:
        try:
            smtp.quit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Microsoft Graph (account personale, device code flow)
# ---------------------------------------------------------------------------

def _http_default(method, url, headers=None, data=None, form=None, json_body=None):
    """Trasporto HTTP di default. Ritorna (status, dict)."""
    hdr = dict(headers or {})
    corpo = data
    if form is not None:
        corpo = urllib.parse.urlencode(form).encode()
        hdr.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif json_body is not None:
        corpo = json.dumps(json_body).encode()
        hdr.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=corpo, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        return status, (json.loads(raw.decode("utf-8")) if raw else {})
    except ValueError:
        return status, {}


def _codice_errore(r, st) -> str:
    """Codice d'errore di Graph/Wallet (es. ErrorAccessDenied), mai il contenuto del messaggio."""
    e = (r or {}).get("error") if isinstance(r, dict) else None
    if isinstance(e, dict):
        return str(e.get("code") or st)
    return str(e or st)


class _Elenco(list):
    """Lista di mail con un flag: `completo` e' False se la lettura si e' fermata prima della fine."""
    completo = True


def _utc_z(iso_locale: str) -> str:
    """ISO naive locale -> UTC con Z (richiesto dai filtri Graph)."""
    dt = datetime.fromisoformat(iso_locale)
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_a_locale(s: str) -> str:
    """Data Graph in UTC -> ISO naive locale."""
    try:
        base = s[:19]
        dt = datetime.fromisoformat(base).replace(tzinfo=timezone.utc)
        return dt.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except Exception:
        return datetime.now().isoformat(timespec="seconds")


class GraphClient:
    SCOPE = "offline_access Mail.ReadWrite Mail.Send Calendars.Read User.Read"
    BASE = "https://graph.microsoft.com/v1.0"

    def __init__(self, client_id, token_path, authority="consumers",
                 http=None, now=time.time):
        self.client_id = client_id
        self.token_path = token_path
        self.authority = authority
        self._http = http or _http_default
        self._now = now

    # --- gestione token -------------------------------------------------
    def _url_auth(self, cosa: str) -> str:
        return f"https://login.microsoftonline.com/{self.authority}/oauth2/v2.0/{cosa}"

    def _carica(self):
        try:
            with open(self.token_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _salva(self, tok: dict, vecchio: dict | None = None) -> None:
        dati = {
            "access_token": tok.get("access_token", ""),
            "refresh_token": tok.get("refresh_token")
            or (vecchio or {}).get("refresh_token", ""),
            "expires_at": self._now() + int(tok.get("expires_in", 3600)),
            "scope": tok.get("scope") or (vecchio or {}).get("scope", ""),
        }
        fd = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dati, f)
        os.chmod(self.token_path, 0o600)

    def has_token(self) -> bool:
        t = self._carica()
        return bool(t and t.get("refresh_token"))

    def scopes(self) -> set[str] | None:
        """Permessi concessi da Microsoft all'ultimo accesso (minuscolo); None se non li conosco."""
        t = self._carica()
        sc = (t or {}).get("scope") or ""
        return {x.lower() for x in sc.split()} if sc.strip() else None

    def puo_inviare(self) -> bool | None:
        """True/False se so se c'e' il permesso Mail.Send, None se il token e' vecchio e non lo dice."""
        sc = self.scopes()
        if sc is None:
            return None
        return any(x.endswith("mail.send") for x in sc)

    def start_device_login(self) -> dict:
        st, r = self._http("POST", self._url_auth("devicecode"),
                           form={"client_id": self.client_id, "scope": self.SCOPE})
        if st != 200 or "device_code" not in r:
            raise RuntimeError(f"avvio login Microsoft fallito: {r.get('error', st)}")
        return {
            "user_code": r["user_code"],
            "verification_uri": r.get("verification_uri") or r.get("verification_url", ""),
            "device_code": r["device_code"],
            "interval": int(r.get("interval", 5)),
            "expires_in": int(r.get("expires_in", 900)),
        }

    def poll_device_login(self, device_code: str) -> bool:
        st, r = self._http("POST", self._url_auth("token"), form={
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": self.client_id,
            "device_code": device_code,
        })
        if st == 200 and r.get("access_token"):
            self._salva(r)
            return True
        err = r.get("error", f"http {st}")
        if err in ("authorization_pending", "slow_down"):
            return False
        raise RuntimeError(f"login Microsoft fallito: {err}")

    def _access_token(self) -> str:
        t = self._carica()
        if not t or not t.get("refresh_token"):
            raise RuntimeError("token Microsoft assente: serve il login")
        if t.get("access_token") and t.get("expires_at", 0) - self._now() > 120:
            return t["access_token"]
        st, r = self._http("POST", self._url_auth("token"), form={
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "refresh_token": t["refresh_token"],
            "scope": self.SCOPE,
        })
        if st != 200 or not r.get("access_token"):
            raise RuntimeError(f"rinnovo token Microsoft fallito: {r.get('error', st)}")
        self._salva(r, vecchio=t)
        return r["access_token"]

    def _graph(self, method, path_o_url, extra=None, json_body=None):
        url = path_o_url if path_o_url.startswith("http") else self.BASE + path_o_url
        hdr = {"Authorization": "Bearer " + self._access_token(),
               "Accept": "application/json"}
        hdr.update(extra or {})
        return self._http(method, url, headers=hdr, json_body=json_body)

    # --- posta ----------------------------------------------------------
    def inbox_since(self, since_iso: str, top: int = 50, folder: str = "inbox", max_pages: int = 10) -> list[dict]:
        """Legge da una cartella (nome noto: inbox, sentitems, archive... oppure id), dalla piu' vecchia, seguendo le pagine.
        Il risultato ha l'attributo `completo`: False se restano pagine non lette (si riparte dall'ultima mail letta)."""
        params = {
            "$filter": f"receivedDateTime ge {_utc_z(since_iso)}",
            "$orderby": "receivedDateTime asc",
            "$top": str(top),
            "$select": ("id,internetMessageId,subject,from,replyTo,toRecipients,"
                        "receivedDateTime,body,internetMessageHeaders,hasAttachments"),
            "$expand": "attachments($select=name)",
        }
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        url = f"/me/mailFolders/{urllib.parse.quote(folder, safe='')}/messages?{q}"
        out = _Elenco()
        pagine = 0
        while url and pagine < max_pages:
            st, r = self._graph("GET", url, extra={"Prefer": 'outlook.body-content-type="text"'})
            if st != 200:
                raise RuntimeError(f"lettura posta Graph fallita: {r.get('error', st)}")
            out.extend(self._mail_da_graph(m) for m in r.get("value", []))
            url = r.get("@odata.nextLink")
            pagine += 1
        out.completo = not url
        return out

    def mail_pages(self, since_iso: str, folder: str = "inbox", top: int = 50,
                   max_items: int = 1500) -> list[dict]:
        """Come inbox_since, ma segue le pagine (per leggere lo storico)."""
        params = {
            "$filter": f"receivedDateTime ge {_utc_z(since_iso)}",
            "$orderby": "receivedDateTime desc",
            "$top": str(top),
            "$select": ("id,internetMessageId,subject,from,replyTo,toRecipients,"
                        "receivedDateTime,body,internetMessageHeaders,hasAttachments"),
        }
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        url = f"/me/mailFolders/{urllib.parse.quote(folder, safe='')}/messages?{q}"
        out: list[dict] = []
        while url and len(out) < max_items:
            st, r = self._graph("GET", url, extra={"Prefer": 'outlook.body-content-type="text"'})
            if st != 200:
                raise RuntimeError(f"lettura posta Graph fallita: {r.get('error', st)}")
            out.extend(self._mail_da_graph(m) for m in r.get("value", []))
            url = r.get("@odata.nextLink")
        return out[:max_items]

    def ids_in_cartella(self, since_iso: str, folder: str = "inbox", max_items: int = 1000):
        """Gli id delle mail di una cartella ricevute da una certa data. Solo lettura.
        Ritorna (insieme di id, completo): completo e' False se la lista e' stata tagliata o non e' finita."""
        params = {"$filter": f"receivedDateTime ge {_utc_z(since_iso)}", "$orderby": "receivedDateTime desc",
                  "$top": "100", "$select": "id"}
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        url = f"/me/mailFolders/{urllib.parse.quote(folder, safe='')}/messages?{q}"
        ids = set()
        while url and len(ids) < max_items:
            st, r = self._graph("GET", url)
            if st != 200:
                raise RuntimeError(f"lettura posta Graph fallita: {r.get('error', st)}")
            ids.update(m.get("id") for m in r.get("value", []) if m.get("id"))
            url = r.get("@odata.nextLink")
        return ids, not url

    @staticmethod
    def _mail_da_graph(m: dict) -> dict:
        def ind(x):
            return ((x or {}).get("emailAddress") or {})

        hdrs = {h.get("name", "").lower(): h.get("value", "")
                for h in m.get("internetMessageHeaders") or []}
        mittente = ind(m.get("from"))
        rp = (m.get("replyTo") or [])
        corpo = (m.get("body") or {}).get("content", "") or ""
        if (m.get("body") or {}).get("contentType", "text").lower() == "html":
            corpo = strip_html(corpo)
        return {
            "uid": m.get("id", ""),
            "message_id": m.get("internetMessageId", "") or "",
            "from_name": mittente.get("name", "") or "",
            "from_addr": (mittente.get("address", "") or "").lower(),
            "reply_to": (ind(rp[0]).get("address", "") if rp else "").lower(),
            "subject": m.get("subject", "") or "",
            "date": _utc_a_locale(m.get("receivedDateTime", "")),
            "body": corpo.strip(),
            "list_unsubscribe": "list-unsubscribe" in hdrs,
            "references": hdrs.get("references", ""),
            "in_reply_to": hdrs.get("in-reply-to", ""),
            "to": ", ".join(ind(x).get("address", "") for x in m.get("toRecipients") or []),
            "attachments": [a.get("name", "") for a in m.get("attachments") or []],
            "graph_id": m.get("id"),
        }

    def allegati_testo(self, graph_id: str) -> list[dict]:
        """[{nome, testo|None, motivo}] per gli allegati di una mail (solo lettura, max 4 file)."""
        out = []
        for a in self.allegati_elenco(graph_id):
            if a["inline"] or len(out) >= MAX_ALLEGATI:
                continue
            nome = a["nome"]
            if a["dimensione"] > MAX_ALLEGATO_BYTES:
                out.append({"nome": nome, "testo": None, "motivo": "troppo grande o non scaricabile"})
                continue
            try:
                d = self.allegato_dati_uno(graph_id, a["id"])
            except RuntimeError:
                out.append({"nome": nome, "testo": None, "motivo": "troppo grande o non scaricabile"})
                continue
            testo = estrai_testo(nome, a["tipo"], d["dati"])
            out.append({"nome": nome, "testo": testo,
                        "motivo": "" if testo else "testo non leggibile (scansione o formato non gestito)"})
        return out

    def send_new(self, to: str, subject: str, body: str) -> None:
        """Invia una mail nuova (SOLO dopo la conferma dell'utente). Resta in Posta inviata."""
        if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}", to or ""):
            raise ValueError("indirizzo non valido")
        if self.puo_inviare() is False:
            raise RuntimeError("permesso Mail.Send non concesso al token")
        st, r = self._graph("POST", "/me/sendMail", json_body={
            "message": {"subject": (subject or "")[:200], "body": {"contentType": "Text", "content": body},
                        "toRecipients": [{"emailAddress": {"address": to}}]},
            "saveToSentItems": True})
        if st not in (200, 202):
            raise RuntimeError(f"invio Graph fallito: {_codice_errore(r, st)} (http {st})")

    def allegati_dati(self, graph_id: str) -> list[dict]:
        """[{nome, dati}] degli allegati (non incorporati, max 4 file, max 8 MB l'uno) per archiviarne una copia."""
        out = []
        for a in self.allegati_elenco(graph_id):
            if a["inline"] or len(out) >= MAX_ALLEGATI or a["dimensione"] > 8_000_000:
                continue
            try:
                d = self.allegato_dati_uno(graph_id, a["id"])
            except RuntimeError:
                continue
            out.append({"nome": d["nome"], "dati": d["dati"]})
        return out

    def id_da_message_id(self, message_id: str) -> str:
        """ID Graph attuale di una mail dal suo Message-ID (l'ID cambia se la mail cambia cartella). '' se non c'e' piu'."""
        mid = (message_id or "").replace("'", "''")
        if not mid:
            return ""
        q = urllib.parse.urlencode({"$filter": f"internetMessageId eq '{mid}'", "$select": "id", "$top": "1"},
                                   quote_via=urllib.parse.quote)
        st, r = self._graph("GET", f"/me/messages?{q}")
        if st != 200:
            raise RuntimeError(f"ricerca mail fallita: {r.get('error', st)}")
        v = r.get("value") or []
        return v[0].get("id", "") if v else ""

    def allegati_elenco(self, graph_id: str) -> list[dict]:
        """[{id, nome, tipo, dimensione, inline, content_id}] degli allegati, SENZA scaricarne il contenuto."""
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}/attachments?$top=50"
                                   "&$select=id,name,contentType,size,isInline")
        if st != 200:
            raise RuntimeError(f"lettura allegati fallita: {r.get('error', st)}")
        return [{"id": a.get("id", ""), "nome": a.get("name", "") or "allegato",
                 "tipo": (a.get("contentType") or "").lower(), "dimensione": int(a.get("size") or 0),
                 "inline": bool(a.get("isInline")), "content_id": a.get("contentId") or ""}
                for a in r.get("value", []) if a.get("id")]

    def allegato_dati_uno(self, graph_id: str, att_id: str) -> dict:
        """{nome, tipo, inline, dati(bytes)} di UN allegato (solo lettura)."""
        import base64
        gid = urllib.parse.quote(graph_id, safe="")
        aid = urllib.parse.quote(att_id, safe="")
        # niente $select: contentBytes esiste solo sul tipo fileAttachment e con $select Graph risponde 400
        st, r = self._graph("GET", f"/me/messages/{gid}/attachments/{aid}")
        if st != 200:
            raise RuntimeError(f"lettura allegato fallita: {r.get('error', st)}")
        if not r.get("contentBytes"):
            raise RuntimeError("allegato senza contenuto scaricabile")
        return {"nome": r.get("name", "") or "allegato", "tipo": (r.get("contentType") or "").lower(),
                "inline": bool(r.get("isInline")), "dati": base64.b64decode(r["contentBytes"])}

    def immagini_esterne(self, graph_id: str) -> int:
        """Quante immagini remote (http/https) contiene il corpo HTML. Solo conteggio: non le scarica mai."""
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}?$select=body")
        if st != 200:
            return 0
        b = r.get("body") or {}
        if (b.get("contentType") or "").lower() != "html":
            return 0
        return len(re.findall(r"<img\b[^>]*?\bsrc\s*=\s*[\"']?\s*https?://", b.get("content") or "", flags=re.I))

    def reply(self, graph_id: str, comment: str) -> None:
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("POST", f"/me/messages/{gid}/reply",
                            json_body={"comment": comment})
        if st not in (200, 201, 202):
            raise RuntimeError(f"risposta Graph fallita: {_codice_errore(r, st)} (http {st})")

    # --- cartelle: spostare/cestinare SOLO su richiesta esplicita ---------
    def list_folders(self) -> list[dict]:
        st, r = self._graph("GET", "/me/mailFolders?$top=100&$select=id,displayName,parentFolderId")
        if st != 200:
            raise RuntimeError(f"elenco cartelle fallito: {r.get('error', st)}")
        return [{"id": f.get("id"), "nome": f.get("displayName", ""),
                 "padre": f.get("parentFolderId")} for f in r.get("value", [])]

    def list_folders_tree(self, max_folders: int = 400, salta=(), tempo: float = 0) -> list[dict]:
        """Tutte le cartelle, sottocartelle comprese (nome = percorso completo).
        salta: nomi (minuscoli) di cartelle di cui non si scende nei figli; tempo: secondi massimi (0 = nessun limite)."""
        import time as _t
        out: list[dict] = []
        fine = _t.monotonic() + tempo if tempo else None

        def visita(url: str, prefisso: str, livello: int) -> None:
            while url and len(out) < max_folders and not (fine and _t.monotonic() > fine):
                st, r = self._graph("GET", url)
                if st != 200:
                    raise RuntimeError(f"elenco cartelle fallito: {r.get('error', st)}")
                for f in r.get("value", []):
                    nome = prefisso + (f.get("displayName", "") or "")
                    out.append({"id": f.get("id"), "nome": nome, "livello": livello})
                    if (f.get("childFolderCount", 0) and livello < 6
                            and (f.get("displayName", "") or "").strip().lower() not in salta):
                        visita(f"/me/mailFolders/{urllib.parse.quote(f['id'], safe='')}/childFolders"
                               "?$top=100&$select=id,displayName,childFolderCount", nome + "/", livello + 1)
                url = r.get("@odata.nextLink")

        visita("/me/mailFolders?$top=100&$select=id,displayName,childFolderCount", "", 0)
        return out

    def ensure_folder(self, percorso: str) -> str:
        """Trova o crea 'Pratiche/2026/Condominio' e ritorna l'id dell'ultima cartella."""
        parent = None
        for nome in [p.strip() for p in percorso.split("/") if p.strip()]:
            base = "/me/mailFolders" if parent is None else \
                f"/me/mailFolders/{urllib.parse.quote(parent, safe='')}/childFolders"
            st, r = self._graph("GET", base + "?$top=100&$select=id,displayName")
            if st != 200:
                raise RuntimeError(f"lettura cartelle fallita: {r.get('error', st)}")
            trovata = next((f for f in r.get("value", [])
                            if f.get("displayName", "").lower() == nome.lower()), None)
            if trovata is None:
                st, trovata = self._graph("POST", base, json_body={"displayName": nome})
                if st not in (200, 201):
                    raise RuntimeError(f"creazione cartella fallita: {trovata.get('error', st)}")
            parent = trovata["id"]
        if parent is None:
            raise ValueError("percorso cartella vuoto")
        return parent

    def move_message(self, graph_id: str, folder_id: str) -> str:
        """Sposta una mail; ritorna il NUOVO id (Graph lo cambia a ogni spostamento), '' se non lo dice."""
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("POST", f"/me/messages/{gid}/move",
                            json_body={"destinationId": folder_id})
        if st not in (200, 201):
            raise RuntimeError(f"spostamento fallito: {r.get('error', st)}")
        return str((r or {}).get("id") or "") if isinstance(r, dict) else ""

    def ids_messaggi_cartella(self, folder_id: str, massimo: int = 500) -> list[str]:
        """Id delle mail contenute in UNA cartella (sola lettura)."""
        out: list[str] = []
        url = (f"/me/mailFolders/{urllib.parse.quote(folder_id, safe='')}/messages?$top=50&$select=id")
        while url and len(out) < massimo:
            st, r = self._graph("GET", url)
            if st != 200:
                raise RuntimeError(f"lettura cartella fallita: {r.get('error', st)}")
            out += [m.get("id") for m in r.get("value", []) if m.get("id")]
            url = r.get("@odata.nextLink")
        return out

    def elimina_cartella(self, folder_id: str) -> None:
        """Elimina una cartella: Outlook la mette in Posta eliminata (si recupera da li')."""
        st, r = self._graph("DELETE", f"/me/mailFolders/{urllib.parse.quote(folder_id, safe='')}")
        if st not in (200, 204):
            raise RuntimeError(f"eliminazione cartella fallita: {r.get('error', st)}")

    def dove_e(self, graph_id: str) -> str:
        """'inbox' se la mail e' ancora nella Posta in arrivo, 'altrove' se e' stata spostata/eliminata
        in un'altra cartella, 'sparita' se non esiste piu'. Solo lettura."""
        if not getattr(self, "_inbox_id", None):
            st, r = self._graph("GET", "/me/mailFolders/inbox?$select=id")
            if st != 200:
                raise RuntimeError(f"lettura cartella fallita: {r.get('error', st)}")
            self._inbox_id = r.get("id")
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}?$select=id,parentFolderId")
        if st == 404:
            return "sparita"
        if st != 200:
            raise RuntimeError(f"lettura mail fallita: {r.get('error', st)}")
        return "inbox" if r.get("parentFolderId") == self._inbox_id else "altrove"

    def message_body(self, graph_id: str) -> str:
        """Testo di una mail (solo lettura), senza salvarlo."""
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}?$select=body",
                            extra={"Prefer": 'outlook.body-content-type="text"'})
        if st != 200:
            raise RuntimeError(f"lettura mail fallita: {r.get('error', st)}")
        b = r.get("body") or {}
        t = b.get("content", "") or ""
        return strip_html(t) if (b.get("contentType", "text").lower() == "html") else t.strip()

    def trash_message(self, graph_id: str) -> str:
        """Sposta in Posta eliminata (recuperabile). Mai cancellazione definitiva. Ritorna il nuovo id."""
        return self.move_message(graph_id, "deleteditems")

    # --- calendario -----------------------------------------------------
    def calendar_view(self, start_iso: str, end_iso: str) -> list[dict]:
        q = urllib.parse.urlencode({
            "startDateTime": _utc_z(start_iso),
            "endDateTime": _utc_z(end_iso),
            "$orderby": "start/dateTime",
            "$top": "100",
            "$select": "subject,start,end,isAllDay",
        }, quote_via=urllib.parse.quote)
        st, r = self._graph("GET", f"/me/calendarView?{q}",
                            extra={"Prefer": 'outlook.timezone="UTC"'})
        if st != 200:
            raise RuntimeError(f"lettura calendario Graph fallita: {r.get('error', st)}")
        eventi = []
        for e in r.get("value", []):
            tutto = bool(e.get("isAllDay"))
            ini = (e.get("start") or {}).get("dateTime", "")
            fin = (e.get("end") or {}).get("dateTime", "")
            eventi.append({
                "titolo": e.get("subject", "") or "",
                # Gli eventi "tutto il giorno" non vanno spostati di fuso
                "inizio": ini[:19] if tutto else _utc_a_locale(ini),
                "fine": fin[:19] if tutto else _utc_a_locale(fin),
                "tutto_il_giorno": tutto,
            })
        return eventi


# ---------------------------------------------------------------------------
# Router IA con quote
# ---------------------------------------------------------------------------

# Groq (dietro Cloudflare) rifiuta con 403, errore 1010, il nome predefinito «Python-urllib»
AGENTE_HTTP = "LioAssistant/1.0"


def _post_default(url, headers, body, timeout=60):
    """POST JSON di default. Ritorna (status, dict). Se c'e' Retry-After lo riporto in dict['_retry_after'] (secondi)."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"User-Agent": AGENTE_HTTP, **headers}, method="POST")
    attesa = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
        try:
            attesa = int(float(e.headers.get("Retry-After")))
        except (TypeError, ValueError, AttributeError):
            attesa = None
    try:
        out = json.loads(raw.decode("utf-8"))
    except ValueError:
        out = {}
    if not isinstance(out, dict):
        out = {}
    if attesa is not None and status != 200:
        out["_retry_after"] = attesa
    return status, out


_QUOTE_SCOPO = {"analisi": 0.6, "bozza": 0.9, "chat": 1.0}
# Tempo massimo per chiamata e lunghezza massima della risposta, per scopo. La chat e' interattiva: se un provider
# non risponde in 20 secondi passo al successivo. Gli altri scopi restano a 60 secondi.
_TIMEOUT_SCOPO = {"chat": 20}
_TIMEOUT_DEFAULT = 60
_MAX_TOKEN_SCOPO = {"chat": 600, "analisi": 500, "bozza": 900}
_MAX_TOKEN_DEFAULT = 800
# Pausa di un provider dopo timeout, errore di rete o 5xx (secondi). Un 429 senza Retry-After breve lo esaurisce fino a mezzanotte.
_PAUSA_PROVIDER = 300
_RETRY_AFTER_BREVE = 120


def _togli_fence(testo: str) -> str:
    t = testo.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?```\s*$", t, re.S)
    return m.group(1).strip() if m else t


_PSEUDO_CAPO = ('piano', 'reparto', 'come', 'casa', 'risposta')


def _ricupera_chiamata(r, purpose):
    """Groq (modelli gpt-oss) a volte risponde 400 `tool_use_failed`: il modello ha «chiamato uno strumento» invece di scrivere
    il JSON chiesto. La chiamata e' in `failed_generation`: la rimetto nella forma JSON che Lio si aspetta. None se non si puo'."""
    err = r.get("error") if isinstance(r, dict) else None
    if not isinstance(err, dict) or err.get("code") != "tool_use_failed":
        return None
    grezzo = str(err.get("failed_generation") or "")
    inizio = grezzo.find("{")
    if inizio < 0:
        return None
    try:
        d = json.JSONDecoder().raw_decode(grezzo[inizio:])[0]
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    if isinstance(d.get("name"), str) and "arguments" in d:
        nome, args = d["name"].split(".")[-1], d["arguments"]
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                return None
        if not isinstance(args, dict):
            return None
        if nome.lower() == "json" or any(k in args for k in ("strumento", "azione") + _PSEUDO_CAPO):
            d = args
        elif purpose != "chat":      # solo la chat ha un protocollo a strumenti
            return None
        elif nome in _PSEUDO_CAPO:
            d = {nome: args.get(nome, next(iter(args.values()), ""))}
        else:
            d = {"strumento": nome, "args": args}
    return json.dumps(d, ensure_ascii=False)


# ---------------------------------------------------------------- allegati: testo estratto in locale
MAX_ALLEGATO_BYTES = 4_000_000
MAX_ALLEGATI = 4


def _zip_xml(dati, nomi, limite=20_000_000):
    """Testo dei file XML indicati dentro uno zip (docx/xlsx/pptx/odt), senza decomprimere file enormi."""
    import io
    import zipfile
    out = []
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        info = {i.filename: i for i in z.infolist()}
        for n in nomi(list(info)):
            if info[n].file_size > limite:
                continue
            # la dimensione scritta nell'intestazione puo' mentire (zip bomb): leggo al massimo il limite
            with z.open(n) as f:
                dati_n = f.read(limite + 1)
            if len(dati_n) > limite:
                continue
            out.append(dati_n.decode("utf-8", "replace"))
    return out


def _xml_testo(xml, fine_riga):
    xml = re.sub(fine_riga, "\n", xml)
    return html_mod.unescape(re.sub(r"<[^>]+>", " ", xml))


def _pdf_decodifica_stream(dizionario: bytes, raw: bytes) -> bytes | None:
    """Applica i filtri dichiarati (ASCII85, ASCIIHex, Flate); None se ce n'e' uno che non so leggere (es. immagini)."""
    import base64
    import zlib
    filtri = re.findall(rb"/(ASCII85Decode|A85|ASCIIHexDecode|AHx|FlateDecode|Fl|LZWDecode|LZW|DCTDecode|JPXDecode|CCITTFaxDecode|RunLengthDecode)\b",
                        dizionario)
    for f in filtri:
        try:
            if f in (b"ASCII85Decode", b"A85"):
                d = raw.strip()
                d = d[2:] if d.startswith(b"<~") else d
                d = d.split(b"~>")[0]
                raw = base64.a85decode(d, adobe=False, ignorechars=b" \t\r\n\x00\x0b\x0c")
            elif f in (b"ASCIIHexDecode", b"AHx"):
                h = re.sub(rb"[^0-9A-Fa-f]", b"", raw.split(b">")[0])
                raw = bytes.fromhex(h.decode() + ("0" if len(h) % 2 else ""))
            elif f in (b"FlateDecode", b"Fl"):
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    raw = zlib.decompressobj().decompress(raw)  # flusso troncato o con code
            else:
                return None
        except Exception:
            return None
    return raw


def _pdf_stringa(v: bytes) -> str:
    """Contenuto di una stringa PDF tra parentesi: escape e ottali (le lettere accentate) -> testo."""
    def sost(m):
        c = m.group(1)
        if c[:1].isdigit():
            return bytes([int(c, 8) & 255])
        return {b"n": b"\n", b"r": b"", b"t": b" ", b"b": b"", b"f": b""}.get(c, c)
    return re.sub(rb"\\([0-7]{1,3}|.)", sost, v, flags=re.S).decode("cp1252", "replace")


def _pdf_oggetti(dati: bytes) -> dict:
    """{numero: corpo} degli oggetti del PDF (quelli non dentro flussi compressi di oggetti)."""
    return {int(m.group(1)): m.group(2) for m in re.finditer(rb"(?<!\d)(\d+)\s+\d+\s+obj\b(.*?)endobj", dati, re.S)}


def _pdf_corpo_stream(dati: bytes, corpo: bytes) -> bytes | None:
    """Contenuto decodificato dello stream di un oggetto (None se non ha stream o ha filtri che non so leggere)."""
    m = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", corpo, re.S)
    if not m:
        return None
    return _pdf_decodifica_stream(corpo[:m.start()], m.group(1))


def _pdf_cmap(testo: bytes) -> dict:
    """Tabella ToUnicode: codice -> testo. Legge bfchar e bfrange (anche con elenco)."""
    def u(h):
        h = re.sub(rb"\s", b"", h)
        try:
            return bytes.fromhex(h.decode()).decode("utf-16-be", "replace")
        except ValueError:
            return ""
    mappa = {}
    for blocco in re.findall(rb"beginbfchar(.*?)endbfchar", testo, re.S):
        for a, b in re.findall(rb"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>", blocco):
            mappa[int(a, 16)] = u(b)
    for blocco in re.findall(rb"beginbfrange(.*?)endbfrange", testo, re.S):
        for lo, hi, dest in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[.*?\]|<[0-9A-Fa-f\s]+>)", blocco, re.S):
            lo, hi = int(lo, 16), int(hi, 16)
            if hi - lo > 70000:
                continue
            if dest.startswith(b"["):
                for i, x in enumerate(re.findall(rb"<([0-9A-Fa-f\s]+)>", dest)):
                    mappa[lo + i] = u(x)
            else:
                base = u(dest[1:-1])
                for i in range(hi - lo + 1):
                    mappa[lo + i] = (base[:-1] + chr(ord(base[-1]) + i)) if base else ""
    return mappa


def _pdf_font_pagina(oggetti: dict, risorse: bytes) -> dict:
    """{/NomeFont: tabella ToUnicode o None} dalle risorse di una pagina."""
    m = re.search(rb"/Font\s*(<<.*?>>|\d+\s+\d+\s+R)", risorse, re.S)
    if not m:
        return {}
    d = m.group(1)
    if not d.startswith(b"<<"):
        d = oggetti.get(int(d.split()[0]), b"")
    out = {}
    for nome, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+\d+\s+R", d):
        f = oggetti.get(int(num), b"")
        t = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", f)
        cm = None
        if t:
            cmraw = oggetti.get(int(t.group(1)))
            cmdati = _pdf_corpo_stream(b"", cmraw) if cmraw else None
            if cmdati:
                cm = _pdf_cmap(cmdati)
        out[nome.decode("latin-1")] = cm
    return out


def _pdf_testo_stream(raw: bytes, font: dict) -> str:
    """Testo di un content stream: ogni stringa mostrata e' separata dalla successiva (a capo o spazio)."""
    def dec(b, cm):
        if cm:
            larghezza = 2 if any(k > 255 for k in cm) else 1
            return "".join(cm.get(int.from_bytes(b[i:i + larghezza], "big"), "") for i in range(0, len(b) - larghezza + 1, larghezza))
        return b.decode("cp1252", "replace")

    def hex_a_bytes(h):
        h = re.sub(rb"\s", b"", h)
        return bytes.fromhex((h + (b"0" if len(h) % 2 else b"")).decode())

    cur = None
    out = []
    pat = rb"/([^\s/<>\[\]()]+)\s+[-\d.]+\s+Tf|\[((?:\\.|[^\]\\])*)\]\s*TJ|(\((?:\\.|[^\\)])*\))\s*(?:Tj|'|\")|<(?!<)([0-9A-Fa-f\s]*)>\s*Tj|\bTm\b|\bT\*|\bTd\b|\bTD\b"
    for t in re.finditer(pat, raw, re.S):
        if t.group(1) is not None:
            cur = font.get(t.group(1).decode("latin-1"))
        elif t.group(2) is not None:
            parte = []
            for el in re.finditer(rb"\(((?:\\.|[^\\)])*)\)|<([0-9A-Fa-f\s]*)>|(-?\d+\.?\d*)", t.group(2)):
                if el.group(1) is not None:
                    parte.append(_pdf_stringa(el.group(1)) if not cur else dec(_pdf_bytes(el.group(1)), cur))
                elif el.group(2) is not None:
                    parte.append(dec(hex_a_bytes(el.group(2)), cur))
                elif float(el.group(3)) < -250:  # spazio tra parole
                    parte.append(" ")
            out.append("".join(parte) + " ")
        elif t.group(3) is not None:
            s = t.group(3)[1:-1]
            out.append((_pdf_stringa(s) if not cur else dec(_pdf_bytes(s), cur)) + " ")
        elif t.group(4) is not None:
            out.append(dec(hex_a_bytes(t.group(4)), cur) + " ")
        else:
            out.append("\n")
    return "".join(out)


def _pdf_bytes(v: bytes) -> bytes:
    def sost(m):
        c = m.group(1)
        if c[:1].isdigit():
            return bytes([int(c, 8) & 255])
        return {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}.get(c, c)
    return re.sub(rb"\\([0-7]{1,3}|.)", sost, v, flags=re.S)


def _pdf_testo_semplice(dati: bytes) -> str | None:
    """Estrazione senza librerie: filtri ASCII85/Flate, font semplici e font CID con tabella ToUnicode (Identity-H),
    testo ruotato (etichette e valori di un grafico) separato, accenti. Pagina per pagina; se la struttura non si legge
    si scorrono tutti i flussi."""
    pezzi = []
    oggetti = _pdf_oggetti(dati)
    pagine = [(n, b) for n, b in sorted(oggetti.items()) if re.search(rb"/Type\s*/Page\b(?!s)", b)]
    for _n, b in pagine:
        font = _pdf_font_pagina(oggetti, b)
        c = re.search(rb"/Contents\s*(\[.*?\]|\d+\s+\d+\s+R)", b, re.S)
        if not c:
            continue
        for num in re.findall(rb"(\d+)\s+\d+\s+R", c.group(1)):
            corpo = oggetti.get(int(num))
            raw = _pdf_corpo_stream(dati, corpo) if corpo else None
            if raw:
                pezzi.append(_pdf_testo_stream(raw, font))
    if len(re.sub(r"\s", "", "".join(pezzi))) <= 20:  # struttura illeggibile: tutti i flussi, font semplici
        pezzi = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", dati, re.S):
            dizionario = dati[max(0, m.start() - 600):m.start()].rsplit(b"obj", 1)[-1]
            raw = _pdf_decodifica_stream(dizionario, m.group(1))
            if raw and b"BT" in raw:
                pezzi.append(_pdf_testo_stream(raw, {}))
    t = re.sub(r"[ \t]*\n[ \t\n]*", "\n", re.sub(r"[ \t]+", " ", "\n".join(pezzi)))
    return t if len(re.sub(r"\s", "", t)) > 20 else None


def _ocr_disponibile() -> bool:
    import shutil
    return shutil.which("tesseract") is not None


def _tesseract(percorso: str, timeout: int = 25) -> str:
    import subprocess
    for lingue in ("ita+eng", "eng"):
        r = subprocess.run(["tesseract", percorso, "stdout", "-l", lingue],
                           capture_output=True, text=True, timeout=timeout)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
    return ""


def ocr_immagine(dati: bytes, estensione: str = ".png") -> str | None:
    """OCR locale (Tesseract) di un'immagine. None se Tesseract non c'e' o non legge nulla."""
    if not _ocr_disponibile():
        return None
    import os
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "img" + estensione)
            with open(f, "wb") as fh:
                fh.write(dati)
            t = _tesseract(f)
        return t if len(t.strip()) > 10 else None
    except Exception:
        return None


def ocr_pdf(dati: bytes, pagine: int = 3) -> str | None:
    """OCR locale delle prime pagine di un PDF scansionato (serve pdftoppm + tesseract)."""
    import shutil
    if not (_ocr_disponibile() and shutil.which("pdftoppm")):
        return None
    import glob
    import os
    import subprocess
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "doc.pdf")
            with open(f, "wb") as fh:
                fh.write(dati)
            subprocess.run(["pdftoppm", "-r", "150", "-f", "1", "-l", str(pagine), "-png", f, os.path.join(d, "p")],
                           capture_output=True, timeout=40)
            testo = "\n".join(_tesseract(x, 25) for x in sorted(glob.glob(os.path.join(d, "p*.png")))[:pagine])
        return testo if len(testo.strip()) > 20 else None
    except Exception:
        return None


def estrai_testo(nome: str, ctype: str, dati: bytes) -> str | None:
    """Testo di un allegato, in locale. None se non leggibile (scansione, immagine, formato non gestito)."""
    n = (nome or "").lower()
    ct = (ctype or "").lower()
    try:
        if n.endswith((".txt", ".csv", ".tsv", ".md", ".log", ".ics", ".json", ".vcf")) or ct.startswith("text/plain"):
            return dati.decode("utf-8", "replace")
        if n.endswith((".htm", ".html")):
            return strip_html(dati.decode("utf-8", "replace"))
        if n.endswith(".xml"):
            return _xml_testo(dati.decode("utf-8", "replace"), r"</[^>]+>")
        if n.endswith((".docx", ".dotx")):
            return _xml_testo("".join(_zip_xml(dati, lambda l: [x for x in l if x == "word/document.xml"])), r"</w:p>")
        if n.endswith((".pptx",)):
            xs = _zip_xml(dati, lambda l: sorted((x for x in l if re.match(r"ppt/slides/slide\d+\.xml$", x)),
                                                 key=lambda x: int(re.findall(r"\d+", x)[0]))[:40])
            return "\n".join(_xml_testo(x, r"</a:p>") for x in xs)
        if n.endswith(".xlsx"):
            ss = _zip_xml(dati, lambda l: [x for x in l if x == "xl/sharedStrings.xml"])
            fogli = _zip_xml(dati, lambda l: sorted(x for x in l if re.match(r"xl/worksheets/sheet\d+\.xml$", x))[:4])
            stringhe = [html_mod.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"<si>(.*?)</si>", ss[0], re.S)] if ss else []
            righe = []
            for f in fogli:
                for riga in re.findall(r"<row[^>]*>(.*?)</row>", f, re.S)[:300]:
                    celle = []
                    for attr, val in re.findall(r"<c([^>]*)>(?:.*?)<v>(.*?)</v>", riga, re.S):
                        celle.append(stringhe[int(val)] if 't="s"' in attr and val.isdigit() and int(val) < len(stringhe) else val)
                    if celle:
                        righe.append(" | ".join(celle))
            return "\n".join(righe)
        if n.endswith((".odt", ".ods", ".odp")):
            return _xml_testo("".join(_zip_xml(dati, lambda l: [x for x in l if x == "content.xml"])), r"</text:p>|</table:table-row>")
        if n.endswith(".rtf"):
            t = dati.decode("latin-1")
            t = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", "replace"), t)
            t = re.sub(r"\\par[d]?", "\n", t)
            return re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", t)
        if n.endswith(".eml") or ct == "message/rfc822":
            import email
            from email import policy
            msg = email.message_from_bytes(dati, policy=policy.default)
            parte = msg.get_body(preferencelist=("plain", "html"))
            t = parte.get_content() if parte else ""
            return "Oggetto: %s\n%s" % (msg.get("subject", ""), strip_html(t) if "<" in t[:200] else t)
        if n.endswith(".pdf") or ct == "application/pdf":
            testo = None
            try:
                import io
                import pypdf
                r = pypdf.PdfReader(io.BytesIO(dati))
                testo = "\n".join((pg.extract_text() or "") for pg in r.pages[:20])
            except Exception:  # libreria assente o PDF che non digerisce: provo senza librerie
                testo = None
            if not testo or len(testo.strip()) <= 20:
                testo = _pdf_testo_semplice(dati)
            if testo and len(testo.strip()) > 20:
                return testo
            return ocr_pdf(dati)  # probabile scansione
        if n.endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp")) or ct.startswith("image/"):
            return ocr_immagine(dati, os.path.splitext(n)[1] or ".png")
    except Exception:
        return None
    return None


# ---------------------------------------------------------------- Wallet (BudgetBakers): SOLA LETTURA
MSG_WALLET_LETTURA = ("Wallet rifiuta la scrittura: il token ha solo il permesso di lettura. "
                      "Crea un token con permesso di scrittura sui movimenti (vedi docs/SBLOCCHI.md).")


class WalletSolaLettura(RuntimeError):
    """Il token Wallet non ha lo scope di scrittura."""
    sola_lettura = True


def _dettaglio_wallet(r) -> str:
    """Motivo breve che Wallet da' per un rifiuto (solo testo di validazione, mai dati), per capire un 400."""
    try:
        if isinstance(r, dict):
            for k in ("message", "error", "detail", "title"):
                v = r.get(k)
                if isinstance(v, (str, dict, list)) and v:
                    return json.dumps(v, ensure_ascii=False)[:160] if not isinstance(v, str) else v[:160]
            ris = [x.get("error") for x in (r.get("results") or []) if isinstance(x, dict) and x.get("error")]
            if ris:
                return json.dumps(ris[0], ensure_ascii=False)[:160]
            return json.dumps(r, ensure_ascii=False)[:160] if r else ""
    except Exception:
        pass
    return ""


class WalletClient:
    """API REST di Wallet. Letture libere; le scritture (set_categories, patch_records, set_labels) solo su conferma."""
    BASE = "https://rest.budgetbakers.com/wallet"

    def __init__(self, token: str, http=None):
        self._token = token
        self._http = http or _http_default
        self._tl = threading.local()  # il flag 'troncato' e' per thread: piu' letture in parallelo non si pestano

    @property
    def troncato(self) -> bool:
        return bool(getattr(self._tl, "troncato", False))

    @troncato.setter
    def troncato(self, v) -> None:
        self._tl.troncato = bool(v)

    def _get(self, path: str, params: dict | None = None) -> dict:
        q = ("?" + urllib.parse.urlencode(params, doseq=True, quote_via=urllib.parse.quote)) if params else ""
        st, r = self._http("GET", self.BASE + path + q,
                           headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"})
        if st == 429:
            raise RuntimeError("Wallet: troppe richieste, riprovo piu' tardi")
        if st != 200:
            raise RuntimeError("Wallet: errore %s" % st)
        return r

    def accounts(self) -> list[dict]:
        return self._get("/v1/api/accounts", {"limit": 200}).get("accounts", [])

    def _elenco(self, path: str, chiavi: tuple, limite: int = 200) -> list[dict]:
        """Elenco paginato di un'entita' di sola lettura; tollera il nome della chiave con cui Wallet lo restituisce."""
        out, offset = [], 0
        self.elenco_troncato = False
        for _ in range(5):
            r = self._get(path, {"limit": limite, "offset": offset})
            lista = next((r[k] for k in chiavi if isinstance(r.get(k), list)), None)
            if lista is None:
                lista = r if isinstance(r, list) else []
            out.extend(x for x in lista if isinstance(x, dict))
            if not isinstance(r, dict) or r.get("nextOffset") is None:
                break
            offset = r["nextOffset"]
        else:
            self.elenco_troncato = True
        return out

    def standing_orders(self) -> list[dict]:
        """Pagamenti ricorrenti (sola lettura): id, name, accountId, amount, type, categoryId, recurrenceRule, dueDate..."""
        return self._elenco("/v1/api/standing-orders", ("standingOrders", "standing-orders", "items", "data"))

    def budgets(self) -> list[dict]:
        """Budget di Wallet (sola lettura): id, name, type, limit, limitOverrides, closed, categoryIds..."""
        return self._elenco("/v1/api/budgets", ("budgets", "items", "data"), limite=20)  # per i budget Wallet accetta al massimo 20

    def record_rules(self) -> list[dict]:
        """Regole sui movimenti (sola lettura): name, keywords, category, labels, fromAccountId/toAccountId."""
        return self._elenco("/v1/api/record-rules", ("recordRules", "record-rules", "rules", "items", "data"))

    def categories(self) -> list[dict]:
        out, offset = [], 0
        for _ in range(5):
            r = self._get("/v1/api/categories", {"limit": 200, "offset": offset})
            out.extend(r.get("categories", []))
            if r.get("nextOffset") is None:
                break
            offset = r["nextOffset"]
        return out

    def set_categories(self, items: list[dict]) -> dict:
        """Assegna la categoria a movimenti [{id, categoryId}] (max 10, tutto o niente). SOLO su conferma dell'utente."""
        if not items or len(items) > 10:
            raise ValueError("da 1 a 10 movimenti per volta")
        url = self.BASE + "/v1/api/records?validation=strict&returnData=false"
        st, r = self._http("PATCH", url, headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"},
                           json_body=[{"id": i["id"], "categoryId": i["categoryId"]} for i in items])
        if st in (401, 403):
            raise WalletSolaLettura(MSG_WALLET_LETTURA)
        if st != 200:
            d = _dettaglio_wallet(r)
            raise RuntimeError("Wallet: errore %s%s" % (st, (" - " + d) if d else ""))
        return r

    def labels(self) -> list[dict]:
        """Etichette (hashtag) di Wallet: [{id, name, color, archived}]. Sola lettura (permesso labels.read)."""
        out, offset = [], 0
        for _ in range(5):
            r = self._get("/v1/api/labels", {"limit": 200, "offset": offset})
            out.extend(r.get("labels", []))
            if r.get("nextOffset") is None:
                break
            offset = r["nextOffset"]
        return out

    def patch_records(self, items: list[dict]) -> dict:
        """Aggiorna categoria e/o etichette di movimenti. Ogni voce: {id, categoryId?, labelIds?}.
        labelIds e' una lista (sostituisce tutte) oppure {add:[...], remove:[...]} (max 50 id per lato).
        Max 20 movimenti per chiamata (limite Wallet), un id una volta sola, tutto o niente sullo schema.
        Se Wallet rifiuta singoli movimenti solleva un errore con il numero. SOLO su conferma dell'utente."""
        if not items or len(items) > 20:
            raise ValueError("da 1 a 20 movimenti per volta")
        corpo, visti = [], set()
        for i in items:
            rid = str(i.get("id") or "")
            if not rid or rid in visti:
                raise ValueError("movimento mancante o ripetuto")
            visti.add(rid)
            v = {"id": rid}
            if i.get("categoryId"):
                v["categoryId"] = str(i["categoryId"])
            if "labelIds" in i and i["labelIds"] is not None:
                li = i["labelIds"]
                if isinstance(li, dict):
                    li = {k: [str(x) for x in li.get(k) or []][:50] for k in ("add", "remove") if li.get(k)}
                    if not li:
                        li = None
                else:
                    li = [str(x) for x in li][:50]
                if li is not None:
                    v["labelIds"] = li
            if len(v) == 1:
                raise ValueError("niente da cambiare")
            corpo.append(v)
        url = self.BASE + "/v1/api/records?validation=strict&returnData=false"
        st, r = self._http("PATCH", url, headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"},
                           json_body=corpo)
        if st in (401, 403):
            raise WalletSolaLettura(MSG_WALLET_LETTURA)
        if st == 429:
            raise RuntimeError("Wallet: troppe richieste, riprovo piu' tardi")
        if st != 200:
            d = _dettaglio_wallet(r)
            raise RuntimeError("Wallet: errore %s%s" % (st, (" - " + d) if d else ""))
        falliti = [x for x in ((r or {}).get("results") or []) if isinstance(x, dict) and x.get("success") is False]
        if falliti:
            d = _dettaglio_wallet({"results": falliti})
            raise RuntimeError("Wallet: %d movimenti non aggiornati%s" % (len(falliti), (" - " + d) if d else ""))
        return r

    def create_records(self, items: list[dict]) -> dict:
        """Crea movimenti [{accountId, amount, recordDate, categoryId?, note?}] (max 20). Non si puo' su conti collegati
        alla banca. SOLO su conferma dell'utente."""
        if not items or len(items) > 20:
            raise ValueError("da 1 a 20 movimenti per volta")
        corpo = []
        for i in items:
            v = {"accountId": str(i["accountId"]), "amount": round(float(i["amount"]), 2), "recordDate": str(i["recordDate"])}
            if i.get("categoryId"):
                v["categoryId"] = str(i["categoryId"])
            if i.get("note"):
                v["note"] = str(i["note"])[:255]
            corpo.append(v)
        url = self.BASE + "/v1/api/records?validation=strict&returnData=true"
        st, r = self._http("POST", url, headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"},
                           json_body=corpo)
        if st in (401, 403):
            raise WalletSolaLettura(MSG_WALLET_LETTURA)
        if st == 429:
            raise RuntimeError("Wallet: troppe richieste, riprovo piu' tardi")
        if st not in (200, 201):
            d = _dettaglio_wallet(r)
            raise RuntimeError("Wallet: errore %s%s" % (st, (" - " + d) if d else ""))
        falliti = [x for x in ((r or {}).get("results") or []) if isinstance(x, dict) and x.get("success") is False]
        if falliti:
            d = _dettaglio_wallet({"results": falliti})
            raise RuntimeError("Wallet: %d movimenti non creati%s" % (len(falliti), (" - " + d) if d else ""))
        return r

    def set_labels(self, items: list[dict]) -> dict:
        """Etichette di movimenti [{id, add:[labelId], remove:[labelId]}] (max 20 per volta). SOLO su conferma."""
        return self.patch_records([{"id": i["id"], "labelIds": {"add": i.get("add") or [], "remove": i.get("remove") or []}}
                                   for i in items])

    def verifica_scrittura(self) -> str:
        """Controllo NON distruttivo del permesso di scrittura: PATCH su un movimento che non esiste.
        Ritorna 'ok' (il server arriva a valutare il movimento: lo scope c'e'), 'manca' (401/403),
        'incerto' (altra risposta o rete). Non modifica mai nulla: l'id e' inventato."""
        url = self.BASE + "/v1/api/records?validation=strict&returnData=false"
        try:
            st, _r = self._http("PATCH", url, headers={"Authorization": "Bearer " + self._token,
                                                       "Accept": "application/json"},
                                json_body=[{"id": "00000000-0000-4000-8000-00000000dead",
                                            "categoryId": "5c5c4e23-00c8-8000-8000-000000000000"}])
        except Exception:
            return "incerto"
        if st in (401, 403):
            return "manca"
        if st in (200, 400, 404, 409, 422):
            return "ok"
        return "incerto"

    def records(self, dal: str, al: str, max_pages: int = 8, **filtri) -> list[dict]:
        """Movimenti con recordDate in [dal, al) (YYYY-MM-DD)."""
        out, offset = [], 0
        self.troncato = False
        for _ in range(max_pages):
            params = {"limit": 200, "offset": offset, "recordDate": ["gte." + dal, "lt." + al]}
            params.update({k: v for k, v in filtri.items() if v})
            r = self._get("/v1/api/records", params)
            out.extend(r.get("records", []))
            if r.get("nextOffset") is None:
                break
            offset = r["nextOffset"]
        else:
            self.troncato = True  # tetto di pagine raggiunto con altri movimenti ancora da leggere
        return out


# ---------------------------------------------------------------- Splitwise: SOLA LETTURA
class SplitwiseClient:
    """API Splitwise con chiave personale (Bearer). Nessuna scrittura da qui."""
    BASE = "https://secure.splitwise.com/api/v3.0"

    def __init__(self, token: str, http=None):
        self._token = token
        self._http = http or _http_default

    def _get(self, path: str, params: dict | None = None) -> dict:
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        st, r = self._http("GET", self.BASE + path + q,
                           headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"})
        if st == 429:
            raise RuntimeError("Splitwise: troppe richieste, riprovo piu' tardi")
        if st != 200:
            raise RuntimeError("Splitwise: errore %s" % st)
        return r

    def friends(self) -> list[dict]:
        return self._get("/get_friends").get("friends", [])

    def expenses(self, limit: int = 20) -> list[dict]:
        return self._get("/get_expenses", {"limit": limit}).get("expenses", [])


class LLMRouter:
    strumenti_nativi = True     # generate() accetta `strumenti` (chiamata nativa alle funzioni)

    def __init__(self, providers, db, today=date.today, http_post=None, log=print, clock=time.time):
        self.providers = list(providers)
        self.db = db
        self._today = today
        self._post = http_post or _post_default
        self._log = log
        self._clock = clock
        # Interruttore per provider (solo in memoria: dopo un riavvio si riprova). Nessuna chiamata mentre e' acceso.
        self.chiave_app = None  # facoltativa: funzione(nome) -> chiave incollata dall'app; se c'e' vale al posto di quella dei file
        self._ultima_chiave = {}
        self.conta = None      # facoltativa: funzione(nome, token_in, token_out, ok): contatore unico dei consumi (provider_ai)
        self.scegli = None     # facoltativa: funzione(lista) -> lista: la scelta dei modelli fatta in un solo posto (app)
        self.misura = None     # facoltativa: funzione(voce, ms, ok) che registra i tempi di ogni chiamata (metriche.py)
        self._pausa = {}       # nome -> istante (clock) fino al quale non lo chiamo
        self._esaurito = {}    # nome -> giorno (isoformat) in cui ha risposto 429: fino a mezzanotte
        try:
            par = inspect.signature(self._post).parameters
            self._post_timeout = "timeout" in par or any(x.kind == x.VAR_KEYWORD for x in par.values())
        except (TypeError, ValueError):
            self._post_timeout = False

    def _con_chiave_app(self, p):
        """La chiave cambiata dall'app vale subito, senza riavvio: con una chiave nuova tolgo anche pausa e quota esaurita."""
        nome = p["name"]
        try:
            k = self.chiave_app(nome) if self.chiave_app else None
        except Exception as e:
            self._log(f"[llm] {nome}: chiave dell'app non leggibile ({type(e).__name__})")
            k = None
        if self._ultima_chiave.get(nome) != k:
            self._ultima_chiave[nome] = k
            self._pausa.pop(nome, None)
            self._esaurito.pop(nome, None)
        return dict(p, api_key=k) if k else p

    def _disponibile(self, nome, giorno):
        if self._esaurito.get(nome) == giorno:
            return False
        fine = self._pausa.get(nome)
        if fine is not None:
            if self._clock() < fine:
                return False
            del self._pausa[nome]
        return True

    def _metti_in_pausa(self, nome, secondi):
        self._pausa[nome] = self._clock() + max(1, secondi)

    def _segna_tempo(self, nome, t0, ok):
        f = self.misura
        if f is None:
            return
        try:
            f('llm:' + nome, (time.monotonic() - t0) * 1000, ok)
        except Exception:
            pass

    def _segna_consumo(self, nome, entrata, uscita, r, ok):
        if self.conta is None:
            return
        try:
            u = (r or {}).get("usageMetadata") or (r or {}).get("usage") or {}
            ti = u.get("promptTokenCount") or u.get("prompt_tokens") or int(len(entrata) / 3.5)
            to = u.get("candidatesTokenCount") or u.get("completion_tokens") or int(len(uscita) / 3.5)
            self.conta(nome, int(ti), int(to), ok)
        except Exception as e:      # un contatore non deve mai fermare la risposta
            self._log(f"[llm] {nome}: consumo non registrato ({type(e).__name__})")

    def _scarta_conteggio(self, giorno, nome):
        """Una risposta bloccata o vuota non e' lavoro consumato: se il database sa farlo, restituisco la richiesta."""
        dec = getattr(self.db, "llm_dec", None)
        if dec:
            try:
                dec(giorno, nome)
            except Exception:
                pass

    def _di_turno(self):
        if self.scegli is None:
            return self.providers
        try:
            return self.scegli(list(self.providers))
        except Exception as e:      # nel dubbio valgono quelli di sempre
            self._log(f"[llm] scelta dei modelli non riuscita ({type(e).__name__})")
            return self.providers

    def generate(self, system: str, prompt: str, want_json: bool = False,
                 purpose: str = "analisi", strumenti=None):
        """Con `strumenti` (dichiarazioni con name, description, parameters) il modello deve chiamarne una e il testo
        restituito e' il JSON {"azione": nome, ...argomenti} (chat_nativo.azione)."""
        giorno = self._today().isoformat()
        frazione = _QUOTE_SCOPO.get(purpose, 0.6)
        for p in self._di_turno():
            p = self._con_chiave_app(p)
            nome = p["name"]
            if not p.get("api_key"):
                continue        # configurato ma senza chiave (ne' nei file ne' dall'app)
            consentite = int(p.get("daily_limit", 0) * frazione)
            if self.db.llm_count(giorno, nome) >= consentite:
                continue
            if not self._disponibile(nome, giorno):
                continue
            try:
                url, hdr, body = self._richiesta(p, system, prompt, want_json, _MAX_TOKEN_SCOPO.get(purpose, _MAX_TOKEN_DEFAULT), strumenti)
            except Exception as e:
                self._log(f"[llm] {nome}: configurazione non valida ({type(e).__name__})")
                continue
            # La richiesta sta per partire: da qui conta nella quota
            self.db.llm_inc(giorno, nome)
            t_post = time.monotonic()
            try:
                if self._post_timeout:
                    stato, r = self._post(url, hdr, body, timeout=_TIMEOUT_SCOPO.get(purpose, _TIMEOUT_DEFAULT))
                else:
                    stato, r = self._post(url, hdr, body)
            except Exception as e:
                self._segna_tempo(nome, t_post, False)
                self._log(f"[llm] {nome}: errore di rete ({type(e).__name__}), in pausa {_PAUSA_PROVIDER // 60} minuti")
                self._metti_in_pausa(nome, _PAUSA_PROVIDER)
                continue
            self._segna_tempo(nome, t_post, stato == 200)
            if stato == 400 and want_json and not strumenti and p.get("kind") == "openai":
                ricuperato = _ricupera_chiamata(r, purpose)
                if ricuperato:
                    self._segna_consumo(nome, system + prompt, ricuperato, r, True)
                    self._log(f"[llm] {nome}: http 400 (tool_use_failed), risposta recuperata")
                    return ricuperato
            if stato != 200:
                self._segna_consumo(nome, system + prompt, "", None, False)
            if stato != 200:
                attesa = r.get("_retry_after") if isinstance(r, dict) else None
                attesa = attesa if isinstance(attesa, (int, float)) and attesa > 0 else None
                if stato == 429 and (attesa is None or attesa > _RETRY_AFTER_BREVE):
                    self._esaurito[nome] = giorno
                    self._log(f"[llm] {nome}: http 429, lo salto fino a domani")
                elif stato == 429 or stato >= 500:
                    self._metti_in_pausa(nome, attesa or _PAUSA_PROVIDER)
                    self._log(f"[llm] {nome}: http {stato}, in pausa")
                else:
                    err = r.get("error") if isinstance(r, dict) else None      # solo il codice: il testo puo' citare la richiesta
                    codice = (err.get("code") or err.get("type") or err.get("status")) if isinstance(err, dict) else None
                    self._log(f"[llm] {nome}: http {stato}" + (f" ({str(codice)[:40]})" if codice else ""))
                continue
            try:
                testo = self._estrai_chiamata(p, r) if strumenti else self._estrai(p, r)
            except Exception:
                self._log(f"[llm] {nome}: risposta inattesa")
                self._scarta_conteggio(giorno, nome)
                continue
            testo = _togli_fence(testo or "")
            self._segna_consumo(nome, system + prompt, testo, r, bool(testo))
            if not testo:
                self._scarta_conteggio(giorno, nome)
                continue
            if want_json:
                try:
                    json.loads(testo)
                except ValueError:
                    self._log(f"[llm] {nome}: JSON non valido")
                    continue
            return testo
        return None

    @staticmethod
    def _richiesta(p, system, prompt, want_json, max_token=None, strumenti=None):
        if p["kind"] == "gemini":
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{p['model']}:generateContent")
            hdr = {"Content-Type": "application/json", "x-goog-api-key": p["api_key"]}
            cfg = {"temperature": 0.3}
            if max_token:
                cfg["maxOutputTokens"] = int(max_token)
            if want_json and not strumenti:     # Gemini non accetta insieme funzioni e risposta JSON
                cfg["responseMimeType"] = "application/json"
            body = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": cfg,
            }
            if strumenti:
                body["tools"] = [{"functionDeclarations": list(strumenti)}]
                body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
            return url, hdr, body
        if p["kind"] == "openai":
            url = p["base_url"].rstrip("/") + "/chat/completions"
            hdr = {"Content-Type": "application/json",
                   "Authorization": "Bearer " + p["api_key"]}
            body = {
                "model": p["model"],
                "temperature": 0.3,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}],
            }
            if max_token:
                # i modelli che ragionano (gpt-oss) contano anche i token di ragionamento nel limite: lascio margine
                body["max_tokens"] = int(max_token) + (1500 if "gpt-oss" in str(p.get("model", "")) else 0)
            if strumenti:
                body["tools"] = [{"type": "function", "function": s} for s in strumenti]
                body["tool_choice"] = "required"
            elif want_json:
                body["response_format"] = {"type": "json_object"}
            return url, hdr, body
        raise ValueError("kind sconosciuto")

    @staticmethod
    def _estrai(p, r):
        if p["kind"] == "gemini":
            return r["candidates"][0]["content"]["parts"][0]["text"]
        return r["choices"][0]["message"]["content"]

    @staticmethod
    def _estrai_chiamata(p, r):
        """La prima funzione chiamata, come JSON del protocollo. Se il modello ha scritto testo, ritorno quello:
        lo accetta il controllo JSON di generate()."""
        if p["kind"] == "gemini":
            parti = r["candidates"][0]["content"]["parts"]
            for parte in parti:
                c = parte.get("functionCall")
                if c:
                    return json.dumps(chat_nativo.azione(c["name"], c.get("args")), ensure_ascii=False)
            return "".join(x.get("text", "") for x in parti)
        m = r["choices"][0]["message"]
        for c in m.get("tool_calls") or []:
            f = c["function"]
            return json.dumps(chat_nativo.azione(f["name"], json.loads(f.get("arguments") or "{}")), ensure_ascii=False)
        return m.get("content")

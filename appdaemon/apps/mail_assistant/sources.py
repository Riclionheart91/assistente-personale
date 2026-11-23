"""Fonti dati dell'assistente posta: IMAP Gmail, SMTP, Microsoft Graph e router IA.

Solo libreria standard. Nessun segreto nel codice: le credenziali arrivano dal chiamante.
Tutti i trasporti di rete sono iniettabili, così i test non toccano la rete.
"""
from __future__ import annotations

import html as html_mod
import imaplib
import json
import os
import re
import smtplib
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
            uids = [u for u in uids if u > last_uid][-limit:]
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
        }
        fd = os.open(self.token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dati, f)
        os.chmod(self.token_path, 0o600)

    def has_token(self) -> bool:
        t = self._carica()
        return bool(t and t.get("refresh_token"))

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
    def inbox_since(self, since_iso: str, top: int = 50, folder: str = "inbox") -> list[dict]:
        """Legge da una cartella (nome noto: inbox, sentitems, archive... oppure id)."""
        params = {
            "$filter": f"receivedDateTime ge {_utc_z(since_iso)}",
            "$orderby": "receivedDateTime asc",
            "$top": str(top),
            "$select": ("id,internetMessageId,subject,from,replyTo,toRecipients,"
                        "receivedDateTime,body,internetMessageHeaders,hasAttachments"),
            "$expand": "attachments($select=name)",
        }
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        st, r = self._graph("GET", f"/me/mailFolders/{urllib.parse.quote(folder, safe='')}/messages?{q}",
                            extra={"Prefer": 'outlook.body-content-type="text"'})
        if st != 200:
            raise RuntimeError(f"lettura posta Graph fallita: {r.get('error', st)}")
        return [self._mail_da_graph(m) for m in r.get("value", [])]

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
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}/attachments?$top={MAX_ALLEGATI * 2}"
                                   "&$select=name,contentType,size,isInline,contentBytes")
        if st != 200:
            raise RuntimeError(f"lettura allegati fallita: {r.get('error', st)}")
        out = []
        for a in r.get("value", []):
            if a.get("isInline") or len(out) >= MAX_ALLEGATI:
                continue
            nome = a.get("name", "") or "(senza nome)"
            if int(a.get("size") or 0) > MAX_ALLEGATO_BYTES or not a.get("contentBytes"):
                out.append({"nome": nome, "testo": None, "motivo": "troppo grande o non scaricabile"})
                continue
            import base64
            testo = estrai_testo(nome, a.get("contentType", ""), base64.b64decode(a["contentBytes"]))
            out.append({"nome": nome, "testo": testo,
                        "motivo": "" if testo else "testo non leggibile (scansione o formato non gestito)"})
        return out

    def send_new(self, to: str, subject: str, body: str) -> None:
        """Invia una mail nuova (SOLO dopo la conferma dell'utente). Resta in Posta inviata."""
        if not re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}", to or ""):
            raise ValueError("indirizzo non valido")
        st, r = self._graph("POST", "/me/sendMail", json_body={
            "message": {"subject": (subject or "")[:200], "body": {"contentType": "Text", "content": body},
                        "toRecipients": [{"emailAddress": {"address": to}}]},
            "saveToSentItems": True})
        if st not in (200, 202):
            raise RuntimeError(f"invio Graph fallito: {r.get('error', st)}")

    def allegati_dati(self, graph_id: str) -> list[dict]:
        """[{nome, dati}] degli allegati (non incorporati, max 4 file, max 8 MB l'uno) per archiviarne una copia."""
        import base64
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("GET", f"/me/messages/{gid}/attachments?$top={MAX_ALLEGATI * 2}"
                                   "&$select=name,size,isInline,contentBytes")
        if st != 200:
            raise RuntimeError(f"lettura allegati fallita: {r.get('error', st)}")
        out = []
        for a in r.get("value", []):
            if a.get("isInline") or len(out) >= MAX_ALLEGATI or not a.get("contentBytes"):
                continue
            if int(a.get("size") or 0) > 8_000_000:
                continue
            out.append({"nome": a.get("name", "") or "allegato", "dati": base64.b64decode(a["contentBytes"])})
        return out

    def reply(self, graph_id: str, comment: str) -> None:
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("POST", f"/me/messages/{gid}/reply",
                            json_body={"comment": comment})
        if st not in (200, 201, 202):
            raise RuntimeError(f"risposta Graph fallita: {r.get('error', st)}")

    # --- cartelle: spostare/cestinare SOLO su richiesta esplicita ---------
    def list_folders(self) -> list[dict]:
        st, r = self._graph("GET", "/me/mailFolders?$top=100&$select=id,displayName,parentFolderId")
        if st != 200:
            raise RuntimeError(f"elenco cartelle fallito: {r.get('error', st)}")
        return [{"id": f.get("id"), "nome": f.get("displayName", ""),
                 "padre": f.get("parentFolderId")} for f in r.get("value", [])]

    def list_folders_tree(self, max_folders: int = 400) -> list[dict]:
        """Tutte le cartelle, sottocartelle comprese (nome = percorso completo)."""
        out: list[dict] = []

        def visita(url: str, prefisso: str, livello: int) -> None:
            while url and len(out) < max_folders:
                st, r = self._graph("GET", url)
                if st != 200:
                    raise RuntimeError(f"elenco cartelle fallito: {r.get('error', st)}")
                for f in r.get("value", []):
                    nome = prefisso + (f.get("displayName", "") or "")
                    out.append({"id": f.get("id"), "nome": nome, "livello": livello})
                    if f.get("childFolderCount", 0) and livello < 6:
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

    def move_message(self, graph_id: str, folder_id: str) -> None:
        gid = urllib.parse.quote(graph_id, safe="")
        st, r = self._graph("POST", f"/me/messages/{gid}/move",
                            json_body={"destinationId": folder_id})
        if st not in (200, 201):
            raise RuntimeError(f"spostamento fallito: {r.get('error', st)}")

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

    def trash_message(self, graph_id: str) -> None:
        """Sposta in Posta eliminata (recuperabile). Mai cancellazione definitiva."""
        self.move_message(graph_id, "deleteditems")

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

def _post_default(url, headers, body):
    """POST JSON di default. Ritorna (status, dict)."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers=dict(headers), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        return status, json.loads(raw.decode("utf-8"))
    except ValueError:
        return status, {}


_QUOTE_SCOPO = {"analisi": 0.6, "bozza": 0.9, "chat": 1.0}


def _togli_fence(testo: str) -> str:
    t = testo.strip()
    m = re.match(r"^```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?```\s*$", t, re.S)
    return m.group(1).strip() if m else t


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
            out.append(z.read(n).decode("utf-8", "replace"))
    return out


def _xml_testo(xml, fine_riga):
    xml = re.sub(fine_riga, "\n", xml)
    return html_mod.unescape(re.sub(r"<[^>]+>", " ", xml))


def _pdf_testo_semplice(dati: bytes) -> str | None:
    """Estrazione minima senza librerie: solo PDF con testo normale (non scansioni, non font speciali)."""
    import zlib
    pezzi = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", dati, re.S):
        raw = m.group(1)
        try:
            raw = zlib.decompress(raw)
        except Exception:
            pass
        if b"BT" not in raw:
            continue
        for bt in re.findall(rb"BT(.*?)ET", raw, re.S):
            riga = []
            for t in re.finditer(rb"\((?:\\.|[^\\)])*\)|\[(?:.|\n)*?\]\s*TJ|T\*|Td|TD|'", bt):
                tok = t.group(0)
                if tok in (b"T*", b"Td", b"TD", b"'"):
                    riga.append("\n")
                    continue
                for sm in re.finditer(rb"\(((?:\\.|[^\\)])*)\)", tok):
                    v = sm.group(1)
                    v = re.sub(rb"\\([nrtbf()\\])", lambda x: {b"n": b"\n", b"r": b"", b"t": b" ", b"b": b"", b"f": b""}.get(x.group(1), x.group(1)), v)
                    riga.append(v.decode("latin-1"))
            pezzi.append("".join(riga))
    t = re.sub(r"[ \t]+", " ", "\n".join(pezzi))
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
class WalletClient:
    """API REST di Wallet con token a sola lettura. Nessuna scrittura da qui."""
    BASE = "https://rest.budgetbakers.com/wallet"

    def __init__(self, token: str, http=None):
        self._token = token
        self._http = http or _http_default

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
            raise RuntimeError("il token Wallet e' solo in lettura")
        if st != 200:
            raise RuntimeError("Wallet: errore %s" % st)
        return r

    def records(self, dal: str, al: str, max_pages: int = 8, **filtri) -> list[dict]:
        """Movimenti con recordDate in [dal, al) (YYYY-MM-DD)."""
        out, offset = [], 0
        for _ in range(max_pages):
            params = {"limit": 200, "offset": offset, "recordDate": ["gte." + dal, "lt." + al]}
            params.update({k: v for k, v in filtri.items() if v})
            r = self._get("/v1/api/records", params)
            out.extend(r.get("records", []))
            if r.get("nextOffset") is None:
                break
            offset = r["nextOffset"]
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
    def __init__(self, providers, db, today=date.today, http_post=None, log=print):
        self.providers = list(providers)
        self.db = db
        self._today = today
        self._post = http_post or _post_default
        self._log = log

    def generate(self, system: str, prompt: str, want_json: bool = False,
                 purpose: str = "analisi"):
        giorno = self._today().isoformat()
        frazione = _QUOTE_SCOPO.get(purpose, 0.6)
        for p in self.providers:
            nome = p["name"]
            consentite = int(p.get("daily_limit", 0) * frazione)
            if self.db.llm_count(giorno, nome) >= consentite:
                continue
            try:
                url, hdr, body = self._richiesta(p, system, prompt, want_json)
            except Exception as e:
                self._log(f"[llm] {nome}: configurazione non valida ({type(e).__name__})")
                continue
            # La richiesta sta per partire: da qui conta nella quota
            self.db.llm_inc(giorno, nome)
            try:
                stato, r = self._post(url, hdr, body)
            except Exception as e:
                self._log(f"[llm] {nome}: errore di rete ({type(e).__name__})")
                continue
            if stato != 200:
                self._log(f"[llm] {nome}: http {stato}")
                continue
            try:
                testo = self._estrai(p, r)
            except Exception:
                self._log(f"[llm] {nome}: risposta inattesa")
                continue
            testo = _togli_fence(testo or "")
            if not testo:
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
    def _richiesta(p, system, prompt, want_json):
        if p["kind"] == "gemini":
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{p['model']}:generateContent")
            hdr = {"Content-Type": "application/json", "x-goog-api-key": p["api_key"]}
            cfg = {"temperature": 0.3}
            if want_json:
                cfg["responseMimeType"] = "application/json"
            body = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": cfg,
            }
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
            if want_json:
                body["response_format"] = {"type": "json_object"}
            return url, hdr, body
        raise ValueError("kind sconosciuto")

    @staticmethod
    def _estrai(p, r):
        if p["kind"] == "gemini":
            return r["candidates"][0]["content"]["parts"][0]["text"]
        return r["choices"][0]["message"]["content"]

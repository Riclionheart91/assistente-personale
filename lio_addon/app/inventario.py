"""Client di SOLA LETTURA per l'add-on 'Inventario Casa' (rete interna di Home Assistant).

Endpoint noti (gia' usati da HA con rest_command):
  GET /voce/manca?t=<token>            -> cosa manca in casa / lista della spesa
  GET /voce/cerca?t=<token>&q=<prod>   -> dove sta un prodotto / quanto ne ho
Risposta: JSON con 'testo' e, se presenti, liste strutturate (formato da verificare, vedi docs/INVENTARIO.md).
Il token non finisce mai nei messaggi d'errore ne' nei log.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

URL_DEFAULT = "http://ddecf2a3-inventario-casa:8099"
TIMEOUT = 4

MSG_NON_RAGGIUNGIBILE = "L'inventario non risponde adesso."
MSG_TOKEN = "L'inventario ha rifiutato il token: controllalo in secrets.yaml."


class InventarioErrore(Exception):
    """Errore gia' in italiano, sicuro da mostrare all'utente."""


def _http_default(url, timeout=TIMEOUT):
    """Ritorna (status, dict). Solleva OSError se la rete non risponde."""
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, raw = r.status, r.read(200_000)
    except urllib.error.HTTPError as e:
        status, raw = e.code, b""
    try:
        return status, (json.loads(raw.decode("utf-8")) if raw else {})
    except ValueError:
        return status, {}


# chiavi in cui un'API ragionevole potrebbe mettere le liste strutturate
_CHIAVI_LISTA = ("articoli", "voci", "items", "lista", "prodotti", "manca", "risultati", "trovati")
_CHIAVI_NOME = ("nome", "name", "prodotto", "articolo", "descrizione", "titolo")
_CHIAVI_QTA = ("quantita", "quantità", "qta", "qty", "quantity", "mancano", "da_comprare")
_CHIAVI_DOVE = ("dove", "posizione", "luogo", "ubicazione", "location", "stanza", "scaffale")
_NIENTE = re.compile(r"\b(non manca|niente|nulla|nessun\w*|tutto (ok|a posto)|e' tutto|è tutto)\b", re.I)


def _pulisci(s, n=80):
    return re.sub(r"\s+", " ", str(s)).strip(" -*•\t")[:n]


def _voce(x):
    """Un elemento qualsiasi -> {'nome','quantita','dove'} oppure None."""
    if isinstance(x, str):
        n = _pulisci(x)
        return {"nome": n, "quantita": "", "dove": ""} if n else None
    if isinstance(x, dict):
        nome = next((x[k] for k in _CHIAVI_NOME if isinstance(x.get(k), (str, int, float)) and str(x[k]).strip()), "")
        if not nome:
            return None
        q = next((x[k] for k in _CHIAVI_QTA if isinstance(x.get(k), (str, int, float)) and not isinstance(x.get(k), bool)), "")
        d = next((x[k] for k in _CHIAVI_DOVE if isinstance(x.get(k), (str, int, float)) and str(x[k]).strip()), "")
        return {"nome": _pulisci(nome), "quantita": _pulisci(q, 30), "dove": _pulisci(d)}
    return None


def voci_da_risposta(r):
    """Estrae le voci strutturate se ci sono; altrimenti prova, con prudenza, dal testo («Mancano: a, b, c»)."""
    if isinstance(r, list):
        r = {"voci": r}
    if not isinstance(r, dict):
        return [], False
    for k in _CHIAVI_LISTA:
        v = r.get(k)
        if isinstance(v, list):
            out = [e for e in (_voce(x) for x in v[:200]) if e]
            return out, True
    testo = str(r.get("testo") or "")
    if not testo.strip() or _NIENTE.search(testo.split(":")[0]):
        return [], bool(testo.strip())
    manca, _finendo, ok = sezioni_da_testo(testo)
    return (manca, False) if ok else ([], False)


_FINENDO = re.compile(r"finend|esaur|quasi", re.I)


def sezioni_da_testo(testo):
    """Il testo parlato ha frasi tipo «Mancano: a, b. Stanno finendo: c, d»: ogni frase e' una sezione.
    Ritorna (mancano, in_esaurimento, ok); ok=False se qualcosa non torna (meglio nessuna voce che voci sbagliate)."""
    manca, finendo, ok = [], [], True
    frasi = [f.strip() for f in re.split(r"(?<=[.!?])\s+|\n+", str(testo or "")) if f.strip()]
    for f in frasi:
        etichetta, sep, corpo = f.partition(":")
        if not sep:
            corpo, etichetta = f, ""
        if len(etichetta.split()) > 5:   # non e' un'etichetta di lista: e' una frase, meglio non indovinare
            ok = False
            continue
        pezzi = [p for p in re.split(r"[;,]|\s+e\s+", corpo) if p.strip()]
        voci = [e for e in (_voce(p.strip().rstrip(". ")) for p in pezzi) if e and len(e["nome"].split()) <= 5]
        if len(voci) != len(pezzi):
            ok = False
            continue
        (finendo if _FINENDO.search(etichetta) else manca).extend(voci)
    return manca[:200], finendo[:200], ok and bool(manca or finendo)


class InventarioClient:
    """Solo lettura. http(url) -> (status, dict) e' iniettabile nei test."""

    def __init__(self, url, token, http=None, timeout=TIMEOUT):
        self._base = (url or URL_DEFAULT).rstrip("/")
        self._token = token
        self._http = http or (lambda u: _http_default(u, timeout))

    def _get(self, path, params=None):
        q = urllib.parse.urlencode(dict(params or {}, t=self._token), quote_via=urllib.parse.quote)
        try:
            st, r = self._http("%s%s?%s" % (self._base, path, q))
        except Exception:  # rete, timeout, DNS: mai il testo dell'errore (contiene l'URL col token)
            raise InventarioErrore(MSG_NON_RAGGIUNGIBILE) from None
        if st in (401, 403):
            raise InventarioErrore(MSG_TOKEN)
        if st == 404:
            raise InventarioErrore("L'inventario non conosce questa richiesta (versione diversa dell'add-on?).")
        if st != 200:
            raise InventarioErrore(MSG_NON_RAGGIUNGIBILE)
        if not isinstance(r, (dict, list)):
            raise InventarioErrore("L'inventario ha risposto in un formato che non capisco.")
        return r

    @staticmethod
    def _esito(r):
        d = r if isinstance(r, dict) else {"voci": r}
        voci, strutturato = voci_da_risposta(d)
        return {"testo": _pulisci(d.get("testo") or "", 1500) if "\n" not in str(d.get("testo") or "") else
                "\n".join(_pulisci(x, 200) for x in str(d["testo"]).split("\n") if x.strip())[:1500],
                "voci": voci, "strutturato": strutturato,
                "finendo": [] if strutturato else sezioni_da_testo(d.get("testo"))[1]}

    def manca(self):
        return self._esito(self._get("/voce/manca"))

    def cerca(self, q):
        q = str(q or "").strip()[:80]
        if len(q) < 2:
            raise InventarioErrore("Dimmi quale prodotto cerchi.")
        return self._esito(self._get("/voce/cerca", {"q": q}))

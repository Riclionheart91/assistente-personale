"""Livello provider AI e accesso a Internet di Lio.

- Registro di provider (Anthropic/Claude, OpenAI e compatibili come Mistral, Google Gemini, modello locale Ollama) con
  routing per compito (web, sintesi, analisi, classificazione), fallback, timeout, un nuovo tentativo, tetti di token
  al mese e per lavoro, contatore dei consumi, interruttore per provider e per categoria di dato.
- Le chiavi stanno SOLO in apps.yaml/secrets.yaml (argomenti dell'app) o nel file riservato dell'istanza (permessi 600).
  Non si scrivono mai nei log, nelle risposte o nell'interfaccia: fuori da qui esce solo "collegato / non collegato".
- OGNI testo che esce passa da anonimizza.py (fail-closed). I dati di classi sensibili vanno solo a modelli locali.
- Ricerca web: la domanda e' gia' anonimizzata; fetch solo di pagine pubbliche http(s) con blocco SSRF (reti private,
  localhost, metadata cloud), limiti di dimensione e tempo, robots.txt rispettato, nessun cookie e nessuna credenziale.
Modulo senza dipendenze da AppDaemon: rete, orologio e archivio sono iniettati (e nei test finti)."""
import html
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime

import anonimizza as AN

COMPITI = ('web', 'sintesi', 'analisi', 'classificazione')
# categorie di dato che possono finire (anonimizzate) in una richiesta esterna
CATEGORIE_DATI = ('posta', 'pratiche', 'documenti', 'archivio', 'cloud', 'soldi', 'casa', 'agenda', 'inventario', 'web')
KV_CONFIG, KV_CONSUMI, KV_USCITE = 'agente_config', 'agente_consumi', 'agente_uscite'
MAX_USCITE = 200
TIMEOUT = {'web': 30, 'sintesi': 60, 'analisi': 30, 'classificazione': 20}
MAX_TOKEN_USCITA = {'web': 700, 'sintesi': 900, 'analisi': 500, 'classificazione': 200}
BUDGET_MESE_DEFAULT, BUDGET_JOB_DEFAULT = 300000, 40000     # token (ingresso + uscita)

# ordine di preferenza per compito (qualita' prima dove serve, economico/locale dove basta)
ORDINE = {
    'web': ('anthropic', 'openai', 'gemini', 'groq', 'mistral', 'ollama'),
    'sintesi': ('anthropic', 'openai', 'gemini', 'groq', 'mistral', 'ollama'),
    'analisi': ('gemini', 'groq', 'mistral', 'openai', 'anthropic', 'ollama'),
    'classificazione': ('ollama', 'gemini', 'groq', 'mistral', 'openai', 'anthropic'),
}
# catalogo: cosa si puo' collegare incollando una chiave (modello e indirizzo modificabili in apps.yaml)
CATALOGO = {
    'anthropic': {'nome': 'Anthropic (Claude)', 'kind': 'anthropic', 'modello': 'claude-sonnet-5-5', 'base_url': 'https://api.anthropic.com',
                  'locale': False, 'qualita': 5, 'costo': 'a consumo, il piu\' alto; ottimo italiano e ragionamento'},
    'openai': {'nome': 'OpenAI', 'kind': 'openai', 'modello': 'gpt-4.1-mini', 'base_url': 'https://api.openai.com/v1',
               'locale': False, 'qualita': 4, 'costo': 'a consumo, medio'},
    'gemini': {'nome': 'Google Gemini', 'kind': 'gemini', 'modello': 'gemini-2.5-flash', 'base_url': 'https://generativelanguage.googleapis.com',
               'locale': False, 'qualita': 4, 'costo': 'gratis con limiti, poi a consumo basso'},
    'groq': {'nome': 'Groq', 'kind': 'openai', 'modello': 'openai/gpt-oss-120b', 'base_url': 'https://api.groq.com/openai/v1',
             'locale': False, 'qualita': 3, 'costo': 'gratis con limiti; riserva della chat'},
    'mistral': {'nome': 'Mistral (UE)', 'kind': 'openai', 'modello': 'mistral-small-latest', 'base_url': 'https://api.mistral.ai/v1',
                'locale': False, 'qualita': 3, 'costo': 'a consumo basso; server in Europa'},
    'ollama': {'nome': 'Modello locale (Ollama)', 'kind': 'openai', 'modello': 'llama3.1:8b', 'base_url': 'http://localhost:11434/v1',
               'locale': True, 'qualita': 2, 'costo': 'nessun costo, i dati non escono; serve un PC/server potente (sulla Pi e\' lento)'},
}
CATALOGO_WEB = {
    'searxng': {'nome': 'SearXNG (tuo server)', 'costo': 'gratis se lo ospiti tu; massima privacy'},
    'duckduckgo': {'nome': 'DuckDuckGo (risposte rapide)', 'costo': 'senza chiave, ma solo risposte istantanee: poche'},
}
_NOME_OK = re.compile(r'^[a-z0-9_]{2,24}$')


def indirizzo_searxng(v):
    """L'indirizzo del proprio SearXNG (anche di casa): solo http/https con un nome, senza credenziali, domanda o ancora. '' se non va."""
    s = str(v or '').strip().rstrip('/')
    if not s or len(s) > 200 or any(ch.isspace() for ch in s):
        return ''
    try:
        p = urllib.parse.urlsplit(s)
        p.port  # noqa: B018  alza se la porta non e' un numero
    except ValueError:
        return ''
    if p.scheme not in ('http', 'https') or not p.hostname or '@' in p.netloc or p.query or p.fragment:
        return ''
    return s


class ErroreProvider(Exception):
    pass


def _http_post(url, headers, body, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={'User-Agent': 'LioAssistant/1.0', **headers}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            st, raw = r.status, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        st, raw = e.code, e.read(200_000)
    try:
        out = json.loads(raw.decode('utf-8'))
    except ValueError:
        out = {}
    return st, out if isinstance(out, dict) else {}


def _http_get_json(url, headers, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': 'LioAssistant/1.0', **headers}, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            st, raw = r.status, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        st, raw = e.code, e.read(200_000)
    try:
        out = json.loads(raw.decode('utf-8'))
    except ValueError:
        out = {}
    return st, out if isinstance(out, dict) else {}


# ------------------------------------------------------------------------------------------------ chiavi
class Chiavi:
    """Chiavi incollate dall'app: file riservato (permessi 600) nella cartella dati DELL'ISTANZA. Mai restituite a nessuno:
    si puo' solo sapere se c'e' (`ha`). Valgono al posto di quelle di apps.yaml/secrets.yaml (cosi' si cambiano senza toccare i file);
    «Scollega» torna a quelle dei file."""

    def __init__(self, percorso):
        self.percorso = percorso

    def _leggi(self):
        try:
            with open(self.percorso) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def ha(self, nome):
        return bool(self._leggi().get(nome))

    def dai(self, nome):
        v = self._leggi().get(nome)
        return v if isinstance(v, str) and v else None

    def metti(self, nome, chiave):
        if not _NOME_OK.match(str(nome)):
            raise ErroreProvider('nome non valido')
        chiave = str(chiave or '').strip()
        if not 8 <= len(chiave) <= 400 or re.search(r'\s', chiave):
            raise ErroreProvider('chiave non valida')
        d = self._leggi()
        d[nome] = chiave
        self._scrivi(d)

    def togli(self, nome):
        d = self._leggi()
        if nome in d:
            del d[nome]
            self._scrivi(d)

    def _scrivi(self, d):
        tmp = self.percorso + '.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(d, f)
        os.replace(tmp, self.percorso)
        try:
            os.chmod(self.percorso, 0o600)
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ configurazione e consumi
def _json(v, d):
    try:
        x = json.loads(v or 'null')
    except (ValueError, TypeError):
        return d
    return x if isinstance(x, type(d)) else d


class Impostazioni:
    """Interruttori e tetti, in kv dell'istanza (mai chiavi)."""
    DEFAULT = {'attivi': {}, 'categorie': {c: True for c in CATEGORIE_DATI}, 'privacy': AN.RIGOROSO, 'web': False, 'web_fetch': False,
               'web_provider': '', 'searxng_url': '', 'budget_mese': BUDGET_MESE_DEFAULT, 'budget_job': BUDGET_JOB_DEFAULT, 'ereditati': False}

    def __init__(self, kv_get, kv_set):
        self._get, self._set = kv_get, kv_set

    def leggi(self):
        c = dict(self.DEFAULT)
        d = _json(self._get(KV_CONFIG), {})
        c['attivi'] = {k: bool(v) for k, v in (d.get('attivi') or {}).items() if _NOME_OK.match(str(k))}
        c['categorie'] = {k: bool((d.get('categorie') or {}).get(k, True)) for k in CATEGORIE_DATI}
        c['privacy'] = d.get('privacy') if d.get('privacy') in AN.LIVELLI else AN.RIGOROSO
        for k in ('web', 'web_fetch', 'ereditati'):
            c[k] = bool(d.get(k, False))
        c['web_provider'] = d.get('web_provider') if d.get('web_provider') in CATALOGO_WEB else ''
        c['searxng_url'] = indirizzo_searxng(d.get('searxng_url'))
        for k, mx in (('budget_mese', 20_000_000), ('budget_job', 2_000_000)):
            try:
                v = int(d.get(k, self.DEFAULT[k]))
            except (TypeError, ValueError):
                v = self.DEFAULT[k]
            c[k] = max(0, min(v, mx))
        return c

    def salva(self, c):
        self._set(KV_CONFIG, json.dumps(c, ensure_ascii=False))


class Consumi:
    """Token e chiamate per provider e per mese (stima da lunghezza se il provider non li dice). Nessun contenuto."""

    def __init__(self, kv_get, kv_set, adesso=datetime.now):
        self._get, self._set, self._adesso = kv_get, kv_set, adesso

    def _mese(self):
        return self._adesso().strftime('%Y-%m')

    def leggi(self):
        d = _json(self._get(KV_CONSUMI), {})
        if d.get('mese') != self._mese():
            return {'mese': self._mese(), 'provider': {}}
        if not isinstance(d.get('provider'), dict):
            d['provider'] = {}
        return d

    def totale_token(self):
        # la chat sta nello stesso contatore ma non consuma il tetto dei lavori
        return sum(int(v.get('tok', 0)) - int(v.get('chat', 0)) for v in self.leggi()['provider'].values() if isinstance(v, dict))

    def aggiungi(self, provider, tok_in, tok_out, ok=True, chat=False):
        d = self.leggi()
        p = d['provider'].setdefault(provider, {'tok': 0, 'in': 0, 'out': 0, 'chiamate': 0, 'errori': 0})
        p['in'] += int(tok_in)
        p['out'] += int(tok_out)
        p['tok'] = p['in'] + p['out']
        p['chiamate'] += 1
        if chat:
            p['chat'] = p.get('chat', 0) + int(tok_in) + int(tok_out)
        if not ok:
            p['errori'] += 1
        self._set(KV_CONSUMI, json.dumps(d))


def stima_token(testo):
    return max(1, int(len(str(testo or '')) / 3.5))


# ------------------------------------------------------------------------------------------------ richieste ai provider
def costruisci_richiesta(p, sistema, prompt, max_token, in_json=False):
    kind = p['kind']
    if kind == 'anthropic':
        url = p['base_url'].rstrip('/') + '/v1/messages'
        hdr = {'Content-Type': 'application/json', 'x-api-key': p['chiave'], 'anthropic-version': '2023-06-01'}
        body = {'model': p['modello'], 'max_tokens': int(max_token), 'system': sistema,
                'messages': [{'role': 'user', 'content': prompt}], 'temperature': 0.3}
        return url, hdr, body
    if kind == 'gemini':
        url = p['base_url'].rstrip('/') + '/v1beta/models/%s:generateContent' % p['modello']
        hdr = {'Content-Type': 'application/json', 'x-goog-api-key': p['chiave']}
        cfg = {'temperature': 0.3, 'maxOutputTokens': int(max_token)}
        if in_json:
            cfg['responseMimeType'] = 'application/json'
        return url, hdr, {'systemInstruction': {'parts': [{'text': sistema}]},
                          'contents': [{'role': 'user', 'parts': [{'text': prompt}]}], 'generationConfig': cfg}
    if kind == 'openai':
        url = p['base_url'].rstrip('/') + '/chat/completions'
        hdr = {'Content-Type': 'application/json'}
        if p.get('chiave'):
            hdr['Authorization'] = 'Bearer ' + p['chiave']
        body = {'model': p['modello'], 'temperature': 0.3,
                # i modelli che ragionano (gpt-oss) contano anche il ragionamento nel limite
                'max_tokens': int(max_token) + (1500 if 'gpt-oss' in str(p['modello']) else 0),
                'messages': [{'role': 'system', 'content': sistema}, {'role': 'user', 'content': prompt}]}
        if in_json:
            body['response_format'] = {'type': 'json_object'}
        return url, hdr, body
    raise ErroreProvider('tipo di provider sconosciuto')


def estrai_risposta(p, r):
    """(testo, token_in, token_out) o ErroreProvider."""
    try:
        if p['kind'] == 'anthropic':
            testo = ''.join(b.get('text', '') for b in r['content'] if isinstance(b, dict))
            u = r.get('usage') or {}
            return testo, int(u.get('input_tokens') or 0), int(u.get('output_tokens') or 0)
        if p['kind'] == 'gemini':
            testo = r['candidates'][0]['content']['parts'][0]['text']
            u = r.get('usageMetadata') or {}
            return testo, int(u.get('promptTokenCount') or 0), int(u.get('candidatesTokenCount') or 0)
        testo = r['choices'][0]['message']['content']
        u = r.get('usage') or {}
        return testo, int(u.get('prompt_tokens') or 0), int(u.get('completion_tokens') or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        raise ErroreProvider('risposta inattesa')


class Router:
    """Sceglie il provider migliore per compito, applica privacy, budget e fallback.
    `config_provider`: lista di dict (da apps.yaml, chiavi gia' risolte dai secrets) che si somma al catalogo."""

    def __init__(self, impost, consumi, chiavi, config_provider=(), post=_http_post, adesso=datetime.now, log=print,
                 noti=lambda: (), audit_kv=None, orologio=time.monotonic, dormi=time.sleep, gate=None):
        self.impost, self.consumi, self.chiavi = impost, consumi, chiavi
        # gate(servizio, nome, categorie, anteprima, motivo, jid) -> 'ok' | 'no' (o alza ServeConsenso): controllo di uscita (uscita.py)
        self.gate = gate
        self._extra = {str(c.get('name') or c.get('nome')): c for c in (config_provider or []) if isinstance(c, dict)}
        self._post, self._adesso, self._log, self._noti = post, adesso, log, noti
        self._audit_kv = audit_kv        # (get, set)
        self._pausa = {}
        self._clock, self._dormi = orologio, dormi

    # ----- elenco provider
    def provider(self, nome):
        base = dict(CATALOGO.get(nome) or {})
        ex = self._extra.get(nome) or {}
        if not base and not ex:
            return None
        kind = ex.get('kind') or base.get('kind')
        p = {'id': nome, 'nome': ex.get('label') or base.get('nome') or nome, 'kind': kind,
             'modello': ex.get('model') or ex.get('modello') or base.get('modello'),
             'base_url': ex.get('base_url') or base.get('base_url') or '',
             'locale': bool(ex.get('locale', base.get('locale', False))), 'qualita': base.get('qualita', 3),
             'costo': base.get('costo', '')}
        chiave = ex.get('api_key') or ex.get('chiave')
        if chiave and str(chiave).startswith('CHIAVE_'):
            chiave = None
        p['chiave'] = self.chiavi.dai(nome) or chiave
        return p

    def elenco(self):
        nomi = list(CATALOGO) + [n for n in self._extra if n not in CATALOGO and _NOME_OK.match(n)]
        return [p for p in (self.provider(n) for n in nomi) if p]

    def stato(self):
        """Per l'interfaccia: MAI chiavi, solo collegato / non collegato, on/off e consumi."""
        c, cons = self.impost.leggi(), self.consumi.leggi()['provider']
        out = []
        for p in self.elenco():
            collegato = bool(p['chiave']) or (p['locale'] and True)
            u = cons.get(p['id']) or {}
            out.append({'id': p['id'], 'nome': p['nome'], 'modello': p['modello'], 'locale': p['locale'], 'costo': p['costo'],
                        'collegato': bool(p['chiave']) if not p['locale'] else bool(p['chiave'] or p['id'] in self._extra),
                        'attivo': bool(c['attivi'].get(p['id'], False)) and collegato,
                        'token_mese': int(u.get('tok', 0)), 'chiamate_mese': int(u.get('chiamate', 0)), 'errori_mese': int(u.get('errori', 0))})
        return out

    # ----- scelta
    def candidati(self, compito, locale_solo=False):
        c = self.impost.leggi()
        ordine = ORDINE.get(compito, ORDINE['sintesi'])
        out = []
        for p in sorted(self.elenco(), key=lambda p: (ordine.index(p['id']) if p['id'] in ordine else len(ordine))):
            if not c['attivi'].get(p['id']):
                continue
            if not p['chiave'] and not (p['locale'] and p['id'] in self._extra):
                continue
            if locale_solo and not p['locale']:
                continue
            if self._pausa.get(p['id'], 0) > self._clock():
                continue
            out.append(p)
        return out

    def budget_ok(self, tok_job_usati=0):
        c = self.impost.leggi()
        return self.consumi.totale_token() < c['budget_mese'] and tok_job_usati < c['budget_job']

    def _audit(self, riga):
        if not self._audit_kv:
            return
        get, set_ = self._audit_kv
        voci = _json(get(KV_USCITE), [])
        voci.append(riga)
        set_(KV_USCITE, json.dumps(voci[-MAX_USCITE:], ensure_ascii=False))

    def uscite(self, n=30):
        if not self._audit_kv:
            return []
        return list(reversed(_json(self._audit_kv[0](KV_USCITE), [])[-n:]))

    # ----- chiamata
    def chiedi(self, compito, sistema, prompt, categorie=(), uso_job=None, in_json=False, jid=None, motivo=''):
        """Testo della risposta (con i valori veri rimessi) o None se nessun provider adatto puo' rispondere.
        `uso_job` e' un dict {'tok': n} aggiornato con i token usati. Alza SoloLocale solo se NON c'e' un modello locale."""
        conf = self.impost.leggi()
        uso_job = uso_job if uso_job is not None else {'tok': 0}
        proibite = [x for x in categorie if not conf['categorie'].get(x, True)]
        if proibite:
            self._audit({'quando': self._adesso().isoformat(timespec='seconds'), 'compito': compito, 'esito': 'categoria_spenta',
                         'categorie_dato': sorted(set(categorie))})
            locali = self.candidati(compito, locale_solo=True)
            if not locali:
                return None
        if not self.budget_ok(uso_job.get('tok', 0)):
            return None
        classi = AN.classifica(str(sistema) + ' ' + str(prompt)) & set(AN.BLOCCATE[conf['privacy']])
        solo_locale = bool(classi) or bool(proibite)
        for p in self.candidati(compito, locale_solo=solo_locale):
            if p['locale']:
                s_out, p_out, anon = sistema, prompt, None
                esito_priv = 'locale'
            else:
                anon = AN.Anonimizzatore(conf['privacy'], noti=self._noti())
                try:
                    s_out, p_out = anon.maschera(sistema), anon.maschera(prompt)
                except AN.ErroreAnonimizzazione as e:
                    self._audit({'quando': self._adesso().isoformat(timespec='seconds'), 'compito': compito, 'provider': p['id'],
                                 'esito': 'bloccato', 'motivo': type(e).__name__, 'classi': sorted(getattr(e, 'classi', []))})
                    continue      # fail-closed: non esce niente; prova un modello locale se c'e'
                esito_priv = 'anonimizzato'
                if self.gate is not None:      # l'utente decide: l'anteprima e' il testo GIA' anonimizzato, quello che uscirebbe davvero
                    if self.gate(p['id'], p['nome'], categorie, p_out, motivo or compito, jid) != 'ok':
                        self._audit({'quando': self._adesso().isoformat(timespec='seconds'), 'compito': compito, 'provider': p['id'],
                                     'esito': 'vietato_da_te', 'categorie_dato': sorted(set(categorie))})
                        continue
            testo = self._invia(p, compito, s_out, p_out, in_json, uso_job)
            if testo is None:
                continue
            self._audit({'quando': self._adesso().isoformat(timespec='seconds'), 'compito': compito, 'provider': p['id'],
                         'esito': esito_priv, 'categorie': (anon.audit() if anon else {}), 'caratteri': len(s_out) + len(p_out),
                         'categorie_dato': sorted(set(categorie))})
            return anon.ripristina(testo) if anon else testo
        return None

    def _invia(self, p, compito, sistema, prompt, in_json, uso_job):
        url, hdr, body = costruisci_richiesta(p, sistema, prompt, MAX_TOKEN_USCITA.get(compito, 600), in_json)
        for tentativo in (1, 2):
            try:
                st, r = self._post(url, hdr, body, timeout=TIMEOUT.get(compito, 40))
            except Exception as e:        # noqa: BLE001  rete/timeout
                self.consumi.aggiungi(p['id'], stima_token(sistema + prompt), 0, ok=False)
                self._log('provider %s: errore di rete (%s)' % (p['id'], type(e).__name__))
                if tentativo == 1:
                    self._dormi(0.5)
                    continue
                self._pausa[p['id']] = self._clock() + 300
                return None
            if st == 200:
                try:
                    testo, ti, to = estrai_risposta(p, r)
                except ErroreProvider:
                    self.consumi.aggiungi(p['id'], stima_token(sistema + prompt), 0, ok=False)
                    return None
                ti = ti or stima_token(sistema + prompt)
                to = to or stima_token(testo)
                self.consumi.aggiungi(p['id'], ti, to)
                uso_job['tok'] = uso_job.get('tok', 0) + ti + to
                return testo if isinstance(testo, str) and testo.strip() else None
            self.consumi.aggiungi(p['id'], stima_token(sistema + prompt), 0, ok=False)
            if st == 429:
                self._pausa[p['id']] = self._clock() + 900
                return None
            if st >= 500 and tentativo == 1:
                self._dormi(1.0)
                continue
            if st in (401, 403):
                self._pausa[p['id']] = self._clock() + 3600
            self._log('provider %s: http %s' % (p['id'], st))
            return None
        return None

    def prova(self, nome):
        """Test di connessione: una richiesta minima e anonima (nessun dato dell'utente). Ritorna (ok, messaggio)."""
        p = self.provider(nome)
        if not p or not (p['chiave'] or p['locale']):
            return False, 'Non collegato: manca la chiave.'
        uso = {'tok': 0}
        t = self._invia(p, 'classificazione', 'Rispondi solo con la parola ok.', 'ping', False, uso)
        return (True, 'Risponde.') if t else (False, 'Non risponde: controlla chiave, modello e rete.')


# ------------------------------------------------------------------------------------------------ web: fetch pubblico sicuro
class ErroreWeb(Exception):
    pass


def ip_pubblico(ip):
    """True solo per indirizzi raggiungibili da Internet: niente privati, loopback, link-local (metadata 169.254.x), CGNAT, multicast..."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, 'ipv4_mapped', None):
        a = a.ipv4_mapped
    if a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified:
        return False
    if a.version == 4 and a in ipaddress.ip_network('100.64.0.0/10'):
        return False
    if a.version == 6 and (a in ipaddress.ip_network('fc00::/7') or a in ipaddress.ip_network('64:ff9b::/96')):
        return False
    return True


def valida_url(url, risolvi=socket.getaddrinfo):
    """(schema, host, porta, percorso, [ip]) se l'indirizzo e' pubblico e ammesso; ErroreWeb altrimenti."""
    try:
        u = urllib.parse.urlsplit(str(url or '').strip())
    except ValueError:
        raise ErroreWeb('indirizzo non valido')
    if u.scheme not in ('http', 'https') or not u.hostname:
        raise ErroreWeb('solo indirizzi http o https')
    if u.username or u.password:
        raise ErroreWeb('indirizzo con credenziali: rifiutato')
    host = u.hostname.strip('.').lower()
    if host in ('localhost',) or host.endswith(('.local', '.localhost', '.internal', '.lan', '.home', '.arpa')):
        raise ErroreWeb('indirizzo non pubblico')
    porta = u.port or (443 if u.scheme == 'https' else 80)
    if porta not in (80, 443):
        raise ErroreWeb('porta non ammessa')
    try:
        info = risolvi(host, porta, type=socket.SOCK_STREAM)
    except OSError:
        raise ErroreWeb('indirizzo non raggiungibile')
    ips = sorted({i[4][0] for i in info})
    if not ips or not all(ip_pubblico(i) for i in ips):
        raise ErroreWeb('indirizzo non pubblico')
    percorso = (u.path or '/') + (('?' + u.query) if u.query else '')
    return u.scheme, host, porta, percorso, ips


def _connetti_pinned(schema, host, porta, ip, timeout):
    sock = socket.create_connection((ip, porta), timeout=timeout)
    if schema == 'https':
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    return sock


def _get_pinned(schema, host, porta, percorso, ip, timeout, max_byte):
    """GET su una connessione GIA' fissata all'IP controllato (niente nuova risoluzione DNS: no rebinding). Nessun cookie."""
    sock = _connetti_pinned(schema, host, porta, ip, timeout)
    conn = http.client.HTTPConnection(host, porta, timeout=timeout)
    conn.sock = sock
    try:
        conn.request('GET', percorso, headers={'Host': host, 'User-Agent': 'LioAssistant/1.0 (+https://riclionheart91.github.io/Lio_Assistant/)',
                                               'Accept': 'text/html,text/plain,application/json;q=0.8', 'Accept-Encoding': 'identity',
                                               'Connection': 'close'})
        r = conn.getresponse()
        corpo = r.read(max_byte + 1)
        return r.status, {k.lower(): v for k, v in r.getheaders()}, corpo[:max_byte], len(corpo) > max_byte
    finally:
        conn.close()


_RX_SCRIPT = re.compile(r'<(script|style|noscript|svg|head)\b.*?</\1>', re.I | re.S)
_RX_TAG = re.compile(r'<[^>]+>')
TIPI_OK = ('text/html', 'text/plain', 'application/json', 'application/xhtml+xml')
MAX_PAGINA_BYTE, TIMEOUT_PAGINA, MAX_TESTO_PAGINA, MAX_REDIRECT = 1_500_000, 10, 6000, 3


def testo_pagina(corpo, tipo):
    t = corpo.decode('utf-8', 'replace')
    if 'html' in tipo:
        t = _RX_SCRIPT.sub(' ', t)
        t = _RX_TAG.sub(' ', t)
        t = html.unescape(t)
    return re.sub(r'\s+', ' ', t).strip()[:MAX_TESTO_PAGINA]


class Web:
    """Ricerca e lettura di pagine pubbliche. Le richieste partono solo da testo gia' anonimo (la ricerca lo verifica di nuovo)."""

    def __init__(self, impost, chiavi, config=None, get_json=_http_get_json, post=_http_post, get_pagina=_get_pinned,
                 risolvi=socket.getaddrinfo, noti=lambda: (), audit=None, adesso=datetime.now, gate=None):
        self.impost, self.chiavi, self.config = impost, chiavi, config or {}
        self.gate = gate
        self._get_json, self._post, self._get_pagina, self._risolvi = get_json, post, get_pagina, risolvi
        self._noti, self._audit, self._adesso = noti, audit, adesso
        self._robots = {}

    def attivo(self):
        c = self.impost.leggi()
        return bool(c['web'] and c['web_provider'] and c['categorie'].get('web', True))

    def stato(self):
        c = self.impost.leggi()
        out = []
        for k, v in CATALOGO_WEB.items():
            collegato = k == 'duckduckgo' or (k == 'searxng' and bool(self.base_searxng()))
            voce = {'id': k, 'nome': v['nome'], 'costo': v['costo'], 'collegato': collegato, 'scelto': c['web_provider'] == k}
            if k == 'searxng':
                voce['indirizzo'] = self.base_searxng()
            out.append(voce)
        return out

    def base_searxng(self):
        """Quello scritto dall'app; altrimenti quello dei file sul Raspberry."""
        return self.impost.leggi().get('searxng_url') or str(self.config.get('searxng_url') or '').rstrip('/')

    def query_sicura(self, q):
        """La domanda come esce verso Internet: anonimizzata (fail-closed), senza segnaposto, breve."""
        c = self.impost.leggi()
        anon = AN.Anonimizzatore(c['privacy'], noti=self._noti())
        m = anon.maschera(str(q or ''))
        m = re.sub(r'\[[A-Z]+_\d+\]', ' ', m)
        m = re.sub(r'\s+', ' ', m).strip()[:200]
        if len(m) < 3:
            raise AN.ErroreAnonimizzazione('domanda troppo povera dopo l\'anonimizzazione')
        if AN.classifica(m):
            raise AN.ErroreAnonimizzazione('domanda sensibile')
        return m, anon.audit()

    def cerca(self, q, max_risultati=5, jid=None, motivo=''):
        """[{titolo, url, estratto}] (solo http/https pubblici). ErroreWeb/ErroreAnonimizzazione se non si puo'."""
        c = self.impost.leggi()
        if not self.attivo():
            raise ErroreWeb('Ricerca web spenta.')
        qs, audit = self.query_sicura(q)
        k = c['web_provider']
        if self.gate is not None and self.gate(k, CATALOGO_WEB.get(k, {}).get('nome', k), ['web'], qs, motivo or 'ricerca web', jid) != 'ok':
            raise ErroreWeb('Hai vietato la ricerca web per questo servizio.')
        tit = []
        if k == 'searxng':
            base = self.base_searxng()
            if not base:
                raise ErroreWeb('SearXNG non configurato.')
            st, r = self._get_json(base + '/search?' + urllib.parse.urlencode({'q': qs, 'format': 'json', 'language': 'it'}), {'Accept': 'application/json'}, 15)
            tit = [(x.get('title'), x.get('url'), x.get('content')) for x in (r.get('results') or [])] if st == 200 else None
        elif k == 'duckduckgo':
            st, r = self._get_json('https://api.duckduckgo.com/?' + urllib.parse.urlencode({'q': qs, 'format': 'json', 'no_html': 1, 'skip_disambig': 1}),
                                   {'Accept': 'application/json'}, 15)
            tit = [(x.get('Text'), x.get('FirstURL'), x.get('Text')) for x in (r.get('RelatedTopics') or []) if isinstance(x, dict) and x.get('FirstURL')] if st == 200 else None
            if st == 200 and r.get('AbstractURL') and r.get('AbstractText'):
                tit.insert(0, (r.get('Heading'), r.get('AbstractURL'), r.get('AbstractText')))
        else:
            raise ErroreWeb('Scegli un servizio di ricerca.')
        if tit is None:
            raise ErroreWeb('Il servizio di ricerca non risponde.')
        out = []
        for t, u, e in tit:
            try:
                valida_url(u, self._risolvi)
            except ErroreWeb:
                continue
            out.append({'titolo': AN.minimizza(t, 120), 'url': str(u)[:300], 'estratto': AN.minimizza(e, 300)})
            if len(out) >= max_risultati:
                break
        if self._audit:
            self._audit({'quando': self._adesso().isoformat(timespec='seconds'), 'compito': 'web', 'provider': k, 'esito': 'anonimizzato',
                         'categorie': audit, 'caratteri': len(qs), 'categorie_dato': ['web']})
        return out

    def _robots_ok(self, schema, host, porta, ip, percorso):
        origine = '%s://%s:%d' % (schema, host, porta)
        rp = self._robots.get(origine)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                st, _h, corpo, _t = self._get_pagina(schema, host, porta, '/robots.txt', ip, 5, 200_000)
                rp.parse(corpo.decode('utf-8', 'replace').splitlines() if st == 200 else [])
            except Exception:       # noqa: BLE001  robots non leggibile: si tratta come assente
                rp.parse([])
            self._robots[origine] = rp
        return rp.can_fetch('LioAssistant', percorso)

    def leggi_pagina(self, url):
        """Testo di una pagina PUBBLICA (breve). Segue al massimo 3 reindirizzamenti, ricontrollando ogni indirizzo."""
        if not self.attivo() or not self.impost.leggi()['web_fetch']:
            raise ErroreWeb('Lettura delle pagine spenta.')
        for _ in range(MAX_REDIRECT + 1):
            schema, host, porta, percorso, ips = valida_url(url, self._risolvi)
            if not self._robots_ok(schema, host, porta, ips[0], percorso):
                raise ErroreWeb('Il sito non vuole essere letto (robots.txt).')
            st, hdr, corpo, troncato = self._get_pagina(schema, host, porta, percorso, ips[0], TIMEOUT_PAGINA, MAX_PAGINA_BYTE)
            if st in (301, 302, 303, 307, 308) and hdr.get('location'):
                url = urllib.parse.urljoin('%s://%s%s' % (schema, host, percorso), hdr['location'])
                continue
            if st != 200:
                raise ErroreWeb('Pagina non disponibile (%s).' % st)
            tipo = (hdr.get('content-type') or '').split(';')[0].strip().lower()
            if tipo not in TIPI_OK:
                raise ErroreWeb('Tipo di pagina non letto.')
            return {'url': url, 'testo': AN.minimizza(testo_pagina(corpo, tipo), 1500), 'troncata': troncato}
        raise ErroreWeb('Troppi reindirizzamenti.')

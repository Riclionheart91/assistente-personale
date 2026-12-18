"""Anagrafica comune: lega lo stesso soggetto (fornitore, banca, datore di lavoro,
negozio) che compare con nomi diversi in aree diverse: mittenti delle mail,
counterParty di Wallet, titoli di pratiche e documenti.

Niente rete, niente IA. Le funzioni di normalizzazione sono pure; la classe
Anagrafica persiste in kv (chiave 'anagrafica', JSON, max 300 entita').
Prudenza: la somiglianza non collega mai da sola, propone soltanto."""
import json
import re
import unicodedata
from datetime import date, datetime

KV_CHIAVE = 'anagrafica'
MAX_ENTITA = 300
SOGLIA_TROVA = 0.85      # somiglianza minima per trova()
SOGLIA_SUGGERISCI = 0.5  # sotto non si propone nulla
SOGLIA_CERTO = 0.95      # da qui in su il suggerimento e' 'certo'
GIORNI_CORRELA = 10
TOLLERANZA_IMPORTO = 0.01

# forme societarie con punti/spazi (prima di togliere la punteggiatura)
_RE_FORME = re.compile(
    r'(?<![a-z0-9])(s\s?\.?\s?p\s?\.?\s?a|s\s?\.?\s?r\s?\.?\s?l|s\s?\.?\s?a\s?\.?\s?s|'
    r's\s?\.?\s?n\s?\.?\s?c|s\s?\.?\s?l|s\s?\.?\s?a)\.?(?![a-z0-9])')
PAROLE_VUOTE = {
    'spa', 'srl', 'sas', 'snc', 'sl', 'sa', 'ltd', 'llc', 'inc', 'gmbh', 'plc', 'ag', 'bv', 'co', 'corp',
    'societa', 'sociedad', 'di', 'del', 'della', 'dei', 'delle', 'degli', 'e', 'ed', 'and', 'the', 'of',
    'de', 'la', 'le', 'il', 'lo', 'i', 'gli', 'en', 'y', 'el', 'los', 'las', 'da', 'a', 'per', 'noreply',
    'no', 'reply', 'info', 'mail', 'posta', 'www', 'com', 'it',
}
# parole troppo comuni per identificare un soggetto da sole
GENERICHE = {
    'energia', 'energy', 'gas', 'luce', 'servizi', 'servizio', 'services', 'service', 'solutions', 'products',
    'group', 'gruppo', 'italia', 'italiana', 'italiano', 'spain', 'espana', 'banca', 'bank', 'banco',
    'assicurazioni', 'assicurazione', 'telefonia', 'telecomunicazioni', 'acqua', 'ambiente', 'clienti',
    'cliente', 'customer', 'supporto', 'support', 'online', 'digital', 'internet', 'mercato', 'libero',
    'pagamenti', 'pagamento', 'fattura', 'fatture', 'bolletta', 'bollette', 'store', 'shop', 'negozio',
    'market', 'supermercato', 'ufficio', 'amministrazione', 'international', 'internazionale', 'general',
    'nazionale', 'generale', 'commerciale', 'trading', 'management', 'consulting', 'tecnologia', 'systems',
    'sistemi', 'technologies', 'tecnologie', 'noreply', 'newsletter', 'team', 'news', 'notifiche', 'alert',
}
PROVIDER_GENERICI = {
    'gmail.com', 'googlemail.com', 'outlook.com', 'outlook.it', 'hotmail.com', 'hotmail.it', 'live.com',
    'live.it', 'yahoo.com', 'yahoo.it', 'libero.it', 'virgilio.it', 'tiscali.it', 'icloud.com', 'me.com',
    'msn.com', 'alice.it', 'tin.it', 'fastwebnet.it', 'aruba.it', 'pec.it', 'legalmail.it', 'email.it',
    'protonmail.com', 'proton.me', 'gmx.com', 'gmx.net', 'aol.com', 'mail.com',
}
_SUFFISSI_DOPPI = {
    'co.uk', 'org.uk', 'ac.uk', 'gov.uk', 'com.au', 'net.au', 'com.es', 'com.br', 'com.ar', 'com.mx',
    'co.jp', 'co.nz', 'com.tr', 'co.za', 'com.pt', 'com.fr',
}


def _senza_accenti(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))


def normalizza(nome):
    """Minuscole, senza accenti/punteggiatura/forme societarie/parole vuote."""
    try:
        if nome is None:
            return ''
        s = _senza_accenti(str(nome)).lower()
        s = _RE_FORME.sub(' ', s)
        s = re.sub(r'[^a-z0-9]+', ' ', s)
        tok = [t for t in s.split() if t not in PAROLE_VUOTE]
        return ' '.join(tok)
    except Exception:
        return ''


def chiave_dominio(addr):
    """Dominio principale di un indirizzo o host: news.enel.it -> enel.it. None se non valido."""
    try:
        if not addr:
            return None
        s = str(addr).strip().lower()
        m = re.search(r'<([^>]*)>', s)
        if m:
            s = m.group(1)
        if '@' in s:
            s = s.rsplit('@', 1)[1]
        s = re.sub(r'^[a-z]+://', '', s)
        s = re.split(r'[/?#:\s>]', s.strip())[0].strip('.')
        lab = [x for x in s.split('.') if x]
        if len(lab) < 2 or not all(re.fullmatch(r'[a-z0-9-]+', x) for x in lab):
            return None
        if '.'.join(lab[-2:]) in _SUFFISSI_DOPPI and len(lab) >= 3:
            return '.'.join(lab[-3:])
        return '.'.join(lab[-2:])
    except Exception:
        return None


def _token_distintivi(norm):
    return {t for t in norm.split() if len(t) > 1 and t not in GENERICHE and not t.isdigit()}


def somiglianza(a, b):
    """Punteggio 0..1 tra due nomi (anche non normalizzati). Prudente: conta solo i token
    distintivi, mai le parole generiche ('energia', 'servizi'...)."""
    na, nb = normalizza(a), normalizza(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = _token_distintivi(na), _token_distintivi(nb)
    if not ta or not tb:
        return 0.0
    comuni = ta & tb
    if not comuni:
        return 0.0
    jac = len(comuni) / len(ta | tb)
    contenuto = len(comuni) / min(len(ta), len(tb))
    punt = 0.5 * jac + 0.5 * contenuto
    if jac == 1.0:
        return 0.97
    # un nome interamente contenuto nell'altro: ok solo se identificativo (token lungo)
    if contenuto == 1.0 and any(len(t) >= 6 for t in comuni):
        punt = max(punt, 0.88)
    elif len(comuni) == 1 and len(next(iter(comuni))) < 6:
        punt = min(punt, 0.6)
    return round(min(punt, 0.94), 3)


def _data(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v).strip()[:10], '%Y-%m-%d').date()
    except Exception:
        return None


def _importo(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return abs(float(v))
        s = re.sub(r'[^\d,.\-]', '', str(v))
        if not s:
            return None
        if ',' in s:
            s = s.replace('.', '').replace(',', '.')
        return abs(float(s))
    except Exception:
        return None


class Anagrafica:
    def __init__(self, kv_get, kv_set):
        self._get = kv_get
        self._set = kv_set
        self.entita = []
        self.unite = {}   # id assorbito -> id che lo ha assorbito
        self._carica()

    # --- persistenza ---
    def _carica(self):
        try:
            raw = self._get(KV_CHIAVE, None)
        except TypeError:
            raw = self._get(KV_CHIAVE)
        except Exception:
            raw = None
        try:
            d = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
        except Exception:
            d = None
        if not isinstance(d, dict):
            return
        for e in d.get('entita') or []:
            if isinstance(e, dict) and e.get('id') and e.get('nome'):
                e.setdefault('tipo', 'altro')
                for k in ('alias', 'domini', 'negati'):
                    if not isinstance(e.get(k), list):
                        e[k] = []
                self.entita.append(e)
        if isinstance(d.get('unite'), dict):
            self.unite = {str(k): str(v) for k, v in d['unite'].items()}

    def _salva(self):
        while len(self.entita) > MAX_ENTITA:
            self.entita.pop(0)  # la piu' vecchia
        try:
            self._set(KV_CHIAVE, json.dumps({'entita': self.entita, 'unite': self.unite}, ensure_ascii=False))
        except Exception:
            pass

    # --- accesso ---
    def get(self, id_):
        id_ = self.unite.get(str(id_), str(id_)) if id_ is not None else None
        for e in self.entita:
            if e['id'] == id_:
                return e
        return None

    def lista(self):
        return list(self.entita)

    @staticmethod
    def _norm_alias(e):
        return {normalizza(x) for x in [e['nome']] + e['alias'] if normalizza(x)}

    # --- ricerca ---
    def trova(self, nome=None, addr=None):
        """Entita' o None: dominio esatto, alias esatto, poi somiglianza alta e non ambigua."""
        try:
            dom = chiave_dominio(addr) if addr else None
            if dom and dom not in PROVIDER_GENERICI:
                for e in self.entita:
                    if dom in e['domini']:
                        return e
            n = normalizza(nome)
            if not n:
                return None
            for e in self.entita:
                if n in self._norm_alias(e):
                    return e
            punti = []
            for e in self.entita:
                if any(set(x.split()) <= set(n.split()) for x in e['negati'] if x):
                    continue  # corretto dall'utente: non ricollegare
                p = max([somiglianza(n, x) for x in [e['nome']] + e['alias']] or [0])
                if p >= SOGLIA_TROVA:
                    punti.append((p, e))
            if not punti:
                return None
            punti.sort(key=lambda x: -x[0])
            if len(punti) > 1 and punti[0][0] - punti[1][0] < 0.05:
                return None  # ambiguo: meglio non indovinare
            return punti[0][1]
        except Exception:
            return None

    # --- scrittura ---
    def _id_nuovo(self, nome, tipo):
        base = re.sub(r'\s+', '-', normalizza(nome)) or 'soggetto'
        base = '%s-%s' % (re.sub(r'[^a-z0-9-]', '', str(tipo or 'altro').lower()) or 'altro', base)[:60]
        usati = {e['id'] for e in self.entita} | set(self.unite)
        i, cand = 1, base
        while cand in usati:
            i += 1
            cand = '%s-%d' % (base, i)
        return cand

    def crea(self, nome, tipo, alias=(), domini=()):
        """Crea un'entita' con id stabile. Se il nome e' gia' noto restituisce quella esistente."""
        try:
            if not normalizza(nome):
                return None
            esiste = self.trova(nome=nome)
            if esiste and normalizza(nome) in self._norm_alias(esiste):
                self.aggiungi_alias(esiste['id'], nome=None)
                for a in alias or ():
                    self.aggiungi_alias(esiste['id'], nome=a)
                for d in domini or ():
                    self.aggiungi_alias(esiste['id'], addr=d)
                return self.get(esiste['id'])
            e = {'id': self._id_nuovo(nome, tipo), 'nome': str(nome).strip(), 'tipo': str(tipo or 'altro'),
                 'alias': [], 'domini': [], 'negati': []}
            self.entita.append(e)
            for a in alias or ():
                self._aggiungi(e, nome=a)
            for d in domini or ():
                self._aggiungi(e, addr=d)
            self._salva()
            return e
        except Exception:
            return None

    def _aggiungi(self, e, nome=None, addr=None):
        n = normalizza(nome)
        if n and n not in self._norm_alias(e):
            e['alias'].append(str(nome).strip())
        if n and n in e['negati']:
            e['negati'].remove(n)  # l'utente lo rivuole esplicitamente
        d = chiave_dominio(addr) if addr else None
        if d and d not in PROVIDER_GENERICI and d not in e['domini']:
            e['domini'].append(d)

    def aggiungi_alias(self, id_, nome=None, addr=None):
        try:
            e = self.get(id_)
            if not e:
                return None
            self._aggiungi(e, nome=nome, addr=addr)
            self._salva()
            return e
        except Exception:
            return None

    def collega(self, id_a, id_b):
        """Unisce b dentro a: l'id di a resta, quello di b rimanda ad a."""
        try:
            a, b = self.get(id_a), self.get(id_b)
            if not a or not b or a is b:
                return a if (a and a is b) else None
            for x in [b['nome']] + b['alias']:
                self._aggiungi(a, nome=x)
            for d in b['domini']:
                if d not in a['domini']:
                    a['domini'].append(d)
            for n in b['negati']:
                if n not in a['negati'] and n not in self._norm_alias(a):
                    a['negati'].append(n)
            for k, v in list(self.unite.items()):
                if v == b['id']:
                    self.unite[k] = a['id']
            self.unite[b['id']] = a['id']
            self.entita = [e for e in self.entita if e is not b]
            self._salva()
            return a
        except Exception:
            return None

    def scollega(self, id_, alias):
        """Toglie un alias (o dominio) all'entita' e ricorda di NON ricollegarlo."""
        try:
            e = self.get(id_)
            if not e or not alias:
                return False
            n = normalizza(alias)
            d = chiave_dominio(alias) if ('@' in str(alias) or '.' in str(alias)) else None
            tolto = False
            if d and d in e['domini']:
                e['domini'].remove(d)
                tolto = True
            if n:
                nuovi = [x for x in e['alias'] if normalizza(x) != n]
                tolto = tolto or len(nuovi) != len(e['alias'])
                e['alias'] = nuovi
                if n != normalizza(e['nome']) and n not in e['negati']:
                    e['negati'].append(n)
                    tolto = True
            if tolto:
                self._salva()
            return tolto
        except Exception:
            return False

    # --- suggerimenti ---
    def suggerisci(self, nomi_mail, nomi_wallet):
        """Coppie probabili mail <-> wallet da far confermare. Non modifica nulla."""
        out, visti = [], set()
        try:
            for a in nomi_mail or []:
                for b in nomi_wallet or []:
                    na, nb = normalizza(a), normalizza(b)
                    if not na or not nb or (na, nb) in visti:
                        continue
                    visti.add((na, nb))
                    ea, eb = self.trova(nome=a), self.trova(nome=b)
                    if ea and eb and ea['id'] == eb['id']:
                        continue  # gia' collegati
                    if (ea and nb in ea['negati']) or (eb and na in eb['negati']):
                        continue
                    p = somiglianza(a, b)
                    if p < SOGLIA_SUGGERISCI:
                        continue
                    motivo = 'stesso nome' if na == nb else (
                        'nome quasi uguale' if p >= SOGLIA_CERTO else 'parole in comune: %s' % ', '.join(
                            sorted(_token_distintivi(na) & _token_distintivi(nb))))
                    out.append({'a': a, 'b': b, 'punteggio': p, 'motivo': motivo, 'certo': p >= SOGLIA_CERTO})
            out.sort(key=lambda x: -x['punteggio'])
        except Exception:
            pass
        return out

    # --- correlazione mail <-> movimenti ---
    def correla(self, entita_id, mail=(), movimenti=()):
        """Abbina mail (con importo) e movimenti: importo uguale (+-0,01) e data entro 10 giorni.
        'certo' se il fornitore e' noto, altrimenti 'probabile'. Ogni elemento si usa una volta."""
        out = []
        try:
            noto = self.get(entita_id) is not None
            cand = []
            for i, m in enumerate(mail or []):
                if not isinstance(m, dict):
                    continue
                im, dm = _importo(m.get('importo')), _data(m.get('data'))
                if im is None or dm is None:
                    continue
                for j, v in enumerate(movimenti or []):
                    if not isinstance(v, dict):
                        continue
                    iv, dv = _importo(v.get('importo')), _data(v.get('data'))
                    if iv is None or dv is None:
                        continue
                    gg = (dv - dm).days
                    if abs(im - iv) <= TOLLERANZA_IMPORTO + 1e-9 and abs(gg) <= GIORNI_CORRELA:
                        cand.append((abs(gg), abs(im - iv), i, j, gg))
            cand.sort()
            usati_m, usati_v = set(), set()
            for _, _, i, j, gg in cand:
                if i in usati_m or j in usati_v:
                    continue
                usati_m.add(i)
                usati_v.add(j)
                out.append({'mail': mail[i], 'movimento': movimenti[j], 'giorni': gg,
                            'certezza': 'certo' if noto else 'probabile'})
        except Exception:
            pass
        return out

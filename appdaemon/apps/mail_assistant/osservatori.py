"""Osservatori: «avvisami se...». Controlli programmati, con tetti, su PAGINE PUBBLICHE, ricerche web e (solo per chi ha la Casa) stati di casa.
Regole fisse: mai dati di pagamento negli argomenti, mai accessi con login, mai azioni: un osservatore solo LEGGE e ti avvisa.
Il motore e' puro: nessuna rete, nessun Home Assistant. Chi lo usa passa il testo gia' letto."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta

from acquisti import blocca_dati_pagamento, pulisci, rileva_iniezione, ErroreAcquisti

KV = 'osservatori'
TIPI = ('pagina', 'parola', 'ricerca', 'casa')
INTERVALLO_MIN = 30              # minuti: mai piu' spesso
INTERVALLO_PREDEFINITO = 360
CONTROLLI_OSS_GIORNO = 12        # per singolo osservatore
CONTROLLI_GIORNO = 48            # in tutto
MAX_OSSERVATORI = 20
MAX_ERRORI = 8                   # dopo tanti errori di fila si mette in pausa da soli
SCADENZA_GIORNI = (1, 365)
STORIA_MAX = 20
OPERATORI = ('>', '<', '>=', '<=', '==')


class ErroreOsservatori(Exception):
    pass


def _json(v, d):
    try:
        x = json.loads(v) if isinstance(v, str) else v
    except (ValueError, TypeError):
        return d
    return x if isinstance(x, type(d)) else d


def firma(testo):
    return hashlib.sha1(re.sub(r'\s+', ' ', str(testo or '')).strip().lower().encode('utf-8', 'ignore')).hexdigest()[:16]


def dominio(url):
    m = re.match(r'^https?://([^/:?#]+)', str(url or '').strip(), re.I)
    return m.group(1).lower() if m else ''


def _url_valido(url):
    u = str(url or '').strip()
    m = re.match(r'^https?://([^\s/?#]+)[^\s]*$', u, re.I)
    if not m or '@' in m.group(1):
        raise ErroreOsservatori('Serve un indirizzo pubblico che inizia con http:// o https://, senza nome utente o password.')
    return u[:300]


def valuta(oss, testo, valore=None):
    """(condizione, dettaglio, firma). Per 'pagina' la condizione e' «la pagina e' cambiata» (decide il motore, vedi registra);
    per parola/ricerca «la parola compare»(o «sparisce»); per casa il confronto con la soglia."""
    t = pulisci(testo, 6000)
    tipo = oss.get('tipo')
    if tipo == 'pagina':
        return False, '', firma(t)
    if tipo in ('parola', 'ricerca'):
        p = str(oss.get('parola') or '').lower()
        c = bool(p) and p in t.lower()
        if oss.get('quando') == 'sparisce':
            c = not c
        dett = ''
        if c and oss.get('quando') != 'sparisce':
            i = t.lower().find(p)
            dett = pulisci(t[max(0, i - 60): i + 100], 160)
            if rileva_iniezione(dett):
                dett = ''
        return c, dett, firma(t)
    if tipo == 'casa':
        try:
            v = float(str(valore).replace(',', '.'))
            s = float(oss.get('soglia'))
        except (TypeError, ValueError):
            return False, '', ''
        op = oss.get('operatore')
        c = {'>': v > s, '<': v < s, '>=': v >= s, '<=': v <= s, '==': v == s}.get(op, False)
        return c, '%s %s %s' % (v, op, s), ''
    return False, '', ''


class Osservatori:
    def __init__(self, kv_get, kv_set, adesso=datetime.now):
        self._get, self._set, self._adesso = kv_get, kv_set, adesso

    # ---- archivio
    def _carica(self):
        d = _json(self._get(KV), {})
        d.setdefault('voci', [])
        d.setdefault('controlli', {})
        return d

    def _salva(self, d):
        oggi = self._adesso().date()
        d['controlli'] = {k: v for k, v in d['controlli'].items() if k >= (oggi - timedelta(days=3)).isoformat()}
        self._set(KV, json.dumps(d, ensure_ascii=False))

    def elenco(self):
        ora = self._adesso()
        out = []
        for v in self._carica()['voci']:
            v = dict(v)
            v['scaduto'] = self._scaduto(v, ora)
            out.append(v)
        return out

    def _scaduto(self, v, ora):
        try:
            return bool(v.get('scade')) and datetime.fromisoformat(v['scade']) <= ora
        except ValueError:
            return False

    # ---- creazione
    def crea(self, tipo, nome, url='', parola='', query='', quando='compare', entita='', operatore='>', soglia=None,
             ogni_min=INTERVALLO_PREDEFINITO, scade_giorni=30):
        blocca_dati_pagamento([tipo, nome, url, parola, query, entita])
        if tipo not in TIPI:
            raise ErroreOsservatori('Tipo di osservatore non valido.')
        nome = pulisci(nome, 80)
        parola = pulisci(parola, 60)
        query = pulisci(query, 120)
        if len(nome) < 2:
            raise ErroreOsservatori('Dai un nome a cio\' che vuoi tenere d\'occhio.')
        v = {'id': 'o' + uuid.uuid4().hex[:8], 'tipo': tipo, 'nome': nome, 'attivo': True, 'creato': self._adesso().isoformat(timespec='seconds'),
             'ultimo_controllo': None, 'ultimo_esito': '', 'errori': 0, 'storia': [], 'firma': '', 'condizione': False, 'avvisi': 0}
        if tipo in ('pagina', 'parola'):
            v['url'] = _url_valido(url)
        if tipo in ('parola', 'ricerca'):
            if len(parola) < 2:
                raise ErroreOsservatori('Scrivi la parola da cercare.')
            v['parola'] = parola
            v['quando'] = 'sparisce' if quando == 'sparisce' else 'compare'
        if tipo == 'ricerca':
            if len(query) < 3:
                raise ErroreOsservatori('Scrivi cosa cercare sul web.')
            v['query'] = query
        if tipo == 'casa':
            if not re.match(r'^[a-z_]+\.[a-z0-9_]+$', str(entita or '')):
                raise ErroreOsservatori('Entita\' di casa non valida.')
            if operatore not in OPERATORI:
                raise ErroreOsservatori('Confronto non valido.')
            try:
                v['soglia'] = float(str(soglia).replace(',', '.'))
            except (TypeError, ValueError):
                raise ErroreOsservatori('Indica la soglia come numero.')
            v['entita'], v['operatore'] = entita, operatore
        try:
            og = int(ogni_min)
        except (TypeError, ValueError):
            og = INTERVALLO_PREDEFINITO
        v['ogni_min'] = max(INTERVALLO_MIN, min(og, 7 * 24 * 60))
        try:
            g = int(scade_giorni)
        except (TypeError, ValueError):
            g = 30
        g = max(SCADENZA_GIORNI[0], min(g, SCADENZA_GIORNI[1]))
        v['scade'] = (self._adesso() + timedelta(days=g)).isoformat(timespec='seconds')
        d = self._carica()
        if len([x for x in d['voci'] if not self._scaduto(x, self._adesso())]) >= MAX_OSSERVATORI:
            raise ErroreOsservatori('Hai gia\' %d osservatori: toglierne uno prima di aggiungerne altri.' % MAX_OSSERVATORI)
        d['voci'].append(v)
        self._salva(d)
        return v

    def _trova(self, d, oid):
        for v in d['voci']:
            if v['id'] == oid:
                return v
        raise ErroreOsservatori('Osservatore non trovato.')

    def imposta(self, oid, attivo=None, ogni_min=None, rimanda_min=None):
        d = self._carica()
        v = self._trova(d, oid)
        if attivo is not None:
            v['attivo'] = bool(attivo)
            if attivo:
                v['errori'] = 0
        if ogni_min is not None:
            v['ogni_min'] = max(INTERVALLO_MIN, min(int(ogni_min), 7 * 24 * 60))
        if rimanda_min is not None:
            v['non_prima'] = (self._adesso() + timedelta(minutes=max(0, min(int(rimanda_min), 7 * 24 * 60)))).isoformat(timespec='seconds')
        self._salva(d)
        return v

    def togli(self, oid):
        d = self._carica()
        self._trova(d, oid)
        d['voci'] = [v for v in d['voci'] if v['id'] != oid]
        self._salva(d)

    # ---- pianificazione
    def prossimo(self, v):
        """Quando sara' il prossimo controllo (datetime) o None se fermo/scaduto."""
        ora = self._adesso()
        if not v.get('attivo') or self._scaduto(v, ora):
            return None
        base = ora
        if v.get('ultimo_controllo'):
            try:
                base = datetime.fromisoformat(v['ultimo_controllo']) + timedelta(minutes=self._intervallo(v))
            except ValueError:
                base = ora
        else:
            base = ora
        if v.get('non_prima'):
            try:
                base = max(base, datetime.fromisoformat(v['non_prima']))
            except ValueError:
                pass
        return max(base, ora) if not v.get('ultimo_controllo') else base

    def _intervallo(self, v):
        """Intervallo con ritiro: ogni errore di fila raddoppia l'attesa, fino a 24 ore."""
        n = int(v.get('errori') or 0)
        return min(int(v.get('ogni_min') or INTERVALLO_PREDEFINITO) * (2 ** min(n, 6)), 24 * 60)

    def dovuti(self, max_giorno=CONTROLLI_GIORNO, tipi=None):
        d = self._carica()
        oggi = self._adesso().date().isoformat()
        resta = max(0, int(max_giorno) - sum(c for k, c in d['controlli'].items() if k == oggi and isinstance(c, int)))
        if resta <= 0:
            return []
        ora = self._adesso()
        out = []
        for v in d['voci']:
            if not v.get('attivo') or self._scaduto(v, ora) or (tipi and v['tipo'] not in tipi):
                continue
            if int(v.get('contati_oggi', {}).get(oggi, 0)) >= CONTROLLI_OSS_GIORNO:
                continue
            p = self.prossimo(v)
            if p is not None and p <= ora:
                out.append(v)
        out.sort(key=lambda v: v.get('ultimo_controllo') or '')
        return out[:resta]

    def registra(self, oid, testo=None, valore=None, errore=''):
        """Registra un controllo. Ritorna (avviso: str|'' , dettaglio). Avvisa solo quando la situazione CAMBIA (mai due volte lo stesso)."""
        d = self._carica()
        v = self._trova(d, oid)
        ora = self._adesso()
        oggi = ora.date().isoformat()
        d['controlli'][oggi] = int(d['controlli'].get(oggi, 0)) + 1
        v.setdefault('contati_oggi', {})
        v['contati_oggi'] = {oggi: int(v['contati_oggi'].get(oggi, 0)) + 1}
        v['ultimo_controllo'] = ora.isoformat(timespec='seconds')
        avviso, dett = '', ''
        if errore:
            v['errori'] = int(v.get('errori') or 0) + 1
            v['ultimo_esito'] = 'errore: ' + pulisci(errore, 80)
            if v['errori'] >= MAX_ERRORI:
                v['attivo'] = False
                v['ultimo_esito'] = 'in pausa: troppi errori di fila'
        else:
            v['errori'] = 0
            c, dett, f = valuta(v, testo, valore)
            if v['tipo'] == 'pagina':
                if v.get('firma') and f != v['firma']:
                    avviso = 'cambiata'
                v['ultimo_esito'] = 'pagina cambiata' if avviso else 'nessun cambiamento'
                v['firma'] = f
            else:
                prima = bool(v.get('condizione'))
                if c and not prima:
                    avviso = 'scattato'
                v['condizione'] = c      # si riarma quando la condizione torna falsa
                v['ultimo_esito'] = 'condizione vera' if c else 'condizione non vera'
                if f:
                    v['firma'] = f
            if avviso:
                v['avvisi'] = int(v.get('avvisi') or 0) + 1
        v['storia'] = ([{'quando': v['ultimo_controllo'], 'esito': v['ultimo_esito'], 'avviso': bool(avviso)}] + list(v.get('storia') or []))[:STORIA_MAX]
        self._salva(d)
        return avviso, dett

    def pulisci_scaduti(self):
        d = self._carica()
        ora = self._adesso()
        n = len(d['voci'])
        d['voci'] = [v for v in d['voci'] if not (self._scaduto(v, ora) and (ora - datetime.fromisoformat(v['scade'])) > timedelta(days=7))]
        if len(d['voci']) != n:
            self._salva(d)
        return n - len(d['voci'])


def testo_avviso(v, avviso, dett=''):
    if avviso == 'cambiata':
        return 'Pagina cambiata', '«%s»: la pagina e\' cambiata dall\'ultima volta.' % v['nome'][:50]
    if v.get('tipo') == 'casa':
        return 'Casa: %s' % v['nome'][:40], dett or 'Soglia raggiunta.'
    verbo = 'non c\'e\' piu\'' if v.get('quando') == 'sparisce' else 'compare'
    return v['nome'][:50], '«%s» %s%s' % (v.get('parola', '')[:30], verbo, (': ' + dett) if dett else '.')

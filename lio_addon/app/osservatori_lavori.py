"""Richiami: lavori lunghi che Lio tiene d'occhio nel tempo e ti RICHIAMANO quando cambia qualcosa
(«avvisami se il prezzo scende sotto 40 €», «dimmi quando arriva il pacco», «avvisami se la bolletta non e' pagata entro il 10»).

Motore puro: nessuna rete, nessun Home Assistant, nessuna dipendenza nuova. Chi lo usa (api_richiami.py) passa le `Fonte`.
Un richiamo LEGGE soltanto e poi avvisa o prepara una PROPOSTA che l'utente conferma: non esegue mai azioni con effetto.

E' diverso da `osservatori.py` («osservatori» di pagine/ricerche/casa, solo web): qui le fonti sono soprattutto DATI LOCALI
(bollette, pratiche, Wallet, inventario, calendario, spedizioni) e le condizioni sono piu' ricche (soglia, cambio, scadenza, stato).
Del web si salva solo il valore estratto e un'impronta (hash): mai la pagina. Il testo del web e' dato non attendibile."""
import hashlib
import json
import random
import re
import uuid
from datetime import date, datetime, timedelta

from acquisti import blocca_dati_pagamento, estrai_prezzi, pulisci, rileva_iniezione
from browser_sicurezza import sospetta_iniezione

KV = 'richiami'
FREQ_MIN = 30                  # minuti: mai piu' spesso
FREQ_PREDEFINITA = 360         # 6 ore
FREQ_MAX = 7 * 24 * 60
SCADENZA_PREDEFINITA = 30      # giorni di vita del controllo
SCADENZA_GIORNI = (1, 365)
MAX_ATTIVI = 20
MAX_PER_GIRO = 4               # mai raffiche: pochi controlli per volta, uno dopo l'altro
MAX_ERRORI = 8                 # dopo tanti errori di fila va in pausa da solo
BACKOFF_MAX_MIN = 24 * 60
ATTESA_BROWSER_MIN = 60        # «in attesa del browser»: riprovo con calma, senza contarlo come errore
COOLDOWN_ORE = 12              # tra due scatti dello stesso richiamo (solo se «ripeti»)
STORICO_MAX = 10
JITTER = 0.10                  # fino al +10% sull'intervallo, per non far partire tutto insieme

STATI = ('attivo', 'pausa', 'scattato', 'scaduto')
FONTI = ('bolletta', 'pratica', 'wallet', 'inventario', 'calendario', 'tracking', 'web')
NOMI_FONTE = {'bolletta': 'Bollette', 'pratica': 'Pratiche', 'wallet': 'Wallet', 'inventario': 'Inventario', 'calendario': 'Calendario',
              'tracking': 'Spedizioni', 'web': 'Pagina web'}
CONDIZIONI = ('soglia', 'cambio', 'scadenza', 'stato')
OPERATORI = {'<': lambda a, b: a < b, '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '>=': lambda a, b: a >= b,
             '==': lambda a, b: abs(a - b) < 1e-9}
COMPLETATI = ('pagata', 'pagato', 'saldata', 'chiusa', 'chiuso', 'fatto', 'completata', 'consegnato', 'consegnata')
# da quale collegamento dei Permessi dipende ogni fonte (None = nessun collegamento dedicato)
CONNESSIONE_FONTE = {'bolletta': 'soldi', 'wallet': 'soldi', 'pratica': 'posta', 'tracking': 'posta', 'calendario': 'calendario',
                     'inventario': None, 'web': 'esterne'}
_MESI = {'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8,
         'settembre': 9, 'ottobre': 10, 'novembre': 11, 'dicembre': 12}


class ErroreRichiami(Exception):
    """Messaggio gia' pronto per chi usa Lio (mai tracce)."""


class FonteNonPronta(Exception):
    """La fonte non e' disponibile adesso (es. browser non configurato o consenso mancante): non e' un errore, si aspetta."""


class ErroreFonte(Exception):
    """La lettura e' fallita: conta come errore (con ritiro progressivo)."""


# --------------------------------------------------------------------------------------------- letture e fonti
def firma(testo):
    return hashlib.sha1(re.sub(r'\s+', ' ', str(testo or '')).strip().lower().encode('utf-8', 'ignore')).hexdigest()[:16]


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 4)
    s = str(v).strip().replace('€', '').replace(' ', '')
    if re.fullmatch(r'-?\d{1,3}(\.\d{3})+(,\d+)?', s):
        s = s.replace('.', '').replace(',', '.')
    else:
        s = s.replace(',', '.')
    try:
        return round(float(s), 4)
    except ValueError:
        return None


def _breve_sicuro(t, n=30):
    """Testo corto che puo' essere salvato e mostrato: ripulito e, se prova a dare ordini, scartato."""
    t = pulisci(t, n)
    return '' if (rileva_iniezione(t) or sospetta_iniezione(t)) else t


def _data(v):
    s = str(v or '')[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


class Lettura:
    """Cio' che una fonte ha visto, gia' ripulito: valore (numero o frase breve), stato, scadenza, impronta. Mai testo di pagine."""
    __slots__ = ('valore', 'stato', 'scadenza', 'firma', 'sospetta')

    def __init__(self, valore=None, stato='', scadenza=None, testo='', sospetta=False):
        n = _num(valore)
        self.valore = n if n is not None else (_breve_sicuro(valore, 40) if isinstance(valore, str) else None)
        self.stato = _breve_sicuro(stato, 30).lower()
        self.scadenza = _data(scadenza)
        self.sospetta = bool(sospetta)
        base = testo if testo else '%s|%s|%s' % (self.valore, self.stato, self.scadenza)
        self.firma = firma(base)

    def numero(self):
        return self.valore if isinstance(self.valore, float) else _num(self.valore)


class Fonte:
    """Una fonte di dati. `backend(parametri) -> dict` e' iniettabile (nei test e' finto): puo' sollevare FonteNonPronta o ErroreFonte.
    Il dict puo' avere: valore, stato, scadenza, testo (solo per l'impronta: viene buttato), sospetta."""

    def __init__(self, nome, backend):
        if nome not in FONTI:
            raise ValueError('fonte sconosciuta: %s' % nome)
        self.nome = nome
        self._backend = backend

    def leggi(self, parametri):
        try:
            r = self._backend(dict(parametri or {}))
        except (FonteNonPronta, ErroreFonte):
            raise
        except Exception as e:      # noqa: BLE001  una fonte che si rompe non deve rompere il giro
            raise ErroreFonte(type(e).__name__)
        if not isinstance(r, dict):
            raise ErroreFonte('risposta non valida')
        return Lettura(r.get('valore'), r.get('stato') or '', r.get('scadenza'), r.get('testo') or '', r.get('sospetta') or False)


def lettura_da_pagina(testo, parametri):
    """Da testo di pagina a dizionario per `Fonte`: prezzo (dopo la parola `cerca`, se c'e') o presenza della parola. Il testo e' dato:
    se contiene frasi rivolte a un assistente la lettura e' marcata `sospetta` e non puo' far scattare niente."""
    t = pulisci(testo, 6000)
    cerca = pulisci((parametri or {}).get('cerca'), 60)
    sosp = rileva_iniezione(t) or sospetta_iniezione(t)
    out = {'testo': t, 'sospetta': sosp}
    area = t
    if cerca:
        i = t.lower().find(cerca.lower())
        out['stato'] = 'presente' if i >= 0 else 'assente'
        if i >= 0:
            area = t[i: i + 300]
    prezzi = estrai_prezzi(area)
    if prezzi:
        out['valore'] = prezzi[0]
    return out


# --------------------------------------------------------------------------------------------- validazione
def _url_valido(url):
    u = str(url or '').strip()
    m = re.match(r'^https?://([^\s/?#]+)[^\s]*$', u, re.I)
    if not m or '@' in m.group(1):
        raise ErroreRichiami('Serve un indirizzo pubblico che inizia con http:// o https://, senza nome utente o password.')
    if re.search(r'(token|sessionid|session|password|passwd|apikey|api_key|secret|otp)=', u, re.I):
        raise ErroreRichiami('Questo indirizzo contiene chiavi o codici di sessione: non lo uso.')
    return u[:300]


def valida_parametri(fonte, parametri):
    p = parametri if isinstance(parametri, dict) else {}
    out = {}
    if fonte == 'web':
        out['url'] = _url_valido(p.get('url'))
        if p.get('cerca'):
            out['cerca'] = pulisci(p['cerca'], 60)
    elif fonte == 'bolletta':
        for k in ('fornitore', 'tipo'):
            if p.get(k):
                out[k] = pulisci(p[k], 40)
    elif fonte == 'wallet':
        if p.get('conto'):
            out['conto'] = pulisci(p['conto'], 40)
    else:       # pratica, inventario, calendario, tracking: una parola da cercare
        t = pulisci(p.get('testo'), 60)
        if fonte in ('pratica', 'inventario', 'calendario') and len(t) < 2:
            raise ErroreRichiami('Scrivi cosa cercare (almeno due lettere).')
        if t:
            out['testo'] = t
    return out


def valida_condizione(c):
    c = c if isinstance(c, dict) else {}
    tipo = c.get('tipo')
    if tipo not in CONDIZIONI:
        raise ErroreRichiami('Condizione non valida.')
    if tipo == 'soglia':
        op = str(c.get('op') or '<')
        n = _num(c.get('valore'))
        if op not in OPERATORI or n is None:
            raise ErroreRichiami('Indica la soglia come numero e se «sotto» o «sopra».')
        return {'tipo': 'soglia', 'op': op, 'valore': n}
    if tipo == 'cambio':
        return {'tipo': 'cambio'}
    if tipo == 'scadenza':
        d = _data(c.get('entro'))
        if not d:
            raise ErroreRichiami('Indica la data limite (giorno, mese e anno).')
        return {'tipo': 'scadenza', 'entro': d}
    atteso = _breve_sicuro(c.get('atteso'), 30).lower()
    if len(atteso) < 2:
        raise ErroreRichiami('Indica lo stato da aspettare (es. «consegnato»).')
    return {'tipo': 'stato', 'atteso': atteso}


def _euro(v):
    return ('%.2f' % v).replace('.', ',') + ' €'


def descrivi(v):
    """Frase breve che spiega cosa fa il richiamo (per anteprima e lista)."""
    c, f = v['condizione'], NOMI_FONTE.get(v['fonte'], v['fonte']).lower()
    ogni = v['ogni_min']
    freq = 'ogni %d min' % ogni if ogni < 120 else 'ogni %d ore' % round(ogni / 60) if ogni < 2880 else 'ogni %d giorni' % round(ogni / 1440)
    if c['tipo'] == 'soglia':
        euro = v['fonte'] in ('web', 'wallet', 'bolletta')
        cond = 'scende sotto' if c['op'] in ('<', '<=') else 'sale sopra' if c['op'] in ('>', '>=') else 'arriva a'
        return 'Guardo %s %s e ti avviso se «%s» %s %s.' % (f, freq, v['titolo'], cond, _euro(c['valore']) if euro else ('%g' % c['valore']))
    if c['tipo'] == 'cambio':
        return 'Guardo %s %s e ti avviso se «%s» cambia.' % (f, freq, v['titolo'])
    if c['tipo'] == 'scadenza':
        return 'Guardo %s %s e ti avviso se «%s» non è a posto entro il %s.' % (f, freq, v['titolo'], c['entro'][8:10] + '/' + c['entro'][5:7])
    return 'Guardo %s %s e ti avviso quando «%s» è «%s».' % (f, freq, v['titolo'], c['atteso'])


# --------------------------------------------------------------------------------------------- «crea da frase»
def _prossima_data(giorno, mese, adesso):
    oggi = adesso.date()
    y, m = oggi.year, (mese or oggi.month)
    for _ in range(14):
        try:
            d = date(y, m, giorno)
            if d >= oggi:
                return d
        except ValueError:
            pass
        if mese:
            y += 1
        else:
            m, y = (1, y + 1) if m == 12 else (m + 1, y)
    return None


def da_frase(frase, adesso=None):
    """Capisce frasi tipiche e ritorna gli argomenti di `crea` (la conferma resta all'utente). ErroreRichiami se non capisce."""
    adesso = adesso or datetime.now()
    t = pulisci(frase, 220)
    blocca_dati_pagamento(t)
    if len(t) < 8:
        raise ErroreRichiami('Scrivi cosa vuoi tenere d\'occhio, per esempio «avvisami se il prezzo di X scende sotto 40 €».')
    low = t.lower()
    url = re.search(r'https?://[^\s<>"«»]+', t)
    url = url.group(0).rstrip('?!.,;:)') if url else ''
    base = {'ogni_min': FREQ_PREDEFINITA, 'scade_giorni': SCADENZA_PREDEFINITA}
    m = re.search(r'(?:bolletta|fattura)(?:\s+(?:della|del|di|dell\')\s*(\w+))?.*?\bentro\s+il\s+(\d{1,2})(?:\s+(?:di\s+)?([a-zà]+))?', low)
    if m and re.search(r'non\s+(?:e|è|\u00e8)\s+(?:stata\s+)?pagat|non\s+pagat|da\s+pagare|non\s+risulta', low):
        mese = _MESI.get(m.group(3) or '')
        d = _prossima_data(int(m.group(2)), mese, adesso)
        if not d:
            raise ErroreRichiami('Non capisco la data: scrivi per esempio «entro il 10».')
        what = (m.group(1) or '').strip()
        return dict(base, titolo=('Bolletta ' + what).strip()[:60], fonte='bolletta', parametri={'tipo': what} if what in ('luce', 'gas', 'acqua') else ({'fornitore': what} if what else {}),
                    condizione={'tipo': 'scadenza', 'entro': d.isoformat()}, ogni_min=720)
    if re.search(r'\b(?:pacco|spedizione|ordine)\b', low) and re.search(r'\barriv|consegn', low):
        q = re.search(r'(?:pacco|spedizione|ordine)\s+(?:di|da|del|della)\s+([\w\' ]{2,30}?)(?:\s*[?.!]|$)', low)
        return dict(base, titolo=('Pacco ' + q.group(1).strip() if q else 'Pacco in arrivo')[:60], fonte='tracking',
                    parametri={'testo': q.group(1).strip()} if q else {}, condizione={'tipo': 'stato', 'atteso': 'consegnato'}, ogni_min=360)
    m = re.search(r'(?:prezzo|costo)\s+(?:di|del|della|dello|dell\')\s+(.{2,60}?)\s+(?:scende|scenda|va|e|è|\u00e8|cala|diventa)?\s*(?:sotto|a meno di|meno di|inferiore a|<)\s*(?:a\s+)?(\d+(?:[.,]\d{1,2})?)', low)
    if m:
        return dict(base, titolo=('Prezzo di ' + m.group(1).strip())[:60], fonte='web', parametri={'url': url} if url else {},
                    condizione={'tipo': 'soglia', 'op': '<', 'valore': _num(m.group(2))}, proponi='lista')
    m = re.search(r'(?:saldo|conto)\s*(?:di\s+)?([\w ]{0,30}?)\s*(?:scende|scenda|va|e|è)?\s*(sotto|sopra|oltre)\s+(?:a\s+)?(\d+(?:[.,]\d{1,2})?)', low)
    if m:
        return dict(base, titolo=('Saldo ' + m.group(1).strip()).strip()[:60], fonte='wallet', parametri={'conto': m.group(1).strip()} if m.group(1).strip() else {},
                    condizione={'tipo': 'soglia', 'op': '<' if m.group(2) == 'sotto' else '>', 'valore': _num(m.group(3))})
    m = re.search(r'quando\s+(?:manca|finisce|e\s+finit\w+|sono\s+finit\w+)\s+(?:il\s+|la\s+|lo\s+|l\'|i\s+|le\s+)?([\w\' ]{2,30})', low)
    if m:
        return dict(base, titolo=m.group(1).strip()[:60].title(), fonte='inventario', parametri={'testo': m.group(1).strip()},
                    condizione={'tipo': 'stato', 'atteso': 'manca'}, ogni_min=720)
    if url and re.search(r'\bcambi|\bnovit|\baggiorn', low):
        return dict(base, titolo=('Pagina ' + re.sub(r'^https?://(?:www\.)?', '', url).split('/')[0])[:60], fonte='web', parametri={'url': url},
                    condizione={'tipo': 'cambio'})
    raise ErroreRichiami('Non ho capito. Prova così: «avvisami se il prezzo di X scende sotto 40 €», «dimmi quando arriva il pacco» '
                         'o «avvisami se la bolletta della luce non è pagata entro il 10».')


# --------------------------------------------------------------------------------------------- messaggio del richiamo
def messaggio_scatto(v, lettura):
    """(titolo, testo, domanda). Solo dati validati: titolo scelto dall'utente e valori numerici/brevi; mai testo grezzo del web.
    `domanda` e' la frase della proposta («Aggiungo...?») o '' se il richiamo non propone niente."""
    c, titolo = v['condizione'], v['titolo'][:50]
    num = lettura.numero()
    soldi = v['fonte'] in ('web', 'wallet', 'bolletta')
    val = _euro(num) if (soldi and num is not None) else ('%g' % num if num is not None else '')
    if c['tipo'] == 'soglia':
        verbo = 'è sceso a' if c['op'] in ('<', '<=') else 'è salito a' if c['op'] in ('>', '>=') else 'è a'
        testo = 'Il valore di «%s» %s %s.' % (titolo, verbo, val)
        if v['fonte'] == 'web' and titolo.lower().startswith('prezzo di'):
            testo = 'Il %s %s %s.' % (titolo[0].lower() + titolo[1:], verbo, val)
    elif c['tipo'] == 'cambio':
        testo = '«%s» è cambiato%s.' % (titolo, (': ora ' + val) if val else '')
    elif c['tipo'] == 'scadenza':
        testo = '«%s» non risulta a posto e la data limite (%s) è arrivata.' % (titolo, c['entro'][8:10] + '/' + c['entro'][5:7])
    else:
        testo = '«%s»: adesso è «%s».' % (titolo, c['atteso'])
    domanda = ''
    if v.get('proponi') == 'lista':
        domanda = '%s Lo aggiungo alla lista degli acquisti?' % testo
    return titolo, testo, domanda


# --------------------------------------------------------------------------------------------- il motore
class Richiami:
    def __init__(self, kv_get, kv_set, adesso=datetime.now, casuale=random.random):
        self._get = kv_get
        self._set = kv_set
        self._adesso = adesso
        self._rnd = casuale

    # ---- archivio
    def _carica(self):
        try:
            d = json.loads(self._get(KV) or '{}')
        except (ValueError, TypeError):
            d = {}
        d = d if isinstance(d, dict) else {}
        d['voci'] = [v for v in d.get('voci', []) if isinstance(v, dict) and v.get('id')]
        if self._aggiorna_scadenze(d):
            self._salva(d)
        return d

    def _salva(self, d):
        self._set(KV, json.dumps(d, ensure_ascii=False))

    def _aggiorna_scadenze(self, d):
        ora, cambiato = self._adesso(), False
        for v in d['voci']:
            if v.get('stato') in ('attivo', 'pausa') and self._finito(v, ora):
                v['stato'], v['ultimo_esito'] = 'scaduto', 'controllo scaduto'
                cambiato = True
        return cambiato

    @staticmethod
    def _finito(v, ora):
        try:
            return datetime.fromisoformat(v['scade']) <= ora
        except (KeyError, ValueError, TypeError):
            return False

    def elenco(self):
        return [dict(v) for v in self._carica()['voci']]

    def _trova(self, d, rid):
        for v in d['voci']:
            if v['id'] == rid:
                return v
        raise ErroreRichiami('Richiamo non trovato.')

    def _attivi(self, d):
        return len([v for v in d['voci'] if v.get('stato') == 'attivo'])

    # ---- creazione e gestione
    def crea(self, titolo, fonte, parametri=None, condizione=None, ogni_min=FREQ_PREDEFINITA, scade_giorni=SCADENZA_PREDEFINITA, proponi='', ripeti=False):
        blocca_dati_pagamento([titolo, fonte, parametri, condizione, proponi])
        titolo = pulisci(titolo, 60)
        if len(titolo) < 2:
            raise ErroreRichiami('Dai un nome a ciò che vuoi tenere d\'occhio.')
        if fonte not in FONTI:
            raise ErroreRichiami('Fonte non valida.')
        par = valida_parametri(fonte, parametri)
        cond = valida_condizione(condizione)
        if cond['tipo'] == 'soglia' and fonte in ('pratica', 'calendario', 'tracking'):
            raise ErroreRichiami('Questa fonte non ha un valore numerico: scegli «cambia» o «stato».')
        if fonte == 'web' and cond['tipo'] == 'stato' and cond['atteso'] not in ('presente', 'assente'):
            raise ErroreRichiami('Per le pagine web lo stato può essere «presente» o «assente» (con la parola da cercare).')
        try:
            og = int(ogni_min)
        except (TypeError, ValueError):
            og = FREQ_PREDEFINITA
        try:
            g = int(scade_giorni)
        except (TypeError, ValueError):
            g = SCADENZA_PREDEFINITA
        g = max(SCADENZA_GIORNI[0], min(g, SCADENZA_GIORNI[1]))
        d = self._carica()
        if self._attivi(d) >= MAX_ATTIVI:
            raise ErroreRichiami('Hai già %d richiami attivi: mettine in pausa o togline uno prima di aggiungerne altri.' % MAX_ATTIVI)
        ora = self._adesso()
        v = {'id': 'r' + uuid.uuid4().hex[:8], 'titolo': titolo, 'fonte': fonte, 'parametri': par, 'condizione': cond,
             'ogni_min': max(FREQ_MIN, min(og, FREQ_MAX)), 'stato': 'attivo', 'creato': ora.isoformat(timespec='seconds'),
             'scade': (ora + timedelta(days=g)).isoformat(timespec='seconds'), 'proponi': 'lista' if proponi == 'lista' else '',
             'ripeti': bool(ripeti), 'jitter': round(self._rnd() * JITTER, 3), 'ultimo_controllo': None, 'ultimo_esito': 'non ancora controllato',
             'ultimo_valore': None, 'ultimo_stato': '', 'firma': '', 'errori': 0, 'condizione_vera': False, 'ultimo_scatto': None,
             'scatti': 0, 'visto': True, 'storico': []}
        d['voci'].append(v)
        self._salva(d)
        return dict(v)

    def pausa(self, rid):
        return self._imposta(rid, 'pausa')

    def riprendi(self, rid):
        d = self._carica()
        v = self._trova(d, rid)
        if v['stato'] == 'scaduto':
            raise ErroreRichiami('Questo controllo è scaduto: creane uno nuovo.')
        if v['stato'] != 'attivo' and self._attivi(d) >= MAX_ATTIVI:
            raise ErroreRichiami('Hai già %d richiami attivi: mettine in pausa uno prima.' % MAX_ATTIVI)
        v['stato'], v['errori'] = 'attivo', 0
        v['ultimo_esito'] = 'ripreso'
        self._salva(d)
        return dict(v)

    def _imposta(self, rid, stato):
        d = self._carica()
        v = self._trova(d, rid)
        if v['stato'] == 'scaduto':
            raise ErroreRichiami('Questo controllo è scaduto: creane uno nuovo.')
        v['stato'] = stato
        self._salva(d)
        return dict(v)

    def elimina(self, rid):
        d = self._carica()
        self._trova(d, rid)
        d['voci'] = [v for v in d['voci'] if v['id'] != rid]
        self._salva(d)

    def segna_visti(self):
        d = self._carica()
        for v in d['voci']:
            v['visto'] = True
        self._salva(d)

    def da_vedere(self):
        """Richiami scattati che l'utente non ha ancora visto (per il badge in Chat)."""
        return len([v for v in self._carica()['voci'] if v.get('stato') == 'scattato' and not v.get('visto')])

    # ---- pianificazione
    def _intervallo(self, v):
        """Intervallo con jitter e ritiro: ogni errore di fila raddoppia l'attesa, fino a 24 ore."""
        base = int(v.get('ogni_min') or FREQ_PREDEFINITA) * (1 + float(v.get('jitter') or 0))
        return min(base * (2 ** min(int(v.get('errori') or 0), 6)), BACKOFF_MAX_MIN)

    def prossimo(self, v):
        if v.get('stato') != 'attivo':
            return None
        if not v.get('ultimo_controllo'):
            return self._adesso()
        try:
            base = datetime.fromisoformat(v['ultimo_controllo'])
        except ValueError:
            return self._adesso()
        attesa = max(self._intervallo(v), ATTESA_BROWSER_MIN if v.get('in_attesa') else 0)
        return base + timedelta(minutes=attesa)

    def dovuti(self, massimo=MAX_PER_GIRO):
        ora = self._adesso()
        out = []
        for v in self._carica()['voci']:
            p = self.prossimo(v)
            if p is not None and (p <= ora or not v.get('ultimo_controllo')):
                out.append(v)
        out.sort(key=lambda v: v.get('ultimo_controllo') or '')
        return out[:max(0, int(massimo))]

    # ---- esecuzione di un controllo
    def controlla(self, rid, fonti, forza=False):
        """Legge la fonte e registra l'esito. `fonti`: {nome: Fonte}. Ritorna {'esito', 'scatto', 'titolo', 'testo', 'domanda'}.
        Non esegue mai azioni: ritorna soltanto cosa notificare/proporre."""
        d = self._carica()
        v = self._trova(d, rid)
        if v['stato'] != 'attivo' and not (forza and v['stato'] == 'pausa'):
            return {'esito': 'non attivo', 'scatto': False}
        fonte = fonti.get(v['fonte'])
        if fonte is None:
            return self._registra(d, v, errore='fonte non disponibile')
        try:
            lettura = fonte.leggi(dict(v['parametri'], _dal=v.get('creato', '')))
        except FonteNonPronta as e:
            return self._registra(d, v, attesa=pulisci(str(e), 60) or 'in attesa del browser')
        except ErroreFonte as e:
            return self._registra(d, v, errore=pulisci(str(e), 60) or 'lettura non riuscita')
        return self._registra(d, v, lettura=lettura)

    def _valuta(self, v, l):
        """(vera: bool, nota). Il testo del web non decide mai: una lettura sospetta non fa scattare niente."""
        if l.sospetta:
            return False, 'pagina sospetta: ignorata'
        c = v['condizione']
        if c['tipo'] == 'soglia':
            n = l.numero()
            if n is None:
                return False, 'valore non trovato'
            return OPERATORI[c['op']](n, c['valore']), ''
        if c['tipo'] == 'cambio':
            return bool(v.get('firma')) and l.firma != v['firma'], ''
        if c['tipo'] == 'stato':
            return bool(l.stato) and (l.stato == c['atteso'] or (c['atteso'] in ('manca', 'consegnato') and l.stato.startswith(c['atteso']))), ''
        # scadenza: scatta se la data limite e' arrivata e la cosa NON e' a posto
        limite = c['entro']
        if l.stato in COMPLETATI:
            return False, 'a posto'
        return self._adesso().date().isoformat() >= limite, ''

    def _registra(self, d, v, lettura=None, errore='', attesa=''):
        ora = self._adesso()
        v['ultimo_controllo'] = ora.isoformat(timespec='seconds')
        v['in_attesa'] = bool(attesa)
        res = {'scatto': False, 'esito': ''}
        if errore:
            v['errori'] = int(v.get('errori') or 0) + 1
            v['ultimo_esito'] = 'errore: ' + errore
            if v['errori'] >= MAX_ERRORI:
                v['stato'], v['ultimo_esito'] = 'pausa', 'in pausa: troppi errori di fila'
        elif attesa:
            v['ultimo_esito'] = attesa
        else:
            v['errori'] = 0
            vera, nota = self._valuta(v, lettura)
            v['ultimo_valore'] = lettura.valore
            v['ultimo_stato'] = lettura.stato
            prima = bool(v.get('condizione_vera'))
            v['condizione_vera'] = vera
            v['firma'] = lettura.firma if not lettura.sospetta else v.get('firma', '')
            if (v['condizione']['tipo'] == 'scadenza' and lettura.stato in COMPLETATI):
                v['stato'], v['ultimo_esito'] = 'scaduto', 'a posto: non serve più'
            elif vera and self._puo_scattare(v, prima, ora):
                v['scatti'] = int(v.get('scatti') or 0) + 1
                v['ultimo_scatto'] = ora.isoformat(timespec='seconds')
                v['visto'] = False
                v['ultimo_esito'] = 'scattato'
                if not v.get('ripeti'):
                    v['stato'] = 'scattato'
                titolo, testo, domanda = messaggio_scatto(v, lettura)
                res.update(scatto=True, titolo=titolo, testo=testo, domanda=domanda)
            elif vera:
                v['ultimo_esito'] = 'condizione vera (già avvisato)'
            else:
                v['ultimo_esito'] = nota or 'condizione non vera'
        res['esito'] = v['ultimo_esito']
        v['storico'] = ([{'quando': v['ultimo_controllo'], 'valore': v.get('ultimo_valore'), 'esito': v['ultimo_esito'][:60]}] + list(v.get('storico') or []))[:STORICO_MAX]
        self._salva(d)
        return res

    def _puo_scattare(self, v, era_vera, ora):
        """Una notifica per scatto: mai di nuovo finche' la condizione resta vera; se «ripeti», dopo che e' tornata falsa e passato il cooldown."""
        if era_vera:
            return False
        if v.get('ultimo_scatto'):
            try:
                if ora - datetime.fromisoformat(v['ultimo_scatto']) < timedelta(hours=COOLDOWN_ORE):
                    return False
            except ValueError:
                pass
        return True

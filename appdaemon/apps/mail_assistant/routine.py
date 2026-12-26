"""Routine: attivita' ricorrenti dette a parole («ogni lunedi' alle 8 fammi il punto»). Motore puro (kv), niente rete, niente IA.
Una routine non invia e non scrive: al momento giusto legge i dati di casa (punto, agenda, bollette...), ricorda, oppure
propone («e' ora: ...») e aspetta l'utente."""
import calendar
import json
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta

KV = 'routine'
MAX_ROUTINE = 20
GRAZIA = timedelta(hours=3)   # se Lio era spento: oltre questo ritardo l'appuntamento si salta, non si recupera
ORA_DEFAULT = '09:00'

GIORNI = ('lunedi', 'martedi', 'mercoledi', 'giovedi', 'venerdi', 'sabato', 'domenica')
NOMI_GIORNI = ('lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica')
_PARTI = {'mattina': '08:00', 'mattino': '08:00', 'mattine': '08:00', 'pranzo': '13:00', 'pomeriggio': '15:00',
          'pomeriggi': '15:00', 'sera': '19:00', 'sere': '19:00'}
_NUMERI = {'una': 1, 'due': 2, 'tre': 3, 'quattro': 4, 'cinque': 5, 'sei': 6, 'sette': 7, 'otto': 8, 'nove': 9, 'dieci': 10,
           'undici': 11, 'dodici': 12}


class ErroreRoutine(ValueError):
    pass


def _norm(s):
    """Minuscolo e senza accenti, STESSA lunghezza del testo: cosi' i pezzi trovati si tagliano anche dall'originale."""
    return ''.join((unicodedata.normalize('NFD', c)[0]) for c in s).lower()[:len(s)]


# ------------------------------------------------------------------ riconoscimento
_G = r'(?:%s|sabati|domeniche)' % '|'.join(GIORNI)
_P = r'(?:\s+(?:di\s+|la\s+|al\s+|in\s+)?(mattina|mattino|sera|pomeriggio))'

_RX_NO = re.compile(r'\bogni\s+(?:\d+|due|tre|quattro|cinque|sei|sette|otto|dieci|quindici|venti|trenta|altro|altra)\b|'
                    r'\bogni\s+(?:ora|minuto|anno|trimestre|bimestre|semestre)\b')
_RX_MESE = re.compile(r'\b(?:ogni mese,?\s+(?:il|al|il giorno)\s+(\d{1,2}|primo)|(?:il\s+)?(\d{1,2}|primo)\s+(?:di|del)\s+ogni\s+mese|'
                      r'ogni\s+(\d{1,2}|primo)\s+del\s+mese|il\s+(\d{1,2}|primo)\s+ogni\s+mese)\b')
_RX_FERIALI = re.compile(r'\b(?:(?:ogni giorno|tutti i giorni)\s+(?:feriale|feriali|lavorativo|lavorativi|da lunedi a venerdi)|'
                         r'(?:nei|i|ogni)\s+(?:giorni\s+)?(?:feriali|feriale|lavorativi)|(?:da|dal)\s+lunedi\s+(?:a|al)\s+venerdi)\b')
_RX_WEEKEND = re.compile(r'\b(?:ogni|tutti i|nel)\s+(?:weekend|week end|fine settimana)\b')
_RX_TUTTI = re.compile(r'\b(?:(?:ogni\s+giorno|tutti\s+i\s+giorni)' + _P + r'?|ogni\s+(mattina|mattino|sera|pomeriggio)|'
                       r'tutte\s+le\s+(mattine|sere)|tutti\s+i\s+(pomeriggi))\b')
_RX_GIORNI = re.compile(r'\b(?:ogni\s+settimana,?\s+(?:il\s+|la\s+|di\s+|al\s+)?|ogni\s+|tutti\s+i\s+|tutte\s+le\s+)'
                        r'(' + _G + r'(?:(?:\s*,\s*|\s+e\s+)(?:il\s+|la\s+|ogni\s+)?' + _G + r')*)' + _P + r'?')
_RX_ORA = re.compile(r"(?:\b(?:alle|ore)\s+(?:ore\s+)?|\ball'\s*)(\d{1,2}|%s)\b(?:\s*[:.]\s*(\d{2})\b|\s+e\s+(mezza|mezzo|un quarto|\d{1,2})\b)?"
                     r"(?:\s+(?:di|del|della)\s+(mattina|mattino|sera|pomeriggio))?" % '|'.join(_NUMERI))
_RX_MEZZO = re.compile(r'\b(?:a|al)\s+(mezzogiorno|mezzanotte)\b')

_LEAD = (r'(?:ricordami|ricordamelo|avvisami|fammi|dimmi|mandami|preparami|dammi|mostrami|controlla|riassumi|riassumimi|leggimi|'
         r'manda|invia|scrivi|paga|accendi|spegni|chiudi|apri|ordina|compra|aggiungi|segnami|programma|voglio|vorrei|crea)')
_RX_CORTESIA = re.compile(r'^\W*(?:lio[,:]?\s+)?(?:per favore\s+|allora\s+|ehi\s+)?')
_RX_DOMANDA = re.compile(r'^(?:quanto|quando|quale|quali|cosa|che|come|perche|chi|dove|ma\s+quanto|ricorda(?:ti)?\s+che)\b')


def _ricorrenza(n):
    """(campi, intervallo) della prima espressione di ripetizione trovata, oppure (None, None)."""
    m = _RX_MESE.search(n)
    if m:
        v = next(x for x in m.groups() if x)
        g = 1 if v == 'primo' else int(v)
        if not 1 <= g <= 31:
            raise ErroreRoutine('Il giorno del mese va da 1 a 31.')
        return {'mese_giorno': g, 'giorni': None, 'parte': None}, m.span()
    for rx, giorni in ((_RX_FERIALI, [0, 1, 2, 3, 4]), (_RX_WEEKEND, [5, 6])):
        m = rx.search(n)
        if m:
            return {'mese_giorno': None, 'giorni': giorni, 'parte': None}, m.span()
    m = _RX_TUTTI.search(n)
    if m:
        return {'mese_giorno': None, 'giorni': list(range(7)), 'parte': next((x for x in m.groups() if x), None)}, m.span()
    m = _RX_GIORNI.search(n)
    if m:
        nomi = re.findall(_G, m.group(1))
        idx = sorted({5 if x == 'sabati' else 6 if x == 'domeniche' else GIORNI.index(x) for x in nomi})
        return {'mese_giorno': None, 'giorni': idx, 'parte': m.group(2)}, m.span()
    return None, None


def _orario(n, parte):
    """('HH:MM', intervallo|None, detto_dall_utente)."""
    m = _RX_ORA.search(n)
    if m:
        h = _NUMERI.get(m.group(1)) or int(m.group(1))
        extra = m.group(3)
        mi = int(m.group(2)) if m.group(2) else (30 if extra in ('mezza', 'mezzo') else 15 if extra == 'un quarto' else int(extra or 0))
        quando = m.group(4) or parte
        if quando in ('sera', 'sere', 'pomeriggio', 'pomeriggi') and 1 <= h <= 11:
            h += 12
        if not (0 <= h <= 23 and 0 <= mi <= 59):
            raise ErroreRoutine('Non ho capito l\'orario.')
        return '%02d:%02d' % (h, mi), m.span(), True
    m = _RX_MEZZO.search(n)
    if m:
        return ('12:00' if m.group(1) == 'mezzogiorno' else '00:00'), m.span(), True
    if parte:
        return _PARTI[parte], None, True
    return ORA_DEFAULT, None, False


def riconosci(testo):
    """Frase -> {azione, tipo, giorni|mese_giorno, ora, ora_detta, frase} oppure None se non e' una richiesta ricorrente.
    Solleva ErroreRoutine se lo e' ma la cadenza non e' gestita."""
    frase = unicodedata.normalize('NFC', ' '.join(str(testo or '').split()))[:300]
    if not frase or frase.endswith('?'):
        return None
    n = _norm(frase)
    ini = _RX_CORTESIA.match(n).end()
    if _RX_DOMANDA.match(n[ini:]):
        return None
    if not re.match(r'(?:%s\b|ogni\b|tutti\b|tutte\b|nei\b|da lunedi\b|dal lunedi\b|nel fine\b|il (?:\d|primo)|alle\b)' % _LEAD, n[ini:]):
        return None
    if _RX_NO.search(n):
        raise ErroreRoutine('Per ora so ripetere ogni giorno, nei feriali, nel weekend, in certi giorni della settimana o un giorno del mese.')
    campi, dove = _ricorrenza(n)
    if not campi:
        if re.search(r'\bogni (?:settimana|mese)\b', n) and re.match(r'(?:%s\b|ogni\b)' % _LEAD, n[ini:]):
            raise ErroreRoutine('Dimmi anche il giorno: per esempio «ogni lunedì alle 8» o «il 5 di ogni mese».')
        return None
    n2 = n[:dove[0]] + ' ' * (dove[1] - dove[0]) + n[dove[1]:]
    ora, dove_ora, detta = _orario(n2, campi.pop('parte'))
    tagli = [(0, ini), dove] + ([dove_ora] if dove_ora else [])
    resto = ''.join(' ' if any(a <= i < b for a, b in tagli) else c for i, c in enumerate(frase))
    resto = ' '.join(resto.split()).strip(' ,.;:!-')
    rn = _norm(resto)
    m = re.match(r'(?:(?:voglio|vorrei)\s+(?:che\s+)?(?:tu\s+)?|programma:?\s+)', rn)
    if m:
        resto, rn = resto[m.end():], rn[m.end():]
    ricorda = False
    m = re.match(r'(?:ricordami|ricordamelo|segnami)\b[\s,]*(?:(?:di|che)\s+)?', rn)
    if m:
        ricorda, resto, rn = True, resto[m.end():], rn[m.end():]
    resto = resto.strip(' ,.;:!-')
    if len(resto) < 2:
        raise ErroreRoutine('Cosa devo fare? Per esempio «ogni lunedì alle 8 fammi il punto».')
    out = dict(campi, azione=resto[:160], ora=ora, ora_detta=detta, frase=frase)
    out['tipo'] = tipo_azione(resto, ricorda)
    return out


_RX_SCRIVE = re.compile(r'\b(?:manda|invia|inoltra|scrivi|rispondi|paga|compra|ordina|prenota|accendi|spegni|apri|chiudi|elimina|cancella|sposta|'
                        r'archivia|cestina|registra|aggiungi|trasferisci|disdici|attiva|disattiva|alza|abbassa|pubblica|condividi)(?:l[aeio]|gli)?\b')


def tipo_azione(azione, ricorda=False):
    """'promemoria', 'proposta' (qualunque cosa che scrive, invia, paga o comanda: non si esegue mai) o il nome di un rapporto di sola lettura."""
    if ricorda:
        return 'promemoria'
    t = _norm(azione)
    if _RX_SCRIVE.search(t):
        return 'proposta'
    for tipo, rx in (('punto', r'\b(?:il punto|punto della|riepilogo|riassunto|situazione|briefing)\b'),
                     ('bollette', r'\bbollett\w*'),
                     ('condominio', r'\bcondomini\w*'),
                     ('splitwise', r'\bsplitwise\b'),
                     ('manca', r'\b(?:cosa manca|manca in casa|da comprare|lista della spesa)\b'),
                     ('spese', r'\b(?:spese|speso|quanto ho speso)\b'),
                     ('sospeso', r'\b(?:in sospeso|pratiche|da fare|urgenze|cose aperte)\b'),
                     ('agenda', r'\b(?:agenda|appuntamenti|impegni|calendario)\b')):
        if re.search(rx, t):
            return tipo
    return 'promemoria'


# ------------------------------------------------------------------ quando
def _vale(r, d):
    if r.get('mese_giorno'):
        return d.day == min(r['mese_giorno'], calendar.monthrange(d.year, d.month)[1])
    return d.weekday() in (r.get('giorni') or [])


def _alle(r, d):
    h, m = r['ora'].split(':')
    return datetime(d.year, d.month, d.day, int(h), int(m))


def ultima_occorrenza(r, adesso):
    for i in range(0, 63):
        d = adesso.date() - timedelta(days=i)
        if _vale(r, d) and _alle(r, d) <= adesso:
            return _alle(r, d)
    return None


def prossima_occorrenza(r, adesso):
    for i in range(0, 63):
        d = adesso.date() + timedelta(days=i)
        if _vale(r, d) and _alle(r, d) > adesso:
            return _alle(r, d)
    return None


def quando_testo(r):
    if r.get('mese_giorno'):
        g = 'il %s di ogni mese' % ('primo' if r['mese_giorno'] == 1 else r['mese_giorno'])
    else:
        gg = r.get('giorni') or []
        if len(gg) == 7:
            g = 'ogni giorno'
        elif gg == [0, 1, 2, 3, 4]:
            g = 'nei giorni feriali'
        elif gg == [5, 6]:
            g = 'nel fine settimana'
        else:
            nomi = [NOMI_GIORNI[i] for i in gg]
            g = 'ogni ' + (', '.join(nomi[:-1]) + ' e ' + nomi[-1] if len(nomi) > 1 else nomi[0])
    return '%s alle %s' % (g, r['ora'])


def effetto_testo(tipo):
    if tipo == 'proposta':
        return 'Non faccio niente da solo: ti avviso e aspetto te.'
    if tipo == 'promemoria':
        return 'Te lo ricordo.'
    return 'Leggo i dati e ti preparo il messaggio in chat.'


# ------------------------------------------------------------------ archivio
class Routine:
    def __init__(self, kv_get, kv_set):
        self._get, self._set = kv_get, kv_set

    def elenco(self):
        try:
            d = json.loads(self._get(KV) or '[]')
        except (ValueError, TypeError):
            d = []
        return [r for r in d if isinstance(r, dict) and r.get('id')] if isinstance(d, list) else []

    def _salva(self, lst):
        self._set(KV, json.dumps(lst, ensure_ascii=False))

    def crea(self, dati, adesso):
        lst = self.elenco()
        if len(lst) >= MAX_ROUTINE:
            raise ErroreRoutine('Hai già %d routine: eliminane una.' % MAX_ROUTINE)
        chiave = lambda r: (_norm(r['azione']), r.get('giorni'), r.get('mese_giorno'), r['ora'])   # noqa: E731
        if any(chiave(r) == chiave(dati) for r in lst):
            raise ErroreRoutine('Questa routine c\'è già.')
        r = {k: dati.get(k) for k in ('azione', 'tipo', 'giorni', 'mese_giorno', 'ora', 'frase')}
        r.update(id='r' + uuid.uuid4().hex[:8], stato='attiva', creata=adesso.isoformat(timespec='seconds'),
                 da=adesso.isoformat(timespec='seconds'), ultima=None, ultimo_testo='')
        lst.append(r)
        self._salva(lst)
        return r

    def _cambia(self, rid, **campi):
        lst = self.elenco()
        for r in lst:
            if r['id'] == rid:
                r.update(campi)
                self._salva(lst)
                return r
        raise ErroreRoutine('Routine non trovata.')

    def pausa(self, rid):
        return self._cambia(rid, stato='pausa')

    def riprendi(self, rid, adesso):
        return self._cambia(rid, stato='attiva', da=adesso.isoformat(timespec='seconds'))   # niente arretrati

    def elimina(self, rid):
        lst = self.elenco()
        resto = [r for r in lst if r['id'] != rid]
        if len(resto) == len(lst):
            raise ErroreRoutine('Routine non trovata.')
        self._salva(resto)

    def esito(self, rid, testo):
        return self._cambia(rid, ultimo_testo=str(testo)[:1500])

    def dovute(self, adesso):
        """Le routine da eseguire adesso. Segna SUBITO l'appuntamento: anche se qualcosa poi fallisce non si ripete."""
        out, lst, cambiato = [], self.elenco(), False
        for r in lst:
            if r.get('stato') != 'attiva':
                continue
            occ = ultima_occorrenza(r, adesso)
            if not occ:
                continue
            s = occ.isoformat(timespec='seconds')
            if s <= str(r.get('da') or '') or s <= str(r.get('ultima') or ''):
                continue
            r['ultima'] = s
            cambiato = True
            if adesso - occ <= GRAZIA:
                out.append(dict(r))
        if cambiato:
            self._salva(lst)
        return out

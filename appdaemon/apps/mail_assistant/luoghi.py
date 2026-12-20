"""Promemoria legati a un luogo (zone di Home Assistant) e timer. Motore puro: lo stato resta in kv, nessuno storico degli spostamenti
(si guarda solo l'ultimo stato per riconoscere il passaggio e il promemoria, una volta scattato, si chiude)."""
import json
import re
import uuid
from datetime import datetime, timedelta

MAX_LUOGHI, MAX_PROMEMORIA, MAX_TIMER = 12, 30, 20
EVENTI = ('arrivo', 'partenza')
KV_ZONE, KV_PROM, KV_TIMER, KV_STATO = 'luoghi_zone', 'luoghi_promemoria', 'timer_attivi', 'luoghi_ultimo'


class ErroreLuoghi(Exception):
    pass


def _j(kv_get, k, d):
    try:
        v = json.loads(kv_get(k) or 'null')
        return v if isinstance(v, type(d)) else d
    except ValueError:
        return d


def _t(t, n=120):
    return re.sub(r'\s+', ' ', str(t or '')).strip()[:n]


class Luoghi:
    def __init__(self, kv_get, kv_set, adesso=datetime.now):
        self.g, self.s, self._adesso = kv_get, kv_set, adesso

    # zone: nome parlante -> entità zona di HA (o 'home')
    def zone(self):
        return _j(self.g, KV_ZONE, [])

    def zona_metti(self, nome, entita):
        nome, entita = _t(nome, 30), _t(entita, 60).lower()
        if not nome or not re.fullmatch(r'zone\.[a-z0-9_]+', entita):
            raise ErroreLuoghi('Serve un nome e una zona di Home Assistant (es. zone.home).')
        z = [x for x in self.zone() if x['nome'].lower() != nome.lower()]
        if len(z) >= MAX_LUOGHI:
            raise ErroreLuoghi('Troppi luoghi.')
        z.append({'nome': nome, 'zona': entita})
        self.s(KV_ZONE, json.dumps(z, ensure_ascii=False))
        return z

    def zona_togli(self, nome):
        z = [x for x in self.zone() if x['nome'].lower() != _t(nome, 30).lower()]
        self.s(KV_ZONE, json.dumps(z, ensure_ascii=False))
        return z

    def _zona_di(self, nome):
        n = _t(nome, 30).lower()
        for x in self.zone():
            if x['nome'].lower() == n:
                return x
        if n in ('casa', 'home'):
            return {'nome': 'Casa', 'zona': 'zone.home'}
        raise ErroreLuoghi('Non conosco il luogo «%s»: aggiungilo nei luoghi.' % _t(nome, 30))

    def prom(self):
        return _j(self.g, KV_PROM, [])

    def prom_proponi(self, testo, luogo, evento='arrivo'):
        """Costruisce la proposta (non salva): la conferma la dà l'utente."""
        testo = _t(testo, 160)
        if not testo:
            raise ErroreLuoghi('Cosa devo ricordarti?')
        if evento not in EVENTI:
            raise ErroreLuoghi('Evento non valido.')
        z = self._zona_di(luogo)
        return {'testo': testo, 'luogo': z['nome'], 'zona': z['zona'], 'evento': evento}

    def prom_crea(self, p):
        lst = self.prom()
        if len([x for x in lst if x.get('attivo')]) >= MAX_PROMEMORIA:
            raise ErroreLuoghi('Troppi promemoria di luogo attivi.')
        x = {'id': 'l' + uuid.uuid4().hex[:6], 'testo': p['testo'], 'luogo': p['luogo'], 'zona': p['zona'], 'evento': p['evento'],
             'attivo': True, 'creato': self._adesso().isoformat(timespec='seconds')}
        lst.append(x)
        self.s(KV_PROM, json.dumps(lst, ensure_ascii=False))
        return x

    def prom_togli(self, pid):
        lst = [x for x in self.prom() if x['id'] != pid]
        self.s(KV_PROM, json.dumps(lst, ensure_ascii=False))
        return lst

    def valuta(self, persona, stato_nuovo):
        """`stato_nuovo` = stato di HA della persona/tracker ('home', 'not_home' o nome della zona). Ritorna i promemoria scattati.
        Si memorizza solo l'ultimo stato (un valore), mai una cronologia."""
        prima = self.g(KV_STATO + ':' + persona)
        self.s(KV_STATO + ':' + persona, str(stato_nuovo)[:40])
        if prima is None or prima == stato_nuovo:
            return []
        lst = self.prom()
        scattati = []
        for x in lst:
            if not x.get('attivo'):
                continue
            nome_zona = x['zona'].split('.', 1)[1]
            arrivo = stato_nuovo == nome_zona and prima != nome_zona
            partenza = prima == nome_zona and stato_nuovo != nome_zona
            if (x['evento'] == 'arrivo' and arrivo) or (x['evento'] == 'partenza' and partenza):
                x['attivo'] = False
                x['scattato'] = self._adesso().isoformat(timespec='seconds')
                scattati.append(dict(x))
        if scattati:
            ids = {x['id'] for x in scattati}
            self.s(KV_PROM, json.dumps([x for x in lst if x['id'] not in ids], ensure_ascii=False))   # chiuso = cancellato, nessuno storico
        return scattati

    # timer
    def timer(self):
        return _j(self.g, KV_TIMER, [])

    def timer_crea(self, minuti, etichetta=''):
        try:
            m = float(minuti)
        except (TypeError, ValueError):
            raise ErroreLuoghi('Quanti minuti?')
        if not (0.5 <= m <= 24 * 60):
            raise ErroreLuoghi('Un timer va da mezzo minuto a 24 ore.')
        lst = self.timer()
        if len(lst) >= MAX_TIMER:
            raise ErroreLuoghi('Troppi timer attivi.')
        t = {'id': 't' + uuid.uuid4().hex[:6], 'etichetta': _t(etichetta, 40) or 'Timer',
             'scade': (self._adesso() + timedelta(minutes=m)).isoformat(timespec='seconds')}
        lst.append(t)
        self.s(KV_TIMER, json.dumps(lst))
        return t

    def timer_togli(self, tid):
        lst = [x for x in self.timer() if x['id'] != tid]
        self.s(KV_TIMER, json.dumps(lst))
        return lst

    def timer_scaduti(self):
        n = self._adesso().isoformat(timespec='seconds')
        lst = self.timer()
        sc = [x for x in lst if x['scade'] <= n]
        if sc:
            self.s(KV_TIMER, json.dumps([x for x in lst if x['scade'] > n]))
        return sc

    def timer_rimanda(self, tid, minuti=10):
        for x in self.timer():
            if x['id'] == tid:
                return None
        return self.timer_crea(minuti, 'Rimandato')


def minuti_da_testo(testo):
    """'10 minuti', 'mezz'ora', '1 ora e 30', '45 sec' -> minuti (float) o None."""
    t = str(testo or '').lower()
    if re.search(r'mezz.?ora', t):
        return 30.0
    tot, trovato = 0.0, False
    for n, u in re.findall(r'(\d+(?:[.,]\d+)?)\s*(ore|ora|h|minuti|minuto|min|m|secondi|secondo|sec|s)\b', t):
        v = float(n.replace(',', '.'))
        tot += v * 60 if u in ('ore', 'ora', 'h') else v / 60 if u in ('secondi', 'secondo', 'sec', 's') else v
        trovato = True
    m = re.search(r'ora e (\d{1,2})\b(?!\s*(?:ore|ora|h|min|m|sec|s))', t)
    if m and trovato:
        tot += float(m.group(1))
    return tot if trovato and tot > 0 else None


KV_SVEGLIE = 'sveglie_coda'
MAX_SVEGLIE = 10


def sveglia_chiedi(kv_get, kv_set, ora, etichetta='Sveglia', adesso=datetime.now):
    """Mette in coda una sveglia VERA di iOS: la crea il Comando rapido di Apple quando passa a prenderla (Lio da solo non può)."""
    m = re.fullmatch(r'\s*(\d{1,2})[:.](\d{2})\s*', str(ora or ''))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ErroreLuoghi('Dimmi l\'ora come 06:45.')
    lst = _j(kv_get, KV_SVEGLIE, [])
    if len(lst) >= MAX_SVEGLIE:
        raise ErroreLuoghi('Ci sono già troppe sveglie in attesa.')
    x = {'id': 's' + uuid.uuid4().hex[:6], 'ora': '%02d:%s' % (int(m.group(1)), m.group(2)), 'etichetta': _t(etichetta, 30) or 'Sveglia',
         'chiesta': adesso().isoformat(timespec='seconds')}
    lst.append(x)
    kv_set(KV_SVEGLIE, json.dumps(lst))
    return x


def sveglie_in_coda(kv_get):
    return _j(kv_get, KV_SVEGLIE, [])


def sveglie_fatte(kv_get, kv_set, ids):
    ids = {str(i)[:12] for i in (ids or []) if isinstance(i, str)}
    lst = [x for x in sveglie_in_coda(kv_get) if x['id'] not in ids]
    kv_set(KV_SVEGLIE, json.dumps(lst))
    return lst

"""Benessere (salute e sonno), luoghi e timer. I dati di salute non passano mai da IA esterne, altoparlanti, pagine condivise o memoria:
i comandi `salute_*` sono esclusi dall'orchestratore e dal Controllo di uscita (categoria «benessere» sempre rifiutata)."""
import json
import os
import re
from datetime import datetime

import luoghi as LU
import salute as SA
from moduli import Comando, Modulo, LETTURA, SCRITTURA

SORGENTI_HA_AMMESSE = {'passi': ('attivita', 0, 100000)}      # sensori dell'app Home Assistant letti dal Raspberry (solo se c'e' il consenso)


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _gestisci(f):
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            return _ok(f(self, a))
        except (SA.ErroreSalute, LU.ErroreLuoghi) as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


def _conferma(a):
    if a.get('conferma') is not True:
        raise SA.ErroreSalute('Serve la tua conferma.')


class SaluteMixin:
    def _sal(self):
        s = self.__dict__.get('_sal_obj')
        if s is None:
            base = self._dir_dati() if hasattr(self, '_dir_dati') else None
            if not base:
                raise SA.ErroreSalute('Cartella dati non disponibile.')
            s = SA.Salute(SA.Archivio(os.path.join(base, 'benessere')))
            self.__dict__['_sal_obj'] = s
        return s

    def _luo(self):
        return LU.Luoghi(self.db.kv_get, self.db.kv_set, datetime.now)

    # ----- Benessere
    @_gestisci
    def salute_stato(self, a):
        """Stato di Benessere: acceso/spento, consensi, dispositivi, durata."""
        return self._sal().stato()

    @_gestisci
    def salute_imposta(self, a):
        """Accende/spegne Benessere, consensi per categoria, durata di conservazione."""
        _conferma(a)
        return self._sal().imposta(a.get('attivo'), a.get('consensi'), a.get('ritenzione'))

    @_gestisci
    def salute_dispositivo_nuovo(self, a):
        """Crea il token del Comando rapido: si vede UNA volta."""
        _conferma(a)
        return self._sal().nuovo_dispositivo(a.get('nome'))

    @_gestisci
    def salute_dispositivo_togli(self, a):
        _conferma(a)
        return self._sal().togli_dispositivo(a.get('id'))

    @_gestisci
    def salute_cancella_tutto(self, a):
        """Cancella tutte le misure, i consensi e i token."""
        _conferma(a)
        return self._sal().cancella_tutto()

    @_gestisci
    def salute_riepilogo(self, a):
        s = self._sal()
        if not s.stato()['attivo']:
            raise SA.ErroreSalute('Benessere è spento.')
        return s.riepilogo()

    @_gestisci
    def salute_sorgenti_imposta(self, a):
        """Collega sensori dell'app Home Assistant (es. passi). Solo categorie con consenso."""
        _conferma(a)
        m = {}
        for k, v in (a.get('sorgenti') or {}).items():
            if k in SORGENTI_HA_AMMESSE and isinstance(v, str) and re.fullmatch(r'sensor\.[a-z0-9_]+', v):
                m[k] = v
        self.db.kv_set('salute_sorgenti', json.dumps(m))
        return {'sorgenti': m}

    # ----- ricezione dal Comando rapido (rotta esterna, solo rete Tailscale)
    def salute_rotta(self, dati, intestazioni, ip):
        try:
            s = self._sal()
        except SA.ErroreSalute:
            return _err('Non disponibile.'), 503
        if isinstance(dati, dict) and 'coda' in dati:      # sveglie vere di iOS: il Comando le legge e le crea
            did, _d, rif = s.autorizza(dati, ip)
            if rif:
                return rif
            if dati['coda'] != 'sveglie' or set(dati) - {'token', 'coda', 'fatte'}:
                return _err('Dati non validi.'), 400
            if 'fatte' in dati:
                if not isinstance(dati['fatte'], list) or len(dati['fatte']) > LU.MAX_SVEGLIE:
                    return _err('Dati non validi.'), 400
                LU.sveglie_fatte(self.db.kv_get, self.db.kv_set, dati['fatte'])
            return _ok({'sveglie': LU.sveglie_in_coda(self.db.kv_get)}), 200
        return s.ricevi(dati, ip)

    # ----- luoghi, promemoria di luogo, timer, sveglie
    @_gestisci
    def luoghi_stato(self, a):
        l = self._luo()
        return {'zone': l.zone(), 'promemoria': l.prom(), 'timer': l.timer(), 'sveglie': LU.sveglie_in_coda(self.db.kv_get),
                'tracker': self.db.kv_get('luoghi_tracker') or ''}

    @_gestisci
    def luoghi_zona_metti(self, a):
        _conferma(a)
        return {'zone': self._luo().zona_metti(a.get('nome'), a.get('zona'))}

    @_gestisci
    def luoghi_zona_togli(self, a):
        _conferma(a)
        return {'zone': self._luo().zona_togli(a.get('nome'))}

    @_gestisci
    def luoghi_tracker_imposta(self, a):
        """La persona di Home Assistant (person.xxx) da seguire per i promemoria di luogo."""
        _conferma(a)
        t = str(a.get('entita') or '').lower()
        if t and not re.fullmatch(r'(person|device_tracker)\.[a-z0-9_]+', t):
            raise LU.ErroreLuoghi('Serve un\'entità person.* o device_tracker.*')
        self.db.kv_set('luoghi_tracker', t)
        return {'tracker': t}

    @_gestisci
    def promemoria_luogo_proponi(self, a):
        return self._luo().prom_proponi(a.get('testo'), a.get('luogo'), a.get('evento') or 'arrivo')

    @_gestisci
    def promemoria_luogo_crea(self, a):
        _conferma(a)
        l = self._luo()
        return l.prom_crea(l.prom_proponi(a.get('testo'), a.get('luogo'), a.get('evento') or 'arrivo'))

    @_gestisci
    def promemoria_luogo_togli(self, a):
        return {'promemoria': self._luo().prom_togli(str(a.get('id') or ''))}

    @_gestisci
    def timer_stato(self, a):
        return {'timer': self._luo().timer()}

    @_gestisci
    def timer_crea(self, a):
        m = a.get('minuti')
        if m is None:
            m = LU.minuti_da_testo(a.get('testo'))
        return self._luo().timer_crea(m, a.get('etichetta') or '')

    @_gestisci
    def timer_togli(self, a):
        return {'timer': self._luo().timer_togli(str(a.get('id') or ''))}

    @_gestisci
    def sveglia_chiedi(self, a):
        """Mette in coda una sveglia vera di iOS (la crea il Comando rapido)."""
        _conferma(a)
        return LU.sveglia_chiedi(self.db.kv_get, self.db.kv_set, a.get('ora'), a.get('etichetta') or 'Sveglia')

    # ----- giro periodico (ogni minuto): timer scaduti, persona nei luoghi, sensori HA (ogni ora)
    def salute_giro(self, kwargs=None):
        try:
            l = self._luo()
            for t in l.timer_scaduti():
                self.notify(t['etichetta'], 'Il timer è scaduto.', tag='timer_' + t['id'], urgente=True,
                            data={'actions': [{'action': 'LIO_TIMER_RIMANDA_' + t['id'], 'title': 'Tra 10 minuti'},
                                              {'action': 'LIO_TIMER_FINE', 'title': 'Ok'}]})
            tr = self.db.kv_get('luoghi_tracker')
            if tr and l.prom():
                stato = self.get_state(tr)
                if stato and stato not in ('unknown', 'unavailable'):
                    for x in l.valuta(tr, stato):
                        self.notify('Promemoria', x['testo'], tag='luogo_' + x['id'], urgente=True)
            self._salute_sensori_ha()
        except Exception as e:      # noqa: BLE001  un guasto qui non deve fermare il resto
            try:
                self.log('salute_giro: %s' % type(e).__name__)
            except Exception:       # noqa: BLE001
                pass

    def _salute_sensori_ha(self):
        try:
            m = json.loads(self.db.kv_get('salute_sorgenti') or '{}')
        except ValueError:
            return
        if not m:
            return
        s = self._sal()
        st = s.stato()
        ora_chiave = datetime.now().strftime('%Y-%m-%d %H')
        if not st['attivo'] or self.db.kv_get('salute_ha_ultimo') == ora_chiave:
            return
        self.db.kv_set('salute_ha_ultimo', ora_chiave)
        dati = {}
        for campo, ent in m.items():
            cat, lo, hi = SORGENTI_HA_AMMESSE[campo]
            if not st['consensi'].get(cat):
                continue
            try:
                v = float(self.get_state(ent))
            except (TypeError, ValueError):
                continue
            if lo <= v <= hi:
                dati[campo] = int(v)
        if dati:
            d = s.a.leggi()
            d.setdefault('giorni', {}).setdefault(datetime.now().date().isoformat(), {}).update(dati)
            s.a.scrivi(d)

    def salute_azione(self, event_name, data, kwargs=None):
        """Bottoni della notifica del timer."""
        a = str((data or {}).get('action') or '')
        m = re.fullmatch(r'LIO_TIMER_RIMANDA_(t[0-9a-f]{6})', a)
        if m:
            try:
                self._luo().timer_crea(10, 'Timer rimandato')
            except LU.ErroreLuoghi:
                pass

    # ----- chat: «tra 10 minuti avvisami», «quando arrivo a casa ricordami di…» (nessun dato di salute passa dalla chat)
    _RX_TIMER = re.compile(r'^(?:imposta|metti|avvia|fai partire)\s+(?:un\s+)?timer\s+(?:di|da|per)\s+(.{2,30}?)(?:\s+per\s+(.{2,30}?))?\W*$|'
                           r'^(?:avvisami|ricordamelo|svegliami)\s+tra\s+(.{2,20}?)(?:\s+(?:di|che)\s+(.{2,40}?))?\W*$', re.I)
    _RX_LUOGO = re.compile(r'^(?:quando|appena)\s+(arrivo|torno|sono|esco)\s+(?:a|da|in|al|alla|dal|dalla)?\s*(casa|[\w\' ]{2,25}?)\s*,?\s*'
                           r'(?:ricordami|avvisami|ricordati)\s+(?:di\s+|che\s+)?(.{3,140}?)\W*$', re.I)

    def _chat_luogo_timer(self, t):
        m = self._RX_TIMER.match(t)
        if m:
            durata = m.group(1) or m.group(3)
            etic = m.group(2) or m.group(4) or ''
            minuti = LU.minuti_da_testo(durata)
            if minuti is None:
                return None
            try:
                x = self._luo().timer_crea(minuti, etic)
            except LU.ErroreLuoghi as e:
                return str(e)
            return 'Timer partito: «%s», tra %s.' % (x['etichetta'], _durata(minuti))
        m = self._RX_LUOGO.match(t)
        if m:
            evento = 'partenza' if m.group(1).lower() == 'esco' else 'arrivo'
            try:
                p = self._luo().prom_proponi(m.group(3), m.group(2).strip(), evento)
            except LU.ErroreLuoghi as e:
                return str(e)
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'luogo', 'p': p}))
            return 'Ti ricordo «%s» quando %s %s. Tengo solo questo promemoria, non i tuoi spostamenti. Rispondi sì per confermare.' % (
                p['testo'], 'esci da' if evento == 'partenza' else 'arrivi a', p['luogo'])
        return None

    def _luogo_conferma(self, p):
        try:
            self._perm_controlla('promemoria_luogo_crea', 'utente')
            self._luo().prom_crea(p['p'])
        except LU.ErroreLuoghi as e:
            return str(e)
        except Exception as e:      # noqa: BLE001  (NonPermesso)
            return getattr(e, 'messaggio', None) or 'Non posso farlo adesso.'
        return 'Fatto, ti avviso io.'


def _durata(m):
    if m >= 60:
        h, r = divmod(int(round(m)), 60)
        return '%d h%s' % (h, (' %d min' % r) if r else '')
    return '%d min' % int(round(m)) if m >= 1 else '%d secondi' % int(round(m * 60))


def modulo_salute(app):
    c = Comando
    return Modulo('salute', [
        c('salute_stato', app.salute_stato, LETTURA, descrizione='Stato di Benessere'),
        c('salute_riepilogo', app.salute_riepilogo, LETTURA, descrizione='Medie e suggerimenti di Benessere'),
        c('salute_imposta', app.salute_imposta, SCRITTURA, conferma=True, descrizione='Accende Benessere e imposta consensi e durata'),
        c('salute_dispositivo_nuovo', app.salute_dispositivo_nuovo, SCRITTURA, conferma=True, descrizione='Crea il codice per il Comando rapido'),
        c('salute_dispositivo_togli', app.salute_dispositivo_togli, SCRITTURA, conferma=True, descrizione='Scollega un dispositivo'),
        c('salute_cancella_tutto', app.salute_cancella_tutto, SCRITTURA, conferma=True, descrizione='Cancella tutti i dati di Benessere'),
        c('salute_sorgenti_imposta', app.salute_sorgenti_imposta, SCRITTURA, conferma=True, descrizione='Collega sensori dell\'app Home Assistant'),
        c('luoghi_stato', app.luoghi_stato, LETTURA, descrizione='Luoghi, promemoria di luogo, timer e sveglie'),
        c('luoghi_zona_metti', app.luoghi_zona_metti, SCRITTURA, conferma=True, descrizione='Aggiunge un luogo'),
        c('luoghi_zona_togli', app.luoghi_zona_togli, SCRITTURA, conferma=True, descrizione='Toglie un luogo'),
        c('luoghi_tracker_imposta', app.luoghi_tracker_imposta, SCRITTURA, conferma=True, descrizione='Persona da seguire per i luoghi'),
        c('promemoria_luogo_proponi', app.promemoria_luogo_proponi, LETTURA, descrizione='Prepara un promemoria di luogo'),
        c('promemoria_luogo_crea', app.promemoria_luogo_crea, SCRITTURA, conferma=True, descrizione='Crea un promemoria di luogo'),
        c('promemoria_luogo_togli', app.promemoria_luogo_togli, SCRITTURA, descrizione='Toglie un promemoria di luogo'),
        c('timer_stato', app.timer_stato, LETTURA, descrizione='Timer attivi'),
        c('timer_crea', app.timer_crea, SCRITTURA, descrizione='Avvia un timer'),
        c('timer_togli', app.timer_togli, SCRITTURA, descrizione='Ferma un timer'),
        c('sveglia_chiedi', app.sveglia_chiedi, SCRITTURA, conferma=True, descrizione='Chiede una sveglia vera di iOS (la crea il Comando rapido)'),
    ], 'Benessere, luoghi e timer (i dati di salute restano sul Raspberry)')

"""Controlli sulla casa: i motori (regole di Home Assistant, elettrodomestici, clima) leggono stati e storico, e quello che
trovano diventa una proposta da approvare. Mixin di MailAssistant (parla con Home Assistant).

Regole ferme: in sola lettura su Home Assistant; i motori non comandano niente; l'approvazione registra solo che hai preso
in carico il rilievo (l'azione dei motori e' un testo, non un comando). Livello di autonomia: 'prudente'."""
import json
from datetime import datetime, timedelta, timezone

import motore_elettrodomestici as ME
import motore_regole as MR
from moduli import Comando, Modulo, LETTURA, SCRITTURA
CERT_ORD = {'certo': 0, 'probabile': 1, 'incerto': 2}
from proposte import MODALITA_PRUDENTE, Proposte, REVERSIBILI, SEMPRE_CONFERMA

DOMINIO = 'casa'
KV_VISTI = 'controlli_visti'
PAUSA_ORE = {1: 72, 2: 72, 3: 12}   # dopo una proposta non la rifaccio prima di cosi' tante ore (per gravita')

# Cosa guardare. Aggiungere un controllo = aggiungere una riga (le entita' mancanti vengono saltate).
PORTE = [('binary_sensor.frigorifero_porta', 'Frigorifero')]
SENSORI_TEMP = [('sensor.temperatura_frigorifero', 'Temperatura frigorifero'), ('sensor.temperatura_freezer', 'Temperatura congelatore')]
CLIMA_FINESTRA = [('climate.alaska_climatecontrol', 'binary_sensor.finestra_soggiorno', 'Soggiorno'),
                  ('climate.pingu_climatecontrol', 'binary_sensor.finestra_camera_da_letto', 'Camera da letto')]

# Consumo di fondo notturno: (entita' di potenza in W, nome). Si confronta l'ultima notte con le precedenti (ultimi 7 giorni).
POTENZA_FONDO = [('sensor.antibagno_scaldabagno_ariston_instantaneous_power', 'Scaldabagno Ariston')]
FONDO_GIORNI = 7
FUSO = 'Europe/Rome'

# 'Ciclo dimenticato' da potenza: (entita' di potenza in W, nome). VUOTA: in Home Assistant oggi non c'e' nessun sensore di
# potenza della lavatrice (solo l'energia in kWh). Se un giorno ci sara' una presa smart con misura, basta aggiungere qui
# la riga, ad esempio: ('sensor.presa_lavatrice_power', 'Lavatrice').
LAVATRICI_POTENZA = []

# 'Bucato da stendere' desunto dall'energia (kWh, contatore che si azzera a mezzanotte): (entita' energia, nome).
LAVATRICI_ENERGIA = [('sensor.lavatrice_energy_today', 'Lavatrice')]


# Robot aspirapolvere (Roborock): il robot, il sensore con la fine dell'ultima pulizia e lo script di Home Assistant
# che fa partire la pulizia generale (legge tipo e intensita' dai selettori della dashboard del robot).
ROBOT = 'vacuum.soggiorno_s7_maxv'
ROBOT_ULTIMO_AVVIO = 'sensor.soggiorno_s7_maxv_inizio_dell_ultima_pulizia'
PERSONA = 'person.rl_home'                    # Riccardo
PERSONA_NON_FUORI = ('home', 'lavoro')        # stati (minuscoli) in cui NON chiedo: a casa o nella zona Lavoro
ROBOT_SCRIPT = 'script.robot_pulisci_tutta_casa'
ROBOT_SELETTORI = ('input_select.tipo_pulizia_robot', 'input_select.intensita_pulizia_robot')
# Impostazione automatica: se tipo o intensita' non sono scelti nella dashboard del robot, prima di partire li imposto io.
ROBOT_DEFAULT = {'input_select.tipo_pulizia_robot': 'Aspira e lava', 'input_select.intensita_pulizia_robot': 'Balanced'}
ROBOT_ORA_DA, ROBOT_ORA_A = 9, 21   # chiedo solo tra le 9 e le 21 (ora locale)
ROBOT_FERMO = ('docked', 'idle', 'paused')   # stati in cui si puo' proporre di farlo partire

# Catalogo dei controlli modificabili dal pannello. Ogni soglia: (chiave, etichetta, default, minimo, massimo, unita').
# Lo stato scelto dall'utente (attivo e soglie) sta in kv 'controlli_config'; qui ci sono solo i valori di fabbrica.
KV_CONFIG = 'controlli_config'
CATALOGO = [
    {'id': 'regole_ferme', 'nome': 'Regole di Home Assistant ferme', 'area': 'regole', 'attivo': True,
     'descrizione': 'Automazioni spente, mai scattate, non disponibili o ferme da troppo tempo.',
     'soglie': [('giorni', 'Giorni senza scattare', 45, 14, 180, 'giorni')]},
    {'id': 'porta_frigo', 'nome': 'Porta del frigo aperta', 'area': 'frigo', 'attivo': True,
     'descrizione': 'Avvisa se la porta del frigorifero resta aperta troppo a lungo.',
     'soglie': [('minuti', 'Minuti di porta aperta', 3, 1, 30, 'min')]},
    {'id': 'sensori_frigo', 'nome': 'Sensori di temperatura del frigo', 'area': 'frigo', 'attivo': True,
     'descrizione': 'Segnala se i sensori di frigorifero e congelatore non misurano piu\'.', 'soglie': []},
    {'id': 'clima_finestra', 'nome': 'Clima acceso con finestra aperta', 'area': 'clima', 'attivo': True,
     'descrizione': 'Il climatizzatore lavora mentre la finestra della stanza e\' aperta.',
     'soglie': [('minuti', 'Minuti di finestra aperta', 10, 3, 60, 'min')]},
    {'id': 'consumo_fondo', 'nome': 'Consumo di fondo notturno', 'area': 'energia', 'attivo': True,
     'descrizione': 'Confronta il consumo minimo dell\'ultima notte con le notti precedenti.',
     'soglie': [('percentuale', 'Aumento rispetto al solito', 40, 20, 200, '%'),
                ('watt', 'Watt minimi di scarto', 50, 10, 300, 'W')]},
    {'id': 'bucato_dimenticato', 'nome': 'Bucato dimenticato', 'area': 'elettrodomestici', 'attivo': True,
     'descrizione': 'La lavatrice ha finito il ciclo da un po\' e il bucato e\' ancora dentro.',
     'soglie': [('minuti', 'Minuti dalla fine del ciclo', 30, 10, 240, 'min')]},
    {'id': 'robot_pulizia', 'nome': 'Pulizia con il robot', 'area': 'elettrodomestici', 'attivo': True,
     'descrizione': 'Se il robot non parte da un po\' e non sei ne\' a casa ne\' al lavoro, ti chiede se farlo partire. Parte solo se confermi.',
     'soglie': [('ore', 'Ore dall\'ultimo avvio', 12, 1, 168, 'h'),
                ('minuti_fuori', 'Minuti fuori da casa e lavoro', 45, 10, 240, 'min'),
                ('ora_da', 'Non chiedermelo prima delle', 9, 0, 23, 'h'),
                ('ora_a', 'Non chiedermelo dopo le', 21, 1, 24, 'h')]},
]
# Controlli aggiuntivi a "plugin": ogni modulo elencato (se esiste) espone
#   CATALOGO = [ {id, nome, area, attivo, descrizione, soglie:[(chiave, etichetta, default, min, max, unita)]} ]
#   rilievi(app, adesso, attivi) -> [ {controllo, dominio ('casa' di default; 'soldi','posta','documenti','sistema'), tipo, titolo, dettaglio, gravita(1-3), fonte, entita?, azione?} ]
# `attivi` = {id_controllo: {soglia: valore}} dei soli controlli accesi del modulo. Un plugin che fallisce non ferma gli altri.
PLUGIN_NOMI = ('controlli_casa_extra', 'controlli_sistema', 'controlli_soldi', 'controlli_posta', 'controlli_documenti', 'controlli_pratiche')
PLUGIN = []
for _n in PLUGIN_NOMI:
    try:
        PLUGIN.append(__import__(_n))
    except ImportError:
        pass
for _p in PLUGIN:
    CATALOGO.extend(c for c in _p.CATALOGO if c['id'] not in {x['id'] for x in CATALOGO})
CATALOGO_PER_ID = {c['id']: c for c in CATALOGO}
AREE = ('frigo', 'clima', 'energia', 'elettrodomestici', 'regole', 'sistema', 'soldi', 'posta', 'documenti', 'pratiche')


def _epoch(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except (ValueError, TypeError):
        return None


def serie_da_storia(storia):
    """Risposta di get_history (lista di liste di dict {state,last_changed}) -> [(epoch, stato)]."""
    righe = storia[0] if storia and isinstance(storia[0], list) else (storia or [])
    out = []
    for r in righe:
        if isinstance(r, dict):
            t = _epoch(r.get('last_changed') or r.get('last_updated'))
            if t is not None:
                out.append((t, r.get('state')))
    return out


def minimi_notturni_per_notte(serie, tz=FUSO):
    """[(data_locale, minimo_W)] in ordine di data: un minimo (mediana 01:00-05:00) per ogni notte che ha campioni."""
    zona = ME.ZoneInfo(tz) if ME.ZoneInfo else timezone.utc
    per_data = {}
    for t, v in ME._pulisci(serie, ME._numero):
        per_data.setdefault(datetime.fromtimestamp(t, zona).date(), []).append((t, v))
    out = []
    for d in sorted(per_data):
        m = ME.minimo_notturno(per_data[d], tz)
        if m is not None:
            out.append((d, m))
    return out


def fondo_anomalo(serie, tz=FUSO, min_notti=3, soglia_perc=40.0, soglia_w=50.0):
    """Consumo di fondo: la notte piu' recente contro le notti precedenti della stessa serie (lista vuota se i dati non bastano)."""
    notti = minimi_notturni_per_notte(serie, tz)
    if len(notti) < min_notti + 1:
        return []
    ultima = notti[-1][0]
    serie_ultima = [(t, v) for t, v in ME._pulisci(serie, ME._numero)
                    if datetime.fromtimestamp(t, ME.ZoneInfo(tz) if ME.ZoneInfo else timezone.utc).date() == ultima]
    return ME.consumo_di_fondo(serie_ultima, [m for _, m in notti[:-1]], tz, min_notti=min_notti,
                               soglia_perc=soglia_perc, soglia_w=soglia_w)


def lavatrice_fine_ciclo_da_energia(serie_kwh, adesso, ore=6, quiete_min=30, soglia_kwh=0.1):
    """'Bucato da stendere' solo dalla serie energetica (kWh, azzerata a mezzanotte): se l'energia e' salita nelle ultime
    `ore` ore (almeno `soglia_kwh`) e poi e' rimasta ferma da oltre `quiete_min` minuti, il ciclo e' PROBABILMENTE finito.
    Non conosce lo stato reale della macchina: per questo la gravita' e' 2 e il dettaglio dice 'probabile'."""
    serie = ME._pulisci(serie_kwh, ME._numero)
    adesso = float(adesso)
    if len(serie) < 2:
        return []
    salite = []                                   # (t, aumento in kWh)
    for (_, v0), (t1, v1) in zip(serie, serie[1:]):
        aumento = v1 - v0 if v1 >= v0 else v1     # un calo e' l'azzeramento di mezzanotte: conta solo il nuovo
        if aumento > 0:
            salite.append((t1, aumento))
    recenti = [(t, a) for t, a in salite if adesso - ore * 3600 <= t <= adesso]
    if not recenti:
        return []
    ultimo = recenti[-1][0]
    totale = sum(a for _, a in recenti)
    ferma = adesso - ultimo
    if totale < soglia_kwh or ferma <= quiete_min * 60:
        return []
    valore_ultimo = [v for t, v in serie if t == ultimo][-1]
    if serie[-1][0] > ultimo and serie[-1][1] != valore_ultimo:
        return []                                  # dopo l'ultimo aumento il valore e' cambiato (es. azzeramento): non e' 'fermo'
    return [ME._rilievo(
        'bucato_da_stendere:%d' % ultimo, 'bucato_da_stendere', 'Bucato da stendere (probabile)',
        'Probabile: l\'energia della lavatrice e\' salita di circa %.2f kWh nelle ultime ore e poi e\' ferma da %s, '
        'quindi il ciclo e\' verosimilmente finito. Lo deduco solo dal contatore dell\'energia, non dallo stato '
        'della macchina: se non sai di averla usata, ignora.' % (totale, ME._fmt_durata(ferma)),
        2, {'energia_kwh': round(totale, 3), 'ultimo_aumento': ultimo, 'ferma_s': ferma, 'probabile': True})]


def robot_da_pulire(stato_robot, ultimo_avvio, adesso, ore=12, persona=None, persona_dal=None, minuti_fuori=45,
                    ora_da=ROBOT_ORA_DA, ora_a=ROBOT_ORA_A, tz=FUSO):
    """Rilievi sul robot: serve a decidere se chiedere di farlo partire. Puro (nessun accesso a Home Assistant).
    Chiede solo se il robot e' fermo, l'ultima pulizia e' stata avviata da almeno `ore` ore e tu non sei ne' a casa
    ne' nella zona Lavoro da almeno `minuti_fuori` minuti, e solo tra `ora_da` e `ora_a` (ora locale). Nel dubbio (stato o orario non noti) non chiede."""
    if str(stato_robot or '').lower() not in ROBOT_FERMO:
        return []
    zona = ME.ZoneInfo(tz) if ME.ZoneInfo else timezone.utc
    if not ora_da <= adesso.astimezone(zona).hour < ora_a:
        return []   # di notte non disturbo
    t = _epoch(ultimo_avvio)
    if t is None or (adesso.timestamp() - t) < ore * 3600:
        return []
    if not persona or str(persona).lower() in PERSONA_NON_FUORI or str(persona).lower() in ('unknown', 'unavailable'):
        return []
    dal = _epoch(persona_dal)
    if dal is None or (adesso.timestamp() - dal) < minuti_fuori * 60:
        return []
    h = int((adesso.timestamp() - t) // 3600)
    return [{'tipo': 'robot_pulizia', 'titolo': 'Faccio partire il robot per la pulizia della casa?', 'gravita': 1,
             'dettaglio': 'Il robot non parte da %d ore e non sei a casa ne\' al lavoro da almeno %d minuti. '
                          'Se confermi avvio la pulizia generale della casa.' % (h, minuti_fuori),
             'azione': {'comando': 'robot_avvia', 'args': {}}}]


class ControlliMixin:
    # --- accesso a Home Assistant (sostituibile nei test) ---------------
    def _ctl_stati(self):
        try:
            return [{'entity_id': k, 'state': (v or {}).get('state'), 'attributes': (v or {}).get('attributes') or {}}
                    for k, v in (self.get_state() or {}).items() if str(k).startswith('automation.')]
        except Exception as e:
            self.log('controlli: stati non letti: %s' % type(e).__name__)
            return []

    def _ctl_storia(self, eid, giorni=1):
        try:
            return serie_da_storia(self.get_history(entity_id=eid, days=giorni))
        except Exception as e:
            self.log('controlli: storia di %s non letta: %s' % (eid, type(e).__name__))
            return []

    def _ctl_stato(self, eid):
        try:
            v = self.get_state(eid)
            return v if isinstance(v, str) else (v or {}).get('state')
        except Exception as e:
            self.log('controlli: stato di %s non letto: %s' % (eid, type(e).__name__))
            return None

    def _ctl_dal(self, eid):
        try:
            return self.get_state(eid, attribute='last_changed')
        except Exception as e:
            self.log('controlli: last_changed di %s non letto: %s' % (eid, type(e).__name__))
            return None

    def _ctl_ora(self):
        return datetime.now(timezone.utc)

    def proposte(self):
        return Proposte(lambda k: self.db.kv_get(k), lambda k, v: self.db.kv_set(k, v), self._ctl_ora)

    # --- configurazione modificabile ---------------------------------------
    def _ctl_cfg_grezza(self):
        try:
            d = json.loads(self.db.kv_get(KV_CONFIG) or '{}')
        except (ValueError, TypeError):
            d = {}
        return d if isinstance(d, dict) else {}

    def _ctl_cfg(self, cid):
        """(attivo, {chiave: valore}) di un controllo: valori scelti dall'utente sopra quelli di fabbrica."""
        voce = CATALOGO_PER_ID[cid]
        salvato = self._ctl_cfg_grezza().get(cid)
        salvato = salvato if isinstance(salvato, dict) else {}
        attivo = salvato.get('attivo', voce['attivo'])
        sv = salvato.get('soglie') if isinstance(salvato.get('soglie'), dict) else {}
        soglie = {}
        for k, _et, dflt, mn, mx, _u in voce['soglie']:
            v = sv.get(k, dflt)
            soglie[k] = v if isinstance(v, (int, float)) and not isinstance(v, bool) and mn <= v <= mx else dflt
        return bool(attivo), soglie

    def controlli_config(self, args=None):
        voci = []
        for c in CATALOGO:
            attivo, val = self._ctl_cfg(c['id'])
            voci.append({'id': c['id'], 'nome': c['nome'], 'area': c['area'], 'descrizione': c['descrizione'],
                         'attivo': attivo,
                         'soglie': {k: {'valore': val[k], 'minimo': mn, 'massimo': mx, 'unita': u, 'nome': et, 'default': d}
                                    for k, et, d, mn, mx, u in c['soglie']}})
        return {'ok': True, 'error': None, 'data': {'voci': voci}}

    def controlli_config_salva(self, args):
        args = args or {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la conferma per cambiare i controlli.'}
        cid = str(args.get('id') or '')
        if cid not in CATALOGO_PER_ID:
            return {'ok': False, 'data': None, 'error': 'Controllo sconosciuto.'}
        voce = CATALOGO_PER_ID[cid]
        attivo, soglie = self._ctl_cfg(cid)
        if 'attivo' in args and args['attivo'] is not None:
            if not isinstance(args['attivo'], bool):
                return {'ok': False, 'data': None, 'error': "'attivo' deve essere vero o falso."}
            attivo = args['attivo']
        nuove = args.get('soglie')
        if nuove is not None:
            if not isinstance(nuove, dict):
                return {'ok': False, 'data': None, 'error': 'Le soglie devono essere un elenco chiave/valore.'}
            ammesse = {k: (et, mn, mx, u) for k, et, _d, mn, mx, u in voce['soglie']}
            for k, v in nuove.items():
                if k not in ammesse:
                    return {'ok': False, 'data': None, 'error': 'Soglia sconosciuta per questo controllo: %s.' % k}
                et, mn, mx, u = ammesse[k]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
                    return {'ok': False, 'data': None, 'error': '%s: serve un numero.' % et}
                if not mn <= v <= mx:
                    return {'ok': False, 'data': None, 'error': '%s: il valore deve stare tra %s e %s %s.' % (et, mn, mx, u)}
                soglie[k] = v
        cfg = self._ctl_cfg_grezza()
        cfg[cid] = {'attivo': attivo, 'soglie': soglie}
        self.db.kv_set(KV_CONFIG, json.dumps(cfg))
        return self.controlli_config()

    # --- i controlli -----------------------------------------------------
    def _ctl_rilievi(self):
        """[(rilievo, fonte)] da tutti i motori attivi. Un motore che fallisce non ferma gli altri.
        Ogni rilievo porta '_controllo' con l'id del controllo del catalogo."""
        adesso, out = self._ctl_ora(), []
        cfg = {c['id']: self._ctl_cfg(c['id']) for c in CATALOGO}

        def prova(cid, fonte, fn):
            if not cfg[cid][0]:
                return
            try:
                for r in fn(cfg[cid][1]) or []:
                    out.append((dict(r, _controllo=cid), fonte))
            except Exception as e:
                self.log('controlli: %s non riuscito: %s' % (fonte, type(e).__name__))
        prova('regole_ferme', 'Regole di Home Assistant',
              lambda s: MR.controlla(self._ctl_stati(), adesso, giorni_ferma=s['giorni']))
        t = adesso.timestamp()
        for eid, nome in PORTE:
            prova('porta_frigo', nome, lambda s, eid=eid, nome=nome: [
                dict(r, entita=nome) for r in ME.porta_aperta_a_lungo(self._ctl_storia(eid, 1), t, soglia_min=s['minuti'])])
        for eid, nome in SENSORI_TEMP:
            prova('sensori_frigo', nome, lambda s, eid=eid, nome=nome: [
                dict(r, entita=nome) for r in ME.sensore_che_non_misura(self._ctl_storia(eid, 14), 14, t)])
        for clima, fin, stanza in CLIMA_FINESTRA:
            prova('clima_finestra', 'Clima ' + stanza, lambda s, c=clima, f=fin, st=stanza: [
                dict(r, entita=st) for r in ME.clima_con_finestra_aperta(
                    self._ctl_storia(c, 1), self._ctl_storia(f, 1), t, minuti=s['minuti'])])
        for eid, nome in POTENZA_FONDO:
            prova('consumo_fondo', nome, lambda s, eid=eid, nome=nome: [
                dict(r, entita=nome) for r in fondo_anomalo(self._ctl_storia(eid, FONDO_GIORNI), FUSO,
                                                            soglia_perc=s['percentuale'], soglia_w=s['watt'])])
        for eid, nome in LAVATRICI_POTENZA:
            prova('bucato_dimenticato', nome, lambda s, eid=eid, nome=nome: [
                dict(r, entita=nome) for r in ME.ciclo_terminato(self._ctl_storia(eid, 1), t, attesa_min=s['minuti'])])
        for eid, nome in LAVATRICI_ENERGIA:
            prova('bucato_dimenticato', nome, lambda s, eid=eid, nome=nome: [
                dict(r, entita=nome) for r in lavatrice_fine_ciclo_da_energia(self._ctl_storia(eid, 1), t, quiete_min=s['minuti'])])
        prova('robot_pulizia', 'Robot aspirapolvere', lambda s: robot_da_pulire(
            self._ctl_stato(ROBOT), self._ctl_stato(ROBOT_ULTIMO_AVVIO), adesso, ore=s['ore'],
            persona=self._ctl_stato(PERSONA), persona_dal=self._ctl_dal(PERSONA), minuti_fuori=s['minuti_fuori'],
            ora_da=s['ora_da'], ora_a=s['ora_a']))
        for plug in PLUGIN:
            attivi = {c['id']: cfg[c['id']][1] for c in plug.CATALOGO if c['id'] in cfg and cfg[c['id']][0]}
            if not attivi:
                continue
            try:
                for r in plug.rilievi(self, adesso, attivi) or []:
                    if r.get('controllo') in attivi:
                        out.append((dict(r, _controllo=r['controllo']), r.get('fonte') or plug.__name__))
            except Exception as e:
                self.log('controlli: %s non riuscito: %s' % (plug.__name__, type(e).__name__))
        return out

    def _ctl_in_pausa(self, chiave, gravita):
        try:
            visti = json.loads(self.db.kv_get(KV_VISTI) or '{}')
        except ValueError:
            visti = {}
        t = visti.get(chiave)
        ore = PAUSA_ORE.get(int(gravita or 2), 72)
        return bool(t) and self._ctl_ora() - datetime.fromisoformat(t) < timedelta(hours=ore), visti

    # Regole di Home Assistant: ogni proposta ha una cosa concreta da fare (reversibile, con conferma): spegnere o riaccendere
    AZIONI_REGOLE = {'spenta': (True, 'Riaccendi la regola'), 'mai_scattata': (False, 'Spegni la regola'), 'ferma': (False, 'Spegni la regola')}

    def _az_regola(self, r, nota):
        voce = self.AZIONI_REGOLE.get(str(r.get('tipo') or ''))
        eid = str(r.get('entita') or '')
        if voce and eid:
            return {'comando': 'regole_ha_stato', 'args': {'id': eid, 'attiva': voce[0], 'nota': nota}}
        return {'comando': '', 'args': {'nota': nota}} if nota else None

    @staticmethod
    def _testo_azione(v):
        """Etichetta del pulsante principale quando la proposta ha un comando vero (es. «Spegni la regola»)."""
        az = v.get('azione') or {}
        if az.get('comando') == 'regole_ha_stato':
            return 'Riaccendi la regola' if (az.get('args') or {}).get('attiva') else 'Spegni la regola'
        if az.get('comando') == 'casa_nuovi_aggiungi':
            return 'Aggiungi a Casa'
        if az.get('comando') == 'chiudi':
            return 'Chiudi la pratica'
        return ''

    @staticmethod
    def _testo_rifiuto(v):
        """Etichetta del pulsante «no»: dice cosa succede davvero (vuota = quella di default del pannello)."""
        return 'No, grazie' if ((v.get('azione') or {}).get('comando') == 'casa_nuovi_aggiungi') else ''

    def controlli_esegui(self, args=None):
        """Lancia i motori e trasforma i rilievi in proposte (nuove). Ritorna {nuove, aperte}."""
        P, nuove, per_controllo = self.proposte(), [], {c['id']: 0 for c in CATALOGO}
        for r, fonte in self._ctl_rilievi():
            tipo = str(r.get('tipo') or 'rilievo')
            az_cmd = None
            if fonte == 'Regole di Home Assistant':
                prop = MR.proposta_per(r)
                titolo, motivo, azione = str(r.get('titolo') or prop['titolo']), prop['motivo'], prop['azione']
            else:
                titolo = '%s: %s' % (r['entita'], r.get('titolo') or tipo) if r.get('entita') else str(r.get('titolo') or tipo)
                motivo, azione = str(r.get('dettaglio') or ''), ''
                az_cmd = r.get('azione') if isinstance(r.get('azione'), dict) else None
            chiave = '%s|%s' % (tipo, titolo)
            pausa, visti = self._ctl_in_pausa(chiave, r.get('gravita'))
            if pausa:
                continue
            pid = P.crea(str(r.get('dominio') or DOMINIO), 'controllo_' + tipo, titolo, motivo, fonte,
                         'certo' if int(r.get('gravita') or 1) >= 3 else 'probabile',
                         az_cmd if fonte != 'Regole di Home Assistant' and az_cmd else
                         (self._az_regola(r, azione) if fonte == 'Regole di Home Assistant' else
                          ({'comando': '', 'args': {'nota': azione}} if azione else None)))
            visti[chiave] = self._ctl_ora().isoformat()
            self.db.kv_set(KV_VISTI, json.dumps(dict(list(visti.items())[-300:])))
            nuove.append({'id': pid, 'titolo': titolo, 'gravita': int(r.get('gravita') or 1), 'controllo': r.get('_controllo')})
            if r.get('_controllo') in per_controllo:
                per_controllo[r['_controllo']] += 1
        return {'ok': True, 'error': None,
                'data': {'nuove': nuove, 'aperte': len(P.aperte()), 'per_controllo': per_controllo}}

    def controlli_giro(self, kwargs=None):
        """Giro periodico: avvisa solo per le cose urgenti (gravita' 3); il resto lo vedi in Casa."""
        try:
            r = self.controlli_esegui()
            for n in r['data']['nuove']:
                if str(n.get('controllo') or '').startswith('pratiche_'):
                    continue    # le pratiche avvisano dal giro delle notifiche (categoria «Scadenze»/«Proposte»), non come «Casa»
                if n['gravita'] >= 3:
                    sis = n.get('controllo') == 'archivio_smb'   # avvisi di sistema: stessa categoria push ("Casa e sistema"), si apre Impostazioni
                    self.notify('Sistema: da guardare' if sis else 'Casa: da guardare', n['titolo'], tag='lio-casa-' + n['id'], categoria='casa',
                                vai='impostazioni' if sis else 'casa', chiave='casa:' + n['id'])
        except Exception as e:
            self.log('controlli errore: %s' % type(e).__name__)

    # --- comandi del pannello ---------------------------------------------
    def controlli_elenco(self, args=None):
        voci = [{'id': v['id'], 'titolo': v['titolo'], 'motivo': v['motivo'], 'fonte': v['fonte'], 'certezza': v['certezza'],
                 'livello': v['livello'], 'nota': (v.get('azione') or {}).get('args', {}).get('nota', ''),
                 'azione_testo': self._testo_azione(v), 'rifiuta_testo': self._testo_rifiuto(v)}
                for v in self.proposte().aperte() if v['dominio'] == DOMINIO]
        return {'ok': True, 'error': None, 'data': {'voci': voci}}

    def controlli_approva(self, args):
        if (args or {}).get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma esplicita per approvare la proposta.'}
        pid = str((args or {}).get('id') or '')
        az = self.proposte().approva(pid)
        if az is None:
            return {'ok': False, 'data': None, 'error': 'Proposta non trovata o scaduta.'}
        return {'ok': True, 'error': None, 'data': {'preso_in_carico': True}}

    def controlli_rifiuta(self, args):
        if (args or {}).get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma esplicita per scartare la proposta.'}
        ok = self.proposte().rifiuta(str((args or {}).get('id') or ''), str((args or {}).get('motivo') or ''))
        return {'ok': bool(ok), 'data': None, 'error': None if ok else 'Proposta non trovata.'}


    def robot_avvia(self, args=None):
        """Fa partire la pulizia generale del robot. SOLO con conferma esplicita; non parte se sta gia' pulendo o e' in errore."""
        if (args or {}).get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma per far partire il robot.'}
        stato = str(self._ctl_stato(ROBOT) or '').lower()
        if stato in ('cleaning', 'returning'):
            return {'ok': False, 'data': None, 'error': 'Il robot sta gia\' lavorando.'}
        if stato not in ROBOT_FERMO:
            return {'ok': False, 'data': None, 'error': 'Il robot non e\' pronto (stato: %s).' % (stato or 'non raggiungibile')}
        try:
            for sel in ROBOT_SELETTORI:
                v = str(self._ctl_stato(sel) or '')
                if not v or v.startswith('Seleziona') or v in ('unknown', 'unavailable'):
                    self.call_service('input_select/select_option', entity_id=sel, option=ROBOT_DEFAULT[sel])
        except Exception as e:
            self.log('robot_avvia: impostazione automatica non riuscita: %s' % type(e).__name__)
            return {'ok': False, 'data': None, 'error': 'Non sono riuscito a impostare tipo e intensita\' di pulizia.'}
        try:
            self.call_service('script/turn_on', entity_id=ROBOT_SCRIPT)
        except Exception as e:
            self.log('robot_avvia: %s' % type(e).__name__)
            return {'ok': False, 'data': None, 'error': 'Non sono riuscito ad avviare il robot.'}
        try:
            self.db.kv_set('robot_avviato', self._ctl_ora().isoformat())
        except Exception:
            pass
        return {'ok': True, 'error': None, 'data': {'testo': 'Ho fatto partire la pulizia generale del robot.'}}

    # --- proposte di tutte le aree ------------------------------------------
    def _proposte_per_utilita(self):
        """Prima le piu' sicure, poi le piu' recenti (le vecchie in fondo)."""
        recenti = sorted(self.proposte().aperte(), key=lambda v: str(v.get('creata')), reverse=True)
        return sorted(recenti, key=lambda v: CERT_ORD.get(v.get('certezza'), 3))

    def proposte_elenco(self, args=None):
        dominio = str((args or {}).get('dominio') or '')
        voci = [{'id': v['id'], 'dominio': v['dominio'], 'tipo': v['tipo'], 'titolo': v['titolo'], 'motivo': v['motivo'],
                 'fonte': v['fonte'], 'certezza': v['certezza'], 'livello': v['livello'], 'scade': v['scade'],
                 'nota': (v.get('azione') or {}).get('args', {}).get('nota', ''), 'azione_testo': self._testo_azione(v), 'rifiuta_testo': self._testo_rifiuto(v)}
                for v in self._proposte_per_utilita() if not dominio or v['dominio'] == dominio]
        return {'ok': True, 'error': None, 'data': {'voci': voci}}

    # --- pulizia veloce: ignorare un gruppo intero di proposte (mai eseguire o cancellare nulla) ---------------------
    GRUPPO_MIN_TIPO = 5      # un tipo con almeno tanti aperti diventa un gruppo
    GRUPPO_VECCHIE_GIORNI = 30

    def _gruppi_proposte(self):
        """[(id, titolo, [voci])] dei gruppi proponibili, ordinati per numero. Solo proposte APERTE."""
        import vita_pratiche as VP
        voci = self.proposte().aperte()
        now = self.now()
        out = []
        ric = [v for v in voci if VP.e_ricevuta_pagamento(v.get('titolo')) or VP.e_ricevuta_pagamento(v.get('motivo'))]
        if ric:
            out.append(('ricevute', 'Ricevute e conferme di pagamento', ric))
        vecchie = []
        for v in voci:
            try:
                if datetime.fromisoformat(v['creata']) < now - timedelta(days=self.GRUPPO_VECCHIE_GIORNI):
                    vecchie.append(v)
            except (KeyError, ValueError, TypeError):
                continue
        if vecchie:
            out.append(('vecchie', 'Proposte vecchie (oltre %d giorni)' % self.GRUPPO_VECCHIE_GIORNI, vecchie))
        per_tipo = {}
        for v in voci:
            per_tipo.setdefault((v['dominio'], v['tipo']), []).append(v)
        for (dom, tipo), lst in per_tipo.items():
            if len(lst) >= self.GRUPPO_MIN_TIPO:
                out.append(('tipo:%s|%s' % (dom, tipo), 'Tutte le proposte «%s» (%s)' % (tipo.replace('_', ' '), dom), lst))
        out.sort(key=lambda g: -len(g[2]))
        return out

    def proposte_gruppi(self, args=None):
        gruppi = [{'id': gid, 'titolo': tit, 'n': len(lst), 'esempi': [str(v['titolo'])[:60] for v in lst[:4]]}
                  for gid, tit, lst in self._gruppi_proposte()]
        return {'ok': True, 'error': None, 'data': {'gruppi': gruppi}}

    def proposte_ignora_gruppo(self, args):
        """Ignora (scarta) le proposte di un gruppo. Serve la conferma e il numero atteso: se l'elenco e' cambiato nel frattempo
        non si fa niente. Non esegue comandi e non cancella dati."""
        args = args or {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la conferma per ignorare le proposte.'}
        gid = str(args.get('id') or '')
        gruppo = next((g for g in self._gruppi_proposte() if g[0] == gid), None)
        if gruppo is None:
            return {'ok': False, 'data': None, 'error': 'Gruppo non trovato: riapri l\'elenco.'}
        try:
            attese = int(args.get('attese'))
        except (TypeError, ValueError):
            return {'ok': False, 'data': None, 'error': 'Indica quante proposte ti aspetti.'}
        if attese != len(gruppo[2]):
            return {'ok': False, 'data': None, 'error': 'L\'elenco e\' cambiato (ora sono %d): riaprilo e riprova.' % len(gruppo[2])}
        P = self.proposte()
        n = sum(1 for v in gruppo[2] if P.rifiuta(v['id'], 'pulizia in blocco'))
        self.registra('proposte_ignorate', 'Pulizia veloce «%s»: %d' % (gruppo[1][:60], n))
        return {'ok': True, 'error': None, 'data': {'ignorate': n}}

    def proposta_approva(self, args):
        args = args or {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la conferma per approvare.'}
        az = self.proposte().approva(str(args.get('id') or ''))
        if az is None:
            return {'ok': False, 'data': None, 'error': 'Proposta non trovata o scaduta.'}
        data = {'preso_in_carico': True}
        if az.get('comando'):
            # non lo eseguo io: lo chiede il pannello, con la conferma del comando vero
            data['da_eseguire'] = {'comando': az['comando'], 'args': az.get('args') or {}}
        return {'ok': True, 'error': None, 'data': data}

    def proposta_rifiuta(self, args):
        args = args or {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la conferma per scartare.'}
        return self.controlli_rifiuta(args)

    # --- autonomia ---------------------------------------------------------
    def autonomia_stato(self, args=None):
        P = self.proposte()
        d = P._carica()
        coppie = {tuple(k.split('|', 1)) for k in d['livelli'] if '|' in k}
        coppie |= {(v['dominio'], v['tipo']) for v in d['voci']}
        tipi = []
        for dom, tipo in sorted(coppie):
            liv = d['livelli'].get('%s|%s' % (dom, tipo), {})
            tipi.append({'dominio': dom, 'tipo': tipo, 'livello': P.livello_per(dom, tipo),
                         'livello_scelto': int(liv.get('livello', 2)), 'puo_salire': P.puo_salire(dom, tipo),
                         'approvazioni_di_fila': int(liv.get('consecutive', 0)),
                         'sempre_conferma': tipo in SEMPRE_CONFERMA or tipo not in REVERSIBILI})
        oggi = P._auto_oggi(d)
        return {'ok': True, 'error': None, 'data': {'modalita': P.modalita, 'tipi': tipi, 'azioni_oggi': int(oggi.get('n', 0)),
                                                    'max_auto_giorno': P.max_auto_giorno}}

    def autonomia_imposta(self, args):
        args = args or {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': "Serve la conferma per cambiare l'autonomia."}
        dom, tipo, liv = str(args.get('dominio') or ''), str(args.get('tipo') or ''), args.get('livello')
        if not dom or not tipo:
            return {'ok': False, 'data': None, 'error': 'Indica dominio e tipo.'}
        if isinstance(liv, bool) or not isinstance(liv, int) or liv not in (1, 2, 3, 4):
            return {'ok': False, 'data': None, 'error': 'Il livello deve essere 1, 2, 3 o 4.'}
        P = self.proposte()
        if not P.imposta_livello(dom, tipo, liv):
            return {'ok': False, 'data': None, 'error':
                    'Livello %d non consentito per "%s": soldi, invii, cancellazioni e accessi restano sempre da confermare, '
                    'e i livelli 3-4 valgono solo per azioni annullabili.' % (liv, tipo)}
        efficace = P.livello_per(dom, tipo)
        msg = 'Livello salvato.'
        if P.modalita == MODALITA_PRUDENTE and liv != efficace:
            msg += " La modalita' resta 'prudente': per ora Lio chiede comunque conferma (livello effettivo %d)." % efficace
        return {'ok': True, 'error': None, 'data': {'livello_scelto': liv, 'livello': efficace, 'modalita': P.modalita,
                                                    'messaggio': msg}}


def modulo_controlli(app):
    return Modulo('controlli', descrizione='Controlli sulla casa e proposte da approvare', comandi=[
        Comando('controlli_elenco', app.controlli_elenco, LETTURA, descrizione='Proposte aperte dei controlli sulla casa'),
        Comando('controlli_esegui', app.controlli_esegui, SCRITTURA, lento=True,
                descrizione='Lancia i controlli ora e prepara le proposte (non modifica Home Assistant)'),
        Comando('controlli_approva', app.controlli_approva, SCRITTURA, conferma=True,
                descrizione='Prende in carico una proposta (non esegue comandi)'),
        Comando('controlli_rifiuta', app.controlli_rifiuta, SCRITTURA, conferma=True, descrizione='Scarta una proposta'),
        Comando('controlli_config', app.controlli_config, LETTURA, descrizione='Catalogo dei controlli con stato e soglie'),
        Comando('controlli_config_salva', app.controlli_config_salva, SCRITTURA, conferma=True,
                descrizione='Accende/spegne un controllo e ne cambia le soglie (con limiti)'),
        Comando('robot_avvia', app.robot_avvia, SCRITTURA, conferma=True, lento=True,
                descrizione='Avvia la pulizia generale del robot aspirapolvere (solo dopo conferma)'),
        Comando('proposte_elenco', app.proposte_elenco, LETTURA, descrizione='Proposte aperte di tutte le aree (filtro dominio)'),
        Comando('proposte_gruppi', app.proposte_gruppi, LETTURA, descrizione='Gruppi di proposte che si possono ignorare in blocco'),
        Comando('proposte_ignora_gruppo', app.proposte_ignora_gruppo, SCRITTURA, conferma=True,
                descrizione='Ignora un gruppo di proposte (con numero atteso e conferma): non esegue e non cancella nulla'),
        Comando('proposta_approva', app.proposta_approva, SCRITTURA, conferma=True,
                descrizione='Prende in carico una proposta; l\'eventuale comando lo chiede il pannello'),
        Comando('proposta_rifiuta', app.proposta_rifiuta, SCRITTURA, conferma=True, descrizione='Scarta una proposta'),
        Comando('autonomia_stato', app.autonomia_stato, LETTURA, descrizione='Livelli di autonomia per tipo di proposta'),
        Comando('autonomia_imposta', app.autonomia_imposta, SCRITTURA, conferma=True,
                descrizione='Sceglie il livello di autonomia di un tipo (solo se consentito)'),
    ])

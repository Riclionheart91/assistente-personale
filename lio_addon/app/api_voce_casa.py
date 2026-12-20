"""Comandi del pannello per gli avvisi a voce: voce_casa_prefs (lettura), voce_casa_imposta e voce_casa_prova (conferma)."""
import json
from datetime import datetime

import voce_casa as vc
from moduli import Comando, Modulo, LETTURA, SCRITTURA


def _ko(m):
    return {'ok': False, 'data': None, 'error': m}


def _ok(d):
    return {'ok': True, 'error': None, 'data': d}


REG_ENTITA = '/homeassistant/.storage/core.entity_registry'


def _piattaforme():
    """{media_player: piattaforma} dal registro entita' di HA (sola lettura). Vuoto se non si legge."""
    try:
        with open(REG_ENTITA, encoding='utf-8') as f:
            ent = json.load(f)['data']['entities']
        return {e['entity_id']: e.get('platform') for e in ent
                if str(e.get('entity_id', '')).startswith('media_player.') and not e.get('disabled_by')}
    except Exception:  # noqa: BLE001
        return {}


class ServizioVoceCasa:
    def __init__(self, app, ora=datetime.now, piattaforme=_piattaforme):
        self.app = app
        self._ora = ora
        self._piattaforme = piattaforme

    def _lista_altoparlanti(self):
        try:
            stati = self.app.get_state() or {}
        except Exception:  # noqa: BLE001
            stati = {}
        return vc.candidati(stati if isinstance(stati, dict) else {}, self._piattaforme())

    def _db(self):
        return self.app.assistant.db

    def voce_casa_prefs(self, args=None):
        p = vc.prefs(self._db())
        return _ok({'prefs': p, 'categorie': [{'id': c, 'nome': n} for c, n in vc.CATEGORIE], 'canali': list(vc.CANALI),
                    'in_casa': vc.in_casa(self.app), 'oggi': vc.annunci_oggi(self._db(), self._ora()), 'tetto': vc.MAX_VOCE_GIORNO,
                    'nota': 'Con la TV accesa parlano solo gli altoparlanti di camera e bagno. Mai importi, IBAN o testi di mail.'})

    def voce_casa_altoparlanti(self, args=None):
        p = vc.prefs(self._db())
        usa = set(p['altoparlanti']['usa'])
        lista = [dict(x, usato=x['id'] in usa) for x in self._lista_altoparlanti()]
        return _ok({'altoparlanti': lista, 'auto': p['altoparlanti']['auto'], 'volume': p['altoparlanti']['volume'],
                    'volume_min': vc.VOLUME_MIN, 'volume_max': vc.VOLUME_MAX,
                    'nota': 'In automatico scelgo io: camera e bagno (Google). Di notte il volume resta basso comunque.'})

    def voce_casa_imposta(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per cambiare gli avvisi a voce.')
        p = vc.imposta_prefs(self._db(), {k: v for k, v in args.items() if k in ('categorie', 'solo_in_casa', 'silenzio', 'altoparlanti')})
        if p is None:
            return _ko('Valore non valido.')
        return _ok({'prefs': p})

    def voce_casa_prova(self, args=None):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per fare una prova a voce.')
        if not vc.in_casa(self.app):
            return _ko('Non risulti a casa: la voce parte solo se ci sei. Fai la prova quando sei in casa.')
        solo = args.get('altoparlante')
        if solo is not None:
            ok = {x['id']: x for x in self._lista_altoparlanti()}
            if solo not in ok:
                return _ko('Altoparlante non riconosciuto.')
            if not ok[solo]['disponibile']:
                return _ko('%s non è raggiungibile adesso (spento o offline).' % ok[solo]['nome'])
        try:
            d = vc.dati_evento(vc.prefs(self._db()), 'Prova di Lio: gli avvisi a voce funzionano.', solo)
            d['prova'] = True
            self.app.fire_event(vc.EVENTO, **d)
        except Exception as e:  # noqa: BLE001
            return _ko('Non sono riuscito a mandare la prova (%s).' % type(e).__name__)
        return _ok({'testo': 'Prova inviata: ascolta gli altoparlanti. Se non senti niente, controlla in Home Assistant gli avvisi vocali.'})


def modulo_voce_casa(app, servizio=None):
    s = servizio or ServizioVoceCasa(app)
    return Modulo('voce_casa', descrizione='Avvisi a voce sugli altoparlanti di casa (Google Cast / Sonos)', comandi=[
        Comando('voce_casa_prefs', s.voce_casa_prefs, LETTURA, descrizione='Per ogni tipo di avviso: solo notifica, voce, entrambi o niente'),
        Comando('voce_casa_altoparlanti', s.voce_casa_altoparlanti, LETTURA, descrizione='Altoparlanti Google e Sonos trovati in casa e quali uso per gli avvisi a voce'),
        Comando('voce_casa_imposta', s.voce_casa_imposta, SCRITTURA, conferma=True,
                descrizione='Cambia il canale (notifica/voce/entrambi/niente) per tipo di avviso, silenzio, altoparlanti e volume della voce'),
        Comando('voce_casa_prova', s.voce_casa_prova, SCRITTURA, conferma=True, descrizione='Annuncio di prova sugli altoparlanti'),
    ])

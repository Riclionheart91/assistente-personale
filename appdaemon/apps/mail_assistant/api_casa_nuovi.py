"""Nuovi dispositivi in Casa: Lio li trova e li PROPONE nel Centro; si aggiungono solo dopo il tuo tocco.

Giro ogni 6 ore (e 2 minuti dopo l'avvio): confronta i dispositivi di Home Assistant con quelli che conosce. La prima volta memorizza
lo stato attuale come baseline e non propone niente. Per ogni dispositivo nuovo crea una proposta («la aggiungo a Casa?»); l'azione
`casa_nuovi_aggiungi` richiede la conferma esplicita e aggiunge tutte le entita' del dispositivo con la stessa funzione di Impostazioni › Casa."""
import json
from datetime import datetime, timezone

import casa
import casa_nuovi as cn
from moduli import Comando, Modulo, LETTURA, SCRITTURA

DOMINIO = 'casa'
TIPO = 'nuovo_dispositivo'


def _ko(msg):
    return {'ok': False, 'data': None, 'error': msg}


class ServizioCasaNuovi:
    def __init__(self, app, ora=None):
        self.app = app
        self._ora = ora or (lambda: datetime.now(timezone.utc))

    def _kv(self, k, default):
        return cn.carica_lista(self.app.db.kv_get(k)) if default == [] else cn.carica_dict(self.app.db.kv_get(k))

    def _salva_visti(self, visti):
        v = sorted(set(visti))[-cn.MAX_VISTI:]
        self.app.db.kv_set(cn.KV_VISTI, json.dumps(v))

    def _noti(self):
        cfg = self.app._casa_cfg()
        return set(cfg['entita']) | set(cfg['sensibili']) | set(self._kv(cn.KV_VISTI, []))

    # --- rilevamento ----------------------------------------------------
    def cerca(self, args=None):
        """Trova i dispositivi nuovi e crea le proposte. Non aggiunge niente."""
        elenco = self.app._casa_tutte()
        if not elenco:
            return _ko('Non riesco a leggere i dispositivi di Home Assistant.')
        if self.app.db.kv_get(cn.KV_VISTI) is None:
            # prima volta: lo stato attuale e' la baseline, nessuna proposta
            self._salva_visti([e['id'] for e in elenco])
            return {'ok': True, 'error': None, 'data': {'baseline': True, 'nuovi': 0, 'proposte': []}}
        adesso = self._ora()
        proposti = self._kv(cn.KV_PROPOSTI, {})
        nuovi = cn.nuovi(elenco, self._noti(), proposti, adesso)
        stanze_ha = cn.aree(elenco)
        P, creati = self.app.proposte(), []
        for d in nuovi:
            pid = P.crea(DOMINIO, TIPO, cn.titolo(d), cn.motivo(d, stanze_ha), 'Nuovi dispositivi',
                         'certo', {'comando': 'casa_nuovi_aggiungi', 'args': {'device': d['id']}}, scade_ore=24 * 14)
            proposti[d['id']] = adesso.isoformat()
            creati.append({'id': pid, 'titolo': cn.titolo(d), 'sensibile': d['sensibile']})
        if creati:
            self.app.db.kv_set(cn.KV_PROPOSTI, json.dumps(dict(list(proposti.items())[-300:])))
            try:
                self.app.notify('Casa: nuovi dispositivi', '%d da aggiungere: %s' % (len(creati), ', '.join(n['nome'] for n in nuovi[:3])),
                                tag='casa-nuovi', categoria='casa', vai='casa', chiave='casa-nuovi:%s' % adesso.strftime('%Y%m%d%H'))
            except Exception as e:  # noqa: BLE001  l'avviso e' un di piu'
                self.app.log('casa_nuovi: avviso non inviato: %s' % type(e).__name__)
        return {'ok': True, 'error': None, 'data': {'baseline': False, 'nuovi': len(creati), 'proposte': creati}}

    def giro(self, kwargs=None):
        try:
            self.cerca()
        except Exception as e:  # noqa: BLE001  come gli altri giri: mai bloccare il resto
            self.app.log('casa_nuovi errore: %s' % type(e).__name__)

    def casa_nuovi_cerca(self, args=None):
        return self.cerca(args)

    # --- aggiunta (solo con la conferma dell'utente) ----------------------
    def casa_nuovi_aggiungi(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko("Serve la tua conferma esplicita per aggiungere il dispositivo a Casa.")
        chiave = str(args.get('device') or '').strip()
        if not chiave:
            return _ko('Manca il dispositivo.')
        elenco = self.app._casa_tutte()
        d = next((x for x in cn.dispositivi(elenco) if x['id'] == chiave or chiave in x['ids']), None)
        if d is None:
            return _ko('Non trovo più questo dispositivo in Home Assistant.')
        cfg = self.app._casa_cfg()
        # casa_salva divide da solo (valida_config): le sensibili nell'elenco sensibili, le altre nelle consentite
        r = self.app.casa_salva({'conferma': True, 'entita': sorted(set(cfg['entita']) | set(d['ids'])),
                                 'sensibili': sorted(set(cfg['sensibili']) | set(d['ids']))})
        if not r.get('ok', True) or r.get('error'):
            return _ko(r.get('error') or 'Non sono riuscito ad aggiungerlo.')
        nuova = self.app._casa_cfg()
        aggiunte = [i for i in d['ids'] if i in set(nuova['entita']) | set(nuova['sensibili'])]
        self._salva_visti(self._kv(cn.KV_VISTI, []) + d['ids'])
        try:
            self.app.notify('Casa', 'Aggiunto a Casa: %s' % d['nome'], tag='casa-aggiunto', categoria='casa', vai='casa',
                            chiave='casa-aggiunto:%s:%s' % (d['id'][:16], self._ora().strftime('%Y%m%d%H%M')))
        except Exception as e:  # noqa: BLE001
            self.app.log('casa_nuovi: avviso non inviato: %s' % type(e).__name__)
        self.app._casa_reg('Nuovo dispositivo aggiunto a Casa: %s (%d elementi)' % (d['nome'], len(aggiunte)))
        return {'ok': True, 'error': None, 'data': {'testo': 'Aggiunto a Casa: %s.' % d['nome'], 'dispositivo': d['nome'],
                                                    'entita': len(aggiunte), 'sensibile': d['sensibile'],
                                                    'stanza': d['stanza'] or ('Sistema' if d['gruppo'] else 'Altro')}}


def modulo_casa_nuovi(app, servizio=None):
    s = servizio or ServizioCasaNuovi(app)
    app.__dict__['_casa_nuovi'] = s
    return Modulo('casa_nuovi', descrizione='Nuovi dispositivi in Casa: Lio li trova e li propone, li aggiungi tu', comandi=[
        Comando('casa_nuovi_cerca', s.casa_nuovi_cerca, SCRITTURA, lento=True,
                descrizione='Cerca nuovi dispositivi in Home Assistant e prepara le proposte (non aggiunge niente)'),
        Comando('casa_nuovi_aggiungi', s.casa_nuovi_aggiungi, SCRITTURA, conferma=True, lento=True,
                descrizione='Aggiunge a Casa un dispositivo nuovo (args: device); sensibili con conferma'),
    ])

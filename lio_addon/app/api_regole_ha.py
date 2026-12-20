"""Regole di Home Assistant gestite da Lio: elenco, dettaglio, proposta (lettura) e applica / stato / annulla (scrittura).

Regole ferme:
- Lio crea e modifica SOLO automazioni con id `lio_...` (le sue). Le altre si leggono, e si accendono/spengono con conferma;
  mai modificate, mai cancellate. Per quelle semplici offre una COPIA gestibile (nuova regola `lio_...`, nata spenta).
- Il modello non scrive mai YAML: produce una struttura JSON validata campo per campo (regole_ha.valida) e solo dopo
  la traduzione in automazione; servizi e entita' sono un elenco chiuso (luce, clima, tapparella, notifica, robot).
- Ogni scrittura chiede conferma=True, salva PRIMA il backup della versione precedente (kv `regole_ha_log`), controlla
  la configurazione di HA, ricarica, verifica che l'automazione esista e, se qualcosa non torna, torna indietro da sola.
- La scrittura passa dalla REST `/api/config/automation/config/<id>` (serve un token: `ha_token` in apps.yaml oppure
  SUPERVISOR_TOKEN dell'add-on). Senza token Lio legge e accende/spegne, ma non crea.
Il client HTTP e' iniettabile: nei test non c'e' rete.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime

import regole_ha as rh
import regole_ricette as RR
from moduli import Comando, Modulo, LETTURA, SCRITTURA

LOG_KEY = 'regole_ha_log'
LOG_MAX = 20
NON_DISPONIBILE = ('Per creare o cambiare regole serve un permesso di Home Assistant che non ho ancora: '
                   'aggiungi `ha_token` (token di accesso a lunga durata) ai dati di Lio.')
MSG_INCLUSIONE = ('Home Assistant ha accettato la regola ma non la carica: il file delle automazioni creato dall\'interfaccia '
                  '(automations.yaml) non è incluso nella configurazione. Serve la riga `automation ui: !include automations.yaml` '
                  'in configuration.yaml (vedi la guida). Ho tolto la regola, non è cambiato niente.')


class ErroreHA(Exception):
    def __init__(self, msg, stato=None):
        super().__init__(msg)
        self.stato = stato


def _http_reale(metodo, url, token, corpo, timeout=20):
    dati = None if corpo is None else json.dumps(corpo).encode('utf-8')
    rq = urllib.request.Request(url, data=dati, method=metodo)
    rq.add_header('Authorization', 'Bearer ' + token)
    rq.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            testo = r.read().decode('utf-8', 'replace')
            return r.status, (json.loads(testo) if testo.strip() else None)
    except urllib.error.HTTPError as e:
        try:
            testo = e.read().decode('utf-8', 'replace')
            return e.code, (json.loads(testo) if testo.strip() else None)
        except Exception:
            return e.code, None
    except Exception as e:
        raise ErroreHA('Home Assistant non risponde (%s).' % type(e).__name__)


class ClienteHA:
    """REST di Home Assistant. `http(metodo, url, token, corpo) -> (status, json)` e' sostituibile nei test."""

    def __init__(self, base_url, token, http=None):
        self.base = str(base_url).rstrip('/')
        self._token = token
        self._http = http or _http_reale

    def _chiama(self, metodo, percorso, corpo=None, ammessi=(200, 201)):
        st, js = self._http(metodo, self.base + percorso, self._token, corpo)
        if st in (401, 403):
            raise ErroreHA('Home Assistant non accetta il token (serve un token di un amministratore).', st)
        if st not in ammessi:
            msg = ''
            if isinstance(js, dict):
                msg = str(js.get('message') or js.get('error') or '')[:160]
            raise ErroreHA('Home Assistant ha risposto %s%s.' % (st, (': ' + msg) if msg else ''), st)
        return st, js

    def config_get(self, rid):
        """Configurazione dell'automazione `rid` se sta nel file dell'interfaccia, altrimenti None (404)."""
        st, js = self._chiama('GET', '/api/config/automation/config/' + rid, ammessi=(200, 404))
        return js if st == 200 and isinstance(js, dict) else None

    def config_set(self, rid, cfg):
        corpo = {k: v for k, v in cfg.items() if k != 'id'}
        _st, js = self._chiama('POST', '/api/config/automation/config/' + rid, corpo)
        if isinstance(js, dict) and js.get('result') not in (None, 'ok'):
            raise ErroreHA('Home Assistant non ha salvato la regola.')

    def config_delete(self, rid):
        self._chiama('DELETE', '/api/config/automation/config/' + rid, ammessi=(200, 404))

    def check_config(self):
        _st, js = self._chiama('POST', '/api/config/core/check_config', {})
        ok = isinstance(js, dict) and js.get('result') == 'valid'
        return ok, (str((js or {}).get('errors') or '')[:200] if not ok else '')

    def reload(self):
        self._chiama('POST', '/api/services/automation/reload', {})


def _json_da_testo(t):
    if not t:
        return None
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', str(t).strip())
    m = re.search(r'\{.*\}', t, re.S)
    for cand in (t, m.group(0) if m else None):
        if cand:
            try:
                o = json.loads(cand)
                if isinstance(o, dict):
                    return o
            except ValueError:
                pass
    return None


def _ko(msg):
    return {'ok': False, 'data': None, 'error': msg}


def _ok(d):
    return {'ok': True, 'error': None, 'data': d}


class ServizioRegoleHa:
    def __init__(self, app, cliente=None, pausa=time.sleep, ora=datetime.now):
        self.app, self._cl, self._pausa, self._ora = app, cliente, pausa, ora
        self._cache = {}

    # ------------------------------------------------------------ accesso (sostituibile nei test)
    def _args(self):
        a = getattr(self.app, 'args', None)
        return a if isinstance(a, dict) or hasattr(a, 'get') else {}

    def cliente(self):
        if self._cl is not None:
            return self._cl
        a = self._args()
        tok = str(a.get('ha_token') or '').strip()
        url = str(a.get('ha_url') or '').strip()
        if not tok or tok.startswith(('<', '!', 'CAMBIA', 'cambia')):
            tok = os.environ.get('SUPERVISOR_TOKEN', '').strip()
            url = url or 'http://supervisor/core'
        if not tok:
            return None
        return ClienteHA(url or 'http://homeassistant:8123', tok)

    def _stati(self):
        try:
            return self.app.get_state() or {}
        except Exception as e:
            self.app.log('regole_ha: stati non letti: %s' % type(e).__name__)
            return {}

    def _env(self, stati=None):
        stati = self._stati() if stati is None else stati
        try:
            cons = (self.app._casa_cfg() or {}).get('entita') or []
        except Exception:
            cons = []
        notif = str(self._args().get('notify_service') or 'notify/mobile_app_rics_iphone')
        return rh.Ambiente(stati, cons, notif.replace('/', '.'))

    def _log_leggi(self):
        try:
            v = json.loads(self.app.db.kv_get(LOG_KEY) or '[]')
            return v if isinstance(v, list) else []
        except Exception:
            return []

    def _log_scrivi(self, v):
        self.app.db.kv_set(LOG_KEY, json.dumps(v[-LOG_MAX:], ensure_ascii=False))

    def _registra(self, dettaglio, esito='ok'):
        try:
            self.app.assistant.registra('regole_ha', dettaglio, esito)
        except Exception as e:
            self.app.log('regole_ha: registro non scritto: %s' % type(e).__name__)

    # ------------------------------------------------------------ automazioni esistenti
    def _automazioni(self, stati):
        out = []
        for eid, v in sorted(stati.items()):
            if not str(eid).startswith('automation.'):
                continue
            at = (v or {}).get('attributes') or {}
            out.append({'entity_id': eid, 'id': str(at.get('id') or ''), 'nome': str(at.get('friendly_name') or eid),
                        'stato': 'on' if (v or {}).get('state') == 'on' else ('off' if (v or {}).get('state') == 'off' else str((v or {}).get('state') or '?')),
                        'ultima_esecuzione': at.get('last_triggered')})
        return out

    def _config(self, cl, rid):
        """(configurazione | None, errore | None). None senza errore = non sta nel file dell'interfaccia."""
        if not rid or cl is None:
            return None, None
        c = self._cache.get(rid)
        if c and time.monotonic() - c[0] < 60:
            return c[1], c[2]
        try:
            cfg, err = cl.config_get(rid), None
        except ErroreHA as e:
            cfg, err = None, str(e)
        self._cache[rid] = (time.monotonic(), cfg, err)
        return cfg, err

    def _trova(self, stati, chiave):
        k = str(chiave or '').strip()
        for a in self._automazioni(stati):
            if k and k in (a['entity_id'], a['id']):
                return a
        return None

    @staticmethod
    def _delicata(a):
        blob = rh.norm(a['entity_id'] + ' ' + a['id'] + ' ' + a['nome'])
        return any(p in blob for p in rh.AUTOMAZIONI_DELICATE)

    def _scheda(self, a, cl, env, con_dettaglio=False):
        cfg, err = self._config(cl, a['id'])
        mio = rh.id_di_lio(a['id'])
        if cl is None:
            origine = 'sconosciuta'
        elif cfg is not None:
            origine = 'lio' if mio else 'interfaccia'
        elif err:
            origine = 'sconosciuta'
        else:
            origine = 'file'
        r = dict(a)
        r['origine'] = origine
        r['modificabile'] = bool(mio and cfg is not None)
        r['delicata'] = self._delicata(a)
        if cfg is not None:
            r['riassunto'] = rh.riassumi(cfg, env.nome)['testo']
        else:
            r['riassunto'] = None
            r['nota'] = ('Regola scritta a mano in un file di Home Assistant: posso accenderla o spegnerla, ma non ne leggo i dettagli.'
                         if origine == 'file' else 'Non riesco a leggerne i dettagli.')
        if con_dettaglio:
            r['config'] = cfg
        return r

    # ------------------------------------------------------------ comandi
    def regole_ha_migrazione(self, args=None):
        """Inventario di TUTTE le automazioni di HA e cosa se ne può fare in Lio. Solo lettura."""
        stati = self._stati()
        env, cl = self._env(stati), self.cliente()
        voci, cont = [], {}
        for a in self._automazioni(stati):
            sc = self._scheda(a, cl, env)
            cfg, _e = self._config(cl, a['id']) if cl is not None else (None, None)
            st = rh.da_ha(cfg, env) if cfg is not None else None
            if sc['origine'] == 'lio':
                esito, perche = 'gia_lio', 'Creata da Lio: la gestisco già io.'
            elif sc['delicata']:
                esito, perche = 'resta_in_ha', 'Sicurezza (allarme, serrature, garage, telecamere): resta in Home Assistant.'
            elif st is not None:
                esito, perche = 'migrabile', 'Semplice: posso rifarla come regola di Lio (nasce spenta, poi spegni l’originale).'
            elif cfg is not None:
                esito, perche = 'complessa', 'Troppo particolare per la copia automatica: la riscrivo con te o la lascio in Home Assistant.'
            else:
                esito, perche = 'da_leggere', 'È in un file scritto a mano: non ne leggo i dettagli da qui.'
            cont[esito] = cont.get(esito, 0) + 1
            voci.append({'entity_id': a['entity_id'], 'nome': a['nome'], 'stato': a['stato'], 'ultima_esecuzione': a['ultima_esecuzione'],
                         'esito': esito, 'perche': perche, 'riassunto': sc.get('riassunto')})
        ordine = {'migrabile': 0, 'complessa': 1, 'da_leggere': 2, 'resta_in_ha': 3, 'gia_lio': 4}
        voci.sort(key=lambda v: (ordine.get(v['esito'], 9), v['nome']))
        return _ok({'totali': len(voci), 'conteggi': cont, 'regole': voci, 'scrittura_pronta': cl is not None})

    def regole_ha_ricette(self, args=None):
        """Regole nuove già pronte per QUESTA casa (clima inverno/estate, presenza, tapparelle, monitoraggio). Solo lettura."""
        stati = self._stati()
        env = self._env(stati)
        esistenti = {rh.norm(a['nome']) for a in self._automazioni(stati)}
        out = []
        for r in RR.genera(env):
            if rh.norm(r['titolo']) in esistenti:
                continue
            cfg = rh.prepara_ha(r['struttura'], 'lio_anteprima', env)
            out.append({'chiave': r['chiave'], 'categoria': r['categoria'], 'titolo': r['titolo'], 'motivo': r['motivo'],
                        'riassunto': rh.riassumi(cfg, env.nome)['testo'], 'struttura': r['struttura']})
        return _ok({'ricette': out, 'scrittura_pronta': self.cliente() is not None})

    def regole_ha_elenco(self, args=None):
        stati = self._stati()
        env = self._env(stati)
        cl = self.cliente()
        schede = [self._scheda(a, cl, env) for a in self._automazioni(stati)]
        cont = {'totali': len(schede)}
        for o in ('lio', 'interfaccia', 'file', 'sconosciuta'):
            cont[o] = sum(1 for s in schede if s['origine'] == o)
        cont['modificabili'] = sum(1 for s in schede if s['modificabile'])
        d = {'regole': schede, 'conteggi': cont, 'scrittura_pronta': cl is not None,
             'puo_annullare': bool(self._log_leggi()), 'prefisso': rh.PREFISSO_ID}
        if cl is None:
            d['avviso'] = NON_DISPONIBILE
        elif cont['file'] == cont['totali'] and cont['totali']:
            d['avviso'] = ('Tutte le regole attuali stanno in file scritti a mano: le leggo e le accendo/spengo, '
                           'ma non le modifico. Le nuove le creo io, con il prefisso «lio_».')
        return _ok(d)

    def regole_ha_dettaglio(self, args):
        args = args if isinstance(args, dict) else {}
        stati = self._stati()
        a = self._trova(stati, args.get('id'))
        if a is None:
            return _ko('Non trovo questa regola.')
        env, cl = self._env(stati), self.cliente()
        s = self._scheda(a, cl, env, True)
        cfg = s.get('config')
        if cfg is not None:
            ri = rh.riassumi(cfg, env.nome)
            s['quando'], s['se'], s['allora'] = ri['quando'], ri['se'], ri['allora']
            st = rh.da_ha(cfg, env)
            s['struttura'] = st
            s['copia_possibile'] = bool(st) and s['origine'] == 'interfaccia'
            s['yaml'] = rh.a_yaml(cfg)
        else:
            s['struttura'], s['copia_possibile'] = None, False
        s['ha_backup'] = any(x.get('id') == a['id'] for x in self._log_leggi())
        return _ok(s)

    def _interpreta(self, testo, env):
        testo = re.sub(r'\s+', ' ', str(testo or '')).strip()
        if len(testo) < 6 or len(testo) > 400:
            raise rh.RegolaErrore('Scrivimi la regola in una frase, tra 6 e 400 caratteri.')
        gen = getattr(getattr(self.app, 'assistant', None), '_gen', None) or getattr(self.app, '_gen', None)
        if gen is None:
            raise rh.RegolaErrore("Per capire la regola serve l'IA attiva (Impostazioni, Privacy).")
        elenco = '\n'.join(rh.elenco_per_ia(env, testo)) or '(nessuna entità disponibile)'
        out = gen(rh.SISTEMA_IA, 'Entità disponibili:\n%s\n\nRichiesta: %s' % (elenco, testo), True, 'regole_ha')
        if out is None:
            raise rh.RegolaErrore("Per capire la regola serve l'IA attiva (Impostazioni, Privacy).")
        j = _json_da_testo(out)
        if not j:
            raise rh.RegolaErrore('Non ho capito la regola: dimmi quando deve scattare e cosa deve fare.')
        if j.get('errore'):
            raise rh.RegolaErrore(re.sub(r'\s+', ' ', str(j['errore']))[:160])
        return j

    def regole_ha_proponi(self, args):
        """Anteprima: non scrive niente. `testo` (IA, output validato) oppure `struttura` oppure `copia_di`."""
        args = args if isinstance(args, dict) else {}
        stati = self._stati()
        env, cl = self._env(stati), self.cliente()
        rid, attiva, copia = None, True, False
        try:
            if args.get('copia_di'):
                a = self._trova(stati, args['copia_di'])
                cfg, _e = self._config(cl, a['id']) if a else (None, None)
                st = rh.da_ha(cfg, env) if cfg is not None else None
                if st is None:
                    return _ko('Questa regola è troppo particolare per farne una copia: ti posso solo riassumere cosa fa.')
                st = dict(st, alias=(st['alias'] + ' (copia Lio)')[:80])
                attiva, copia = False, True
            elif isinstance(args.get('struttura'), dict):
                st = args['struttura']
            else:
                st = self._interpreta(args.get('testo'), env)
            st = rh.valida(st, env)
            if args.get('id'):
                rid = str(args['id'])
                if not rh.id_di_lio(rid):
                    return _ko('Posso cambiare solo le regole create da Lio.')
                if cl is None or self._config(cl, rid)[0] is None:
                    return _ko('Non trovo la regola da cambiare.')
            else:
                esistenti = [x['id'] for x in self._automazioni(stati)]
                rid = rh.crea_id(st['alias'], esistenti)
            cfg_ha = rh.prepara_ha(st, rid, env)
        except rh.RegolaErrore as e:
            return _ko(str(e))
        ri = rh.riassumi(cfg_ha, env.nome)
        avvisi = []
        if cl is None:
            avvisi.append(NON_DISPONIBILE)
        if copia:
            avvisi.append("È una copia: nasce spenta e l'originale resta com'è. Accendila solo se spegni l'originale, "
                          'altrimenti le cose succedono due volte.')
        return _ok({'struttura': st, 'id_proposto': rid, 'nuova': not args.get('id'), 'riassunto': ri, 'descrizione': ri['testo'],
                    'yaml': rh.a_yaml(cfg_ha), 'json': cfg_ha, 'attiva': attiva, 'avvisi': avvisi,
                    'livello': 2, 'richiede_conferma': True, 'applicabile': cl is not None})

    # --- scrittura con rete di sicurezza
    def _ripristina(self, cl, rid, prima):
        try:
            if prima is None:
                cl.config_delete(rid)
            else:
                cl.config_set(rid, prima)
            cl.reload()
            self._cache.pop(rid, None)
            return True
        except Exception as e:
            self.app.log('regole_ha: ripristino di %s non riuscito: %s' % (rid, type(e).__name__))
            return False

    def _attende(self, rid, alias=None):
        for _ in range(8):
            for a in self._automazioni(self._stati()):
                if a['id'] == rid and (alias is None or a['nome'] == alias):
                    return a
            self._pausa(0.5)
        return None

    def regole_ha_applica(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per creare o cambiare una regola.')
        cl = self.cliente()
        if cl is None:
            return _ko(NON_DISPONIBILE)
        stati = self._stati()
        env = self._env(stati)
        try:
            st = rh.valida(args.get('struttura'), env)
            rid = str(args.get('id') or '')
            if rid and not rh.id_di_lio(rid):
                return _ko('Posso cambiare solo le regole create da Lio, mai le altre.')
            if not rid:
                rid = rh.crea_id(st['alias'], [x['id'] for x in self._automazioni(stati)])
            cfg = rh.prepara_ha(st, rid, env)
        except rh.RegolaErrore as e:
            return _ko(str(e))
        try:
            prima = cl.config_get(rid)           # backup della versione precedente (None = nuova)
        except ErroreHA as e:
            return _ko(str(e))
        if args.get('id') and prima is None:
            return _ko('Non trovo la regola da cambiare.')
        if not args.get('id') and prima is not None:
            return _ko('Esiste già una regola con questo nome interno: scegli un altro nome.')
        voce = {'id': rid, 'tipo': 'config', 'prima': prima, 'alias': st['alias'], 'quando': self._ora().isoformat(timespec='seconds')}
        self._log_scrivi(self._log_leggi() + [voce])    # il backup e' salvato PRIMA di scrivere
        fallito = None
        try:
            cl.config_set(rid, cfg)
            ok, err = cl.check_config()
            if not ok:
                fallito = 'Home Assistant giudica la configurazione non valida%s.' % ((' (%s)' % err) if err else '')
            else:
                cl.reload()
        except ErroreHA as e:
            fallito = str(e)
        a = None
        if not fallito:
            a = self._attende(rid, st['alias'])
            if a is None:
                fallito = MSG_INCLUSIONE if prima is None else 'Home Assistant non ha caricato la nuova versione.'
        if fallito:
            ripristinato = self._ripristina(cl, rid, prima)
            log = self._log_leggi()
            if log and log[-1].get('id') == rid and log[-1].get('quando') == voce['quando']:
                self._log_scrivi(log[:-1])
            self._registra('Regola %s non applicata: %s' % (rid, fallito[:120]), 'errore')
            return _ko(fallito + ('' if ripristinato else ' Attenzione: non sono riuscito a rimettere tutto com\'era, controlla in Home Assistant.'))
        self._cache.pop(rid, None)
        attiva = args.get('attiva') is not False
        nota = ''
        if not attiva:
            try:
                self.app.call_service('automation/turn_off', entity_id=a['entity_id'])
                self._pausa(0.5)
                v = self._trova(self._stati(), rid)
                nota = ' È spenta, come richiesto.' if v and v['stato'] == 'off' else ' Non sono riuscito a spegnerla: controllala.'
            except Exception as e:
                nota = ' Non sono riuscito a spegnerla (%s).' % type(e).__name__
        self._registra('Regola %s %s: %s' % (rid, 'aggiornata' if prima is not None else 'creata', st['alias'][:80]))
        return _ok({'id': rid, 'entity_id': a['entity_id'], 'nuova': prima is None,
                    'testo': ('Regola aggiornata.' if prima is not None else 'Regola creata.') + nota,
                    'riassunto': rh.riassumi(cfg, env.nome)['testo'], 'puo_annullare': True})

    def regole_ha_stato(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per accendere o spegnere una regola.')
        if not isinstance(args.get('attiva'), bool):
            return _ko('Indica se accenderla o spegnerla.')
        stati = self._stati()
        a = self._trova(stati, args.get('id'))
        if a is None:
            return _ko('Non trovo questa regola.')
        if self._delicata(a):
            return _ko('Questa regola riguarda la sicurezza (allarmi, telecamere, serrature): la accendi o spegni da Home Assistant.')
        voluto = 'on' if args['attiva'] else 'off'
        if a['stato'] == voluto:
            return _ok({'id': a['id'] or a['entity_id'], 'stato': voluto, 'testo': 'Era già %s.' % ('accesa' if voluto == 'on' else 'spenta')})
        try:
            self.app.call_service('automation/turn_on' if args['attiva'] else 'automation/turn_off', entity_id=a['entity_id'])
        except Exception as e:
            return _ko('Home Assistant non ha eseguito il comando (%s).' % type(e).__name__)
        self._pausa(0.5)
        v = self._trova(self._stati(), a['entity_id'])
        if not v or v['stato'] != voluto:
            return _ko('Ho dato il comando ma la regola non risulta %s.' % ('accesa' if args['attiva'] else 'spenta'))
        self._log_scrivi(self._log_leggi() + [{'id': a['id'] or a['entity_id'], 'tipo': 'stato', 'entity_id': a['entity_id'],
                                               'prima': a['stato'], 'alias': a['nome'], 'quando': self._ora().isoformat(timespec='seconds')}])
        self._registra('Regola %s %s' % (a['entity_id'], 'accesa' if args['attiva'] else 'spenta'))
        return _ok({'id': a['id'] or a['entity_id'], 'stato': voluto, 'puo_annullare': True,
                    'testo': 'Regola %s.' % ('accesa' if args['attiva'] else 'spenta')})

    def regole_ha_annulla(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko("Serve la tua conferma esplicita per annullare l'ultima modifica.")
        log = self._log_leggi()
        chiave = str(args.get('id') or '')
        idx = next((i for i in range(len(log) - 1, -1, -1) if not chiave or log[i].get('id') == chiave), None)
        if idx is None:
            return _ko("Non c'è niente da annullare.")
        v = log[idx]
        if v.get('tipo') == 'stato':
            try:
                self.app.call_service('automation/turn_on' if v.get('prima') == 'on' else 'automation/turn_off', entity_id=v['entity_id'])
            except Exception as e:
                return _ko('Home Assistant non ha eseguito il comando (%s).' % type(e).__name__)
            self._pausa(0.5)
            r = self._trova(self._stati(), v['entity_id'])
            if not r or r['stato'] != v.get('prima'):
                return _ko('Non risulta tornata come prima: controlla in Home Assistant.')
            testo = 'Rimessa %s.' % ('accesa' if v.get('prima') == 'on' else 'spenta')
        else:
            rid = str(v.get('id') or '')
            if not rh.id_di_lio(rid):
                return _ko('Posso ripristinare solo le regole create da Lio.')
            cl = self.cliente()
            if cl is None:
                return _ko(NON_DISPONIBILE)
            if not self._ripristina(cl, rid, v.get('prima')):
                return _ko('Non sono riuscito a ripristinare la versione precedente: la backup resta salvata, riprova.')
            if v.get('prima') is not None:
                if self._attende(rid, v['prima'].get('alias')) is None:
                    return _ko('Ho rimesso la versione precedente ma Home Assistant non la mostra ancora: controlla.')
                testo = 'Ripristinata la versione precedente.'
            else:
                testo = 'La regola creata da Lio è stata tolta.'
        self._log_scrivi(log[:idx] + log[idx + 1:])
        self._registra('Annullata ultima modifica a %s' % v.get('id'))
        return _ok({'id': v.get('id'), 'testo': testo, 'puo_annullare': bool(log[:idx] + log[idx + 1:])})


def modulo_regole_ha(app, servizio=None):
    s = servizio or ServizioRegoleHa(app)
    return Modulo('regole_ha', descrizione='Regole di Home Assistant: leggerle, proporne di nuove, applicarle con conferma', comandi=[
        Comando('regole_ha_elenco', s.regole_ha_elenco, LETTURA, lento=True,
                descrizione='Automazioni di Home Assistant con stato, ultima esecuzione, riassunto e se Lio le puo\' modificare'),
        Comando('regole_ha_migrazione', s.regole_ha_migrazione, LETTURA, lento=True,
                descrizione='Inventario delle automazioni di Home Assistant: quali si possono migrare in Lio'),
        Comando('regole_ha_ricette', s.regole_ha_ricette, LETTURA, lento=True,
                descrizione='Regole nuove già pronte per la casa (clima, presenza, tapparelle, monitoraggio)'),
        Comando('regole_ha_dettaglio', s.regole_ha_dettaglio, LETTURA, lento=True, descrizione='Dettaglio di una automazione'),
        Comando('regole_ha_proponi', s.regole_ha_proponi, LETTURA, lento=True,
                descrizione='Da una richiesta in italiano prepara una bozza di regola validata; non scrive niente'),
        Comando('regole_ha_applica', s.regole_ha_applica, SCRITTURA, conferma=True, lento=True,
                descrizione='Crea o aggiorna una regola Lio in Home Assistant (backup, verifica, rollback)'),
        Comando('regole_ha_stato', s.regole_ha_stato, SCRITTURA, conferma=True, lento=True,
                descrizione='Accende o spegne una automazione'),
        Comando('regole_ha_annulla', s.regole_ha_annulla, SCRITTURA, conferma=True, lento=True,
                descrizione="Annulla l'ultima modifica alle regole (ripristina dal backup)"),
    ])

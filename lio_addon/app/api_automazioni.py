"""Automazioni di casa dentro Lio: i motori (AppDaemon e YAML) restano dove sono; qui se ne vedono i parametri (helper di Home Assistant)
e si cambiano a mano o con una frase. Ogni modifica: validazione rigida, conferma (rafforzata per sorveglianza e telecamere),
verifica dello stato dopo la scrittura e annulla dell'ultimo lotto. Mappa dei motori: automazioni_mappa.py."""
import json
import re
import time
import uuid
from datetime import datetime

import automazioni_mappa as MAPPA
from moduli import Comando, Modulo, LETTURA, SCRITTURA

LOG_KEY = 'automazioni_log'
LOG_MAX = 20
MAX_LOTTO = 8
_RE_ORA = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$')
_RE_VIETATO = re.compile(r'\{\{|\{%|\{#|<script|`')
SISTEMA_IA = (
    "Trasformi una richiesta in italiano in modifiche ai parametri della casa. Rispondi SOLO con un oggetto JSON, nessun testo.\n"
    "Forma: {\"modifiche\": [{\"entity\": ID, \"valore\": V}], \"spiegazione\": \"una frase breve\"}\n"
    "V: numero per i parametri numerici (nel loro intervallo), true/false per gli interruttori, una delle opzioni per le scelte, "
    "\"HH:MM\" per gli orari, testo breve per i testi. Massimo 8 modifiche. Usa SOLO gli ID dell'elenco. "
    "Se la richiesta non e' realizzabile con questi parametri rispondi {\"errore\": \"motivo breve\"}.")


def _ko(msg):
    return {'ok': False, 'data': None, 'error': msg}


def _ok(d):
    return {'ok': True, 'error': None, 'data': d}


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


def _num(v):
    if isinstance(v, bool):
        raise ValueError('numero')
    if isinstance(v, str):
        v = v.strip().replace(',', '.')
    return float(v)


def _fmt(x):
    return int(x) if float(x) == int(x) else round(float(x), 3)


class ServizioAutomazioni:
    def __init__(self, app, pausa=time.sleep, ora=datetime.now):
        self.app, self._pausa, self._ora = app, pausa, ora
        self._par = {}                      # entity -> (parametro, motore)
        for m in MAPPA.MOTORI:
            for p in m['parametri']:
                self._par[p['entity']] = (p, m)
        self._motori = {m['id']: m for m in MAPPA.MOTORI}

    # ------------------------------------------------------------ accesso
    def _stati(self):
        try:
            return self.app.get_state() or {}
        except Exception as e:
            self.app.log('automazioni: stati non letti: %s' % type(e).__name__)
            return {}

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
            self.app.assistant.registra('automazioni', dettaglio, esito)
        except Exception as e:
            self.app.log('automazioni: registro non scritto: %s' % type(e).__name__)

    # ------------------------------------------------------------ lettura dei parametri
    @staticmethod
    def _limiti(p, st):
        at = (st or {}).get('attributes') or {}
        lo, hi, step = p.get('min'), p.get('max'), p.get('step')
        try:
            if at.get('min') is not None:
                lo = max(float(at['min']), lo) if lo is not None else float(at['min'])
            if at.get('max') is not None:
                hi = min(float(at['max']), hi) if hi is not None else float(at['max'])
            if at.get('step') is not None and step is None:
                step = float(at['step'])
        except (TypeError, ValueError):
            pass
        return lo, hi, step

    @staticmethod
    def _valore(p, st):
        """Valore attuale nella forma che usa l'interfaccia (None = non disponibile)."""
        s = (st or {}).get('state')
        if s is None or s in ('unknown', 'unavailable', ''):
            return None
        t = p['tipo']
        try:
            if t == 'numero':
                return _fmt(float(s))
            if t == 'interruttore':
                return s == 'on'
            if t == 'orario':
                return str(s)[:5]
        except (TypeError, ValueError):
            return None
        return str(s)

    def _opzioni(self, p, st):
        ops = ((st or {}).get('attributes') or {}).get('options')
        return list(ops) if isinstance(ops, list) and ops else list(p.get('opzioni') or [])

    def _scheda_param(self, p, stati):
        st = stati.get(p['entity'])
        lo, hi, step = self._limiti(p, st)
        return {'entity': p['entity'], 'nome': p['nome'], 'gruppo': p['gruppo'], 'tipo': p['tipo'],
                'valore': self._valore(p, st), 'min': lo, 'max': hi, 'step': step, 'unita': p.get('unita') or '',
                'opzioni': self._opzioni(p, st) if p['tipo'] == 'scelta' else None,
                'descrizione': p.get('descrizione') or '', 'delicato': bool(p.get('delicato'))}

    def _regole_di(self, m, stati):
        out = []
        for eid, v in sorted(stati.items()):
            if not str(eid).startswith('automation.'):
                continue
            at = (v or {}).get('attributes') or {}
            rid = str(at.get('id') or eid.split('.', 1)[1])
            if self._motore_della_regola(rid) == m['id']:
                out.append({'entity_id': eid, 'id': rid, 'nome': str(at.get('friendly_name') or eid),
                            'stato': 'on' if (v or {}).get('state') == 'on' else 'off' if (v or {}).get('state') == 'off' else '?',
                            'ultima': at.get('last_triggered')})
        return out

    def _motore_della_regola(self, rid):
        for m in MAPPA.MOTORI:                                  # prima vince il prefisso piu' specifico (esatto) poi l'ordine
            if rid in m['regole']:
                return m['id']
        for m in MAPPA.MOTORI:
            if any(rid.startswith(x) for x in m['regole']):
                return m['id']
        return None

    def _riassunto(self, a_id):
        """Riassunto in italiano (solo se Lio puo' leggere la configurazione: serve ha_token). Mai un errore."""
        try:
            from api_regole_ha import ServizioRegoleHa
            sv = getattr(self.app, '_regole_ha_srv', None) or ServizioRegoleHa(self.app)
            cl = sv.cliente()
            if cl is None:
                return None
            cfg, _e = sv._config(cl, a_id)
            if cfg is None:
                return None
            import regole_ha as rh
            return rh.riassumi(cfg, sv._env().nome)['testo']
        except Exception:
            return None

    def _scheda_motore(self, m, stati):
        sw = m.get('interruttore')
        stato = '?'
        if sw and (stati.get(sw) or {}).get('state') in ('on', 'off'):
            stato = stati[sw]['state']
        ultime = [r['ultima'] for r in self._regole_di(m, stati) if r.get('ultima')]
        return {'id': m['id'], 'nome': m['nome'], 'icona': m['icona'], 'gruppo': m['gruppo'], 'descrizione': m['descrizione'],
                'stato': stato, 'interruttore': {'entity': sw} if sw else None, 'ultima': max(ultime) if ultime else None,
                'n_parametri': sum(1 for p in m['parametri'] if p['entity'] in stati), 'delicato': bool(m.get('delicato'))}

    # ------------------------------------------------------------ comandi di lettura
    def automazioni_motori(self, args=None):
        stati = self._stati()
        return _ok({'motori': [self._scheda_motore(m, stati) for m in MAPPA.MOTORI], 'scrittura_pronta': bool(stati)})

    def automazioni_motore(self, args):
        m = self._motori.get(str((args or {}).get('id') or ''))
        if m is None:
            return _ko('Non conosco questo motore.')
        stati = self._stati()
        par = [self._scheda_param(p, stati) for p in m['parametri'] if p['entity'] in stati]
        regole = self._regole_di(m, stati)
        for r in regole[:12]:
            r['riassunto'] = self._riassunto(r['id'])
        for r in regole[12:]:
            r['riassunto'] = None
        return _ok({'motore': self._scheda_motore(m, stati), 'parametri': par,
                    'regole': [{'entity_id': r['entity_id'], 'nome': r['nome'], 'stato': r['stato'], 'riassunto': r['riassunto']} for r in regole]})

    # ------------------------------------------------------------ validazione e scrittura
    def _valida(self, entity, valore, stati):
        """Ritorna (parametro, motore, valore normalizzato) o solleva ValueError con un messaggio per l'utente."""
        voce = self._par.get(str(entity or ''))
        if voce is None:
            raise ValueError('«%s» non è tra le cose che posso regolare.' % str(entity)[:60])
        p, m = voce
        st = stati.get(p['entity'])
        if st is None:
            raise ValueError('Non trovo «%s» in Home Assistant.' % p['nome'])
        t = p['tipo']
        if t == 'numero':
            try:
                v = _num(valore)
            except (TypeError, ValueError):
                raise ValueError('%s: serve un numero.' % p['nome'])
            lo, hi, _s = self._limiti(p, st)
            if (lo is not None and v < lo) or (hi is not None and v > hi) or v != v:
                raise ValueError('%s: il valore deve stare tra %s e %s.' % (p['nome'], _fmt(lo), _fmt(hi)))
            return p, m, _fmt(v)
        if t == 'interruttore':
            if isinstance(valore, bool):
                return p, m, valore
            if str(valore).strip().lower() in ('on', 'true', '1', 'acceso', 'si', 'sì'):
                return p, m, True
            if str(valore).strip().lower() in ('off', 'false', '0', 'spento', 'no'):
                return p, m, False
            raise ValueError('%s: serve acceso o spento.' % p['nome'])
        if t == 'scelta':
            ops = self._opzioni(p, st)
            if valore not in ops:
                raise ValueError('%s: scegli una tra le opzioni previste.' % p['nome'])
            return p, m, str(valore)
        if t == 'orario':
            s = str(valore or '').strip()
            if not _RE_ORA.match(s):
                raise ValueError('%s: serve un orario tipo 07:30.' % p['nome'])
            return p, m, s[:5]
        s = re.sub(r'\s+', ' ', str(valore if valore is not None else '')).strip()
        if len(s) > 120 or _RE_VIETATO.search(s):
            raise ValueError('%s: testo troppo lungo o non ammesso.' % p['nome'])
        return p, m, s

    def _scrivi(self, p, v):
        e, dom = p['entity'], p['entity'].split('.')[0]
        t = p['tipo']
        if t == 'numero':
            self.app.call_service('input_number/set_value', entity_id=e, value=v)
        elif t == 'interruttore':
            self.app.call_service('%s/%s' % (dom, 'turn_on' if v else 'turn_off'), entity_id=e)
        elif t == 'scelta':
            self.app.call_service('input_select/select_option', entity_id=e, option=v)
        elif t == 'orario':
            self.app.call_service('input_datetime/set_datetime', entity_id=e, time=v + ':00')
        else:
            self.app.call_service('input_text/set_value', entity_id=e, value=v)

    def _coincide(self, p, atteso):
        v = self._valore(p, self._stati().get(p['entity']))
        if p['tipo'] == 'numero' and v is not None:
            return abs(float(v) - float(atteso)) < 1e-6
        return v == atteso

    def _applica_lotto(self, voci, delicata_ok):
        """voci: [(p, m, valore)] gia' validate. Scrive, verifica, salva il lotto per l'annulla. Ritorna (ok, messaggio, prima/dopo)."""
        stati = self._stati()
        if any(p.get('delicato') or m.get('delicato') for p, m, _v in voci) and delicata_ok is not True:
            return None, 'Questa modifica riguarda sorveglianza o telecamere: serve la conferma rafforzata.', None
        prima = [self._valore(p, stati.get(p['entity'])) for p, _m, _v in voci]
        lotto = {'id': uuid.uuid4().hex[:8], 'quando': self._ora().isoformat(timespec='seconds'),
                 'modifiche': [{'entity': p['entity'], 'prima': pr, 'dopo': v, 'delicato': bool(p.get('delicato') or m.get('delicato'))}
                               for (p, m, v), pr in zip(voci, prima)]}
        self._log_scrivi(self._log_leggi() + [lotto])             # il valore precedente e' salvato PRIMA di scrivere
        fatte, errore = [], None
        for p, _m, v in voci:
            try:
                self._scrivi(p, v)
            except Exception as e:
                errore = 'Home Assistant non ha eseguito «%s» (%s).' % (p['nome'], type(e).__name__)
                break
            fatte.append((p, v))
        if not errore:
            self._pausa(0.4)
            for p, v in fatte:
                if not self._coincide(p, v):
                    errore = '«%s» non risulta cambiato: controlla in Home Assistant.' % p['nome']
                    break
        if errore:
            for (p, _v), pr in zip(fatte, prima):                  # rimette com'era quello che era gia' cambiato
                if pr is not None:
                    try:
                        self._scrivi(p, pr)
                    except Exception:
                        pass
            log = self._log_leggi()
            self._log_scrivi([x for x in log if x.get('id') != lotto['id']])
            self._registra('Automazioni non applicate: %s' % errore[:120], 'errore')
            return False, errore, None
        return True, lotto, prima

    @staticmethod
    def _txt(v):
        if v is True:
            return 'acceso'
        if v is False:
            return 'spento'
        return '—' if v is None else str(v)

    def automazioni_param_imposta(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per cambiare un parametro.')
        try:
            p, m, v = self._valida(args.get('entity'), args.get('valore'), self._stati())
        except ValueError as e:
            return _ko(str(e))
        ok, esito, prima = self._applica_lotto([(p, m, v)], args.get('conferma_delicata'))
        if ok is None or ok is False:
            return _ko(esito)
        self._registra('%s: %s → %s' % (p['nome'], self._txt(prima[0]), self._txt(v)))
        return _ok({'testo': '%s: ora %s%s.' % (p['nome'], self._txt(v), (' ' + p['unita']) if p.get('unita') and p['tipo'] == 'numero' else ''),
                    'prima': prima[0], 'dopo': v, 'puo_annullare': True})

    def automazioni_applica(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko('Serve la tua conferma esplicita per applicare le modifiche.')
        mod = args.get('modifiche')
        if not isinstance(mod, list) or not mod:
            return _ko('Non ci sono modifiche da applicare.')
        if len(mod) > MAX_LOTTO:
            return _ko('Al massimo %d modifiche alla volta.' % MAX_LOTTO)
        stati, voci, visti = self._stati(), [], set()
        for x in mod:
            if not isinstance(x, dict):
                return _ko('Modifica non valida.')
            try:
                voce = self._valida(x.get('entity'), x.get('dopo', x.get('valore')), stati)
            except ValueError as e:
                return _ko(str(e))
            if voce[0]['entity'] in visti:
                return _ko('Lo stesso parametro compare due volte.')
            visti.add(voce[0]['entity'])
            voci.append(voce)
        ok, esito, prima = self._applica_lotto(voci, args.get('conferma_delicata'))
        if ok is None or ok is False:
            return _ko(esito)
        self._registra('Applicate %d modifiche ai parametri' % len(voci))
        return _ok({'testo': '%s fatte.' % ('Modifica' if len(voci) == 1 else '%d modifiche' % len(voci)),
                    'modifiche': [{'entity': p['entity'], 'nome': p['nome'], 'prima': pr, 'dopo': v} for (p, _m, v), pr in zip(voci, prima)],
                    'puo_annullare': True})

    def automazioni_annulla(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return _ko("Serve la tua conferma esplicita per annullare l'ultima modifica.")
        log = self._log_leggi()
        if not log:
            return _ko("Non c'è niente da annullare.")
        lotto = log[-1]
        if any(x.get('delicato') for x in lotto.get('modifiche', [])) and args.get('conferma_delicata') is not True:
            return _ko("Questa modifica riguardava sorveglianza o telecamere: serve la conferma rafforzata anche per annullarla.")
        stati, bad = self._stati(), []
        for x in reversed(lotto.get('modifiche', [])):
            voce = self._par.get(x.get('entity'))
            if voce is None or x.get('prima') is None:
                bad.append(x.get('entity'))
                continue
            try:
                self._scrivi(voce[0], x['prima'])
            except Exception:
                bad.append(x['entity'])
        self._pausa(0.4)
        for x in lotto.get('modifiche', []):
            voce = self._par.get(x.get('entity'))
            if voce and x.get('prima') is not None and not self._coincide(voce[0], x['prima']):
                bad.append(x['entity'])
        if bad:
            return _ko('Non tutto è tornato come prima (%d): controlla in Home Assistant.' % len(set(bad)))
        resto = log[:-1]
        self._log_scrivi(resto)
        self._registra('Annullato un lotto di %d modifiche' % len(lotto.get('modifiche', [])))
        return _ok({'testo': 'Rimesso come prima.', 'puo_annullare': bool(resto)})

    # ------------------------------------------------------------ a parole
    def _elenco_per_ia(self, testo, stati, massimo=90):
        parole = {w for w in re.sub(r'[^a-z0-9àèéìòù]+', ' ', str(testo).lower()).split() if len(w) >= 4}
        righe = []
        for e, (p, m) in self._par.items():
            st = stati.get(e)
            if st is None:
                continue
            blob = (p['nome'] + ' ' + m['nome'] + ' ' + p['gruppo']).lower()
            punti = -sum(1 for w in parole if w[:5] in blob)
            lo, hi, _s = self._limiti(p, st)
            r = '%s = %s [%s · %s]' % (e, p['nome'], m['nome'], p['tipo'])
            if p['tipo'] == 'numero':
                r += ' %s..%s %s' % (_fmt(lo), _fmt(hi), p.get('unita') or '')
            elif p['tipo'] == 'scelta':
                r += ' opzioni: ' + '|'.join(self._opzioni(p, st))
            r += ' ora=%s' % self._txt(self._valore(p, st))
            righe.append((punti, e, r))
        righe.sort()
        return [r for _p, _e, r in righe[:massimo]]

    def automazioni_proponi(self, args):
        """Anteprima: non scrive niente. L'IA propone, qui si valida tutto."""
        testo = re.sub(r'\s+', ' ', str((args or {}).get('testo') or '')).strip()
        if len(testo) < 6 or len(testo) > 400:
            return _ko('Scrivimi cosa cambiare in una frase, tra 6 e 400 caratteri.')
        gen = getattr(getattr(self.app, 'assistant', None), '_gen', None) or getattr(self.app, '_gen', None)
        if gen is None:
            return _ko("Per capire la richiesta serve l'IA attiva (Impostazioni, Privacy).")
        stati = self._stati()
        elenco = '\n'.join(self._elenco_per_ia(testo, stati)) or '(nessun parametro disponibile)'
        out = gen(SISTEMA_IA, 'Parametri disponibili:\n%s\n\nRichiesta: %s' % (elenco, testo), True, 'automazioni')
        if out is None:
            return _ko("Per capire la richiesta serve l'IA attiva (Impostazioni, Privacy).")
        j = _json_da_testo(out)
        if not j:
            return _ko('Non ho capito: dimmi cosa vuoi cambiare e di quanto.')
        if j.get('errore'):
            return _ko(re.sub(r'\s+', ' ', str(j['errore']))[:160])
        mod, visti, scartate = [], set(), 0
        for x in (j.get('modifiche') if isinstance(j.get('modifiche'), list) else [])[:MAX_LOTTO]:
            if not isinstance(x, dict):
                scartate += 1
                continue
            try:
                p, m, v = self._valida(x.get('entity'), x.get('valore'), stati)
            except ValueError:
                scartate += 1
                continue
            if p['entity'] in visti:
                continue
            visti.add(p['entity'])
            mod.append({'entity': p['entity'], 'nome': p['nome'], 'motore': m['nome'], 'prima': self._valore(p, stati.get(p['entity'])),
                        'dopo': v, 'unita': p.get('unita') or '', 'delicato': bool(p.get('delicato') or m.get('delicato'))})
        if not mod:
            return _ko('Non trovo parametri adatti a questa richiesta: prova a dirmi quale motore e quale valore.')
        return _ok({'modifiche': mod, 'spiegazione': re.sub(r'\s+', ' ', str(j.get('spiegazione') or ''))[:200],
                    'scartate': scartate, 'richiede_conferma': True, 'delicato': any(x['delicato'] for x in mod)})


def modulo_automazioni(app, servizio=None):
    s = servizio or ServizioAutomazioni(app)
    return Modulo('automazioni', descrizione='Motori di casa (clima, tapparelle, sveglia, telecamere...): vedere e cambiare i parametri', comandi=[
        Comando('automazioni_motori', s.automazioni_motori, LETTURA,
                descrizione='Elenco dei motori della casa con stato, ultima azione e numero di parametri'),
        Comando('automazioni_motore', s.automazioni_motore, LETTURA, lento=True,
                descrizione='Parametri e regole di un motore (args: id)'),
        Comando('automazioni_proponi', s.automazioni_proponi, LETTURA, lento=True,
                descrizione='Da una frase prepara le modifiche ai parametri, validate; non scrive niente'),
        Comando('automazioni_param_imposta', s.automazioni_param_imposta, SCRITTURA, conferma=True, lento=True,
                descrizione='Cambia un parametro di un motore (sorveglianza e telecamere: conferma rafforzata)'),
        Comando('automazioni_applica', s.automazioni_applica, SCRITTURA, conferma=True, lento=True,
                descrizione='Applica fino a 8 modifiche ai parametri in un colpo, annullabili insieme'),
        Comando('automazioni_annulla', s.automazioni_annulla, SCRITTURA, conferma=True, lento=True,
                descrizione="Annulla l'ultima modifica ai parametri"),
    ])

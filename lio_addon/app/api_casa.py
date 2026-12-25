"""Casa: legge e comanda Home Assistant SOLO sulle entita' consentite. Mixin di MailAssistant.

Regole ferme (vedi docs/CASA.md):
- l'impostazione `casa_entita` e' vuota di default: finche' e' vuota non si comanda niente;
- i domini sensibili (serrature, allarme, garage/cancelli, telecamere, valvole, sirene) servono consenso
  esplicito nell'impostazione E una conferma in chat ogni volta; script e automazioni mai;
- l'esito detto all'utente e' quello RILETTO dopo l'azione;
- si comanda solo da una frase scritta dall'utente in chat, mai da testo di mail o di altre fonti.
"""
import json
import re
import time
from datetime import datetime

import casa
import meteo
from moduli import Comando, Modulo, LETTURA, SCRITTURA

_TEMPLATE_AREE = ("{% set ns = namespace(d={}) %}{% for s in states %}{% if s.domain in " + repr(list(casa.DOMINI_TUTTI)) +
                  " %}{% set did = device_id(s.entity_id) %}{% set a = area_name(s.entity_id) %}"
                  "{% if a or did %}{% set _ = ns.d.update({s.entity_id: {'a': a or '', 'i': did or '', "
                  "'n': (device_attr(did, 'name_by_user') or device_attr(did, 'name') or '') if did else '', "
                  "'m': (device_attr(did, 'model') or '') if did else '', 'p': (device_attr(did, 'manufacturer') or '') if did else ''}}) %}{% endif %}"
                  "{% endif %}{% endfor %}{{ ns.d | tojson }}")

MSG_VUOTO = ("Per ora non comando niente in casa: scegli cosa posso toccare in Impostazioni > Casa. "
             "Finché non scegli, non accendo e non spengo niente.")


class CasaMixin:
    CASA_TENTATIVI = 5

    # --- accesso a Home Assistant (sostituibile nei test) ---------------
    def _casa_pausa(self):
        time.sleep(0.5)

    def _casa_ora(self):
        return datetime.now()

    _REG_DIR = '/homeassistant/.storage/'

    @staticmethod
    def _casa_tpl(ids):
        """Template per un piccolo blocco di entita': un errore non rovina le altre (default su ogni valore)."""
        elenco = json.dumps(list(ids))
        return ("{% set ns = namespace(d={}) %}{% for e in " + elenco + " %}"
                "{% set did = device_id(e) %}{% set a = area_name(e) %}"
                "{% set _ = ns.d.update({e: {'a': a or '', 'i': did or '', "
                "'n': (device_attr(did, 'name_by_user') or device_attr(did, 'name') or '') if did else '', "
                "'m': (device_attr(did, 'model') or '') if did else '', "
                "'p': (device_attr(did, 'manufacturer') or '') if did else ''}}) %}{% endfor %}{{ ns.d | tojson }}")

    @staticmethod
    def _casa_norm(r, meta):
        if isinstance(r, str):
            r = json.loads(r)
        n = 0
        if isinstance(r, dict):
            for k, v in r.items():
                if isinstance(v, dict) and (v.get('a') or v.get('i')):
                    meta[str(k)] = {x: str(v.get(x) or '') for x in ('a', 'i', 'n', 'm', 'p')}
                    n += 1
                elif isinstance(v, str) and v:               # vecchio formato: solo stanza
                    meta[str(k)] = {'a': v, 'i': '', 'n': '', 'm': '', 'p': ''}
                    n += 1
        return n

    def _casa_registri(self, ids):
        """Fallback: area/dispositivo letti dai registri di HA su file ({} se non leggibili)."""
        def carica(nome, chiave):
            with open(self._REG_DIR + nome, encoding='utf-8') as f:
                return (json.load(f).get('data') or {}).get(chiave) or []
        try:
            aree = {str(a.get('id') or a.get('area_id')): a.get('name') or '' for a in carica('core.area_registry', 'areas')}
            dev = {str(d.get('id')): d for d in carica('core.device_registry', 'devices')}
            ent = {e.get('entity_id'): e for e in carica('core.entity_registry', 'entities')}
        except Exception as e:
            self.log('casa: registri su file non letti: %s' % type(e).__name__)
            return {}
        meta = {}
        for eid in ids:
            e = ent.get(eid) or {}
            d = dev.get(str(e.get('device_id') or '')) or {}
            ar = aree.get(str(e.get('area_id') or d.get('area_id') or ''), '')
            if ar or d:
                meta[eid] = {'a': ar, 'i': str(d.get('id') or ''), 'n': str(d.get('name_by_user') or d.get('name') or ''),
                             'm': str(d.get('model') or ''), 'p': str(d.get('manufacturer') or '')}
        return meta

    def _casa_meta(self):
        """{entita: {a: stanza, i: id dispositivo, n: nome, m: modello, p: produttore}}.
        Template a blocchi piccoli (errore isolato per blocco), poi fallback sui registri su file.
        Cache 5 minuti SOLO se il risultato e' buono; se vuoto/parziale si riprova dopo 20 secondi."""
        c = getattr(self, '_casa_meta_c', None)
        t = time.monotonic()
        if c and t - c[0] < c[2]:
            return c[1]
        try:
            stati = self.get_state() or {}
        except Exception as e:
            self.log('casa: stati non letti per i metadati: %s' % type(e).__name__)
            stati = {}
        ids = [k for k in stati if k.split('.', 1)[0] in casa.DOMINI_TUTTI]
        meta, errori, blocchi = {}, 0, 0
        for i in range(0, len(ids), 25):
            blocco = ids[i:i + 25]
            blocchi += 1
            try:
                self._casa_norm(self.render_template(self._casa_tpl(blocco)), meta)
            except Exception as e:
                errori += 1
                self.log('casa: metadati blocco %d falliti (%s), provo una per una' % (blocchi, type(e).__name__))
                for eid in blocco:
                    try:
                        self._casa_norm(self.render_template(self._casa_tpl([eid])), meta)
                    except Exception:
                        pass
        da_file = 0
        if ids and len([k for k, v in meta.items() if v['a']]) < max(1, len(ids) // 10):
            self.log('casa: metadati da HA incompleti (%d/%d): uso i registri su file' % (len(meta), len(ids)))
            for k, v in self._casa_registri(ids).items():
                if k not in meta or (v['a'] and not meta[k]['a']):
                    meta[k] = v
                    da_file += 1
        buono = bool(meta) and any(v['a'] for v in meta.values())
        if not buono:
            self.log('casa: ATTENZIONE metadati vuoti (%d entita, %d blocchi con errore)' % (len(ids), errori))
        self._casa_diag_meta = {'entita': len(ids), 'con_metadati': len(meta), 'errori_blocchi': errori, 'da_file': da_file}
        self._casa_meta_c = (t, meta, 300 if buono else 20)
        return meta

    def _casa_aree(self):
        return {k: v['a'] for k, v in self._casa_meta().items() if v['a']}

    def _casa_tutte(self):
        """Tutte le entita' gestibili (consentite o no) con stato attuale."""
        try:
            stati = self.get_state()
        except Exception as e:
            self.log('casa: stati non letti: %s' % type(e).__name__)
            return []
        meta = self._casa_meta()
        disp = {k: {'id': v['i'], 'nome': v['n'], 'modello': v['m'], 'produttore': v['p']} for k, v in meta.items() if v['i']}
        return casa.costruisci_elenco(stati, self._casa_aree(), disp)

    def _casa_leggi(self, eid):
        try:
            v = self.get_state(eid, attribute='all')
        except Exception:
            return None
        return casa.da_stato(eid, v, self._casa_aree().get(eid, ''))

    def _casa_cfg(self):
        return casa.carica_config(self.db.kv_get('casa_entita'))

    def _casa_reg(self, dettaglio, esito='ok'):
        try:
            self.assistant.registra('casa', dettaglio, esito)
        except Exception as e:
            self.log('casa: registro non scritto: %s' % type(e).__name__)

    # --- comandi del pannello -------------------------------------------
    def casa_elenco(self, args=None):
        elenco = self._casa_tutte()
        cfg = self._casa_cfg()
        return {'ok': True, 'error': None, 'data': {
            'gruppi': casa.gruppi(elenco, cfg), 'consentite': cfg['entita'], 'sensibili': cfg['sensibili'],
            'n_entita': len(elenco), 'vuota': casa.config_vuota(cfg)}}

    def casa_salva(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma esplicita per cambiare cosa Lio puo\' leggere e comandare.'}
        elenco = self._casa_tutte()
        if not elenco:
            return {'ok': False, 'data': None, 'error': 'Non riesco a leggere le entità di Home Assistant.'}
        ent = [x for x in (args.get('entita') or []) if isinstance(x, str)]
        sens = [x for x in (args.get('sensibili') or []) if isinstance(x, str)]
        cfg = casa.valida_config(elenco, ent, sens)
        self.db.kv_set('casa_entita', json.dumps(cfg))
        self._casa_reg('Impostazioni casa: %d entità, %d sensibili' % (len(cfg['entita']), len(cfg['sensibili'])))
        return self.casa_elenco()

    # --- schermata Casa (stile Home): stato delle sole entita' consentite e comando con un tocco -------
    def casa_home(self, args=None):
        """Casa v3: stanze con DISPOSITIVI (una tessera per dispositivo fisico) e gruppi di sistema (AdGuard, Frigate, Sonos, meteo)."""
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            return {'ok': True, 'error': None, 'data': {'vuota': True, 'stanze': [], 'gruppi': []}}
        vista = casa.carica_vista(self.db.kv_get('casa_vista'))
        visibili = casa.consentite(self._casa_tutte(), cfg)      # stati SEMPRE freschi: la cache (5 min) copre solo stanza e dispositivo
        stanze, gruppi, nasc = casa.raggruppa(visibili, vista)
        return {'ok': True, 'error': None, 'data': {'vuota': False, 'notte': self._casa_notte(), 'nascoste': len(nasc),
                                                    'stanze': stanze, 'gruppi': gruppi, 'aperture': casa.aperture(visibili),
                                                    'non_disponibili': [{k: n.get(k, '') for k in ('id', 'nome', 'stanza', 'dominio', 'cambiato')}
                                                                        for n in nasc if n.get('motivo') == 'Non disponibile'],
                                                    'n_dispositivi': sum(len(x['dispositivi']) for x in stanze) + sum(len(g['dispositivi']) for g in gruppi),
                                                    'n_stanze': len([x for x in stanze if x['nome'] != 'Altro']),
                                                    'meta_ok': bool(getattr(self, '_casa_meta_c', None) and any(v['a'] for v in self._casa_meta_c[1].values()))}}

    def casa_diagnostica(self, args=None):
        """LETTURA: conteggi per capire perche' manca qualcosa in Casa (nessun comando, nessuna modifica)."""
        cfg = self._casa_cfg()
        elenco = self._casa_tutte()
        visibili = casa.consentite(elenco, cfg)
        vista = casa.carica_vista(self.db.kv_get('casa_vista'))
        stanze, gruppi, nasc = casa.raggruppa(visibili, vista)
        rel = {}
        for e in visibili:
            r = casa.rilevanza(e)
            rel[r] = rel.get(r, 0) + 1
        motivi = {}
        for n in nasc:
            m = n.get('motivo') or 'nascosta' if isinstance(n, dict) else 'nascosta'
            motivi[m] = motivi.get(m, 0) + 1
        return {'ok': True, 'error': None, 'data': {
            'entita_totali': len(elenco), 'consentite': len(visibili),
            'con_stanza': len([e for e in visibili if e.get('area')]),
            'con_dispositivo': len([e for e in visibili if (e.get('dev') or {}).get('id')]),
            'rilevanza': rel, 'nascoste': len(nasc), 'motivi_nascoste': motivi,
            'n_stanze': len([s for s in stanze if s['nome'] != 'Altro']),
            'stanze': [s['nome'] for s in stanze], 'gruppi': [g['id'] for g in gruppi],
            'metadati': getattr(self, '_casa_diag_meta', {})}}

    def _casa_notte(self):
        """True se la casa e' in «modo notte» (blocco tapparelle di notte o 'dormendo' acceso): solo lettura."""
        for eid in ('input_boolean.notte_tapparelle', 'input_boolean.dormendo'):
            try:
                if str(self.get_state(eid) or '').lower() == 'on':
                    return True
            except Exception:
                continue
        return False

    def _casa_vista_dati(self):
        cfg = self._casa_cfg()
        elenco = casa.consentite(self._casa_tutte(), cfg)
        return elenco, casa.carica_vista(self.db.kv_get('casa_vista'))

    def casa_vista(self, args=None):
        """Dispositivi che la schermata Casa non mostra (restano attivi per notifiche e controlli) e il motivo."""
        elenco, vista = self._casa_vista_dati()
        _s, _g, nasc = casa.raggruppa(elenco, vista)
        return {'ok': True, 'error': None, 'data': {'nascoste': nasc, 'n': len(nasc)}}

    def casa_vista_imposta(self, args):
        args = args if isinstance(args, dict) else {}
        if args.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma esplicita per cambiare cosa mostra Casa.'}
        eid = args.get('id')
        if not isinstance(eid, str) or not isinstance(args.get('mostra'), bool):
            return {'ok': False, 'data': None, 'error': 'Indica quale dispositivo e se mostrarlo.'}
        elenco, vista = self._casa_vista_dati()
        try:
            nuova = casa.imposta_vista_dispositivo(vista, eid, args['mostra'], elenco)
        except casa.CasaErrore as e:
            return {'ok': False, 'data': None, 'error': str(e)}
        self.db.kv_set('casa_vista', json.dumps(nuova))
        self._casa_reg('Vista Casa: %s %s' % (eid, 'mostrato' if args['mostra'] else 'nascosto'))
        return self.casa_vista()

    def casa_comando(self, args):
        """Un tocco dalla schermata Casa. Stesse regole della chat: solo entita' consentite, le delicate chiedono conferma."""
        args = args if isinstance(args, dict) else {}
        eid, comando = str(args.get('id') or ''), casa.comando_valido(args.get('comando'))
        if not comando:
            return {'ok': False, 'data': None, 'error': 'Comando non valido.'}
        cfg = self._casa_cfg()
        e = next((x for x in casa.consentite(self._casa_tutte(), cfg) if x['id'] == eid), None)
        if e is None:
            self._casa_reg('Rifiutato (non consentita): %s' % eid[:60], 'rifiutato')
            return {'ok': False, 'data': None, 'error': 'Non ho il permesso di comandarla (Impostazioni > Casa).'}
        testo = self._casa_esegui([e], comando, args.get('valore'), None, False, args.get('conferma') is True)
        nuovo = self._casa_leggi(eid) or e
        for _ in range(4):                       # lo stato cambia un attimo dopo il servizio: attendo fino a ~1 s invece di rispondere con quello vecchio
            if nuovo.get('stato') != e.get('stato') or (nuovo.get('attrs') or {}) != (e.get('attrs') or {}) or comando not in casa.COMANDI:
                break
            time.sleep(0.25)
            nuovo = self._casa_leggi(eid) or nuovo
        return {'ok': True, 'error': None, 'data': {'testo': testo, 'stato': nuovo.get('stato'), 'attrs': nuovo.get('attrs') or {}}}

    # --- Lio e la casa: stato e azioni rapide (solo lettura qui; le azioni passano dalla chat) -------
    def _lio_casa_entita(self):
        """Entita' consentite con stato attuale. Config vuota = niente (Lio non guarda e non comanda nulla)."""
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            return []
        return casa.consentite(self._casa_tutte(), cfg)

    def lio_casa_rapido(self, args=None):
        """Riepilogo compatto + 4-6 azioni rapide SICURE. Ogni azione e' {etichetta, testo}: la UI manda `testo` alla chat
        come se l'utente l'avesse scritto (cosi' valgono permessi, conferme e «annulla» di sempre). Mai serrature/allarmi/garage."""
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            return {'ok': True, 'error': None, 'data': {'vuota': True, 'messaggio': MSG_VUOTO, 'riepilogo': None, 'azioni': []}}
        ents = casa.consentite(self._casa_tutte(), cfg)
        puo = casa.leggi_annulla(self.db.kv_get('casa_annulla'), self._casa_ora()) is not None
        d = casa.riepilogo_casa(ents, puo)
        d['vuota'] = False
        d['messaggio'] = None
        return {'ok': True, 'error': None, 'data': d}

    # --- meteo (sola lettura dell'entita' weather consentita) -------------
    def meteo_risposta(self, it):
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            return "Per dirti il meteo mi serve l'entità meteo di Home Assistant: consentila in Impostazioni > Casa."
        ents = [e for e in casa.consentite(self._casa_tutte(), cfg) if e.get('dominio') == 'weather']
        if not ents:
            return "Non vedo un'entità meteo tra quelle consentite: aggiungila in Impostazioni > Casa (gruppo Meteo)."
        e = sorted(ents, key=lambda x: (0 if 'home' in x['id'] or 'casa' in x['id'] else 1, x['id']))[0]
        prev = []
        if (it or {}).get('quando') != 'ora':
            try:
                r = self.call_service('weather/get_forecasts', entity_id=e['id'], type='daily')
                r = (r or {}).get('service_response', r) if isinstance(r, dict) else {}
                prev = ((r or {}).get(e['id']) or {}).get('forecast') or []
            except Exception as ex:      # noqa: BLE001
                self.log('meteo: previsioni non lette: %s' % type(ex).__name__)
        return meteo.descrivi(e.get('stato'), e.get('attrs') or {}, prev, it)

    # --- domande di stato -----------------------------------------------
    def casa_stato(self, q):
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            return MSG_VUOTO.replace('non comando niente in casa', 'non leggo niente in casa')
        ents = casa.consentite(self._casa_tutte(), cfg)
        t = casa.norm(q)
        if re.search(r'\b(apert[oaie]|sblocca\w*)\b', t) and re.match(r'^(cosa|che cosa|quali cose|c e qualcosa|ci sono cose|dimmi cosa)\b', t):
            return self._casa_aperto(ents)
        if re.match(r'^quali\b', t) and re.search(r'\b(accese|accesi|aperte|aperti)\b', t):
            return self._casa_quali(q, t, ents)
        if any(k in t for k in ('temperatur', 'gradi', 'caldo', 'freddo', 'umidit')):
            return self._casa_stato_temp(q, t, ents)
        r = casa.trova(q, ents, tutto=True if casa.parole_dominio(t)[1] else None)
        trovate = r['trovate'] or r['ambiguo']
        if not trovate:
            return "Non trovo niente del genere tra le cose che mi hai consentito (Impostazioni > Casa)."
        righe = [casa.descrivi(e) for e in trovate[:8]]
        for w, stato in (('accesa', 'on'), ('acceso', 'on'), ('accese', 'on'), ('accesi', 'on'), ('spenta', 'off'), ('spento', 'off'),
                         ('spente', 'off'), ('spenti', 'off'), ('aperta', 'open'), ('aperto', 'open'), ('aperte', 'open'), ('aperti', 'open'),
                         ('chiusa', 'closed'), ('chiuso', 'closed'), ('chiuse', 'closed'), ('chiusi', 'closed')):
            if w in t.split():
                alt = {'on': ('on', 'open'), 'off': ('off', 'closed'), 'open': ('open', 'on', 'unlocked'), 'closed': ('closed', 'off', 'locked')}[stato]
                tutte = all(e['stato'] in alt for e in trovate)
                if len(trovate) == 1:
                    return ('Sì. ' if tutte else 'No. ') + righe[0] + '.'
                return ('Sì, tutte. ' if tutte else 'No, non tutte. ') + '\n'.join(righe)
        return '\n'.join(righe) if len(righe) > 1 else righe[0] + '.'

    def _casa_aperto(self, ents):
        """Cosa e' aperto o sbloccato tra le entita' consentite (finestre, porte, tapparelle, serrature)."""
        aperte = [e for e in ents if (e['dominio'] == 'binary_sensor' and e['attrs'].get('device_class') in casa.APERTURE and e['stato'] == 'on')
                  or (e['dominio'] == 'cover' and e['stato'] == 'open') or (e['dominio'] == 'lock' and e['stato'] == 'unlocked')]
        if not aperte:
            return 'Tra le cose che mi hai consentito non risulta aperto niente.'
        return 'Aperto: ' + ', '.join(e['nome'] + (' (%s)' % e['area'] if e['area'] else '') for e in aperte[:10]) + '.'

    def _casa_quali(self, q, t, ents):
        dom = casa.parole_dominio(t)[0]
        acceso = bool(re.search(r'\b(accese|accesi)\b', t))
        pool = [e for e in ents if not dom or e['dominio'] in dom]
        ok = ('on',) if acceso else ('open', 'on', 'unlocked')
        sel = [e for e in pool if e['stato'] in ok]
        if not sel:
            return 'Nessuna, tra le cose che mi hai consentito.'
        return ', '.join(e['nome'] + (' (%s)' % e['area'] if e['area'] else '') for e in sel[:12]) + '.'

    def _casa_stato_temp(self, q, t, ents):
        umid = 'umidit' in t
        pool = [e for e in ents if (e['dominio'] == 'sensor' and e['attrs'].get('device_class') == ('humidity' if umid else 'temperature'))
                or (e['dominio'] == 'climate' and not umid)]
        tok = casa._contenuto(t)
        trovate = [e for e in pool if all(any(casa._combacia(w, p) for p in casa._parole_entita(e)) for w in tok)] if tok else pool
        if not trovate:
            return "Non trovo un sensore di %s tra le cose che mi hai consentito." % ('umidità' if umid else 'temperatura')
        out = []
        for e in trovate[:6]:
            a = e['attrs']
            if e['dominio'] == 'climate':
                cur = casa._num(a.get('current_temperature'))
                out.append('%s: %s' % (e['nome'], ('%s °C' % casa._fmt(cur)) if cur is not None else 'temperatura non disponibile'))
            else:
                v = casa._num(e['stato'])
                out.append('%s: %s' % (e['nome'], ('%s %s' % (casa._fmt(v), a.get('unit_of_measurement') or '')).strip() if v is not None else 'non disponibile'))
        return '\n'.join(out)

    # --- azioni ---------------------------------------------------------
    def casa_azione(self, q, comando, valore=None, tutto=None, testo_utente=None, da_ia=False, conferma=False):
        """Risolve il nome tra le SOLE entita' consentite ed esegue. Ritorna il testo da dire all'utente."""
        comando = casa.comando_valido(comando)
        if not comando:
            self._casa_reg('Comando non valido: %s' % str(q)[:60], 'rifiutato')
            return 'Posso solo accendere, spegnere, aprire, chiudere o impostare.'
        cfg = self._casa_cfg()
        if casa.config_vuota(cfg):
            self._casa_reg('Rifiutato (nessuna entità consentita): %s %s' % (comando, str(q)[:60]), 'rifiutato')
            return MSG_VUOTO
        tutte = self._casa_tutte()
        cons = casa.consentite(tutte, cfg)
        r = casa.trova(q, cons, comando, tutto)
        if not r['trovate'] and not r['ambiguo']:
            fuori = casa.trova(q, [e for e in tutte if e not in cons and e['classe'] != 'lettura'], comando, tutto)
            nomi = [e['nome'] for e in (fuori['trovate'] or fuori['ambiguo'])]
            if nomi:
                self._casa_reg('Rifiutato (non consentita): %s %s' % (comando, ', '.join(nomi)[:120]), 'rifiutato')
                return ('Non ho il permesso di comandare %s. Se vuoi, lo abiliti in Impostazioni > Casa.' % ', '.join(nomi[:3]))
            self._casa_reg('Nessuna entità trovata: %s %s' % (comando, str(q)[:60]), 'rifiutato')
            return 'Non trovo niente del genere tra le cose che mi hai consentito (Impostazioni > Casa).'
        if r['ambiguo']:
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'casa_scelta', 'ids': [e['id'] for e in r['ambiguo']], 'comando': comando,
                                                       'valore': valore, 'quando': self._casa_ora().isoformat(timespec='seconds')}))
            return 'Quale intendi? %s. Dimmelo (anche «tutte»).' % ', '.join(e['nome'] + (' (%s)' % e['area'] if e['area'] else '') for e in r['ambiguo'])
        return self._casa_esegui(r['trovate'], comando, valore, testo_utente, da_ia, conferma)

    def _casa_esegui(self, ents, comando, valore, testo_utente=None, da_ia=False, conferma=False):
        cfg = self._casa_cfg()
        voci, righe = [], []
        for e in ents:
            if e['dominio'] in casa.DOMINI_MAI or e['classe'] not in ('normale', 'sensibile'):
                continue
            if not e.get('derivata') and e['id'] not in (cfg['sensibili'] if e['classe'] == 'sensibile' else cfg['entita']):
                self._casa_reg('Rifiutato (non consentita): %s' % e['nome'], 'rifiutato')
                righe.append('Non ho il permesso di comandare %s.' % e['nome'])
                continue
            if da_ia and not casa.coerente(testo_utente or '', comando, e):
                self._casa_reg('Rifiutato (la tua frase non lo chiedeva): %s %s' % (comando, e['nome']), 'rifiutato')
                righe.append('Non ho capito bene cosa vuoi fare con %s: scrivimelo di nuovo.' % e['nome'])
                continue
            try:
                pi = casa.piano(e, comando, valore)
            except casa.CasaErrore as x:
                self._casa_reg('Rifiutato: %s %s' % (comando, e['nome']), 'rifiutato')
                righe.append(str(x))
                continue
            voci.append((e, pi))
        sens = [e for e, _ in voci if e['classe'] == 'sensibile']
        if sens and not conferma:
            if len(voci) > 1:  # le sensibili si fanno una alla volta
                voci = [(e, p) for e, p in voci if e['classe'] != 'sensibile']
                righe.append('Per %s ti chiedo di dirmelo da sola, una alla volta.' % ', '.join(e['nome'] for e in sens))
            else:
                e = sens[0]
                self.db.kv_set('chat_pending', json.dumps({'tipo': 'casa', 'ids': [e['id']], 'comando': comando, 'valore': valore,
                                                           'quando': self._casa_ora().isoformat(timespec='seconds')}))
                self._casa_reg('Chiesta conferma: %s %s' % (comando, e['nome']), 'conferma')
                return 'Questa è una cosa delicata: %s %s. Confermi? Rispondi sì.' % (comando, e['nome'])
        if voci:
            self.db.kv_set('chat_pending', '')
        snaps, buoni = [], 0
        for e, pi in voci:
            prima = self._casa_leggi(e['id']) or e
            snaps.append(casa.snapshot(prima))
            esito, testo = self._casa_chiama(e, pi, prima, comando)
            righe.append(testo)
            buoni += esito != 'no'
        if snaps:
            self.db.kv_set('casa_annulla', casa.memoria_annulla(snaps, self._casa_ora(), '%s %s' % (comando, ', '.join(s['nome'] for s in snaps))))
        if buoni:
            righe.append('Per tornare indietro scrivi «annulla».')
        return '\n'.join(righe) if righe else 'Non ho fatto niente.'

    def _casa_chiama(self, e, pi, prima, comando):
        """Chiama i servizi, rilegge lo stato e ritorna (esito, testo) con l'esito VERO."""
        try:
            for dom, srv, dati in pi['chiamate']:
                self.call_service('%s/%s' % (dom, srv), **dati)
        except Exception as x:
            self.log('casa: servizio non riuscito: %s' % type(x).__name__)
            self._casa_reg('Errore: %s %s' % (comando, e['nome']), 'errore')
            return 'no', 'Non sono riuscito a comandare %s.' % e['nome']
        esito, testo = 'no', ''
        for i in range(self.CASA_TENTATIVI):
            self._casa_pausa()
            dopo = self._casa_leggi(e['id'])
            esito, testo = casa.verifica(dopo, pi, prima)
            if esito != 'no':
                break
        self._casa_reg('%s %s: %s' % (comando, e['nome'], testo[:120]), 'ok' if esito != 'no' else 'errore')
        return esito, testo

    # --- annulla --------------------------------------------------------
    def casa_annulla(self, conferma=False):
        d = casa.leggi_annulla(self.db.kv_get('casa_annulla'), self._casa_ora())
        if not d:
            return None
        cfg = self._casa_cfg()
        righe, fatte = [], 0
        sens = [v for v in d['voci'] if v['classe'] == 'sensibile']
        if sens and not conferma:
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'casa', 'undo': True, 'quando': self._casa_ora().isoformat(timespec='seconds')}))
            self._casa_reg('Chiesta conferma: annulla %s' % d.get('descr', ''), 'conferma')
            return 'Per tornare indietro su %s serve la tua conferma. Confermi? Rispondi sì.' % ', '.join(v['nome'] for v in sens)
        for v in d['voci']:
            if v['id'] not in (cfg['sensibili'] if v['classe'] == 'sensibile' else cfg['entita']):
                self._casa_reg('Annulla rifiutato (non consentita): %s' % v['nome'], 'rifiutato')
                righe.append('Non ho il permesso di comandare %s.' % v['nome'])
                continue
            try:
                pi = casa.piano_annulla(v)
            except casa.CasaErrore:
                pi = None
            if not pi:
                righe.append('%s: non so come rimetterlo com\'era.' % v['nome'])
                continue
            prima = self._casa_leggi(v['id'])
            if prima is None:
                righe.append('%s non risponde.' % v['nome'])
                continue
            esito, testo = self._casa_chiama(prima, pi, prima, 'annulla')
            righe.append(testo)
            fatte += esito != 'no'
        if fatte:
            self.db.kv_set('casa_annulla', '')
        self.db.kv_set('chat_pending', '')
        return '\n'.join(righe)

    # --- dalla chat -----------------------------------------------------
    def _chat_casa(self, it, text):
        if it.get('tipo') == 'casa_stato':
            return self.casa_stato(it.get('q') or text)
        # il testo che comanda e' SEMPRE la frase scritta dall'utente in chat (mai mail o altre fonti)
        return self.casa_azione(it.get('q') or text, it.get('comando'), it.get('valore'), it.get('tutto'),
                                testo_utente=text, da_ia=bool(it.get('da_ia')))

    def _casa_scelta(self, pend, text):
        """Risposta a 'Quale intendi?'. None se la frase non c'entra."""
        try:
            quando = datetime.fromisoformat(pend.get('quando'))
        except (TypeError, ValueError):
            quando = None
        if not quando or (self._casa_ora() - quando).total_seconds() > casa.SCADENZA_CONFERMA_MIN * 60:
            self.db.kv_set('chat_pending', '')
            return None
        ids = set(pend.get('ids') or [])
        opz = [e for e in self._casa_tutte() if e['id'] in ids]
        scelte = casa.scegli_tra(opz, text)
        if not scelte:
            return None
        self.db.kv_set('chat_pending', '')
        return self._casa_esegui(scelte, pend.get('comando'), pend.get('valore'))

    def _casa_conferma(self, p):
        try:
            quando = datetime.fromisoformat(p.get('quando'))
        except (TypeError, ValueError):
            quando = None
        if not quando or (self._casa_ora() - quando).total_seconds() > casa.SCADENZA_CONFERMA_MIN * 60:
            return 'La conferma è scaduta: dimmi di nuovo cosa vuoi fare.'
        if p.get('undo'):
            return self.casa_annulla(conferma=True) or 'Non c\'è più niente da annullare.'
        ids = set(p.get('ids') or [])
        ents = [e for e in self._casa_tutte() if e['id'] in ids]
        if not ents:
            return 'Non trovo più quel dispositivo.'
        return self._casa_esegui(ents, p.get('comando'), p.get('valore'), conferma=True)


def modulo_casa(app):
    """La Casa come modulo: i suoi comandi, per il registro. `app` e' chi ha il mixin (ha i metodi casa_*)."""
    return Modulo('casa', descrizione='Home Assistant: stato e comandi sulle sole entita\' consentite', comandi=[
        Comando('casa_elenco', app.casa_elenco, LETTURA, descrizione='Elenco delle entita\' della casa che Lio puo\' toccare, per stanza'),
        Comando('casa_home', app.casa_home, LETTURA, descrizione='Riepilogo della casa per la schermata iniziale'),
        Comando('casa_salva', app.casa_salva, SCRITTURA, conferma=True, descrizione='Sceglie quali entita\' Lio puo\' leggere e comandare'),
        Comando('casa_vista', app.casa_vista, LETTURA, descrizione='Dispositivi nascosti dalla schermata Casa (restano attivi per notifiche e controlli)'),
        Comando('casa_diagnostica', app.casa_diagnostica, LETTURA, descrizione='Diagnostica Casa: conteggi di entita, stanze, dispositivi, nascoste ed errori metadati'),
        Comando('casa_vista_imposta', app.casa_vista_imposta, SCRITTURA, conferma=True, descrizione='Mostra o nasconde un dispositivo nella schermata Casa'),
        Comando('casa_comando', app.casa_comando, SCRITTURA, lento=True, conferma=True,
                descrizione='Un comando a un\'entita\' consentita; le delicate chiedono sempre conferma'),
        Comando('lio_casa_rapido', app.lio_casa_rapido, LETTURA, lento=True,
                descrizione='Riepilogo compatto e azioni rapide sicure per la casa'),
    ])

"""Comandi degli Osservatori («avvisami se...»), del Piano azioni («Cosa farò nelle prossime ore») e del Registro attivita'.
Un osservatore LEGGE soltanto (pagine pubbliche, ricerche, stati di casa) e ti avvisa: non compra, non scrive, non accede con login."""
import json
import threading
from datetime import datetime, timedelta

import acquisti as AQ
import agente as AG
import osservatori as OS
import provider_ai as PA
import uscita as US
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_CONFIG = 'osservatori_config'
KV_PIANO = 'piano_stato'
_LOCK = threading.Lock()
ORE_PIANO = 12


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            AQ.blocca_dati_pagamento({k: v for k, v in a.items() if k != 'conferma'})
            return _ok(f(self, a))
        except (OS.ErroreOsservatori, AQ.ErroreAcquisti, AG.ErroreAgente) as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


def _pubblico(v):
    """Cio' che vede il pannello: niente di piu' del necessario."""
    k = ('id', 'tipo', 'nome', 'attivo', 'url', 'parola', 'quando', 'query', 'entita', 'operatore', 'soglia', 'ogni_min', 'scade', 'scaduto',
         'ultimo_controllo', 'ultimo_esito', 'errori', 'avvisi', 'storia', 'creato', 'non_prima')
    return {x: v[x] for x in k if x in v}


class OsservatoriMixin:
    def _osv(self):
        return OS.Osservatori(self.db.kv_get, self.db.kv_set)

    def _osv_cfg(self):
        try:
            d = json.loads(self.db.kv_get(KV_CONFIG) or '{}')
        except (ValueError, TypeError):
            d = {}
        d = d if isinstance(d, dict) else {}
        try:
            mx = int(d.get('controlli_giorno', OS.CONTROLLI_GIORNO))
        except (TypeError, ValueError):
            mx = OS.CONTROLLI_GIORNO
        return {'controlli_giorno': max(0, min(mx, 200)), 'attivo': d.get('attivo', True) is not False}

    def _osv_membro(self):
        return bool(getattr(self, '_membro', False))

    # ----- comandi
    @_sicuro
    def osserva_elenco(self, a):
        """Osservatori, limiti e impostazioni."""
        o = self._osv()
        return {'osservatori': [_pubblico(v) for v in o.elenco()], 'config': self._osv_cfg(), 'casa': not self._osv_membro(),
                'limiti': {'intervallo_min': OS.INTERVALLO_MIN, 'max': OS.MAX_OSSERVATORI, 'per_giorno': OS.CONTROLLI_OSS_GIORNO},
                'tipi': [t for t in OS.TIPI if t != 'casa' or not self._osv_membro()]}

    @_sicuro
    def osserva_crea(self, a):
        """Crea un osservatore. Con anteprima=true mostra solo cosa controllerei, senza salvare."""
        tipo = str(a.get('tipo') or '')
        if tipo == 'casa' and self._osv_membro():
            raise OS.ErroreOsservatori('La Casa non e\' tra le cose che puoi osservare qui.')
        campi = dict(tipo=tipo, nome=a.get('nome') or a.get('parola') or a.get('query') or '', url=a.get('url') or '', parola=a.get('parola') or '',
                     query=a.get('query') or '', quando=a.get('quando') or 'compare', entita=a.get('entita') or '', operatore=a.get('operatore') or '>',
                     soglia=a.get('soglia'), ogni_min=a.get('ogni_min') or OS.INTERVALLO_PREDEFINITO, scade_giorni=a.get('scade_giorni') or 30)
        if a.get('anteprima') is True:
            tmp = OS.Osservatori(lambda k, d=None: None, lambda k, v: None, datetime.now)
            v = tmp.crea(**campi)
            return {'anteprima': _pubblico(v), 'frase': self._osv_frase(v), 'dominio': OS.dominio(v.get('url')) or ('web' if tipo == 'ricerca' else '')}
        with _LOCK:
            v = self._osv().crea(**campi)
        self._ag_reg('osservatore_nuovo', '%s: %s' % (v['tipo'], v['nome'][:60]))
        return {'osservatorio': _pubblico(v), 'frase': self._osv_frase(v)}

    @staticmethod
    def _osv_frase(v):
        ogni = v['ogni_min']
        freq = 'ogni %d min' % ogni if ogni < 120 else 'ogni %d ore' % round(ogni / 60)
        if v['tipo'] == 'pagina':
            return 'Controllo %s %s e ti avviso se cambia.' % (OS.dominio(v['url']), freq)
        if v['tipo'] == 'parola':
            return 'Controllo %s %s e ti avviso quando «%s» %s.' % (OS.dominio(v['url']), freq, v['parola'], 'sparisce' if v['quando'] == 'sparisce' else 'compare')
        if v['tipo'] == 'ricerca':
            return 'Cerco «%s» sul web %s e ti avviso quando «%s» %s.' % (v['query'], freq, v['parola'], 'sparisce' if v['quando'] == 'sparisce' else 'compare')
        return 'Guardo %s %s e ti avviso quando e\' %s %s.' % (v['entita'], freq, v['operatore'], v['soglia'])

    @_sicuro
    def osserva_imposta(self, a):
        """Pausa, ripresa, intervallo o rinvio di un osservatore."""
        with _LOCK:
            v = self._osv().imposta(str(a.get('id') or ''), attivo=a.get('attivo') if 'attivo' in a else None,
                                    ogni_min=a.get('ogni_min'), rimanda_min=a.get('rimanda_min'))
        return {'osservatorio': _pubblico(v)}

    @_sicuro
    def osserva_togli(self, a):
        """Toglie un osservatore."""
        if a.get('conferma') is not True:
            raise OS.ErroreOsservatori('Serve la tua conferma.')
        with _LOCK:
            self._osv().togli(str(a.get('id') or ''))
        self._ag_reg('osservatore_tolto', str(a.get('id'))[:20])
        return {'tolto': True}

    @_sicuro
    def osserva_config(self, a):
        """Interruttore generale e tetto di controlli al giorno."""
        if a.get('conferma') is not True:
            raise OS.ErroreOsservatori('Serve la tua conferma.')
        c = self._osv_cfg()
        if 'attivo' in a:
            c['attivo'] = bool(a['attivo'])
        if 'controlli_giorno' in a:
            try:
                c['controlli_giorno'] = max(0, min(int(a['controlli_giorno']), 200))
            except (TypeError, ValueError):
                raise OS.ErroreOsservatori('Numero non valido.')
        self.db.kv_set(KV_CONFIG, json.dumps(c))
        return c

    @_sicuro
    def osserva_ora(self, a):
        """Controlla subito un osservatore (conta nei tetti)."""
        oid = str(a.get('id') or '')
        v = next((x for x in self._osv().elenco() if x['id'] == oid), None)
        if not v:
            raise OS.ErroreOsservatori('Osservatore non trovato.')
        if not self._osv_ok():
            raise OS.ErroreOsservatori('Internet e AI esterne sono spenti nei Permessi.')
        esito = self._osv_controlla(v)
        nuovo = next((x for x in self._osv().elenco() if x['id'] == oid), v)
        return {'osservatorio': _pubblico(nuovo), 'esito': esito}

    # ----- controllo programmato
    def _osv_ok(self):
        try:
            return self._perm_esterne_ok()
        except Exception:      # noqa: BLE001
            return False

    def _osv_leggi(self, v):
        """(testo, valore). Solleva AG.Fermo se serve il consenso, ErroreAgente/ErroreWeb per gli errori."""
        t = v['tipo']
        if t == 'casa':
            if self._osv_membro() or self._perm().livello('casa') == 'nessuno':
                raise AG.ErroreAgente('Casa non disponibile.')
            return '', self.get_state(v['entita'])
        if t == 'ricerca':
            items = self._ag_web_cerca(v['query'])
            return ' '.join('%s %s' % (x.get('titolo', ''), x.get('dettaglio', '')) for x in items), None
        dom = OS.dominio(v['url'])
        try:
            r = self._ag_gate('web', dom, ['pagina pubblica'], 'Lio leggerebbe la pagina pubblica %s' % v['url'][:120], 'Osservatore «%s»' % v['nome'][:40], None)
        except US.ServeConsenso:
            raise AG.Fermo('consenso')
        if r != 'ok':
            raise AG.ErroreAgente('Uscita verso %s non consentita.' % dom)
        try:
            return self._ag_web().leggi_pagina(v['url']).get('testo', ''), None
        except PA.ErroreWeb as e:
            raise AG.ErroreAgente(str(e))

    def _osv_controlla(self, v):
        """Un controllo. Ritorna una frase per l'utente. Errori e consensi mancanti non fanno rumore."""
        o = self._osv()
        try:
            testo, valore = self._osv_leggi(v)
        except AG.Fermo:
            return 'Serve il tuo ok per leggere il sito (guarda «Serve il tuo ok»).'
        except (AG.ErroreAgente, Exception) as e:      # noqa: BLE001
            with _LOCK:
                o.registra(v['id'], errore=str(e) if isinstance(e, AG.ErroreAgente) else type(e).__name__)
            return 'Non sono riuscito a controllare.'
        with _LOCK:
            avviso, dett = o.registra(v['id'], testo=testo, valore=valore)
        if avviso:
            titolo, msg = OS.testo_avviso(v, avviso, dett)
            try:
                self.notify(titolo, msg, tag='osv-' + v['id'], categoria='proposte', vai='oggi')
            except Exception as e:      # noqa: BLE001
                self.log('osservatori: notifica non inviata (%s)' % type(e).__name__)
            return 'Avviso inviato.'
        return 'Controllato: niente di nuovo.'

    def osservatori_giro(self, kwargs=None):
        cfg = self._osv_cfg()
        if not cfg['attivo'] or not cfg['controlli_giorno'] or not self._osv_ok():
            return
        try:
            dovuti = self._osv().dovuti(cfg['controlli_giorno'])
            self._osv().pulisci_scaduti()
        except Exception as e:      # noqa: BLE001
            self.log('osservatori: giro saltato (%s)' % type(e).__name__)
            return
        for v in dovuti[:6]:       # al massimo 6 per giro: mai raffiche
            try:
                self._osv_controlla(v)
            except Exception as e:      # noqa: BLE001
                self.log('osservatori: controllo fallito (%s)' % type(e).__name__)

    # ----- piano azioni
    def _piano_stato(self):
        try:
            d = json.loads(self.db.kv_get(KV_PIANO) or '{}')
        except (ValueError, TypeError):
            d = {}
        return d if isinstance(d, dict) else {}

    @_sicuro
    def piano_azioni(self, a):
        """«Cosa farò nelle prossime ore»: controlli programmati, cose che aspettano te, con Ferma e Rimanda dove si puo'."""
        try:
            ore = max(1, min(int(a.get('ore') or ORE_PIANO), 48))
        except (TypeError, ValueError):
            ore = ORE_PIANO
        ora = datetime.now()
        limite = ora + timedelta(hours=ore)
        voci = []
        cfg = self._osv_cfg()
        ok = cfg['attivo'] and self._osv_ok()
        o = self._osv()
        for v in o.elenco():
            if v.get('scaduto'):
                continue
            p = o.prossimo(v) if ok else None
            if v.get('attivo') and p and p <= limite:
                voci.append({'id': 'oss:' + v['id'], 'tipo': 'osservatore', 'titolo': 'Controllo «%s»' % v['nome'][:50],
                             'quando': max(p, ora).isoformat(timespec='minutes'), 'nota': self._osv_frase({**v, 'ogni_min': v['ogni_min']}),
                             'azioni': ['ferma', 'rimanda']})
        try:
            mon = AQ.Monitor(self.db.kv_get, self.db.kv_set)
            for m in mon.elenco()[:10]:
                ult = m.get('ultimo_controllo')
                try:
                    p = datetime.fromisoformat(ult) + timedelta(hours=AQ.INTERVALLO_MIN_ORE) if ult else ora
                except ValueError:
                    p = ora
                if p <= limite:
                    voci.append({'id': 'acq:' + str(m.get('id')), 'tipo': 'prezzo', 'titolo': 'Controllo il prezzo di «%s»' % str(m.get('nome'))[:40],
                                 'quando': max(p, ora).isoformat(timespec='minutes'), 'nota': 'Ti avviso se scende sotto %.2f €. La gestisci da Acquisti.' % float(m.get('soglia') or 0),
                                 'azioni': []})
        except Exception:      # noqa: BLE001
            pass
        try:
            for d in self.assistant.pending_drafts(5):
                voci.append({'id': 'bozza:%s' % d.get('id'), 'tipo': 'attesa', 'titolo': 'Bozza pronta: aspetto il tuo ok',
                             'quando': ora.isoformat(timespec='minutes'), 'nota': str(d.get('oggetto') or d.get('subject') or '')[:80] or 'Non invio niente senza di te.', 'azioni': []})
            for e in self.assistant.pending_events(5):
                voci.append({'id': 'evento:%s' % e.get('pratica_id'), 'tipo': 'attesa', 'titolo': 'Scadenza da mettere in agenda',
                             'quando': ora.isoformat(timespec='minutes'), 'nota': '%s, %s' % (str(e.get('titolo'))[:50], e.get('scadenza')), 'azioni': []})
        except Exception:      # noqa: BLE001
            pass
        nascoste = {k: v for k, v in self._piano_stato().items() if isinstance(v, str) and v > ora.isoformat(timespec='seconds')}
        voci = [x for x in voci if x['id'] not in nascoste]
        voci.sort(key=lambda x: x['quando'])
        return {'voci': voci[:40], 'ore': ore, 'attivo': ok, 'ora': ora.isoformat(timespec='minutes'),
                'nota': '' if ok else 'Gli osservatori sono fermi: Internet e AI esterne sono spenti o l\'interruttore e\' su «spento».'}

    @_sicuro
    def piano_voce(self, a):
        """Ferma o rimanda una voce del piano (solo gli osservatori si possono fermare)."""
        vid = str(a.get('id') or '')
        azione = str(a.get('azione') or '')
        if azione not in ('ferma', 'rimanda'):
            raise OS.ErroreOsservatori('Azione non valida.')
        if not vid.startswith('oss:'):
            raise OS.ErroreOsservatori('Questa voce la gestisci dalla sua sezione.')
        with _LOCK:
            if azione == 'ferma':
                v = self._osv().imposta(vid[4:], attivo=False)
            else:
                v = self._osv().imposta(vid[4:], rimanda_min=int(a.get('minuti') or 240))
        self._ag_reg('piano_' + azione, v['nome'][:60])
        return {'osservatorio': _pubblico(v)}

    # ----- registro attivita'
    @_sicuro
    def registro_attivita(self, a):
        """Registro delle azioni di Lio con filtri (connessione, esito, testo, periodo)."""
        import permessi as PM
        try:
            lim = max(1, min(int(a.get('limite') or 80), 200))
        except (TypeError, ValueError):
            lim = 80
        conn = a.get('conn') if a.get('conn') in PM.CONNESSIONI else None
        esito = str(a['esito'])[:20] if a.get('esito') else None
        righe = self._perm().registro(conn, esito, 200)
        q = str(a.get('q') or '').strip().lower()[:40]
        if q:
            righe = [r for r in righe if q in (str(r.get('comando', '')) + ' ' + str(r.get('nota', ''))).lower()]
        gg = a.get('giorni')
        if gg:
            try:
                da = (datetime.now() - timedelta(days=max(1, min(int(gg), 90)))).isoformat(timespec='seconds')
                righe = [r for r in righe if str(r.get('quando', '')) >= da]
            except (TypeError, ValueError):
                pass
        return {'righe': righe[:lim], 'connessioni': list(PM.CONNESSIONI)}


def modulo_osservatori(app):
    c = Comando
    return Modulo('osservatori', [
        c('osserva_elenco', app.osserva_elenco, LETTURA, descrizione='Osservatori («avvisami se...») e loro limiti'),
        c('osserva_crea', app.osserva_crea, SCRITTURA, descrizione='Crea un osservatore o ne mostra l\'anteprima'),
        c('osserva_imposta', app.osserva_imposta, SCRITTURA, descrizione='Pausa, riprende o rimanda un osservatore'),
        c('osserva_togli', app.osserva_togli, SCRITTURA, conferma=True, descrizione='Toglie un osservatore'),
        c('osserva_config', app.osserva_config, SCRITTURA, conferma=True, descrizione='Interruttore e tetto dei controlli al giorno'),
        c('osserva_ora', app.osserva_ora, SCRITTURA, lento=True, descrizione='Controlla subito un osservatore'),
        c('piano_azioni', app.piano_azioni, LETTURA, descrizione='Cosa farà Lio nelle prossime ore'),
        c('piano_voce', app.piano_voce, SCRITTURA, descrizione='Ferma o rimanda una voce del piano'),
        c('registro_attivita', app.registro_attivita, LETTURA, descrizione='Registro delle attivita\' di Lio con filtri'),
    ], 'Osservatori, piano delle azioni e registro (leggono e avvisano, non agiscono)')

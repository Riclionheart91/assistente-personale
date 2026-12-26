"""Il «capo» dentro la chat (interruttore `capo_chat`, spento): unica voce, segue i lavori fino in fondo. Mixin di MailAssistant.

Legge tutto passando da permessi e controllore; ogni modifica si conferma in chat, una alla volta, e solo allora parte."""
import inspect
import json
import re
import threading
import uuid
from datetime import datetime

import agente as AG
import capo as CP
import core_base as CB
import thread as TH
from moduli import Comando, Modulo, SCRITTURA
from orchestratore import RIPIEGO

_RIFIUTO = 'Non sono riuscito a farlo: %s'


MAX_GIRI, MAX_MISSIONI = 6, 10
_RX_MAIL = re.compile(r'[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}')
# parole che uniscono un'altra richiesta a un comando di casa: allora decide il capo
_RX_COMPOSTA = re.compile(r'\b(poi|inoltre|anche|e (?:dimmi|controlla|guarda|ricordami|scrivi|cerca|manda|segna|fammi))\b', re.I)


def _leggibile(args):
    voci = ['%s: %s' % (k.replace('_', ' '), str(v)[:200]) for k, v in args.items()]
    return (' (%s)' % '; '.join(voci)) if voci else ''


def _quando(args):
    def leggi(v, formato):
        try:
            return datetime.strptime(str(v or ''), formato)
        except ValueError:
            return None
    d, o = leggi(args.get('data'), '%Y-%m-%d'), leggi(args.get('ora'), '%H:%M')
    return {'titolo': str(args.get('titolo') or '')[:150], 'data': d.date() if d else None, 'ora': o.time() if o else None}


def modulo_capo(app):
    """Comandi che prima esistevano solo come risposte della chat: promemoria, evento e mail nuova."""
    def comando(fn):
        def f(args=None):
            a = args or {}
            if a.get('conferma') is not True:
                return {'ok': False, 'data': None, 'error': 'Serve la tua conferma.'}
            it = _quando(a)
            if not it['titolo']:
                return {'ok': False, 'data': None, 'error': 'Manca il titolo.'}
            return {'ok': True, 'data': {'testo': fn(it)}, 'error': None}
        return f
    def mail_nuova(args=None):
        a = args or {}
        if a.get('conferma') is not True:
            return {'ok': False, 'data': None, 'error': 'Serve la tua conferma.'}
        if not _RX_MAIL.fullmatch(str(a.get('a') or '')) or not str(a.get('testo') or '').strip():
            return {'ok': False, 'data': None, 'error': 'Servono indirizzo e testo.'}
        mancano = CB.segnaposto(a.get('testo')) + CB.segnaposto(a.get('oggetto'))
        if mancano:
            return {'ok': False, 'data': None, 'error': 'La bozza ha parti da completare: %s' % ', '.join(mancano)}
        app.assistant.invia_nuova(a['a'], str(a.get('oggetto') or 'Richiesta'), str(a['testo']))
        return {'ok': True, 'data': {'msg': 'Inviata a %s.' % a['a']}, 'error': None}
    return Modulo('agenda_nuovi', [
        Comando('mail_nuova', mail_nuova, SCRITTURA, conferma=True, descrizione='Scrive e invia una mail nuova'),
        Comando('promemoria_nuovo', comando(lambda it: app._chat_promemoria(it)), SCRITTURA, conferma=True, descrizione='Crea un promemoria'),
        Comando('agenda_evento_nuovo', comando(lambda it: app._chat_evento(it)), SCRITTURA, conferma=True, descrizione='Mette un evento in calendario'),
    ])


class CapoMixin:
    def _capo_attivo(self):
        try:
            return bool(self.assistant.setting('capo_chat') and self.assistant.setting('usa_ia')
                        and getattr(self.assistant.llm, 'providers', None))
        except Exception:      # noqa: BLE001  - nel dubbio resta la chat di sempre
            return False

    def _capo_tocca(self, tipo, text):
        """Una chat sola: al capo va tutto, tranne le conferme e il comando di casa secco (riflesso immediato, senza modello)."""
        if tipo in ('conferma', 'annulla', 'casa_annulla') or len(text) <= 3:
            return False
        if tipo in ('casa', 'casa_stato'):
            return bool(_RX_COMPOSTA.search(text) or self._due_richieste(text))
        return True

    # --- come si usa un comando -------------------------------------------------
    def _capo_funzione(self, nome):
        if self.moduli.delega(nome):
            return getattr(self.assistant, '_api_' + nome)
        return self.moduli._comandi[nome][1].fn

    def _capo_codice(self, nome):
        """Il codice del comando, seguendo di un passo le funzioni a cui delega."""
        try:
            src = inspect.getsource(self._capo_funzione(nome))
        except Exception:      # noqa: BLE001
            return ''
        if len(src.strip().splitlines()) <= 4:
            for n in re.findall(r'\b(?:app|self)\.(\w+)', src)[:4]:
                f = getattr(self, n, None) or getattr(self.assistant, n, None)
                if callable(f) and n != nome:
                    try:
                        src += '\n' + inspect.getsource(f)
                    except Exception:      # noqa: BLE001
                        pass
        return src

    def _capo_argomenti(self, nome):
        return list(CP.ARGOMENTI[nome]) if nome in CP.ARGOMENTI else CP.nomi_argomenti(self._capo_codice(nome))

    def _capo_appunti(self):
        try:
            d = json.loads(self.db.kv_get('capo_appunti') or '{}')
        except ValueError:
            d = {}
        return d if isinstance(d, dict) else {}

    def _capo_sorgente(self, nome):
        visto = self._capo_appunti().get(nome)
        extra = '\nArgomenti: %s' % ', '.join(CP.ARGOMENTI[nome]) if nome in CP.ARGOMENTI else ''
        if visto:
            extra += '\nUltimo errore visto con questo comando: %s' % visto
        return self._capo_codice(nome)[:3000] + extra

    def _capo_prepara(self, nome, args):
        """Controlli prima di mettere in coda; per una mail nuova scrive qui la bozza, cosi' la confermi leggendola."""
        if nome != 'mail_nuova':
            return args, None
        to = str(args.get('a') or '').strip().lower()
        if not _RX_MAIL.fullmatch(to):
            return args, 'Manca un indirizzo email valido in "a": cercalo nei dati o chiedilo all\'utente.'
        oggetto, testo = str(args.get('oggetto') or ''), str(args.get('testo') or '')
        if not testo:
            b = self.assistant.bozza_nuova(args.get('nome') or to, str(args.get('argomento') or ''), addr=to)
            if not b:
                return args, 'Non riesco a scrivere la bozza adesso.'
            oggetto, testo = b['oggetto'], b['testo']
        return {'a': to, 'oggetto': oggetto[:150] or 'Richiesta', 'testo': testo}, None

    def _capo_llm(self, sistema, messaggi):
        prompt = '\n\n'.join(('Utente: ' if m['role'] == 'user' else 'Tu: ') + m['content'] for m in messaggi)
        return self.assistant._gen(sistema, prompt, True, 'chat')

    def _capo_nuovo(self, text, now, letto_fuori=False):
        def casa(frase):
            it = CB.chat_intent(frase, now)
            if it.get('tipo') not in ('casa', 'casa_stato'):
                return 'Non e\' un comando di casa che conosco.'
            return self._chat_casa(it, frase)
        return CP.Capo(self.moduli, self._ia_esegui_comando, self._capo_llm, argomenti=self._capo_argomenti, sorgente=self._capo_sorgente,
                       prepara=self._capo_prepara, casa=None if letto_fuori else casa, letto_fuori=letto_fuori,
                       riservati=bool(self.assistant.setting('capo_riservati')), adesso=lambda: now)

    def _capo(self, text, now, giro=None):
        """Risposta del capo, o None se il modello non c'e': allora vale la chat di sempre."""
        orc = self._capo_nuovo(text, now, letto_fuori=giro is not None)
        try:
            hist = json.loads(self.db.kv_get('chat_hist') or '[]')[-8:]
        except ValueError:
            hist = []
        storia = []
        for x in hist:
            storia += [{'role': 'user', 'content': str(x[0])[:600]}, {'role': 'assistant', 'content': str(x[1])[:600]}]
        pend = self._pending() or {}
        domanda = text
        if pend.get('tipo') == 'capo' and giro is None:
            domanda = '(In attesa di conferma, non eseguito: %s)\n%s' % (
                json.dumps([{'comando': p['comando'], 'args': p['args']} for p in pend.get('passi', [])], ensure_ascii=False)[:2000], text)
        with self._ctl_contesto(text):
            r = orc.esegui(domanda, storia)
        self._chat_usati = [t['strumento'] for t in r['traccia']]
        if not r['traccia'] and r['risposta'] == RIPIEGO:
            return None
        out = r['risposta']
        if 'pratiche' in self._chat_usati and not r['coda'] and re.search(r'pratic.*(pulsant|bottone)|(pulsant|bottone).*pratic', text, re.I):
            res = self.assistant.api('pratiche', {'filtro': 'aperte', 'limit': 8})
            self._chat_scelte_pratiche((res.get('data') or []) if res.get('ok') else [], 'chied' in text.lower())
        if r['coda'] and str((self._pending() or {}).get('tipo', '')).startswith('casa'):
            return out + '\n\nPrima rispondi alla richiesta sulla casa; il resto chiedimelo subito dopo.'
        if r['coda']:
            nuovo = {'tipo': 'capo', 'passi': r['coda'], 'n': len(r['coda']), 'obiettivo': (giro or {}).get('obiettivo') or text[:500],
                     'missione': (giro or {}).get('id')}
            self.db.kv_set('chat_pending', json.dumps(nuovo, ensure_ascii=False))
            out = '%s\n\n%s' % (out, self._capo_domanda(r['coda'], len(r['coda'])))
        return out

    @staticmethod
    def _capo_domanda(passi, n):
        p = passi[0]
        conto = ' (%d di %d)' % (n - len(passi) + 1, n) if n > 1 else ''
        if p['comando'] == 'mail_nuova':
            a = p['args']
            cosa = 'invio questa mail\n\nA: %s\nOggetto: %s\n\n%s\n\n' % (a.get('a'), a.get('oggetto'), a.get('testo'))
        else:
            cosa = '%s%s. ' % (p['descrizione'], _leggibile(p['args']))
        come = 'È una modifica delicata: scrivi «autorizzo» per confermare' if p.get('delicato') else 'Rispondi sì per confermare'
        return 'Da fare%s: %s%s, no per annullare tutto.' % (conto, cosa, come)

    def _capo_conferma(self, pend):
        passi = pend.get('passi') or []
        if not passi:
            return "Non c'è niente da confermare."
        p, resto = passi[0], passi[1:]
        frase, self._chat_frase = str(getattr(self, '_chat_frase', '')).strip(' .!'), ''
        if p.get('delicato') and frase != 'autorizzo':
            self.db.kv_set('chat_pending', json.dumps(pend, ensure_ascii=False))
            return 'Questa è delicata: per farla scrivi «autorizzo». Con «no» annullo.'
        prima = self._capo_avviati()
        ok, esito = self._capo_esegui(p['comando'], dict(p['args']))
        if ok:
            self._capo_segui(pend, self._capo_avviati() - prima)
        elif not pend.get('ritentato'):
            # impara dall'errore: lo annota e prova a correggersi (la nuova versione va confermata di nuovo)
            appunti = self._capo_appunti()
            appunti[p['comando']] = ('args %s: %s' % (sorted(p['args']), esito))[:200]
            self.db.kv_set('capo_appunti', json.dumps(appunti, ensure_ascii=False))
            meglio = self._capo('Il comando %s con %s non è riuscito (%s). Correggilo e rimettilo in coda, oppure di\' cosa ti manca.' %
                                (p['comando'], json.dumps(p['args'], ensure_ascii=False)[:800], esito), datetime.now())
            nuovo = self._pending() or {}
            if meglio and nuovo.get('tipo') == 'capo':
                nuovo.update(passi=nuovo['passi'] + resto, n=len(nuovo['passi']) + len(resto), ritentato=True,
                             obiettivo=pend.get('obiettivo'), missione=pend.get('missione'))
                self.db.kv_set('chat_pending', json.dumps(nuovo, ensure_ascii=False))
                return '%s\n\n%s' % (esito, meglio)
            esito = '%s\n\n%s' % (esito, meglio) if meglio else esito
        if resto:
            self.db.kv_set('chat_pending', json.dumps(dict(pend, passi=resto), ensure_ascii=False))
            esito = '%s\n\n%s' % (esito, self._capo_domanda(resto, pend.get('n', len(passi))))
        return esito

    def _capo_esegui(self, nome, args):
        """Dopo la tua conferma: permessi e controllore valgono comunque. Ritorna (riuscito, frase)."""
        if not self.moduli.ha(nome):
            return False, _RIFIUTO % 'il comando non esiste.'
        args = dict(args, conferma=True)
        try:
            self._perm_controlla(nome, 'utente')
            blocco = self._ctl_gate(nome, args, 'utente', confermato=True, richiesta="Confermato in chat: %s." % nome)
            if blocco:
                return False, _RIFIUTO % blocco.get('error')
            res = self.assistant.api(nome, args) if self.moduli.delega(nome) else self.moduli.esegui(nome, args)
        except Exception as e:      # noqa: BLE001  (NonPermesso compreso)
            return False, _RIFIUTO % (getattr(e, 'messaggio', '') or type(e).__name__)
        if not (isinstance(res, dict) and res.get('ok')):
            return False, _RIFIUTO % str((res or {}).get('error') or 'errore')[:200]
        detto = (res.get('data') or {}) if isinstance(res.get('data'), dict) else {}
        return True, str(detto.get('testo') if nome != 'mail_nuova' and detto.get('testo') else detto.get('msg') or 'Fatto: %s.' % nome.replace('_', ' '))

    # --- missioni: segue ciò che ha avviato finché l'obiettivo è raggiunto -------
    def _capo_missioni(self):
        try:
            d = json.loads(self.db.kv_get('capo_missioni') or '[]')
        except ValueError:
            d = []
        return d if isinstance(d, list) else []

    def _capo_salva_missioni(self, lst):
        self.db.kv_set('capo_missioni', json.dumps(lst[-MAX_MISSIONI:], ensure_ascii=False))

    def _capo_avviati(self):
        """I lavori e gli osservatori che esistono adesso (per riconoscere quelli nati da una conferma)."""
        out = set()
        for prefisso, elenco in (('lavoro', lambda: self._ag_lavori().elenco()), ('occhio', lambda: self._ric().elenco())):
            try:
                out |= {(prefisso, x['id']) for x in elenco()}
            except Exception:      # noqa: BLE001
                pass
        return out

    def _capo_segui(self, pend, nuovi):
        if not nuovi:
            return
        lst = self._capo_missioni()
        m = next((x for x in lst if x['id'] == pend.get('missione')), None)
        if m is None:
            m = {'id': 'm' + uuid.uuid4().hex[:8], 'obiettivo': pend.get('obiettivo') or '', 'attese': [], 'giri': 0}
            lst.append(m)
            pend['missione'] = m['id']
        m['attese'] = m.get('attese', []) + [list(x) for x in sorted(nuovi)]
        m['stato'] = 'attiva'
        self._capo_salva_missioni(lst)

    def _capo_esito(self, tipo, ident):
        """Il risultato di una cosa attesa, o None se non è ancora pronta."""
        if tipo == 'lavoro':
            j = self._ag_lavori().get(ident)
            if j is None:
                return {'titolo': ident, 'stato': 'eliminato'}
            if j.get('stato') not in AG.FINALI and j.get('stato') != 'serve_te':
                return None
            return {'titolo': j.get('titolo'), 'stato': j.get('stato'), 'errore': j.get('errore'), 'risultato': j.get('risultato')}
        v = next((x for x in self._ric().elenco() if x['id'] == ident), None)
        if v is None:
            return {'titolo': ident, 'stato': 'eliminato'}
        return None if v.get('stato') in ('attivo', 'pausa') else v

    def capo_giro(self, kwargs=None):
        """Ogni due minuti: quando ciò che ha avviato è pronto, decide il passo successivo e te lo dice in chat."""
        try:
            if not self._capo_attivo():
                return
            with self.__dict__.setdefault('_chat_lock_obj', threading.RLock()):
                self._capo_avanza()
        except Exception as e:      # noqa: BLE001
            self.log('capo: giro non riuscito (%s)' % type(e).__name__)

    def _capo_avanza(self):
        lst = self._capo_missioni()
        for m in lst:
            if m.get('stato') != 'attiva' or self._pending():
                continue        # una cosa per volta: se aspetto un tuo sì non ne aggiungo un altro
            esiti = [self._capo_esito(t, i) for t, i in m.get('attese', [])]
            if not esiti or any(x is None for x in esiti):
                continue
            m['giri'] = m.get('giri', 0) + 1
            testo = ('Obiettivo dell\'utente: %s\nQuello che avevi avviato è pronto.\n%s risultati>>>\n%s\n%s\n'
                     'Decidi il passo successivo: se serve altro mettilo in coda, altrimenti rispondi con il risultato.') % (
                         m['obiettivo'], CP.INIZIO, json.dumps(CP.senza_segreti(esiti), ensure_ascii=False, default=str)[:5000], CP.FINE)
            out = self._capo(testo, datetime.now(), giro=m)
            if out is None:
                if m['giri'] >= MAX_GIRI:
                    m['stato'] = 'chiusa'
            else:
                m['attese'] = []
                m['stato'] = 'in_attesa' if self._pending() and m['giri'] < MAX_GIRI else 'chiusa'
                self._thread().aggiungi(TH.PRINCIPALE, 'lio', out)
                self._notifica_ha('Lio', 'Ho fatto un passo avanti su: %s' % m['obiettivo'][:80], 'lio-capo')
            self._capo_salva_missioni(lst)

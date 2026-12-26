"""Il «capo» dentro la chat (interruttore `capo_chat`, spento). Mixin di MailAssistant.

Legge tutto passando da permessi e controllore; ogni modifica si conferma in chat, una alla volta, e solo allora parte."""
import inspect
import json
from datetime import datetime

import capo as CP
from moduli import Comando, Modulo, SCRITTURA
from orchestratore import RIPIEGO

_RIFIUTO = 'Non sono riuscito a farlo: %s'


def _leggibile(args):
    voci = ['%s: %s' % (k.replace('_', ' '), str(v)[:60]) for k, v in args.items()]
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
    """Promemoria ed eventi nuovi: prima esistevano solo come risposte della chat, ora anche come comandi."""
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
    return Modulo('agenda_nuovi', [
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

    def _capo_argomenti(self, nome):
        if nome in CP.ARGOMENTI:
            return list(CP.ARGOMENTI[nome])
        try:
            if self.moduli.delega(nome):
                fn = getattr(self.assistant, '_api_' + nome)
            else:
                fn = self.moduli._comandi[nome][1].fn
            return CP.nomi_argomenti(inspect.getsource(fn))
        except Exception:      # noqa: BLE001
            return []

    def _capo_llm(self, sistema, messaggi):
        prompt = '\n\n'.join(('Utente: ' if m['role'] == 'user' else 'Tu: ') + m['content'] for m in messaggi)
        return self.assistant._gen(sistema, prompt, True, 'chat')

    def _capo(self, text, now):
        """Risposta del capo, o None se il modello non c'e': allora vale la chat di sempre."""
        orc = CP.Capo(self.moduli, self._ia_esegui_comando, self._capo_llm, argomenti=self._capo_argomenti, adesso=lambda: now)
        try:
            hist = json.loads(self.db.kv_get('chat_hist') or '[]')[-4:]
        except ValueError:
            hist = []
        storia = []
        for x in hist:
            storia += [{'role': 'user', 'content': str(x[0])[:300]}, {'role': 'assistant', 'content': str(x[1])[:300]}]
        with self._ctl_contesto(text):
            r = orc.esegui(text, storia)
        self._chat_usati = [t['strumento'] for t in r['traccia']]
        if not r['traccia'] and r['risposta'] == RIPIEGO:
            return None
        out = r['risposta']
        if r['coda']:
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'capo', 'passi': r['coda'], 'n': len(r['coda'])}, ensure_ascii=False))
            out = '%s\n\n%s' % (out, self._capo_domanda(r['coda'], len(r['coda'])))
        return out

    @staticmethod
    def _capo_domanda(passi, n):
        p = passi[0]
        conto = ' (%d di %d)' % (n - len(passi) + 1, n) if n > 1 else ''
        return 'Da fare%s: %s%s. Rispondi sì per confermare, no per annullare tutto.' % (conto, p['descrizione'], _leggibile(p['args']))

    def _capo_conferma(self, pend):
        passi = pend.get('passi') or []
        if not passi:
            return "Non c'è niente da confermare."
        p, resto = passi[0], passi[1:]
        esito = self._capo_esegui(p['comando'], dict(p['args']))
        if resto:
            self.db.kv_set('chat_pending', json.dumps(dict(pend, passi=resto), ensure_ascii=False))
            esito = '%s\n\n%s' % (esito, self._capo_domanda(resto, pend.get('n', len(passi))))
        return esito

    def _capo_esegui(self, nome, args):
        """Dopo il tuo «sì»: permessi e controllore valgono comunque."""
        if not self.moduli.ha(nome):
            return _RIFIUTO % 'il comando non esiste.'
        args = dict(args, conferma=True)
        try:
            self._perm_controlla(nome, 'utente')
            blocco = self._ctl_gate(nome, args, 'utente', confermato=True, richiesta="Confermato in chat: %s." % nome)
            if blocco:
                return _RIFIUTO % blocco.get('error')
            res = self.assistant.api(nome, args) if self.moduli.delega(nome) else self.moduli.esegui(nome, args)
        except Exception as e:      # noqa: BLE001  (NonPermesso compreso)
            return _RIFIUTO % (getattr(e, 'messaggio', '') or type(e).__name__)
        if not (isinstance(res, dict) and res.get('ok')):
            return _RIFIUTO % str((res or {}).get('error') or 'errore')[:200]
        detto = (res.get('data') or {}) if isinstance(res.get('data'), dict) else {}
        return str(detto.get('testo') or detto.get('msg') or 'Fatto: %s.' % nome.replace('_', ' '))

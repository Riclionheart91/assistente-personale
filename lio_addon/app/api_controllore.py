"""Controllore indipendente collegato a Lio: comandi `controllore_*` e il punto unico `_ctl_gate`. Mixin di MailAssistant.

Ordine fisso: permessi/regole fisse -> controllore -> eventuale conferma dell'utente. Il controllore puo' solo irrigidire.
`_ctl_gate` si chiama da ogni percorso che esegue scritture: pannello/HTTP/automazioni (`run_cmd`), orchestratore e compiti
(`_ia_esegui_comando`), conferme in chat, azioni dalle notifiche. Le proposte approvate si eseguono dal pannello: passano da `run_cmd`."""
import threading
from contextlib import contextmanager

import controllore as CT
from moduli import Comando, Modulo, LETTURA, SCRITTURA

_ESENTI = ('permessi_', 'uscita_', 'controllore_')      # impostazioni dei controlli stessi: mai bloccati da se' stessi


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m, d=None):
    return {'ok': False, 'data': d, 'error': m}


class ControlloreMixin:
    def _ctl(self):
        c = self.__dict__.get('_ctl_obj')
        if c is None:
            c = CT.Controllore(self.db.kv_get, self.db.kv_set, self._ctl_modello)
            self.__dict__['_ctl_obj'] = c
        return c

    def _ctl_modello(self, sistema, prompt):
        """Il secondo modello: solo tramite `_gen` (mascheramento, interruttore IA) e solo se «Internet e AI esterne» lo consente."""
        try:
            if not self._perm_esterne_ok():
                return None
        except Exception:      # noqa: BLE001
            return None
        return self.assistant._gen(sistema, prompt, True, 'controllore')

    # contesto della richiesta in corso (per thread): testo dell'utente e contenuto esterno letto di recente
    def _ctl_tl(self):
        t = self.__dict__.get('_ctl_local')
        if t is None:
            t = threading.local()
            self.__dict__['_ctl_local'] = t
        return t

    @contextmanager
    def _ctl_contesto(self, richiesta='', esterno=''):
        t = self._ctl_tl()
        prima = (getattr(t, 'richiesta', ''), getattr(t, 'esterno', ''))
        t.richiesta, t.esterno = str(richiesta or ''), str(esterno or '')
        try:
            yield
        finally:
            t.richiesta, t.esterno = prima

    def _ctl_gate(self, comando, args, attore, confermato=False, richiesta=None, esterno=None):
        """None se l'azione puo' partire; altrimenti la risposta {ok:False,...} da restituire al posto di eseguirla.
        attore 'utente': tocco nel pannello/chat. «chiedi» passa solo se l'utente ha gia' dato la conferma esplicita
        (args.conferma / conferma_controllore / `confermato`). attore 'lio': «chiedi» e «blocca» fermano sempre (mai si auto-conferma)."""
        args = args if isinstance(args, dict) else {}
        flag = args.pop('conferma_controllore', None) is True and attore == 'utente'
        nome = str(comando or '')
        if nome.startswith(_ESENTI):
            return None
        try:
            tipo = self.moduli.tipo(nome) if self.moduli.ha(nome) else None
        except Exception:      # noqa: BLE001
            tipo = None
        if tipo is None or tipo == LETTURA:
            return None             # comando non registrato o di sola lettura: non si controlla
        t = self._ctl_tl()
        rich = richiesta if richiesta is not None else getattr(t, 'richiesta', '')
        est = esterno if esterno is not None else getattr(t, 'esterno', '')
        if not rich and attore == 'utente':
            rich = 'L\'utente ha toccato nel pannello il comando «%s».' % nome
        try:
            d = self._ctl().verifica(rich, nome, args, tipo)
        except Exception as e:      # noqa: BLE001  fail-closed anche se il controllore stesso si rompe
            self.log('controllore errore: %s' % type(e).__name__)
            d = {'verdetto': CT.CHIEDI if CT.classe_azione(nome, tipo) == CT.ESTERNA else CT.CONSENTI,
                 'motivo': 'Controllo non disponibile.', 'rischio': 'medio'}
        v = d['verdetto']
        if v == CT.CONSENTI:
            return None
        info = {'controllore': v, 'motivo': d.get('motivo', ''), 'rischio': d.get('rischio', 'medio')}
        if v == CT.CHIEDI and attore == 'utente' and (flag or confermato or args.get('conferma') is True):
            return None             # l'utente ha gia' confermato esplicitamente: la conferma e' il passo dopo il controllore
        if v == CT.CHIEDI:
            return _err('Controllo di sicurezza: %s Se vuoi procedere conferma.' % (d.get('motivo') or 'serve la tua conferma.'), dict(info, serve_conferma=attore == 'utente'))
        return _err('Controllo di sicurezza: azione fermata. %s' % (d.get('motivo') or ''), info)

    _NOTIFICA = {'SEND': 'bozza_invia', 'TRASH': 'cestina', 'MOVE': 'sposta'}

    def _ctl_gate_notifica(self, action):
        """Azioni dai bottoni delle notifiche (invia bozza, cestina, sposta): il tocco e' la conferma, ma «blocca» ferma lo stesso."""
        nome = self._NOTIFICA.get(str(action or '').partition('_')[0])
        if not nome:
            return None
        r = self._ctl_gate_diretto(nome, {'azione': str(action)[:40]}, 'Tocco su un bottone della notifica: %s.' % nome)
        return r

    def _ctl_gate_diretto(self, nome, args, richiesta):
        """Per percorsi che non passano dal registro (notifiche, conferme in chat): classe dal nome, tocco = conferma."""
        if not self._ctl().impostazioni()['acceso']:
            return None
        try:
            d = self._ctl().verifica(richiesta, nome, args, 'scrittura')
        except Exception:      # noqa: BLE001
            return None     # l'utente ha gia' confermato: se il controllo si rompe non si blocca
        if d['verdetto'] == CT.BLOCCA:
            self.log('controllore: azione %s fermata' % nome)
            return _err('Controllo di sicurezza: azione fermata. %s' % (d.get('motivo') or ''), {'controllore': CT.BLOCCA, 'motivo': d.get('motivo', '')})
        return None

    # --- comandi ---
    def controllore_stato(self, args=None):
        return _ok(self._ctl().impostazioni())

    def controllore_imposta(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la conferma per cambiare il controllore.')
        if not isinstance(a.get('acceso'), bool):
            return _err('Scegli acceso o spento.')
        self._ctl().imposta(a['acceso'])
        return _ok(self._ctl().impostazioni())

    def controllore_registro(self, args=None):
        a = args or {}
        try:
            lim = int(a.get('limite') or 30)
        except (TypeError, ValueError):
            lim = 30
        return _ok({'voci': self._ctl().registro(lim)})


def modulo_controllore(app):
    c = Comando
    return Modulo('controllore', [
        c('controllore_stato', app.controllore_stato, LETTURA, descrizione='Controllore di sicurezza: acceso o spento'),
        c('controllore_imposta', app.controllore_imposta, SCRITTURA, conferma=True, descrizione='Accende o spegne il controllore di sicurezza'),
        c('controllore_registro', app.controllore_registro, LETTURA, descrizione='Controlli recenti del controllore (dati mascherati)'),
    ], 'Controllore indipendente: un secondo modello rilegge ogni azione con effetti')

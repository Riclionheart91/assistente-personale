"""Centro permessi: comandi `permessi_*` e il punto di controllo unico `_perm_controlla`. Mixin di MailAssistant."""
import permessi as PM
from moduli import Comando, Modulo, LETTURA, SCRITTURA


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class PermessiMixin:
    def _perm(self):
        p = self.__dict__.get('_perm_obj')
        if p is None:
            p = PM.Permessi(self.db.kv_get, self.db.kv_set)
            self.__dict__['_perm_obj'] = p
        return p

    def _perm_controlla(self, comando, attore='lio'):
        """Unico punto di controllo. Solleva PM.NonPermesso. I comandi dei permessi stessi non passano di qui."""
        if str(comando).startswith(('permessi_', 'uscita_')):
            return None
        try:
            tipo = self.moduli.tipo(comando) if self.moduli.ha(comando) else None
        except Exception:      # noqa: BLE001
            tipo = None
        return self._perm().controlla(comando, tipo, attore)

    def _perm_proponi(self, comando):
        """Lio vuole PROPORRE un'azione: serve almeno «lettura e proposta». True se si puo'; il rifiuto va nel registro."""
        conn = PM.connessione_di(comando)
        if conn is None:
            return True
        p = self._perm()
        if p.consenti(conn, 'proposta', 'lio'):
            return True
        p._scrivi(conn, comando, 'proposta', 'negato', 'livello: ' + PM.NOMI_LIVELLO[p.livello(conn)], 'lio')
        return False

    def _perm_esterne_ok(self):
        return self._perm().consenti_esterne()

    def permessi_stato(self, args=None):
        return _ok(self._perm().stato())

    def permessi_imposta(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la conferma per cambiare i permessi.')
        try:
            self._perm().imposta(str(a.get('connessione') or ''), str(a.get('livello') or ''))
        except ValueError:
            return _err('Scegli un collegamento e un livello validi.')
        return _ok(self._perm().stato())

    def permessi_registro(self, args=None):
        a = args or {}
        return _ok({'voci': self._perm().registro(a.get('connessione') or None, a.get('esito') or None, a.get('limite') or 60)})


def modulo_permessi(app):
    c = Comando
    return Modulo('permessi', [
        c('permessi_stato', app.permessi_stato, LETTURA, descrizione='Livelli di accesso per collegamento'),
        c('permessi_imposta', app.permessi_imposta, SCRITTURA, conferma=True, descrizione='Cambia il livello di accesso di un collegamento'),
        c('permessi_registro', app.permessi_registro, LETTURA, descrizione='Registro delle attività e dei permessi negati'),
    ], 'Centro permessi: cosa può fare Lio, collegamento per collegamento')

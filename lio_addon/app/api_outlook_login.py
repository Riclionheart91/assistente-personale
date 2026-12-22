"""Ricollega Outlook da Lio, senza passare da Home Assistant: il pannello mostra il codice e il link di Microsoft.
Il codice di accesso non e' un segreto (serve solo a te, nella pagina di Microsoft, per pochi minuti). Password e token non passano da qui:
l'accesso lo confermi tu su microsoft.com e i token restano nel Raspberry. Comandi: outlook_ricollega_avvia, outlook_ricollega_stato."""
from datetime import datetime, timedelta

from moduli import Comando, Modulo, LETTURA, SCRITTURA


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class OutlookLoginMixin:
    def outlook_ricollega_avvia(self, args=None):
        g = getattr(self, 'graph', None)
        if not g:
            return _err('Outlook non e\' configurato in questa istanza.')
        info = getattr(self, '_login_info', None)
        if self._login and info and info['scade'] > datetime.now():
            return _ok(self._outlook_login_vista('in_attesa'))     # il codice e' ancora buono: lo rimostro
        try:
            r = g.start_device_login()
        except Exception as e:
            self.log('Errore avvio login Outlook: %s' % type(e).__name__)
            return _err('Microsoft non risponde adesso. Riprova tra un minuto.')
        scade = datetime.now() + timedelta(seconds=int(r.get('expires_in', 900)))
        self._login = {'device_code': r['device_code'], 'interval': int(r.get('interval', 5)),
                       'next': datetime.now(), 'expires': scade}
        self._login_info = {'codice': str(r['user_code']), 'url': str(r.get('verification_uri') or 'https://microsoft.com/devicelogin'), 'scade': scade}
        return _ok(self._outlook_login_vista('in_attesa'))

    def _outlook_login_vista(self, stato):
        info = getattr(self, '_login_info', None) or {}
        d = {'stato': stato}
        if stato == 'in_attesa' and info:
            d.update(codice=info['codice'], url=info['url'], secondi=max(0, int((info['scade'] - datetime.now()).total_seconds())))
        return d

    def outlook_ricollega_stato(self, args=None):
        info = getattr(self, '_login_info', None)
        if not info:
            return _ok({'stato': 'nessuno'})
        if self._login and info['scade'] > datetime.now():
            return _ok(self._outlook_login_vista('in_attesa'))
        self._login_info = None
        g = getattr(self, 'graph', None)
        if not self._login and g is not None and g.has_token() and info['scade'] > datetime.now():
            self._outlook_error = False
            return _ok({'stato': 'collegato'})
        return _ok({'stato': 'scaduto'})


def modulo_outlook_login(app):
    return Modulo('outlook_login', descrizione='Ricollega Outlook mostrando il codice di Microsoft nell\'app', comandi=[
        Comando('outlook_ricollega_avvia', app.outlook_ricollega_avvia, SCRITTURA, lento=True, conferma=True,
                descrizione='Avvia il collegamento di Outlook e mostra il codice da inserire su microsoft.com/devicelogin'),
        Comando('outlook_ricollega_stato', app.outlook_ricollega_stato, LETTURA,
                descrizione='Dice se il collegamento di Outlook e\' in attesa, riuscito o scaduto'),
    ])

"""Ricollega Outlook da Lio: codice mostrato nell'app, stato in attesa/collegato/scaduto, permessi."""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
from api_outlook_login import OutlookLoginMixin  # noqa: E402
import permessi  # noqa: E402


class G:
    tok = False

    def start_device_login(self):
        return {'user_code': 'ABCD1234', 'verification_uri': 'https://microsoft.com/devicelogin', 'device_code': 'dc', 'interval': 5, 'expires_in': 900}

    def has_token(self):
        return self.tok


class A(OutlookLoginMixin):
    def __init__(self, graph=True):
        self.graph = G() if graph else None
        self._login = None
        self._login_info = None
        self._outlook_error = True

    def log(self, m):
        pass


def test_avvia_mostra_codice_e_stato():
    a = A()
    r = a.outlook_ricollega_avvia()
    assert r['ok'] and r['data']['stato'] == 'in_attesa' and r['data']['codice'] == 'ABCD1234'
    assert 'device_code' not in str(r)
    assert a.outlook_ricollega_stato()['data']['stato'] == 'in_attesa'
    assert a.outlook_ricollega_avvia()['data']['codice'] == 'ABCD1234'   # non ne crea un secondo


def test_collegato_e_scaduto():
    a = A()
    a.outlook_ricollega_avvia()
    a._login = None
    a.graph.tok = True
    assert a.outlook_ricollega_stato()['data']['stato'] == 'collegato' and a._outlook_error is False
    b = A()
    b.outlook_ricollega_avvia()
    b._login_info['scade'] = datetime.now() - timedelta(seconds=1)
    assert b.outlook_ricollega_stato()['data']['stato'] == 'scaduto'


def test_senza_outlook_configurato_e_permessi():
    assert not A(graph=False).outlook_ricollega_avvia()['ok']
    assert permessi.connessione_di('outlook_ricollega_avvia') is None

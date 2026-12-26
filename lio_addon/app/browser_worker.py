"""Worker del browser di Lio: processo SEPARATO da Lio (contenitore o add-on), con una piccola API JSON protetta da token.

Perche' separato: un browser vero e' pesante e apre pagine non fidate. Cosi' non tocca AppDaemon, i dati di Lio, ne' la rete di casa.
- una sola sessione per volta, profilo temporaneo VUOTO (niente cookie ne' accessi dell'utente), distrutto alla chiusura;
- download disattivati, niente file://, ogni richiesta di rete controllata (anti-SSRF) anche nei reindirizzamenti;
- limiti di tempo, di pagine e di dimensioni; miniature JPEG piccole;
- Lio non fa mai login, pagamenti o invii: il worker rifiuta le azioni sensibili comunque (difesa doppia).
Avvio:  BROWSER_TOKEN=... python3 browser_worker.py --porta 5060 [--simulato]"""
import argparse
import base64
import hmac
import json
import os
import re
import tempfile
import shutil
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import browser_sicurezza as BS

MAX_CORPO = 20000          # byte di richiesta
MAX_TESTO = 12000          # caratteri di testo restituiti
MAX_PAGINE = 12            # pagine aperte in una sessione
MAX_SECONDI = 240          # durata massima di una sessione
INATTIVITA = 90            # chiusura per inattivita'
MAX_TABELLE = 5
MAX_RIGHE = 40
MAX_MINIATURA = 90000      # byte


class ErroreWorker(Exception):
    def __init__(self, msg, codice=400):
        super().__init__(msg)
        self.codice = codice


# ----------------------------------------------------------------------------------------------- backend simulato (test)
class BackendSimulato:
    """Siti finti in memoria: serve a provare TUTTO il resto senza un browser vero. `pagine`: url -> dict(titolo, testo, campi, link, tabelle, pulsanti)."""

    def __init__(self, pagine=None):
        self.pagine = pagine or {}
        self.richieste = []
        self.profilo = None
        self.url = ''
        self.cronologia = []
        self.aperto = False
        self.compilati = {}
        self.cliccati = []

    def avvia(self, profilo):
        if not os.path.isdir(profilo) or os.listdir(profilo):
            raise ErroreWorker('Profilo non vuoto.', 500)
        self.profilo, self.aperto = profilo, True

    def _pag(self):
        return self.pagine.get(self.url) or {'titolo': 'Pagina non trovata', 'testo': '', 'campi': [], 'link': [], 'tabelle': [], 'pulsanti': []}

    def vai(self, url, controllo):
        self.richieste.append(url)
        controllo(url)
        dest = self.pagine.get(url, {}).get('reindirizza')
        while dest:
            controllo(dest)
            self.richieste.append(dest)
            url, dest = dest, self.pagine.get(dest, {}).get('reindirizza')
        self.url = url
        self.cronologia.append(url)

    def stato(self):
        p = self._pag()
        return {'url': self.url, 'titolo': p.get('titolo', '')}

    def testo(self):
        return self._pag().get('testo', '')

    def campi(self):
        return list(self._pag().get('campi', []))

    def link(self):
        return list(self._pag().get('link', []))

    def pulsanti(self):
        return list(self._pag().get('pulsanti', []))

    def tabelle(self):
        return list(self._pag().get('tabelle', []))

    def compila(self, indice, valore):
        self.compilati[indice] = valore

    def clicca(self, indice, controllo):
        pul = self.pulsanti()
        self.cliccati.append(pul[indice]['etichetta'])
        dest = pul[indice].get('vai')
        if dest:
            self.vai(dest, controllo)

    def miniatura(self):
        return b'\xff\xd8\xff\xe0SIMULATO'

    def chiudi(self):
        self.aperto = False


# ----------------------------------------------------------------------------------------------- backend Playwright (reale)
class BackendPlaywright:
    """Chromium senza interfaccia. Importa Playwright solo qui: se manca, il worker parte ma risponde «non disponibile»."""

    def __init__(self):
        try:
            from playwright.sync_api import sync_playwright      # noqa: PLC0415
        except Exception:      # noqa: BLE001
            raise ErroreWorker('Playwright non e\' installato nel worker.', 503)
        self._sp = sync_playwright
        self._pw = self._ctx = self._page = None
        self._controllo = None
        self._pagine = 0

    def avvia(self, profilo):
        self._pw = self._sp().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            profilo, headless=True, accept_downloads=False, java_script_enabled=True, service_workers='block', permissions=[],
            viewport={'width': 800, 'height': 1000}, locale='it-IT', args=['--disable-extensions', '--disable-sync', '--no-first-run', '--disable-dev-shm-usage', '--no-sandbox'])
        self._page = self._ctx.new_page()
        self._page.set_default_timeout(15000)
        self._ctx.route('**/*', self._instrada)
        self._page.on('dialog', lambda d: d.dismiss())
        self._page.on('download', lambda d: d.cancel())

    def _instrada(self, route, request):
        u = request.url
        if u.startswith(('data:', 'blob:', 'about:')):
            return route.continue_()
        try:
            if self._controllo:
                self._controllo(u)
        except Exception:      # noqa: BLE001  qualunque dubbio = blocco
            return route.abort('blockedbyclient')
        return route.continue_()

    def vai(self, url, controllo):
        self._controllo = controllo
        controllo(url)
        self._page.goto(url, wait_until='domcontentloaded', timeout=20000)
        controllo(self._page.url)
        self._pagine += 1

    def stato(self):
        return {'url': self._page.url, 'titolo': self._page.title()}

    def testo(self):
        return self._page.evaluate("() => (document.body ? document.body.innerText : '')")

    def campi(self):
        return self._page.evaluate("""() => [...document.querySelectorAll('input,select,textarea')].slice(0,60).map((e,i)=>({indice:i,nome:e.name||e.id||e.getAttribute('aria-label')||e.placeholder||'',tipo:e.type||e.tagName.toLowerCase(),autocomplete:e.autocomplete||''}))""")

    def link(self):
        return self._page.evaluate("""() => [...document.querySelectorAll('a[href]')].slice(0,80).map(a=>({testo:(a.innerText||'').trim().slice(0,80),url:a.href}))""")

    def pulsanti(self):
        return self._page.evaluate("""() => [...document.querySelectorAll('button,[role=button],input[type=button],input[type=submit]')].slice(0,60).map((e,i)=>({indice:i,etichetta:(e.innerText||e.value||e.getAttribute('aria-label')||'').trim().slice(0,100),tipo:e.type||'button'}))""")

    def tabelle(self):
        return self._page.evaluate("""() => [...document.querySelectorAll('table')].slice(0,5).map(t=>[...t.rows].slice(0,40).map(r=>[...r.cells].slice(0,12).map(c=>(c.innerText||'').trim().slice(0,80))))""")

    def compila(self, indice, valore):
        self._page.locator('input,select,textarea').nth(indice).fill(valore)

    def clicca(self, indice, controllo):
        self._controllo = controllo
        self._page.locator('button,[role=button],input[type=button],input[type=submit]').nth(indice).click(timeout=8000)
        self._page.wait_for_load_state('domcontentloaded', timeout=10000)
        controllo(self._page.url)

    def miniatura(self):
        return self._page.screenshot(type='jpeg', quality=45, clip={'x': 0, 'y': 0, 'width': 800, 'height': 600})

    def chiudi(self):
        for f in (lambda: self._ctx.close(), lambda: self._pw.stop()):
            try:
                f()
            except Exception:      # noqa: BLE001
                pass


# ----------------------------------------------------------------------------------------------- sessione e dispatch
class Worker:
    def __init__(self, token, fabbrica_backend, risolvi=BS.risolvi_dns, orologio=time.monotonic):
        if not token or len(token) < 16:
            raise ValueError('token troppo corto (almeno 16 caratteri)')
        self._token = token.encode()
        self._fabbrica, self._risolvi, self._clock = fabbrica_backend, risolvi, orologio
        self._lock = threading.RLock()
        self._s = None

    # ----- autenticazione
    def autorizza(self, intestazione):
        m = re.fullmatch(r'Bearer (\S{16,200})', str(intestazione or ''))
        return bool(m) and hmac.compare_digest(m.group(1).encode(), self._token)

    def _controllo(self, url):
        BS.valida_url(url, self._risolvi)

    # ----- sessione
    def _chiudi_sessione(self):
        s, self._s = self._s, None
        if s:
            try:
                s['b'].chiudi()
            finally:
                shutil.rmtree(s['dir'], ignore_errors=True)

    def _scaduta(self):
        s = self._s
        return bool(s) and (self._clock() - s['t0'] > MAX_SECONDI or self._clock() - s['ultimo'] > INATTIVITA)

    def _sessione(self, sid=None):
        if self._s and self._scaduta():
            self._chiudi_sessione()
        if not self._s or (sid and sid != self._s['id']):
            raise ErroreWorker('Nessuna sessione aperta.', 409)
        self._s['ultimo'] = self._clock()
        return self._s

    def esegui(self, comando, a):
        a = a if isinstance(a, dict) else {}
        with self._lock:
            if comando == 'health':
                return {'ok': True, 'sessione': bool(self._s and not self._scaduta())}
            if comando == 'apri':
                return self._apri(a)
            if comando == 'chiudi':
                self._chiudi_sessione()
                return {'chiusa': True}
            if comando == 'stato':
                if self._s and self._scaduta():
                    self._chiudi_sessione()
                return self._stato_corto() if self._s else {'sessione': None}
            f = {'vai': self._vai, 'leggi': self._leggi, 'tabelle': self._tabelle, 'schermata': self._schermata, 'link': self._link,
                 'cerca': self._cerca, 'compila': self._compila, 'clicca': self._clicca}.get(comando)
            if not f:
                raise ErroreWorker('Comando sconosciuto.', 404)
            return f(self._sessione(a.get('sessione')), a)

    def _apri(self, a):
        if self._s and not self._scaduta():
            raise ErroreWorker('C\'e\' gia\' una sessione aperta: chiudila prima.', 409)
        self._chiudi_sessione()
        url = BS.valida_url(a.get('url'), self._risolvi)
        d = tempfile.mkdtemp(prefix='lio_browser_')
        b = self._fabbrica()
        try:
            b.avvia(d)
            self._s = {'id': uuid.uuid4().hex[:12], 'dir': d, 'b': b, 't0': self._clock(), 'ultimo': self._clock(), 'pagine': 0}
            self._vai(self._s, {'url': url})
        except BS.ErroreBrowser:
            self._chiudi_sessione()
            shutil.rmtree(d, ignore_errors=True)
            raise
        except ErroreWorker:
            self._chiudi_sessione()
            shutil.rmtree(d, ignore_errors=True)
            raise
        except Exception as e:      # noqa: BLE001
            self._chiudi_sessione()
            shutil.rmtree(d, ignore_errors=True)
            raise ErroreWorker('Non sono riuscito ad aprire la pagina (%s).' % type(e).__name__, 502)
        return self._stato_corto()

    def _stato_corto(self):
        s = self._s
        st = s['b'].stato()
        return {'sessione': s['id'], 'url': st['url'], 'titolo': str(st['titolo'])[:140], 'pagine': s['pagine'], 'sospetti': BS.sospetti(st['url'])}

    def _vai(self, s, a):
        if s['pagine'] >= MAX_PAGINE:
            raise ErroreWorker('Troppe pagine in questa sessione: chiudi e riapri.', 429)
        url = BS.valida_url(a.get('url'), self._risolvi)
        try:
            s['b'].vai(url, self._controllo)
        except BS.ErroreBrowser:
            raise
        except ErroreWorker:
            raise
        except Exception as e:      # noqa: BLE001
            raise ErroreWorker('Pagina non raggiungibile (%s).' % type(e).__name__, 502)
        s['pagine'] += 1
        return self._stato_corto()

    def _leggi(self, s, a):
        t = re.sub(r'\s+', ' ', str(s['b'].testo() or '')).strip()[:MAX_TESTO]
        campi = s['b'].campi()
        return dict(self._stato_corto(), testo=t, moduli_sensibili=BS.pagina_con_moduli_sensibili(campi), troncato=len(t) >= MAX_TESTO,
                    accesso_o_pagamento=BS.pagina_di_accesso_o_pagamento(campi, s['b'].stato()['url']))

    def _link(self, s, a):
        out = []
        for l in s['b'].link()[:80]:
            try:
                u = BS.valida_url(l.get('url'))      # solo sintassi, niente DNS: sono solo link da mostrare
            except BS.ErroreBrowser:
                continue
            out.append({'testo': str(l.get('testo', ''))[:80], 'url': u[:300]})
        return {'link': out[:40]}

    def _tabelle(self, s, a):
        t = [[[str(c)[:80] for c in r[:12]] for r in tab[:MAX_RIGHE]] for tab in s['b'].tabelle()[:MAX_TABELLE]]
        return {'tabelle': t}

    def _schermata(self, s, a):
        raw = s['b'].miniatura()
        if len(raw) > MAX_MINIATURA:
            raise ErroreWorker('Miniatura troppo grande.', 413)
        return {'jpeg_base64': base64.b64encode(raw).decode(), 'url': s['b'].stato()['url']}

    def _cerca(self, s, a):
        """Scrive la richiesta nell'UNICO campo di ricerca del sito e preme l'unico pulsante di ricerca. Niente altro."""
        q = re.sub(r'\s+', ' ', str(a.get('q') or '')).strip()[:200]
        if len(q) < 2:
            raise ErroreWorker('Scrivi cosa cercare.')
        campi = s['b'].campi()
        if BS.pagina_di_accesso_o_pagamento(campi, s['b'].stato()['url']):
            raise ErroreWorker('Questa e\' una pagina di accesso o di pagamento: qui continui tu.', 403)
        cand = [c for c in campi if BS.campo_ricerca(c.get('nome', ''), c.get('tipo', ''), c.get('autocomplete', ''))]
        if len(cand) != 1:
            raise ErroreWorker('Non trovo un campo di ricerca chiaro in questa pagina.', 422)
        s['b'].compila(cand[0]['indice'], q)
        pul = [p for p in s['b'].pulsanti() if re.search(r'(cerca|search|vai|go|trova|find)', p.get('etichetta', ''), re.I) and BS.azione_ammessa('mostra altro ' + p.get('etichetta', ''), 'button')
               and not re.search(r'(accedi|login|paga|pay|ordina)', p.get('etichetta', ''), re.I)
               and not BS.etichetta_bloccata(p.get('etichetta', ''))]      # «Prenota e vai», «Go to send»: mai
        if len(pul) != 1:
            raise ErroreWorker('Non trovo il pulsante di ricerca.', 422)
        s['b'].clicca(pul[0]['indice'], self._controllo)
        s['pagine'] += 1
        return self._stato_corto()

    def _compila(self, s, a):
        """Compila UN campo non sensibile. Mai password, carte, dati personali: rifiutato qui anche se Lio lo chiedesse."""
        campi = s['b'].campi()
        try:
            i = int(a.get('indice'))
        except (TypeError, ValueError):
            raise ErroreWorker('Campo non valido.')
        c = next((x for x in campi if x.get('indice') == i), None)
        if not c:
            raise ErroreWorker('Campo non trovato.', 404)
        if BS.campo_sensibile(c.get('nome', ''), c.get('tipo', ''), c.get('autocomplete', '')):
            raise ErroreWorker('Questo campo chiede dati personali o di pagamento: lo compili tu.', 403)
        v = re.sub(r'[\x00-\x1f]', ' ', str(a.get('valore') or ''))[:200]
        s['b'].compila(i, v)
        return {'compilato': i}

    def _clicca(self, s, a):
        pul = s['b'].pulsanti()
        try:
            i = int(a.get('indice'))
        except (TypeError, ValueError):
            raise ErroreWorker('Pulsante non valido.')
        p = next((x for x in pul if x.get('indice') == i), None)
        if not p:
            raise ErroreWorker('Pulsante non trovato.', 404)
        if not BS.azione_ammessa(p.get('etichetta', ''), p.get('tipo', 'button')):
            raise ErroreWorker('Questa azione la fai tu: Lio non paga, non accede, non invia e non accetta condizioni.', 403)
        s['b'].clicca(i, self._controllo)
        s['pagine'] += 1
        return self._stato_corto()


# ----------------------------------------------------------------------------------------------- HTTP
def crea_server(worker, host='127.0.0.1', porta=5060):
    class H(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'

        def log_message(self, *a):      # niente log di indirizzi e contenuti
            pass

        def _rispondi(self, codice, d):
            raw = json.dumps(d, ensure_ascii=False).encode()
            self.send_response(codice)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            if not worker.autorizza(self.headers.get('Authorization')):
                return self._rispondi(401, {'ok': False, 'error': 'non autorizzato'})
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_CORPO:
                return self._rispondi(413, {'ok': False, 'error': 'richiesta troppo grande'})
            try:
                a = json.loads(self.rfile.read(n) or b'{}')
            except ValueError:
                return self._rispondi(400, {'ok': False, 'error': 'json non valido'})
            m = re.fullmatch(r'/v1/([a-z]{3,10})', self.path)
            if not m:
                return self._rispondi(404, {'ok': False, 'error': 'non trovato'})
            try:
                return self._rispondi(200, {'ok': True, 'data': worker.esegui(m.group(1), a)})
            except BS.ErroreBrowser as e:
                return self._rispondi(403, {'ok': False, 'error': str(e)})
            except ErroreWorker as e:
                return self._rispondi(e.codice, {'ok': False, 'error': str(e)})
            except Exception as e:      # noqa: BLE001
                return self._rispondi(500, {'ok': False, 'error': 'errore interno (%s)' % type(e).__name__})

        def do_GET(self):
            self._rispondi(405, {'ok': False, 'error': 'usa POST'})

    return ThreadingHTTPServer((host, porta), H)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='0.0.0.0')
    ap.add_argument('--porta', type=int, default=5060)
    ap.add_argument('--simulato', action='store_true')
    a = ap.parse_args()
    token = os.environ.get('BROWSER_TOKEN', '')
    fab = BackendSimulato if a.simulato else BackendPlaywright
    w = Worker(token, fab)
    srv = crea_server(w, a.host, a.porta)
    try:
        srv.serve_forever()
    finally:
        w._chiudi_sessione()


if __name__ == '__main__':
    main()

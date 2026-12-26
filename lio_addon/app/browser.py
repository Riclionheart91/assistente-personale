"""Browser integrato di Lio: il lato Lio (client del worker). Nessuna rete diretta: parla solo col worker, con un token.

Regole:
- ogni sito nuovo passa dal Controllo di uscita (servizio «browser:<dominio>», categoria «pagina»): l'utente vede l'indirizzo e decide;
- l'indirizzo deve restare IDENTICO dopo l'anonimizzazione e non contenere chiavi, token o sessioni: altrimenti non esce;
- il testo letto e' sempre avvolto come dato non attendibile e Lio non esegue mai istruzioni che trova nelle pagine;
- Lio non fa login, pagamenti, invii o accettazioni; compila solo il campo di ricerca e clicca solo azioni innocue (vedi browser_sicurezza);
- una sessione per volta; l'utente puo' fermare o «riprendere lui» in ogni momento."""
import json
import re
import threading
import urllib.request
from urllib.parse import urlsplit, unquote_plus

import browser_sicurezza as BS
from anonimizza import Anonimizzatore, ErroreAnonimizzazione, SoloLocale

SERVIZIO = 'browser:'
MAX_PASSI = 12
TIMEOUT = 25


class ErroreBrowserLio(Exception):
    pass


class Trasporto:
    """Chiamata HTTP al worker. Iniettabile nei test."""

    def __init__(self, base, token, timeout=TIMEOUT):
        b = str(base or '').rstrip('/')
        p = urlsplit(b)
        if p.scheme not in ('http', 'https') or not p.hostname:
            raise ErroreBrowserLio('Indirizzo del browser non valido.')
        self.base, self._token, self.timeout = b, str(token or ''), timeout

    def __call__(self, comando, args):
        if not re.fullmatch(r'[a-z]{3,10}', str(comando)):
            raise ErroreBrowserLio('Comando non valido.')
        req = urllib.request.Request('%s/v1/%s' % (self.base, comando), data=json.dumps(args or {}).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self._token})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:      # noqa: S310  base fissata dalla configurazione, non da pagine
                raw = r.read(2_000_000)
        except urllib.error.HTTPError as e:
            raw = e.read(200_000)
        except Exception as e:      # noqa: BLE001
            raise ErroreBrowserLio('Il browser non risponde (%s).' % type(e).__name__)
        try:
            d = json.loads(raw)
        except ValueError:
            raise ErroreBrowserLio('Risposta del browser non valida.')
        if not isinstance(d, dict) or not d.get('ok'):
            raise ErroreBrowserLio(str((d or {}).get('error') or 'errore del browser')[:200])
        return d.get('data') or {}


class Browser:
    def __init__(self, trasporto, gate, noti=(), risolvi=None, registra=None):
        """gate(servizio, nome, categorie, anteprima, motivo, jid) -> 'ok'|'no' o alza ServeConsenso. Lo stesso dell'Assistente."""
        self._t, self._gate, self._noti, self._risolvi = trasporto, gate, tuple(noti), risolvi
        self._reg = registra or (lambda *a: None)
        self._lock = threading.RLock()
        self._sid = None
        self.passi = 0

    # ----- controlli prima di uscire
    def _controlla_url(self, url, motivo, jid):
        u = BS.valida_url(url, self._risolvi)
        if BS.url_con_segreti(u):
            raise ErroreBrowserLio('Questo indirizzo contiene chiavi o codici di sessione: non lo apro.')
        # si controlla sia la forma scritta sia quella decodificata (%40, + = spazio): «Mario+Rossi» e' comunque un nome
        for forma in {u, unquote_plus(u), unquote_plus(unquote_plus(u))}:
            try:
                if Anonimizzatore(noti=self._noti).maschera(forma) != forma:
                    raise ErroreBrowserLio('Questo indirizzo contiene dati personali: non lo apro.')
            except (ErroreAnonimizzazione, SoloLocale):
                raise ErroreBrowserLio('Questo indirizzo contiene dati personali: non lo apro.')
        dom = BS.dominio(u)
        if self._gate(SERVIZIO + dom, dom, ['pagina'], u, motivo, jid) != 'ok':
            raise ErroreBrowserLio('Hai vietato a Lio di usare il sito %s.' % dom)
        return u

    # ----- comandi
    def apri(self, url, motivo='Aprire una pagina', jid=None):
        with self._lock:
            u = self._controlla_url(url, motivo, jid)
            if self._sid:
                self._t('chiudi', {})
                self._sid = None
            self.passi = 0
            r = self._t('apri', {'url': u})
            self._sid = r.get('sessione')
            self.passi = 1
            self._reg('browser', 'aperto %s' % BS.dominio(u))
            return self._scheda(r)

    def vai(self, url, motivo='Aprire un\'altra pagina', jid=None):
        with self._lock:
            self._serve_sessione()
            self._limite()
            u = self._controlla_url(url, motivo, jid)
            r = self._t('vai', {'sessione': self._sid, 'url': u})
            self.passi += 1
            return self._scheda(r)

    def leggi(self):
        with self._lock:
            self._serve_sessione()
            r = self._t('leggi', {'sessione': self._sid})
            out = self._scheda(r)
            out['testo'] = BS.avvolgi_dati(r.get('testo', ''))
            out['istruzioni_sospette'] = BS.sospetta_iniezione(r.get('testo', ''))
            out['moduli_sensibili'] = bool(r.get('moduli_sensibili'))
            out['accesso_o_pagamento'] = bool(r.get('accesso_o_pagamento'))
            if out['moduli_sensibili']:
                out['avvisi'] = out['avvisi'] + ['La pagina chiede dati personali o di pagamento: li inserisci tu, Lio non lo fa.']
            return out

    def tabelle(self):
        with self._lock:
            self._serve_sessione()
            return {'tabelle': self._t('tabelle', {'sessione': self._sid}).get('tabelle', [])}

    def link(self):
        with self._lock:
            self._serve_sessione()
            return {'link': self._t('link', {'sessione': self._sid}).get('link', [])}

    def cerca_nel_sito(self, q):
        with self._lock:
            self._serve_sessione()
            self._limite()
            q = re.sub(r'\s+', ' ', str(q or '')).strip()[:200]
            try:
                if Anonimizzatore(noti=self._noti).maschera(q) != q:
                    raise ErroreBrowserLio('La ricerca contiene dati personali: non la scrivo in un sito.')
            except (ErroreAnonimizzazione, SoloLocale):
                raise ErroreBrowserLio('La ricerca contiene dati personali: non la scrivo in un sito.')
            r = self._t('cerca', {'sessione': self._sid, 'q': q})
            self.passi += 1
            return self._scheda(r)

    def clicca(self, indice):
        with self._lock:
            self._serve_sessione()
            self._limite()
            r = self._t('clicca', {'sessione': self._sid, 'indice': int(indice)})
            self.passi += 1
            return self._scheda(r)

    def schermata(self):
        with self._lock:
            self._serve_sessione()
            r = self._t('schermata', {'sessione': self._sid})
            return {'jpeg_base64': r.get('jpeg_base64', ''), 'url': r.get('url', '')}

    def stato(self):
        with self._lock:
            try:
                r = self._t('stato', {})
            except ErroreBrowserLio as e:
                return {'attivo': False, 'raggiungibile': False, 'errore': str(e)}
            if not r.get('sessione'):
                self._sid = None
                return {'attivo': False, 'raggiungibile': True}
            self._sid = r['sessione']
            return dict(self._scheda(r), attivo=True, raggiungibile=True)

    def chiudi(self):
        with self._lock:
            try:
                self._t('chiudi', {})
            finally:
                self._sid = None
                self.passi = 0
            return {'chiusa': True}

    # ----- interni
    def _serve_sessione(self):
        if not self._sid:
            raise ErroreBrowserLio('Il browser non ha una pagina aperta.')

    def _limite(self):
        if self.passi >= MAX_PASSI:
            raise ErroreBrowserLio('Ho fatto molti passaggi di fila: fermo qui. Guarda e dimmi come proseguire.')

    def _scheda(self, r):
        url = str(r.get('url') or '')
        return {'sessione': r.get('sessione') or self._sid, 'url': url, 'dominio': BS.dominio(url), 'titolo': str(r.get('titolo') or '')[:140],
                'avvisi': list(r.get('sospetti') or [])[:5], 'pagine': r.get('pagine', self.passi)}

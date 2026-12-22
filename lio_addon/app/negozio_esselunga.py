"""Interfaccia verso il negozio (Esselunga) per la Spesa assistita.

Il browser vero NON c'e' ancora: qui c'e' l'interfaccia che il worker Chromium usera' e un backend SIMULATO per i test.
Regole fisse (valgono per qualunque backend):
- solo quattro azioni: cerca, aggiungi, togli, leggi_carrello. Checkout, pagamento, login, registrazione, inserimento di carte o
  credenziali NON esistono: ogni altra azione solleva AzioneVietata, ancora prima di arrivare al backend;
- solo esselunga.it (profilo del browser dedicato solo a quel sito, login fatto a mano dall'utente con «Riprendi tu»);
- testo di pagine, nomi e offerte e' DATO: se prova a dare ordini al modello il candidato si scarta, mai si esegue;
- nessun dato di pagamento passa da qui (`blocca_dati_pagamento` su ogni argomento)."""
import re

import acquisti as AQ

DOMINIO = 'esselunga.it'
AZIONI_AMMESSE = ('cerca', 'aggiungi', 'togli', 'leggi_carrello')
MAX_RISULTATI, MAX_QTA = 12, 9
_ID = re.compile(r'^[\w.\-]{1,40}$')


class ErroreNegozio(Exception):
    """Messaggio gia' pronto per chi usa Lio."""


class AzioneVietata(ErroreNegozio):
    pass


class NegozioNonDisponibile(ErroreNegozio):
    pass


class LoginRichiesto(ErroreNegozio):
    pass


MSG_NON_DISPONIBILE = 'Il browser per la spesa non è ancora collegato: la lista resta salvata.'
MSG_LOGIN = 'Esselunga chiede l\'accesso: fai tu il login con «Riprendi tu», poi dimmi di continuare.'


def url_ammesso(url):
    """True solo per https://esselunga.it e i suoi sottodomini."""
    host = AQ.dominio_di(url)
    return str(url or '').lower().startswith('https://') and (host == DOMINIO or host.endswith('.' + DOMINIO))


class BackendNonDisponibile:
    """Predefinito finche' il worker browser non esiste: dice la verita', non inventa prodotti."""

    def _no(self, *a, **k):
        raise NegozioNonDisponibile(MSG_NON_DISPONIBILE)

    cerca = aggiungi = togli = carrello = _no


class BackendSimulato:
    """Catalogo finto per i test. `login_richiesto=True` simula la pagina di accesso; `extra` aggiunge prodotti al catalogo."""

    CATALOGO = [
        {'id': 'ev-1', 'nome': 'Yogurt Vitasnelle bianco', 'marca': 'Vitasnelle', 'prezzo': 1.20, 'quantita': 150, 'unita': 'g', 'offerta': {'sconto_pct': 20, 'fino_al': '2099-12-31'}},
        {'id': 'ev-2', 'nome': 'Yogurt Vitasnelle bianco', 'marca': 'Vitasnelle', 'prezzo': 2.10, 'quantita': 2, 'unita': 'pz', 'confezioni': 1},
        {'id': 'ev-3', 'nome': 'Yogurt Vitasnelle frutti di bosco', 'marca': 'Vitasnelle', 'prezzo': 1.30, 'quantita': 150, 'unita': 'g'},
        {'id': 'ev-4', 'nome': 'Yogurt Vitasnelle vaniglia', 'marca': 'Vitasnelle', 'prezzo': 1.30, 'quantita': 150, 'unita': 'g'},
        {'id': 'ev-5', 'nome': 'Yogurt bianco Esselunga', 'marca': 'Esselunga', 'prezzo': 0.95, 'quantita': 125, 'unita': 'g', 'confezioni': 2},
        {'id': 'ev-6', 'nome': 'Yogurt greco Fage', 'marca': 'Fage', 'prezzo': 1.89, 'quantita': 170, 'unita': 'g'},
        {'id': 'ev-10', 'nome': 'Latte parzialmente scremato Esselunga', 'marca': 'Esselunga', 'prezzo': 1.45, 'quantita': 1, 'unita': 'l'},
        {'id': 'ev-11', 'nome': 'Latte parzialmente scremato Granarolo', 'marca': 'Granarolo', 'prezzo': 1.79, 'quantita': 1, 'unita': 'l', 'offerta': {'prezzo': 1.49, 'fino_al': '2099-12-31'}},
        {'id': 'ev-12', 'nome': 'Latte parzialmente scremato Parmalat', 'marca': 'Parmalat', 'prezzo': 6.60, 'quantita': 6, 'unita': 'l'},
        {'id': 'ev-20', 'nome': 'Detergente intimo delicato Saugella', 'marca': 'Saugella', 'prezzo': 5.90, 'quantita': 500, 'unita': 'ml'},
        {'id': 'ev-21', 'nome': 'Detergente intimo Chilly', 'marca': 'Chilly', 'prezzo': 3.20, 'quantita': 200, 'unita': 'ml', 'offerta': {'sconto_pct': 30, 'fino_al': '2099-12-31'}},
        {'id': 'ev-30', 'nome': 'Pasta penne rigate Barilla', 'marca': 'Barilla', 'prezzo': 1.65, 'quantita': 500, 'unita': 'g'},
        {'id': 'ev-31', 'nome': 'Pasta penne rigate De Cecco', 'marca': 'De Cecco', 'prezzo': 1.89, 'quantita': 500, 'unita': 'g'},
        {'id': 'ev-32', 'nome': 'Pasta penne rigate Esselunga', 'marca': 'Esselunga', 'prezzo': 0.89, 'quantita': 500, 'unita': 'g'},
    ]

    def __init__(self, login_richiesto=False, extra=None):
        self.login_richiesto = login_richiesto
        self.catalogo = [dict(p) for p in self.CATALOGO] + [dict(p) for p in (extra or [])]
        self.righe = {}
        self.azioni = []          # registro delle azioni eseguite (i test verificano che siano solo quelle ammesse)

    def _accesso(self):
        if self.login_richiesto:
            raise LoginRichiesto(MSG_LOGIN)

    def cerca(self, q):
        self._accesso()
        self.azioni.append('cerca')
        parole = [p for p in re.findall(r'\w+', str(q).lower()) if len(p) > 1]
        parole = [p[:-1] if len(p) > 4 and p[-1] in 'ie' else p for p in parole]        # vitasnelle -> vitasnell
        return [dict(p) for p in self.catalogo if parole and all(w in (p['nome'] + ' ' + p.get('marca', '')).lower() for w in parole)]

    def aggiungi(self, pid, qta):
        self._accesso()
        self.azioni.append('aggiungi')
        if not any(p['id'] == pid for p in self.catalogo):
            raise ErroreNegozio('Prodotto non trovato nel negozio.')
        self.righe[pid] = self.righe.get(pid, 0) + qta

    def togli(self, pid, qta):
        self._accesso()
        self.azioni.append('togli')
        if pid not in self.righe:
            return
        if qta is None or qta >= self.righe[pid]:
            del self.righe[pid]
        else:
            self.righe[pid] -= qta

    def carrello(self):
        self._accesso()
        self.azioni.append('leggi_carrello')
        nomi = {p['id']: p for p in self.catalogo}
        return [{'id': k, 'nome': nomi[k]['nome'], 'qta': q, 'prezzo': nomi[k]['prezzo']} for k, q in self.righe.items()]


class NegozioEsselunga:
    """Quello che Lio usa: cerca, aggiungi, togli, leggi_carrello. Il `backend` e' il browser vero (poi) o il simulato (test)."""

    nome = 'esselunga'

    def __init__(self, backend=None):
        self._b = backend if backend is not None else BackendNonDisponibile()
        self.scartati = 0

    def disponibile(self):
        return not isinstance(self._b, BackendNonDisponibile)

    # ----- le uniche azioni
    def cerca(self, prodotto):
        q = AQ.blocca_dati_pagamento(AQ.pulisci(prodotto, 80))
        if len(q) < 2:
            raise ErroreNegozio('Dimmi quale prodotto cercare.')
        if AQ.rileva_iniezione(q):
            raise ErroreNegozio('Questa richiesta non la posso usare per una ricerca.')
        grezzi = self._b.cerca(q)
        out, self.scartati = [], 0
        for c in (grezzi or [])[:60]:
            p = self._pulisci(c)
            if p is None:
                self.scartati += 1
            else:
                out.append(p)
            if len(out) >= MAX_RISULTATI:
                break
        return out

    def aggiungi(self, prodotto_id, qta=1):
        pid, q = self._id(prodotto_id), self._qta(qta)
        self._b.aggiungi(pid, q)
        return {'id': pid, 'qta': q}

    def togli(self, prodotto_id, qta=None):
        pid = self._id(prodotto_id)
        q = None if qta is None else self._qta(qta)
        self._b.togli(pid, q)
        return {'id': pid}

    def leggi_carrello(self):
        out = []
        for x in self._b.carrello() or []:
            if not isinstance(x, dict) or not _ID.match(str(x.get('id') or '')):
                continue
            try:
                q = int(x.get('qta'))
            except (TypeError, ValueError):
                continue
            out.append({'id': str(x['id']), 'nome': AQ.testo_web(x.get('nome'), 90), 'qta': q, 'prezzo': x.get('prezzo')})
        return out

    def esegui(self, azione, **kw):
        """Punto unico per il worker: qualunque azione fuori dall'elenco (checkout, paga, login...) e' vietata."""
        if azione not in AZIONI_AMMESSE:
            raise AzioneVietata('Azione non ammessa: Lio cerca, aggiunge e toglie dal carrello, poi paghi tu.')
        return getattr(self, azione)(**kw)

    # ----- dettagli
    @staticmethod
    def _id(v):
        s = str(v or '')
        if not _ID.match(s):
            raise ErroreNegozio('Prodotto non valido.')
        return s

    @staticmethod
    def _qta(v):
        try:
            q = int(v)
        except (TypeError, ValueError):
            raise ErroreNegozio('Quantità non valida.')
        if not 1 <= q <= MAX_QTA:
            raise ErroreNegozio('Quantità non valida (da 1 a %d).' % MAX_QTA)
        return q

    @staticmethod
    def _pulisci(c):
        """Candidato dal sito -> dizionario pulito, oppure None. Il testo della pagina e' dato: se da' ordini al modello si scarta tutto."""
        if not isinstance(c, dict) or not _ID.match(str(c.get('id') or '')):
            return None
        for k in ('nome', 'marca', 'unita'):
            if AQ.rileva_iniezione(c.get(k)):
                return None
        o = c.get('offerta')
        if isinstance(o, dict) and AQ.rileva_iniezione(o.get('etichetta')):
            return None
        nome = AQ.testo_web(c.get('nome'), 90)
        if not nome:
            return None
        out = {'id': str(c['id']), 'nome': nome, 'marca': AQ.testo_web(c.get('marca'), 40), 'prezzo': c.get('prezzo'),
               'quantita': c.get('quantita'), 'unita': AQ.testo_web(c.get('unita'), 8), 'confezioni': c.get('confezioni', 1)}
        if isinstance(o, dict):
            out['offerta'] = {'sconto_pct': o.get('sconto_pct'), 'prezzo': o.get('prezzo'), 'fino_al': str(o.get('fino_al') or '')[:10],
                              'etichetta': AQ.testo_web(o.get('etichetta'), 40)}
        if c.get('url') and url_ammesso(c['url']):
            out['url'] = str(c['url'])[:300]
        return out

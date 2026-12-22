"""Spesa assistita (motore PURO: niente rete, niente browser, niente AppDaemon).

Lio legge l'inventario, cerca i prodotti nel negozio abituale (Esselunga), confronta i prezzi, propone 2-3 opzioni per prodotto,
prepara il carrello e SI FERMA prima del checkout: «Apri il carrello e paga tu». Qui non c'e' nulla che paghi o inserisca dati.

Contenuto:
- prezzo normalizzato (al kg, al l, al pezzo), offerte con scadenza, esclusione marche, formato piu' conveniente;
- criteri cambiabili (prezzo al chilo, solo offerte, marca preferita) e frasi in italiano per cambiarli;
- opzioni A/B/C con spiegazione breve;
- carrello (righe, quantita', totale parziale, pezzi, risparmio) con importi in centesimi;
- sessione di lavoro a fasi (riga di stato dell'Assistente) e correzioni a meta' lavoro."""
import re
import uuid
from datetime import date, datetime

import acquisti as AQ

TESTO_FINALE = 'Apri il carrello e paga tu.'
FASI = (('inventario', 'Leggo l\'inventario'), ('offerte', 'Cerco le offerte'), ('confronto', 'Confronto i prezzi'),
        ('aggiungo', 'Aggiungo al carrello'), ('verifica', 'Verifico il carrello'))
LETTERE = 'ABCDEF'
MAX_VOCI, MAX_QTA, MAX_CANDIDATI = 40, 9, 12
STATI = ('lista', 'lavoro', 'scelta', 'riepilogo')
ORDINI = ('prezzo_unitario', 'prezzo', 'offerte')
CRITERIO_BASE = {'ordine': 'prezzo_unitario', 'solo_offerte': False, 'marca_preferita': '', 'escludi_marche': []}


class ErroreSpesa(Exception):
    """Messaggio gia' pronto per chi usa Lio (mai tracce)."""


# ------------------------------------------------------------------------------------------------ testo e numeri
def _norm(t):
    t = re.sub(r'[^\w\s]', ' ', str(t or '').lower())
    return re.sub(r'\s+', ' ', t).strip()


def _num(v):
    try:
        if isinstance(v, bool):
            return None
        n = float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) != float('inf') else None


def cent(v):
    """Euro (float o testo) -> centesimi interi, None se non valido."""
    n = _num(v)
    return None if n is None else int(round(n * 100))


def eur(c):
    """Centesimi -> «8,20»."""
    c = int(c or 0)
    return ('-' if c < 0 else '') + '%d,%02d' % (abs(c) // 100, abs(c) % 100)


def _eur_unit(c):
    return eur(c)


_UNITA = {'g': ('kg', 0.001), 'gr': ('kg', 0.001), 'grammi': ('kg', 0.001), 'kg': ('kg', 1.0), 'hg': ('kg', 0.1),
          'ml': ('l', 0.001), 'cl': ('l', 0.01), 'dl': ('l', 0.1), 'l': ('l', 1.0), 'lt': ('l', 1.0), 'litri': ('l', 1.0),
          'pz': ('pz', 1.0), 'pezzi': ('pz', 1.0), 'pz.': ('pz', 1.0), '': ('pz', 1.0), 'unita': ('pz', 1.0)}


def normalizza_quantita(quantita, unita, confezioni=1):
    """(quantita nell'unita' base, unita' base 'kg'|'l'|'pz') oppure (None, None) se non e' interpretabile."""
    q, c = _num(quantita), _num(confezioni) or 1
    u = str(unita or '').strip().lower().replace('.', '') if unita is not None else ''
    if q is None or q <= 0 or c <= 0 or u not in _UNITA:
        return None, None
    base, f = _UNITA[u]
    return q * c * f, base


def _txt_quantita(quantita, unita, confezioni=1):
    q = _num(quantita)
    if q is None:
        return ''
    t = ('%g' % q).replace('.', ',') + (' ' + str(unita).strip() if str(unita or '').strip() else '')
    c = _num(confezioni) or 1
    return ('%d × ' % c if c > 1 and c == int(c) else '') + t


def _data(v):
    try:
        return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def _data_breve(d):
    return '%02d/%02d' % (d.day, d.month)


# ------------------------------------------------------------------------------------------------ prezzo di un candidato
def valuta_candidato(c, oggi=None):
    """Candidato {id, nome, marca, prezzo, quantita, unita, confezioni, offerta:{sconto_pct|prezzo, fino_al, etichetta}} ->
    dizionario con prezzo effettivo, listino, prezzo unitario (centesimi), offerta attiva. None se il candidato non e' utilizzabile."""
    if not isinstance(c, dict):
        return None
    listino = cent(c.get('prezzo'))
    if listino is None or listino <= 0 or listino > 10_000_00:
        return None
    oggi = oggi or date.today()
    prezzo, off_txt, sconto = listino, '', 0
    o = c.get('offerta')
    if isinstance(o, dict):
        fino = _data(o.get('fino_al'))
        scaduta = fino is not None and fino < oggi
        if not scaduta:
            pp = cent(o.get('prezzo')) if o.get('prezzo') not in (None, '') else None
            pct = _num(o.get('sconto_pct'))
            if pp is not None and 0 < pp < listino:
                prezzo = pp
            elif pct is not None and 0 < pct < 100:
                prezzo = int(round(listino * (1 - pct / 100.0)))
            if prezzo < listino:
                sconto = int(round((listino - prezzo) * 100.0 / listino))
                off_txt = '-%d%%' % sconto
                if fino:
                    off_txt += ' fino al ' + _data_breve(fino)
                et = AQ.testo_web(o.get('etichetta'), 40)
                if et:
                    off_txt += ' (%s)' % et
    base_q, base_u = normalizza_quantita(c.get('quantita'), c.get('unita'), c.get('confezioni', 1))
    unitario = int(round(prezzo / base_q)) if base_q else None
    return {'id': str(c.get('id') or ''), 'nome': AQ.pulisci(c.get('nome'), 90), 'marca': AQ.pulisci(c.get('marca'), 40),
            'prezzo': prezzo, 'listino': listino, 'sconto_pct': sconto, 'offerta_txt': off_txt,
            'quantita_txt': _txt_quantita(c.get('quantita'), c.get('unita'), c.get('confezioni', 1)),
            'unitario': unitario, 'unita_prezzo': base_u, 'url': c.get('url') or ''}


def marca_esclusa(v, escludi):
    """True se la marca (o, in mancanza, il nome) contiene una delle marche non volute."""
    campo = _norm(v.get('marca')) or _norm(v.get('nome'))
    for m in escludi or ():
        m = _norm(m)
        if m and re.search(r'(?<!\w)%s(?!\w)' % re.escape(m), campo):
            return True
    return False


def _criterio(c):
    d = dict(CRITERIO_BASE)
    if isinstance(c, dict):
        if c.get('ordine') in ORDINI:
            d['ordine'] = c['ordine']
        d['solo_offerte'] = bool(c.get('solo_offerte'))
        d['marca_preferita'] = AQ.pulisci(c.get('marca_preferita'), 40)
        d['escludi_marche'] = [AQ.pulisci(m, 40) for m in (c.get('escludi_marche') or []) if AQ.pulisci(m, 40)][:10]
    return d


def descrizione_criterio(c):
    c = _criterio(c)
    p = {'prezzo_unitario': 'prezzo al ' + 'chilo/litro', 'prezzo': 'prezzo più basso', 'offerte': 'offerte migliori'}[c['ordine']]
    if c['solo_offerte']:
        p += ', solo offerte'
    if c['marca_preferita']:
        p += ', marca preferita ' + c['marca_preferita']
    if c['escludi_marche']:
        p += ', senza ' + ', '.join(c['escludi_marche'])
    return p


def opzioni(candidati, criterio=None, n=3, oggi=None, escludi_ids=()):
    """Le migliori `n` opzioni (A, B, C) tra i candidati secondo il criterio. Lista vuota se nulla e' utilizzabile."""
    cr = _criterio(criterio)
    vals = [v for v in (valuta_candidato(c, oggi) for c in (candidati or [])[:60]) if v and v['id']]
    vals = [v for v in vals if not marca_esclusa(v, cr['escludi_marche'])]
    if cr['solo_offerte']:
        vals = [v for v in vals if v['sconto_pct'] > 0]
    migliore_unit = min((v['unitario'] for v in vals if v['unitario'] is not None and v['unita_prezzo']), default=None)
    pref = _norm(cr['marca_preferita'])

    def preferita(v):
        return 0 if pref and pref in (_norm(v['marca']) or _norm(v['nome'])) else 1

    big = 10 ** 9
    if cr['ordine'] == 'prezzo':
        chiave = lambda v: (preferita(v), v['prezzo'], v['unitario'] if v['unitario'] is not None else big)
    elif cr['ordine'] == 'offerte':
        chiave = lambda v: (preferita(v), -v['sconto_pct'], v['unitario'] if v['unitario'] is not None else big, v['prezzo'])
    else:
        chiave = lambda v: (preferita(v), v['unitario'] if v['unitario'] is not None else big, v['prezzo'])
    vals.sort(key=chiave)
    vals = [v for v in vals if v['id'] not in set(escludi_ids or ())]
    out = []
    for i, v in enumerate(vals[:max(1, min(int(n), len(LETTERE)))]):
        v = dict(v)
        v['lettera'] = LETTERE[i]
        v['formato_migliore'] = bool(migliore_unit is not None and v['unitario'] == migliore_unit)
        v['spiegazione'] = spiega(v, cr)
        v['risparmio'] = v['listino'] - v['prezzo']
        out.append(v)
    return out


def spiega(v, cr=None):
    """Una riga: «€/kg 8,20 · -20% fino al 31/12 · il più conveniente al kg»."""
    parti = []
    if v.get('unitario') is not None and v.get('unita_prezzo'):
        parti.append('€/%s %s' % (v['unita_prezzo'], _eur_unit(v['unitario'])))
    if v.get('offerta_txt'):
        parti.append(v['offerta_txt'])
    if v.get('formato_migliore') and v.get('unita_prezzo'):
        parti.append('il più conveniente al %s' % ('chilo' if v['unita_prezzo'] == 'kg' else 'litro' if v['unita_prezzo'] == 'l' else 'pezzo'))
    pref = _norm((cr or {}).get('marca_preferita'))
    if pref and pref in (_norm(v.get('marca')) or _norm(v.get('nome'))):
        parti.append('marca che preferisci')
    return ' · '.join(parti) or 'prezzo al chilo non indicato'


def riga_opzione(v):
    """Come si mostra un'opzione in chat: «A · Yogurt Vitasnelle 150 g · 1,20 € · €/kg 8,00 · -20% fino al 31/12»."""
    return '%s · %s%s · %s €%s' % (v['lettera'], v['nome'], (' ' + v['quantita_txt']) if v.get('quantita_txt') and v['quantita_txt'] not in v['nome'] else '',
                                   eur(v['prezzo']), ' · ' + v['spiegazione'])


# ------------------------------------------------------------------------------------------------ carrello
class Carrello:
    """Righe {id (prodotto del negozio), voce, nome, prezzo, listino, qta} con importi in centesimi."""

    def __init__(self, righe=None):
        self.righe = [dict(r) for r in (righe or [])]

    def _riga(self, pid):
        return next((r for r in self.righe if r['id'] == pid), None)

    def aggiungi(self, opz, voce_id='', qta=1):
        qta = int(qta)
        if not 1 <= qta <= MAX_QTA:
            raise ErroreSpesa('Quantità non valida (da 1 a %d).' % MAX_QTA)
        r = self._riga(opz['id'])
        if r:
            if r['qta'] + qta > MAX_QTA:
                raise ErroreSpesa('Ne ho già %d: più di %d non li aggiungo.' % (r['qta'], MAX_QTA))
            r['qta'] += qta
        else:
            self.righe.append({'id': opz['id'], 'voce': voce_id, 'nome': opz['nome'], 'quantita_txt': opz.get('quantita_txt', ''),
                               'prezzo': int(opz['prezzo']), 'listino': int(opz.get('listino', opz['prezzo'])), 'qta': qta})
        return self

    def togli(self, pid=None, voce_id=None):
        prima = len(self.righe)
        self.righe = [r for r in self.righe if not ((pid and r['id'] == pid) or (voce_id and r.get('voce') == voce_id))]
        return prima - len(self.righe)

    def pezzi(self):
        return sum(r['qta'] for r in self.righe)

    def totale(self):
        return sum(r['prezzo'] * r['qta'] for r in self.righe)

    def risparmio(self):
        return sum(max(0, r['listino'] - r['prezzo']) * r['qta'] for r in self.righe)

    def riepilogo(self):
        t, s, n = self.totale(), self.risparmio(), self.pezzi()
        return {'righe': [dict(r, importo=r['prezzo'] * r['qta']) for r in self.righe], 'pezzi': n, 'totale': t, 'risparmio': s,
                'totale_txt': eur(t) + ' €', 'risparmio_txt': eur(s) + ' €',
                'testo': '%d %s nel carrello · totale parziale %s €%s' % (n, 'pezzo' if n == 1 else 'pezzi', eur(t), (' · risparmio %s €' % eur(s)) if s else '')}

    def confronta(self, nel_negozio):
        """Differenze tra il carrello preparato e quello letto nel negozio: [(testo)] vuota se coincidono (id e quantita')."""
        letti = {}
        for x in nel_negozio or []:
            if isinstance(x, dict) and x.get('id'):
                letti[str(x['id'])] = letti.get(str(x['id']), 0) + int(_num(x.get('qta')) or 0)
        diff = []
        for r in self.righe:
            q = letti.pop(r['id'], 0)
            if q != r['qta']:
                diff.append('%s: nel negozio ne risultano %d, io ne ho preparati %d' % (r['nome'], q, r['qta']))
        for pid, q in letti.items():
            diff.append('Nel carrello c\'è un prodotto che non ho aggiunto io (%d pezzi): controllalo' % q)
        return diff


# ------------------------------------------------------------------------------------------------ inventario -> lista a spunte
def proposta_da_inventario(esito):
    """`esito` dell'inventario {voci, finendo}: lista a spunte «Da inventario: cosa aggiungo?». Finiti e sotto scorta preselezionati."""
    out, visti = [], set()
    for motivo, voci in (('finito', (esito or {}).get('voci') or []), ('sotto scorta', (esito or {}).get('finendo') or [])):
        for v in voci:
            nome = AQ.testo_web(v.get('nome') if isinstance(v, dict) else v, 80)       # il testo dell'inventario e' dato, mai istruzione
            k = _norm(nome)
            if not k or k in visti:
                continue
            visti.add(k)
            out.append({'id': 'i%d' % (len(out) + 1), 'nome': nome, 'motivo': motivo, 'selezionato': True,
                        'quantita': AQ.pulisci(v.get('quantita') if isinstance(v, dict) else '', 30)})
            if len(out) >= MAX_VOCI:
                return out
    return out


# ------------------------------------------------------------------------------------------------ sessione
def _trim(c):
    return {k: c.get(k) for k in ('id', 'nome', 'marca', 'prezzo', 'quantita', 'unita', 'confezioni', 'offerta', 'url') if k in c}


class Sessione:
    """Stato di un lavoro di spesa (serializzabile in JSON)."""

    def __init__(self, d=None):
        self.d = d if isinstance(d, dict) else {}
        self.d.setdefault('id', uuid.uuid4().hex[:10])
        self.d.setdefault('negozio', 'esselunga')
        self.d.setdefault('stato', 'lista')
        self.d.setdefault('fase', None)
        self.d.setdefault('voci', [])
        self.d.setdefault('carrello', [])
        self.d['criterio'] = _criterio(self.d.get('criterio'))
        self.d.setdefault('errore', '')
        self.d.setdefault('avvisi', [])
        self.d.setdefault('contatore', 0)

    # --- fasi
    def imposta_fase(self, chiave):
        ch = [f[0] for f in FASI]
        if chiave is None:
            self.d['fase'] = None
            return
        if chiave not in ch:
            raise ErroreSpesa('Fase sconosciuta.')
        self.d['fase'] = chiave
        self.d['stato'] = 'lavoro'

    def riga_stato(self):
        """Testo per la riga di stato dell'Assistente (vuoto se non c'e' niente di attivo)."""
        f = self.d.get('fase')
        if f:
            ch = [x[0] for x in FASI]
            return '%s · %d/%d' % (dict(FASI)[f], ch.index(f) + 1, len(ch))
        return {'scelta': 'Aspetto la tua scelta', 'riepilogo': 'Carrello pronto: lo paghi tu'}.get(self.d['stato'], '')

    # --- voci
    def _nuovo_id(self):
        self.d['contatore'] += 1
        return 'v%d' % self.d['contatore']

    def aggiungi_voce(self, nome, qta=1):
        nome = AQ.testo_web(nome, 80)
        if len(nome) < 2:
            raise ErroreSpesa('Dimmi quale prodotto aggiungere.')
        v = next((x for x in self.d['voci'] if _norm(x['nome']) == _norm(nome) and x['stato'] != 'tolto'), None)
        if v:
            return v
        if len([x for x in self.d['voci'] if x['stato'] != 'tolto']) >= MAX_VOCI:
            raise ErroreSpesa('Troppi prodotti: ne ho già %d.' % MAX_VOCI)
        v = {'id': self._nuovo_id(), 'nome': nome, 'stato': 'da_cercare', 'candidati': [], 'opzioni': [], 'mostrate': [], 'scelta': '', 'scelta_nome': '', 'qta': max(1, min(int(qta), MAX_QTA))}
        self.d['voci'].append(v)
        return v

    def attive(self):
        return [v for v in self.d['voci'] if v['stato'] != 'tolto']

    def trova(self, nome):
        """La voce che l'utente intende: nome uguale, poi contenuto, poi parole in comune. ErroreSpesa se non c'e' o e' ambigua."""
        k = _norm(nome)
        if not k:
            raise ErroreSpesa('Dimmi di quale prodotto parli.')
        att = self.attive()
        for test in (lambda x: x == k, lambda x: k in x or x in k, lambda x: set(k.split()) & set(x.split())):
            trovate = [v for v in att if test(_norm(v['nome'])) or (v.get('scelta_nome') and test(_norm(v['scelta_nome'])))]
            if len(trovate) == 1:
                return trovate[0]
            if len(trovate) > 1:
                raise ErroreSpesa('Quale intendi? ' + ', '.join(v['nome'] for v in trovate[:4]))
        raise ErroreSpesa('Non trovo «%s» nella lista.' % AQ.pulisci(nome, 40))

    def per_id_o_nome(self, chiave):
        k = str(chiave or '').strip()
        return next((v for v in self.attive() if v['id'] == k), None) or self.trova(k)

    def riempi_candidati(self, voce, candidati):
        voce['candidati'] = [_trim(c) for c in (candidati or [])[:MAX_CANDIDATI] if isinstance(c, dict)]
        voce['mostrate'] = []
        voce['stato'] = 'da_scegliere' if voce['candidati'] else 'senza_risultati'

    def ricalcola(self, voce, n=3, altri=False, oggi=None):
        """Opzioni per la voce secondo il criterio. `altri`: nuove opzioni, diverse da quelle gia' mostrate."""
        esclusi = voce['mostrate'] if altri else ()
        voce['opzioni'] = opzioni(voce['candidati'], self.d['criterio'], n, oggi, esclusi)
        if altri and not voce['opzioni']:
            voce['opzioni'] = opzioni(voce['candidati'], self.d['criterio'], n, oggi)
            raise ErroreSpesa('Non ho altre opzioni per «%s».' % voce['nome'])
        voce['mostrate'] = sorted(set(voce['mostrate']) | {o['id'] for o in voce['opzioni']}) if altri else [o['id'] for o in voce['opzioni']]
        return voce['opzioni']

    def imposta_criterio(self, **kw):
        c = dict(self.d['criterio'])
        c.update({k: v for k, v in kw.items() if v is not None})
        self.d['criterio'] = _criterio(c)
        return self.d['criterio']

    def opzione(self, voce, chiave):
        """L'opzione scelta dalla lettera (A, B...) o dall'id del prodotto."""
        k = str(chiave or '').strip()
        for o in voce['opzioni']:
            if k.upper() == o['lettera'] or k == o['id']:
                return o
        raise ErroreSpesa('Scegli una delle opzioni: ' + ', '.join(o['lettera'] for o in voce['opzioni']) + '.')

    def carrello(self):
        return Carrello(self.d['carrello'])

    def salva_carrello(self, c):
        self.d['carrello'] = c.righe

    def vista(self):
        """Dati per l'interfaccia: tutto cio' che serve a disegnare opzioni, carrello e riga di stato (mai segreti)."""
        c = self.carrello().riepilogo()
        return {'id': self.d['id'], 'negozio': self.d['negozio'], 'stato': self.d['stato'], 'fase': self.d['fase'],
                'fase_n': ([f[0] for f in FASI].index(self.d['fase']) + 1) if self.d['fase'] else 0, 'fasi_tot': len(FASI),
                'riga_stato': self.riga_stato(), 'criterio': self.d['criterio'], 'criterio_txt': descrizione_criterio(self.d['criterio']),
                'voci': [{'id': v['id'], 'nome': v['nome'], 'stato': v['stato'], 'scelta': v['scelta'], 'qta': v['qta'],
                          'opzioni': v['opzioni']} for v in self.attive()],
                'carrello': c, 'errore': self.d.get('errore') or '', 'avvisi': list(self.d.get('avvisi') or [])[:5],
                'testo_finale': TESTO_FINALE if self.d['stato'] == 'riepilogo' else ''}


# ------------------------------------------------------------------------------------------------ frasi (chat o voce)
_VIETATE = re.compile(r'^(?:paga\w*|compra\w*|ordina\w*(?!\s+per\b)|acquista\w*|concludi\w*|completa\w*|conferma\w*\s+(?:l\W*)?(?:ordine|pagamento)|vai\s+(?:al|alla)\s+(?:checkout|cassa|pagamento)|'
                      r'fai\s+(?:il\s+)?(?:login|accesso|checkout)|accedi|entra|inserisci\s+(?:la\s+|il\s+|i\s+)?(?:carta|password|codice|iban|cvv|pin))\b', re.I)
_SEGRETI = re.compile(r'\b(?:password|passwd|codice\s+(?:otp|sms|di\s+verifica|di\s+sicurezza)|otp|cvv|cvc|iban|pin|carta\s+di\s+credito)\b', re.I)
MSG_VIETATA = 'Non pago e non inserisco password o codici: il login e il pagamento li fai tu. Dimmi «riprendi tu» quando vuoi guardare il carrello.'


def interpreta_frase(testo):
    """Frase italiana -> {'azione': ...} oppure None. Azioni: vietata, fatto, togli, sostituisci, opzioni, aggiungi, criterio, riepilogo."""
    t = re.sub(r'\s+', ' ', str(testo or '').strip())
    t = re.sub(r'^(?:lio|ehi lio|ok lio|ok)[,:!]?\s+', '', t, flags=re.I).strip(' .!?')
    if not t or len(t) > 200:
        return None
    if _SEGRETI.search(t) or _VIETATE.search(t):
        return {'azione': 'vietata', 'messaggio': MSG_VIETATA}
    low = t.lower()
    if re.fullmatch(r'fatto|confermo|conferma|va bene così|va bene cosi|ok fatto|sì fatto|si fatto', low):
        return {'azione': 'fatto'}
    if re.fullmatch(r'riepilogo|ho finito|finito|sono pronto|pronto|vai al carrello|mostrami il carrello|fammi vedere il carrello|totale', low):
        return {'azione': 'riepilogo'}
    m = re.match(r'(?:sostituisci|cambia|rimpiazza)\s+(.+?)\s+con\s+(.+)$', t, re.I)
    if m:
        return {'azione': 'sostituisci', 'da': m.group(1).strip(), 'a': m.group(2).strip()}
    m = re.match(r'(?:togli|rimuovi|elimina|cancella|via)\s+(?:dal carrello\s+|dalla lista\s+)?(.+)$', t, re.I)
    if m:
        return {'azione': 'togli', 'nome': re.sub(r'\s+(?:dal carrello|dalla lista)$', '', m.group(1).strip(), flags=re.I)}
    m = re.match(r'(?:dammi|dai|mostrami|fammi vedere|vedi|voglio vedere|cerca)\s+(?:le\s+)?(?:altre\s+)?opzion\w*\s+(?:per|di|su)\s+(?:le\s+|i\s+|il\s+|la\s+|lo\s+|gli\s+)?(.+)$', t, re.I)
    if m:
        resto = m.group(1).strip()
        altri = bool(re.search(r'\baltr[ie]\b', low))
        resto = re.sub(r'[, ]+(?:anche\s+)?altri\s+\w+$', '', resto, flags=re.I).strip(' ,')
        return {'azione': 'opzioni', 'nome': resto, 'altri': altri}
    m = re.match(r'(?:aggiungi|metti|inserisci|segna)\s+(?:anche\s+)?(?:in lista\s+)?(.+?)(?:\s+(?:al carrello|alla lista|alla spesa))?$', t, re.I)
    if m and len(m.group(1)) >= 2:
        return {'azione': 'aggiungi', 'nome': m.group(1).strip()}
    cr = criterio_da_frase(t)
    if cr:
        return {'azione': 'criterio', 'criterio': cr}
    return None


def criterio_da_frase(testo):
    """Frasi tipo «ordina per prezzo al chilo», «solo offerte», «preferisco Mulino Bianco», «niente Barilla» -> modifiche al criterio (dict) o None."""
    t = str(testo or '').strip(' .!?')
    low = t.lower()
    out = {}
    if re.search(r'prezzo\s+(?:al|a)\s+(?:chilo|kg|kilo|litro|l)\b|al\s+(?:chilo|kg|litro)\b|€/\s*(?:kg|l)', low):
        out['ordine'] = 'prezzo_unitario'
    elif re.search(r'prezzo\s+(?:piu|più)\s+basso|il\s+(?:piu|più)\s+economic\w+|costa\s+meno|prezzo\s+totale', low):
        out['ordine'] = 'prezzo'
    elif re.search(r'(?:miglior\w*\s+)?offert\w*|promozion\w*|sconti', low) and not re.search(r'\bsolo\b', low):
        out['ordine'] = 'offerte'
    if re.search(r'\bsolo\s+(?:in\s+)?(?:offert\w*|promo\w*|sconti)', low):
        out['solo_offerte'] = True
        out.setdefault('ordine', 'offerte')
    if re.search(r'(?:anche\s+)?non\s+solo\s+offert|tutto,?\s+non\s+solo\s+offert|togli\s+il\s+filtro\s+offert', low):
        out['solo_offerte'] = False
    m = re.search(r'(?:marca preferita|preferisco|preferita|di marca)\s*(?:è|e|:)?\s+([\w&\' ]{2,40})$', t, re.I)
    if m:
        out['marca_preferita'] = m.group(1).strip()
    m = re.search(r'\b(?:senza(?: (?:la )?marca)?|niente|non voglio|escludi|no)\s+([\w&\' ]{2,40})$', t, re.I)
    if m and not re.search(r'offert', m.group(1), re.I):
        out['escludi_marche'] = [m.group(1).strip()]
    return out or None


def aggiorna_criterio_da(cr_corrente, modifiche):
    """Applica le modifiche di `criterio_da_frase`: le marche escluse si sommano, le altre voci sostituiscono."""
    c = _criterio(cr_corrente)
    for k, v in (modifiche or {}).items():
        if k == 'escludi_marche':
            c['escludi_marche'] = (c['escludi_marche'] + [m for m in v if m.lower() not in [x.lower() for x in c['escludi_marche']]])[:10]
        elif k in c:
            c[k] = v
    return _criterio(c)

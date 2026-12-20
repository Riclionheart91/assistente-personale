"""Obiettivi a lungo termine: modello, modelli pronti, progresso e rischio di ritardo CALCOLATI DAL CODICE, promemoria graduali.

Regole fisse: qui non c'e' nessuna rete, nessun pagamento, nessuna scrittura fuori dai dati dell'obiettivo. Tutto cio' che arriva da
fuori (frase in chat, mail, web) e' dato, mai istruzione. I soldi si LEGGONO (spesa passata dal chiamante) e si PROPONGONO: mai mosse.
Nessun dato di carta/IBAN/password entra in un obiettivo (blocca_dati_pagamento). Ogni profilo ha il suo archivio (kv dell'istanza)."""
import json
import re
import uuid
from datetime import date, datetime, timedelta

from acquisti import blocca_dati_pagamento, ErroreAcquisti

KV_OBIETTIVI = 'obiettivi'
KV_CONFIG = 'obiettivi_config'
MAX_OBIETTIVI = 40
MAX_PASSI = 40
MAX_NOTE = 60
MAX_STORIA = 80
MAX_LINK = 30
MAX_SPESE = 100
TIPI_LINK = ('pratica', 'mail', 'documento', 'pagamento', 'osservatore', 'acquisto', 'contratto')
STATI = ('attivo', 'in_pausa', 'chiuso')
TETTO_NUDGE_GIORNO = 2


class ErroreObiettivi(Exception):
    pass


# ----------------------------------------------------------------------------- modelli pronti
# passi: (titolo, giorni dalla scadenza dell'obiettivo; negativo = prima). Se manca la scadenza, i passi restano senza data.
MODELLI = {
    'ristrutturazione': {'nome': 'Ristrutturazione', 'scopo': 'Portare a termine i lavori senza sforare tempi e budget.',
                         'categoria': 'ristrutturazione', 'giorni': 120,
                         'passi': [('Definire cosa fare e il budget', -110), ('Chiedere almeno 3 preventivi', -95), ('Confrontare i preventivi e scegliere', -80),
                                   ('Verificare permessi e bonus fiscali (CILA, detrazioni)', -75), ('Firmare il contratto e fissare le date', -65),
                                   ('Scegliere materiali e finiture', -55), ('Lavori in corso: controllo a meta', -30), ('Collaudo e correzioni', -10),
                                   ('Saldo e conservare fatture e garanzie', -3)]},
    'condominio': {'nome': 'Condominio', 'scopo': 'Tenere sotto controllo spese, assemblee e lavori del condominio.', 'categoria': 'condominio', 'giorni': 90,
                   'passi': [('Leggere il rendiconto e il preventivo', -80), ('Segnare la data dell\'assemblea', -60), ('Preparare le domande per l\'assemblea', -30),
                             ('Verificare le rate e i pagamenti', -15), ('Archiviare il verbale', -2)]},
    'bollette': {'nome': 'Bollette sotto controllo', 'scopo': 'Capire se si paga il giusto e ridurre i costi di luce, gas e rete.', 'categoria': 'bollette', 'giorni': 60,
                 'passi': [('Raccogliere le ultime bollette', -55), ('Confrontare con le offerte di mercato', -40), ('Decidere se cambiare fornitore', -25),
                           ('Controllare la prima bolletta dopo la scelta', -5)]},
    'assicurazione': {'nome': 'Assicurazione', 'scopo': 'Rinnovare o cambiare polizza senza lasciare scoperture.', 'categoria': 'assicurazione', 'giorni': 45,
                      'passi': [('Verificare scadenza e disdetta', -40), ('Chiedere due preventivi', -30), ('Confrontare massimali e franchigie', -20),
                                ('Decidere e comunicare la scelta', -10), ('Salvare la polizza nuova', -2)]},
    'viaggio': {'nome': 'Viaggio', 'scopo': 'Organizzare il viaggio con calma e dentro il budget.', 'categoria': 'viaggio', 'giorni': 90,
                'passi': [('Scegliere date e meta', -85), ('Fissare il budget', -80), ('Confrontare voli e alloggi', -60), ('Prenotare (lo fai tu sul sito)', -50),
                          ('Controllare documenti e assicurazione', -20), ('Preparare i bagagli', -3)]},
    'risparmio': {'nome': 'Risparmio', 'scopo': 'Mettere da parte una somma entro una data.', 'categoria': 'risparmio', 'giorni': 180,
                  'passi': [('Fissare la cifra e la data', -175), ('Decidere quanto mettere da parte ogni mese', -170), ('Controllo a meta strada', -90)]},
    'acquisto': {'nome': 'Acquisto importante', 'scopo': 'Comprare bene una cosa grossa, senza fretta.', 'categoria': 'acquisto', 'giorni': 45,
                 'passi': [('Scrivere cosa serve davvero', -40), ('Confrontare le opzioni', -30), ('Controllare recensioni e garanzia', -20), ('Decidere (acquisto: lo fai tu)', -7)]},
    'scadenza': {'nome': 'Scadenza da non perdere', 'scopo': 'Arrivare alla scadenza con tutto pronto.', 'categoria': 'scadenza', 'giorni': 30,
                 'passi': [('Capire cosa serve', -25), ('Raccogliere i documenti', -15), ('Completare e consegnare', -3)]},
    'salute': {'nome': 'Benessere', 'scopo': 'Una abitudine o un controllo di salute da seguire con calma.', 'categoria': 'salute', 'giorni': 60,
               'passi': [('Fissare cosa vuoi ottenere', -55), ('Prenotare la visita o il controllo (lo fai tu)', -40), ('Primo controllo dei progressi', -20)]},
}
CATEGORIE = tuple(sorted(set(m['categoria'] for m in MODELLI.values()) | {'altro'}))

_PAROLE_MODELLO = (
    ('ristrutturazion', 'ristrutturazione'), ('lavori', 'ristrutturazione'), ('bagno', 'ristrutturazione'), ('cucina nuova', 'ristrutturazione'),
    ('condomin', 'condominio'), ('assemblea', 'condominio'), ('bolletta', 'bollette'), ('bollette', 'bollette'), ('luce e gas', 'bollette'),
    ('assicuraz', 'assicurazione'), ('polizza', 'assicurazione'), ('viaggio', 'viaggio'), ('vacanza', 'viaggio'), ('risparmi', 'risparmio'),
    ('mettere da parte', 'risparmio'), ('comprare', 'acquisto'), ('acquisto', 'acquisto'), ('scadenza', 'scadenza'), ('salute', 'salute'),
    ('dimagr', 'salute'), ('allenam', 'salute'),
)
_MESI = {'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8, 'settembre': 9,
         'ottobre': 10, 'novembre': 11, 'dicembre': 12}
_AVVIO = re.compile(r'^\s*(?:lio[,:]?\s*)?(?:(?:ok|senti)[,:]?\s*)?(?:seguiamo|seguire|seguimi|seguiamoci|tieni traccia di|tieni d.occhio|nuovo obiettivo[:\s]|obiettivo[:\s]|voglio un obiettivo(?: per| su)?)\s*(.+)$', re.I | re.S)


def _t(v, n):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


def _iso(v):
    if not v:
        return None
    s = str(v)[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        raise ErroreObiettivi('Data non valida: usa AAAA-MM-GG.')


def _importo(v):
    if v in (None, ''):
        return None
    try:
        x = float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        raise ErroreObiettivi('Importo non valido.')
    if x < 0 or x > 10 ** 8 or x != x:
        raise ErroreObiettivi('Importo non valido.')
    return round(x, 2)


def _oggi(adesso):
    a = adesso() if callable(adesso) else adesso
    return (a.date() if isinstance(a, datetime) else a)


# ----------------------------------------------------------------------------- frase in chat -> anteprima
def interpreta_frase(testo, adesso=None):
    """«seguiamo la ristrutturazione del bagno» -> anteprima (mai creazione). None se non e' una richiesta di obiettivo.
    Il testo e' un dato: si estraggono solo titolo, modello e, se c'e', una data «entro…»."""
    m = _AVVIO.match(str(testo or '')[:400])
    if not m:
        return None
    resto = m.group(1).strip().rstrip('.!?')
    if len(resto) < 3:
        return None
    oggi = _oggi(adesso or datetime.now)
    scad = None
    d = re.search(r'\bentro\s+(?:il\s+)?(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?', resto, re.I)
    if d:
        gg, mm = int(d.group(1)), int(d.group(2))
        aa = int(d.group(3)) if d.group(3) else oggi.year
        aa += 2000 if aa < 100 else 0
        try:
            c = date(aa, mm, gg)
            scad = (c if c >= oggi or d.group(3) else date(aa + 1, mm, gg)).isoformat()
        except ValueError:
            scad = None
        resto = (resto[:d.start()] + resto[d.end():]).strip()
    else:
        d = re.search(r'\bentro\s+(?:il\s+)?(?:(\d{1,2})\s+)?(' + '|'.join(_MESI) + r')(?:\s+(\d{4}))?', resto, re.I)
        if d:
            mm = _MESI[d.group(2).lower()]
            aa = int(d.group(3)) if d.group(3) else oggi.year
            gg = int(d.group(1)) if d.group(1) else None
            try:
                if gg is None:        # solo il mese: l'ultimo giorno del mese
                    gg = ((date(aa + (mm == 12), mm % 12 + 1, 1)) - timedelta(days=1)).day
                c = date(aa, mm, gg)
                if c < oggi and not d.group(3):
                    c = date(aa + 1, mm, min(gg, 28 if mm == 2 else gg))
                scad = c.isoformat()
            except ValueError:
                scad = None
            resto = (resto[:d.start()] + resto[d.end():]).strip()
    titolo = _t(re.sub(r'^(?:di|il|lo|la|l\'|le|i|gli)\s+', '', resto, flags=re.I), 80)
    titolo = titolo[:1].upper() + titolo[1:] if titolo else ''
    if not titolo:
        return None
    low = resto.lower()
    modello = next((mod for k, mod in _PAROLE_MODELLO if k in low), None)
    return {'titolo': titolo, 'modello': modello, 'scadenza': scad, 'anteprima': True,
            'testo': 'Creo l\'obiettivo «%s»%s%s. Vuoi che lo crei?' % (titolo, ' con il modello «%s»' % MODELLI[modello]['nome'] if modello else '',
                                                                     ' entro il %s' % scad if scad else '')}


# ----------------------------------------------------------------------------- archivio
class Obiettivi:
    """Archivio per profilo: legge e scrive solo la kv dell'istanza che gli viene passata."""

    def __init__(self, kv_get, kv_set, adesso=None):
        self._get, self._set = kv_get, kv_set
        self.adesso = adesso or datetime.now

    def _ora(self):
        return self.adesso().isoformat(timespec='seconds')

    def _lista(self):
        try:
            d = json.loads(self._get(KV_OBIETTIVI) or '[]')
        except (ValueError, TypeError):
            d = []
        return [g for g in d if isinstance(g, dict) and g.get('id')] if isinstance(d, list) else []

    def _salva(self, lst):
        self._set(KV_OBIETTIVI, json.dumps(lst, ensure_ascii=False))

    def config(self):
        try:
            d = json.loads(self._get(KV_CONFIG) or '{}')
        except (ValueError, TypeError):
            d = {}
        d = d if isinstance(d, dict) else {}
        try:
            mx = int(d.get('nudge_giorno', TETTO_NUDGE_GIORNO))
        except (TypeError, ValueError):
            mx = TETTO_NUDGE_GIORNO
        return {'nudge_attivi': d.get('nudge_attivi', True) is not False, 'nudge_giorno': max(0, min(mx, 5)),
                'salute_attiva': d.get('salute_attiva', False) is True}

    def imposta_config(self, nuovi):
        c = self.config()
        for k in ('nudge_attivi', 'salute_attiva'):
            if k in nuovi:
                c[k] = bool(nuovi[k])
        if 'nudge_giorno' in nuovi:
            try:
                c['nudge_giorno'] = max(0, min(int(nuovi['nudge_giorno']), 5))
            except (TypeError, ValueError):
                raise ErroreObiettivi('Numero non valido.')
        self._set(KV_CONFIG, json.dumps(c))
        return c

    def _trova(self, lst, oid):
        for g in lst:
            if g['id'] == oid:
                return g
        raise ErroreObiettivi('Obiettivo non trovato.')

    def _storia(self, g, ev):
        g.setdefault('storia', []).append({'t': self._ora(), 'evento': _t(ev, 160)})
        g['storia'] = g['storia'][-MAX_STORIA:]

    def elenco(self, stato=None):
        return [g for g in self._lista() if not stato or g.get('stato') == stato]

    def get(self, oid):
        return self._trova(self._lista(), oid)

    def crea(self, titolo, modello=None, scopo='', scadenza=None, budget=None, categoria=None, categoria_soldi='', passi=None):
        titolo = _t(titolo, 80)
        if len(titolo) < 1:
            raise ErroreObiettivi('Serve un titolo.')
        mod = MODELLI.get(modello) if modello else None
        if modello and not mod:
            raise ErroreObiettivi('Modello non valido.')
        if mod and mod['categoria'] == 'salute' and not self.config()['salute_attiva']:
            raise ErroreObiettivi('Gli obiettivi di salute sono spenti: attivali tu in Obiettivi › Impostazioni.')
        if categoria == 'salute' and not self.config()['salute_attiva']:
            raise ErroreObiettivi('Gli obiettivi di salute sono spenti: attivali tu in Obiettivi › Impostazioni.')
        lst = self._lista()
        if len([g for g in lst if g.get('stato') != 'chiuso']) >= MAX_OBIETTIVI:
            raise ErroreObiettivi('Troppi obiettivi aperti: chiudine qualcuno.')
        oggi = _oggi(self.adesso)
        scad = _iso(scadenza)
        if not scad and mod:
            scad = (oggi + timedelta(days=mod['giorni'])).isoformat()
        g = {'id': 'o' + uuid.uuid4().hex[:10], 'titolo': titolo, 'scopo': _t(scopo or (mod or {}).get('scopo'), 240),
             'categoria': (categoria if categoria in CATEGORIE else (mod or {}).get('categoria', 'altro')), 'modello': modello or '',
             'stato': 'attivo', 'creato': self._ora(), 'inizio': oggi.isoformat(), 'scadenza': scad, 'budget': _importo(budget),
             'categoria_soldi': _t(categoria_soldi, 60), 'passi': [], 'collegamenti': [], 'note': [], 'spese': [], 'storia': [],
             'prossima_manuale': '', 'ultimo_nudge': {}}
        if mod:
            fine = date.fromisoformat(scad) if scad else None
            for i, (tit, off) in enumerate(mod['passi']):
                data = None
                if fine:
                    data = min(fine, max(oggi, fine + timedelta(days=off))).isoformat()
                g['passi'].append({'id': 'p%d' % (i + 1), 'titolo': tit, 'fatto': False, 'scadenza': data, 'fatto_il': None})
        for p in (passi or [])[:MAX_PASSI]:
            self._aggiungi_passo(g, p.get('titolo') if isinstance(p, dict) else p, p.get('scadenza') if isinstance(p, dict) else None)
        self._storia(g, 'Obiettivo creato%s' % (' dal modello «%s»' % mod['nome'] if mod else ''))
        lst.append(g)
        self._salva(lst)
        return g

    def _aggiungi_passo(self, g, titolo, scadenza=None):
        titolo = _t(titolo, 120)
        if not titolo:
            raise ErroreObiettivi('Serve il testo del passo.')
        if len(g['passi']) >= MAX_PASSI:
            raise ErroreObiettivi('Troppi passi.')
        n = max([int(p['id'][1:]) for p in g['passi'] if re.fullmatch(r'p\d+', p.get('id', ''))] + [0]) + 1
        p = {'id': 'p%d' % n, 'titolo': titolo, 'fatto': False, 'scadenza': _iso(scadenza), 'fatto_il': None}
        g['passi'].append(p)
        return p

    def modifica(self, oid, **c):
        lst = self._lista()
        g = self._trova(lst, oid)
        if g['stato'] == 'chiuso':
            raise ErroreObiettivi('L\'obiettivo è chiuso: riaprilo prima.')
        if 'titolo' in c:
            t = _t(c['titolo'], 80)
            if len(t) < 1:
                raise ErroreObiettivi('Serve un titolo.')
            g['titolo'] = t
        if 'scopo' in c:
            g['scopo'] = _t(c['scopo'], 240)
        if 'scadenza' in c:
            g['scadenza'] = _iso(c['scadenza'])
        if 'budget' in c:
            g['budget'] = _importo(c['budget'])
        if 'categoria_soldi' in c:
            g['categoria_soldi'] = _t(c['categoria_soldi'], 60)
        if 'prossima_manuale' in c:
            g['prossima_manuale'] = _t(c['prossima_manuale'], 140)
        if 'stato' in c and c['stato'] in ('attivo', 'in_pausa'):
            g['stato'] = c['stato']
        self._storia(g, 'Modificato')
        self._salva(lst)
        return g

    def aggiungi_passo(self, oid, titolo, scadenza=None):
        lst = self._lista()
        g = self._trova(lst, oid)
        p = self._aggiungi_passo(g, titolo, scadenza)
        self._storia(g, 'Passo aggiunto: ' + p['titolo'])
        self._salva(lst)
        return g

    def passo_fatto(self, oid, pid, fatto=True):
        lst = self._lista()
        g = self._trova(lst, oid)
        for p in g['passi']:
            if p['id'] == pid:
                p['fatto'] = bool(fatto)
                p['fatto_il'] = _oggi(self.adesso).isoformat() if fatto else None
                self._storia(g, ('Fatto: ' if fatto else 'Riaperto: ') + p['titolo'])
                self._salva(lst)
                return g
        raise ErroreObiettivi('Passo non trovato.')

    def togli_passo(self, oid, pid):
        lst = self._lista()
        g = self._trova(lst, oid)
        n = len(g['passi'])
        g['passi'] = [p for p in g['passi'] if p['id'] != pid]
        if len(g['passi']) == n:
            raise ErroreObiettivi('Passo non trovato.')
        self._storia(g, 'Passo tolto')
        self._salva(lst)
        return g

    def nota(self, oid, testo):
        testo = _t(testo, 400)
        if not testo:
            raise ErroreObiettivi('La nota è vuota.')
        lst = self._lista()
        g = self._trova(lst, oid)
        g['note'].append({'t': self._ora(), 'testo': testo})
        g['note'] = g['note'][-MAX_NOTE:]
        self._salva(lst)
        return g

    def spesa(self, oid, importo, nota=''):
        x = _importo(importo)
        if not x:
            raise ErroreObiettivi('Importo non valido.')
        lst = self._lista()
        g = self._trova(lst, oid)
        g['spese'].append({'t': self._ora(), 'importo': x, 'nota': _t(nota, 80)})
        g['spese'] = g['spese'][-MAX_SPESE:]
        self._storia(g, 'Spesa segnata: %.2f €' % x)
        self._salva(lst)
        return g

    def collega(self, oid, tipo, rif, etichetta=''):
        if tipo not in TIPI_LINK:
            raise ErroreObiettivi('Tipo di collegamento non valido.')
        rif = _t(rif, 80)
        if not rif:
            raise ErroreObiettivi('Manca il riferimento.')
        lst = self._lista()
        g = self._trova(lst, oid)
        if any(l['tipo'] == tipo and l['rif'] == rif for l in g['collegamenti']):
            return g
        if len(g['collegamenti']) >= MAX_LINK:
            raise ErroreObiettivi('Troppi collegamenti.')
        g['collegamenti'].append({'tipo': tipo, 'rif': rif, 'etichetta': _t(etichetta, 80)})
        self._storia(g, 'Collegato: %s' % (_t(etichetta, 60) or tipo))
        self._salva(lst)
        return g

    def scollega(self, oid, tipo, rif):
        lst = self._lista()
        g = self._trova(lst, oid)
        g['collegamenti'] = [l for l in g['collegamenti'] if not (l['tipo'] == tipo and l['rif'] == rif)]
        self._salva(lst)
        return g

    def chiudi(self, oid, riapri=False):
        lst = self._lista()
        g = self._trova(lst, oid)
        g['stato'] = 'attivo' if riapri else 'chiuso'
        self._storia(g, 'Riaperto' if riapri else 'Chiuso')
        self._salva(lst)
        return g

    def elimina(self, oid):
        lst = self._lista()
        self._trova(lst, oid)
        self._salva([g for g in lst if g['id'] != oid])

    def segna_nudge(self, oid, chiave):
        lst = self._lista()
        g = self._trova(lst, oid)
        g.setdefault('ultimo_nudge', {})[chiave] = _oggi(self.adesso).isoformat()
        g['ultimo_nudge'] = dict(list(g['ultimo_nudge'].items())[-20:])
        self._salva(lst)


# ----------------------------------------------------------------------------- calcolo (mai il modello)
def calcola(g, oggi, speso_soldi=None):
    """Indicatori di un obiettivo, tutti da dati: passi, date, spese. `speso_soldi` e' la spesa letta da Soldi (o None)."""
    oggi = _oggi(oggi)
    passi = g.get('passi') or []
    tot, fatti = len(passi), sum(1 for p in passi if p.get('fatto'))
    pct_passi = round(100 * fatti / tot) if tot else None
    scad = date.fromisoformat(g['scadenza']) if g.get('scadenza') else None
    ini = date.fromisoformat(g['inizio']) if g.get('inizio') else None
    giorni = (scad - oggi).days if scad else None
    pct_tempo = None
    if scad and ini and scad > ini:
        pct_tempo = max(0, min(100, round(100 * (oggi - ini).days / (scad - ini).days)))
    in_ritardo = [p for p in passi if not p.get('fatto') and p.get('scadenza') and date.fromisoformat(p['scadenza']) < oggi]
    manuale = round(sum(s.get('importo', 0) for s in g.get('spese') or []), 2)
    spesa = round(manuale + (speso_soldi or 0), 2) if (speso_soldi is not None or manuale) else None
    budget = g.get('budget')
    pct_budget = round(100 * spesa / budget) if (budget and spesa is not None) else None
    chiuso = g.get('stato') == 'chiuso'
    fatto_tutto = tot > 0 and fatti == tot
    if chiuso or fatto_tutto:
        rischio, motivi = 'ok', []
    else:
        motivi = []
        livello = 0
        if scad and giorni < 0:
            livello, motivi = 3, ['scadenza superata di %d giorni' % -giorni]
        if in_ritardo:
            livello = max(livello, 2 if len(in_ritardo) == 1 else 3)
            motivi.append('%d passi in ritardo' % len(in_ritardo) if len(in_ritardo) > 1 else '1 passo in ritardo')
        if pct_tempo is not None and pct_passi is not None:
            gap = pct_tempo - pct_passi
            if gap > 30:
                livello = max(livello, 2); motivi.append('sei indietro rispetto al tempo')
            elif gap > 15:
                livello = max(livello, 1); motivi.append('un po\' indietro rispetto al tempo')
        if pct_budget is not None:
            if pct_budget > 100:
                livello = max(livello, 3); motivi.append('budget superato')
            elif pct_budget >= 85:
                livello = max(livello, 1); motivi.append('budget quasi finito')
        rischio = ('ok', 'attenzione', 'a_rischio', 'in_ritardo')[livello]
        if rischio == 'ok' and not tot and not scad:
            rischio = 'nd'
    mensile = None
    if budget and scad and giorni is not None and giorni > 0 and spesa is not None and spesa < budget:
        mesi = max(1.0, giorni / 30.0)
        mensile = round((budget - spesa) / mesi, 2)
    return {'passi_tot': tot, 'passi_fatti': fatti, 'pct_passi': pct_passi, 'giorni': giorni, 'pct_tempo': pct_tempo,
            'passi_in_ritardo': len(in_ritardo), 'spesa': spesa, 'spesa_soldi': speso_soldi, 'spesa_manuale': manuale, 'budget': budget,
            'pct_budget': pct_budget, 'rischio': rischio, 'motivi': motivi, 'proposta_mensile': mensile,
            'prossima_azione': prossima_azione(g, oggi)}


def prossima_azione(g, oggi):
    """Sempre esplicita: il primo passo non fatto (prima i scaduti, poi per data), altrimenti la nota dell'utente, altrimenti cosa fare per partire."""
    oggi = _oggi(oggi)
    if g.get('stato') == 'chiuso':
        return {'testo': 'Obiettivo chiuso.', 'passo': None, 'tipo': 'chiuso'}
    aperti = [p for p in g.get('passi') or [] if not p.get('fatto')]
    if aperti:
        aperti.sort(key=lambda p: (p.get('scadenza') or '9999-12-31', p['id']))
        p = aperti[0]
        scaduto = bool(p.get('scadenza')) and date.fromisoformat(p['scadenza']) < oggi
        return {'testo': p['titolo'], 'passo': p['id'], 'scadenza': p.get('scadenza'), 'tipo': 'scaduto' if scaduto else 'passo'}
    if g.get('prossima_manuale'):
        return {'testo': g['prossima_manuale'], 'passo': None, 'tipo': 'manuale'}
    if g.get('passi'):
        return {'testo': 'Tutti i passi sono fatti: chiudi l\'obiettivo o aggiungi un passo.', 'passo': None, 'tipo': 'completo'}
    return {'testo': 'Aggiungi il primo passo (anche piccolo) o scegli un modello.', 'passo': None, 'tipo': 'vuoto'}


def scheda(g, oggi, speso_soldi=None):
    c = calcola(g, oggi, speso_soldi)
    return dict(g, calcolo=c)


def riassunto(g, oggi, speso_soldi=None):
    """Riga per elenchi (Oggi, Piano azioni): solo campi calcolati."""
    c = calcola(g, oggi, speso_soldi)
    return {'id': g['id'], 'titolo': g['titolo'], 'categoria': g.get('categoria'), 'stato': g.get('stato'), 'scadenza': g.get('scadenza'),
            'giorni': c['giorni'], 'pct_passi': c['pct_passi'], 'pct_budget': c['pct_budget'], 'rischio': c['rischio'],
            'prossima_azione': c['prossima_azione']['testo'], 'passo': c['prossima_azione'].get('passo')}


_ORDINE_RISCHIO = {'in_ritardo': 0, 'a_rischio': 1, 'attenzione': 2, 'ok': 3, 'nd': 4}


def ordina(righe):
    return sorted(righe, key=lambda r: (_ORDINE_RISCHIO.get(r['rischio'], 9), r['giorni'] if r['giorni'] is not None else 10 ** 6, r['titolo']))


# ----------------------------------------------------------------------------- promemoria graduali
# soglie in giorni alla scadenza dell'obiettivo: da leggero a deciso. Un solo avviso per obiettivo al giorno, tetto giornaliero totale.
SOGLIE_OBIETTIVO = (30, 14, 7, 3, 1, 0)
SOGLIE_PASSO = (3, 1, 0)


def nudge_dovuti(goal, calcolo, oggi, cfg, gia_oggi=0, silenzio=False):
    """Lista (0 o 1 voce) di avvisi dovuti per questo obiettivo. Rispetta: silenzio, tetto giornaliero, un avviso per soglia, pausa/chiuso.
    Ogni soglia scatta una volta; un passo scaduto richiama ogni 3 giorni, al massimo 4 volte. Il tono sale con l'urgenza."""
    oggi = _oggi(oggi)
    if silenzio or not cfg.get('nudge_attivi', True) or gia_oggi >= cfg.get('nudge_giorno', TETTO_NUDGE_GIORNO):
        return []
    if goal.get('stato') != 'attivo':
        return []
    ult = goal.get('ultimo_nudge') or {}
    if oggi.isoformat() in ult.values():
        return []
    pa = calcolo['prossima_azione']
    cand = []
    for p in goal.get('passi') or []:
        if p.get('fatto') or not p.get('scadenza'):
            continue
        d = (date.fromisoformat(p['scadenza']) - oggi).days
        if d < 0:
            n = (-d) // 3
            if (-d) % 3 == 0 and n <= 4:
                cand.append((0, 'passo:%s:r%d' % (p['id'], n), 'alto', 'Passo in ritardo: «%s» (da %d giorni). %s' % (p['titolo'], -d, 'Lo sposto o lo faccio?')))
        elif d in SOGLIE_PASSO:
            cand.append((1 if d == 0 else 2, 'passo:%s:s%d' % (p['id'], d), 'medio' if d else 'alto',
                         'Passo %s: «%s».' % ('di oggi' if d == 0 else 'tra %d %s' % (d, 'giorno' if d == 1 else 'giorni'), p['titolo'])))
    giorni = calcolo.get('giorni')
    if giorni is not None and giorni in SOGLIE_OBIETTIVO and giorni >= 0:
        tono = 'basso' if giorni >= 14 else 'medio' if giorni >= 3 else 'alto'
        cand.append((3, 'scad:s%d' % giorni, tono, 'Mancano %d giorni (%s). Prossima mossa: %s' % (giorni, '%d%% dei passi fatti' % calcolo['pct_passi'] if calcolo.get('pct_passi') is not None else 'nessun passo ancora', pa['testo'])))
    if calcolo.get('rischio') in ('a_rischio', 'in_ritardo'):
        sett = oggi.isocalendar()[:2]
        cand.append((4, 'rischio:%d-%d' % sett, 'medio', 'Rischio di ritardo: %s. Prossima mossa: %s' % ('; '.join(calcolo['motivi'][:2]) or 'controlla i passi', pa['testo'])))
    cand = [c for c in cand if c[1] not in ult]
    if not cand:
        return []
    cand.sort(key=lambda c: c[0])
    _, chiave, tono, testo = cand[0]
    return [{'chiave': chiave, 'tono': tono, 'titolo': goal['titolo'], 'testo': testo[:220]}]


# ----------------------------------------------------------------------------- rapporto esportabile (Libreria)
def rapporto_md(g, oggi, speso_soldi=None):
    c = calcola(g, oggi, speso_soldi)
    r = ['# Obiettivo: %s' % g['titolo'], '']
    if g.get('scopo'):
        r += [g['scopo'], '']
    r += ['- Stato: %s' % g.get('stato'), '- Scadenza: %s' % (g.get('scadenza') or 'non fissata')]
    if c['giorni'] is not None:
        r.append('- Giorni alla scadenza: %d' % c['giorni'])
    r.append('- Passi: %d/%d%s' % (c['passi_fatti'], c['passi_tot'], ' (%d%%)' % c['pct_passi'] if c['pct_passi'] is not None else ''))
    if g.get('budget'):
        r.append('- Budget: %.2f € · speso %.2f €%s' % (g['budget'], c['spesa'] or 0, ' (%d%%)' % c['pct_budget'] if c['pct_budget'] is not None else ''))
    r += ['- Rischio di ritardo: %s%s' % (c['rischio'].replace('_', ' '), ' (' + '; '.join(c['motivi']) + ')' if c['motivi'] else ''),
          '- Prossima azione: %s' % c['prossima_azione']['testo'], '', '## Passi']
    for p in g.get('passi') or []:
        r.append('- [%s] %s%s' % ('x' if p.get('fatto') else ' ', p['titolo'], ' (entro %s)' % p['scadenza'] if p.get('scadenza') else ''))
    if g.get('collegamenti'):
        r += ['', '## Collegamenti'] + ['- %s: %s' % (l['tipo'], l.get('etichetta') or l['rif']) for l in g['collegamenti']]
    if g.get('note'):
        r += ['', '## Note'] + ['- %s: %s' % (n['t'][:10], n['testo']) for n in g['note'][-10:]]
    if g.get('storia'):
        r += ['', '## Storia'] + ['- %s %s' % (s['t'][:10], s['evento']) for s in g['storia'][-15:]]
    r += ['', '_Calcolato da Lio il %s con i dati dell\'obiettivo; nessuna stima del modello._' % _oggi(oggi).isoformat()]
    return '\n'.join(r)

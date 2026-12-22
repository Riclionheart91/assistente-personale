"""Stato a livelli e narrazione dei passi per i lavori dell'Assistente (logica PURA: niente rete, niente AppDaemon, niente I/O).

Tre livelli per lo stesso lavoro, pensati per chi vuole poco e per chi vuole tutto:
  1. emoji + 2-4 parole            «🛒 Cerco le offerte»
  2. frase breve con il progresso  «Controllo 4 prodotti su 12 · totale parziale 62,40 €»
  3. dettaglio: i passi fatti / in corso (log leggibile e sicuro)
Il log e' sempre mascherato: niente dati sensibili, URL ridotti al dominio, mai testo di pagine.
Speculare a homeassistant/www/assistente/lio_extra_stato_core.js (stessi stati, stesse frasi)."""
import re
import time

STATI = ('coda', 'lavoro', 'attesa', 'pausa', 'finito', 'errore')
DA_STATO_LAVORO = {'in_coda': 'coda', 'in_corso': 'lavoro', 'serve_te': 'attesa', 'in_pausa': 'pausa', 'finito': 'finito',
                   'errore': 'errore', 'annullato': 'finito'}
EMOJI = {'ricerca': '🔎', 'analisi': '📊', 'compito': '🧩', 'acquisto': '🛒', 'naviga': '🌐', 'spesa': '🛒'}
ETICHETTE = {'coda': 'In coda', 'lavoro': 'Ci sto lavorando', 'attesa': 'Aspetto te', 'pausa': 'In pausa', 'finito': 'Fatto', 'errore': 'Qualcosa non va'}
MAX_FRASE = 80
MAX_PAROLE_L1 = 4
MAX_LOG = 30
INTERVALLO = 2.0      # secondi: al massimo un aggiornamento narrato ogni 2 s

_URL = re.compile(r'(?:https?://|www\.)([^\s/?#]+)[^\s]*', re.I)
_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_IBAN = re.compile(r'\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b')
_NUM_LUNGO = re.compile(r'(?<![\w,.])\d(?:[\s-]?\d){8,}(?![\w])')
_CODICE = re.compile(r'\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}\b')
_SEGRETO = re.compile(r'\b(?:password|passwd|pwd|token|secret|chiave|otp|pin|cvv|codice)\s*[:=]\s*\S+', re.I)


def maschera(testo, limite=120):
    """Toglie dal testo tutto cio' che non deve finire in un log leggibile: URL (resta il dominio), e-mail, IBAN, numeri lunghi, codici, segreti."""
    t = ' '.join(str(testo or '').split())
    t = _SEGRETO.sub('[riservato]', t)
    t = _URL.sub(lambda m: m.group(1).lower().split('@')[-1].split(':')[0] + '/…', t)
    t = _EMAIL.sub('[e-mail]', t)
    t = _IBAN.sub('[conto]', t)
    t = _NUM_LUNGO.sub('[numero]', t)
    t = _CODICE.sub('[codice]', t)
    return _taglia(t, limite)


def _taglia(t, n):
    t = str(t or '').strip()
    if len(t) <= n:
        return t
    t = t[:n - 1].rsplit(' ', 1)[0] if ' ' in t[:n - 1] else t[:n - 1]
    return t.rstrip(' ,;:.-·') + '…'


def stato_di(job):
    """Stato normalizzato (uno di STATI) di un lavoro; None se non e' un lavoro."""
    if not isinstance(job, dict):
        return None
    return DA_STATO_LAVORO.get(str(job.get('stato') or '')) or (job.get('stato') if job.get('stato') in STATI else None)


def _eur(x):
    try:
        return ('%.2f' % float(x)).replace('.', ',') + ' €'
    except (TypeError, ValueError):
        return ''


# ------------------------------------------------------------------------------------------------ NARRAZIONE

_INIZIO = {'ricerca': 'Mi metto a cercare: %s', 'analisi': 'Comincio ad analizzare: %s', 'compito': 'Parto con: %s',
           'acquisto': 'Confronto i prezzi: %s', 'naviga': 'Apro la pagina e la leggo', 'spesa': 'Preparo la spesa'}


def narra(job, evento, **dati):
    """Frase breve (max 80 caratteri), calda e in italiano, per un evento del lavoro:
    inizio | avanzamento (dati: passo, pct) | scelta | pausa | fine | errore (dati: motivo). Mai testo grezzo di pagine: tutto passa da maschera()."""
    job = job if isinstance(job, dict) else {}
    tipo = str(job.get('tipo') or '')
    titolo = maschera(job.get('titolo'), 50)
    if evento == 'inizio':
        f = _INIZIO.get(tipo, 'Ci sto lavorando: %s')
        return _taglia(f % titolo if '%s' in f else f, MAX_FRASE)
    if evento == 'avanzamento':
        passo = maschera(dati.get('passo') or job.get('passo_corrente'), 60)
        pct = dati.get('pct', job.get('progresso'))
        if not passo:
            return _taglia('Vado avanti%s' % (' · %d%%' % pct if isinstance(pct, int) and 0 < pct < 100 else ''), MAX_FRASE)
        return _taglia(passo + (' · %d%%' % pct if isinstance(pct, int) and 0 < pct < 100 else ''), MAX_FRASE)
    if evento == 'scelta':
        return _taglia(maschera(dati.get('testo'), 60) or 'Mi serve una tua scelta per continuare', MAX_FRASE)
    if evento == 'pausa':
        return 'Sono in pausa: riprendo quando vuoi'
    if evento == 'fine':
        return _taglia('Fatto: %s' % titolo if titolo else 'Ho finito', MAX_FRASE)
    if evento == 'errore':
        m = maschera(dati.get('motivo') or job.get('errore'), 55)
        return _taglia('Non ci sono riuscito: %s' % m if m else 'Non ci sono riuscito, riprova', MAX_FRASE)
    return ''


class Narratore:
    """Registra i passi di UN lavoro senza spam: al massimo una voce ogni `intervallo` secondi, i passi rapidi si accorpano
    (resta l'ultimo). `passo()` ritorna i campi da salvare nel lavoro ({} se non c'e' nulla da scrivere adesso)."""

    def __init__(self, orologio=time.monotonic, intervallo=INTERVALLO):
        self._clock, self.intervallo = orologio, intervallo
        self._ultimo_t = None
        self._ultimo = ''
        self._in_attesa = None
        self.log = []

    def passo(self, pct, passo):
        t = maschera(passo, 70)
        if not t or t == self._ultimo:
            return {}
        ora = self._clock()
        if self._ultimo_t is not None and ora - self._ultimo_t < self.intervallo:
            self._in_attesa = (t, pct)     # accorpa: vale solo l'ultimo
            return {}
        return self._scrivi(t, pct, ora)

    def _scrivi(self, t, pct, ora):
        self._in_attesa = None
        self._ultimo, self._ultimo_t = t, ora
        self.log.append({'t': t, 'p': int(pct) if isinstance(pct, (int, float)) else 0})
        self.log = self.log[-MAX_LOG:]
        return {'narrazione': list(self.log)}

    def chiudi(self):
        """Scrive l'eventuale passo accorpato rimasto in sospeso (da chiamare a fine lavoro)."""
        if not self._in_attesa:
            return {}
        t, pct = self._in_attesa
        return self._scrivi(t, pct, self._clock())


# ------------------------------------------------------------------------------------------------ LIVELLI

def azioni(job, stato=None):
    """Azioni offerte all'interfaccia (id stabili: apri, pausa, riprendi, annulla)."""
    st = stato or stato_di(job)
    pausabile = (job or {}).get('tipo') == 'compito'
    if st == 'attesa':
        return [{'id': 'apri', 'testo': 'Apri e scegli'}, {'id': 'annulla', 'testo': 'Annulla'}]
    if st in ('coda', 'lavoro'):
        return ([{'id': 'pausa', 'testo': 'Pausa'}] if pausabile else []) + [{'id': 'annulla', 'testo': 'Annulla'}]
    if st == 'pausa':
        return [{'id': 'riprendi', 'testo': 'Riprendi'}, {'id': 'annulla', 'testo': 'Annulla'}]
    return []


def livelli(job):
    """I tre livelli di un lavoro: {stato, l1, l2, l3: [{t, s}], azioni, progresso}. None se non e' un lavoro.
    Campi facoltativi del lavoro: narrazione [{t,p}], frase_progresso (livello 2 dato dal motore), passi_fatti [str]."""
    st = stato_di(job)
    if not st:
        return None
    tipo = str(job.get('tipo') or '')
    ic = EMOJI.get(tipo, '✨')
    passo = maschera(job.get('passo_corrente'), 60)
    pct = job.get('progresso') if isinstance(job.get('progresso'), (int, float)) else 0
    # livello 1
    if st == 'lavoro' and passo:
        l1 = ' '.join(passo.split()[:MAX_PAROLE_L1])
    elif st == 'finito' and job.get('stato') == 'annullato':
        l1 = 'Fermato'
    else:
        l1 = ETICHETTE[st]
    l1 = ic + ' ' + l1.rstrip('.…')
    # livello 2
    log = [x for x in (job.get('narrazione') or []) if isinstance(x, dict) and x.get('t')]
    if st == 'lavoro':
        l2 = maschera(job.get('frase_progresso'), MAX_FRASE) or narra(job, 'avanzamento', passo=passo, pct=int(pct))
    elif st == 'attesa':
        l2 = maschera(job.get('frase_progresso'), MAX_FRASE) or narra(job, 'scelta')
    elif st == 'coda':
        l2 = _taglia('In coda: %s' % maschera(job.get('titolo'), 50), MAX_FRASE) if job.get('titolo') else 'In coda: parto a breve'
    elif st == 'pausa':
        l2 = narra(job, 'pausa')
    elif st == 'errore':
        l2 = narra(job, 'errore')
    else:
        l2 = 'Lavoro fermato da te' if job.get('stato') == 'annullato' else (maschera(job.get('frase_progresso'), MAX_FRASE) or narra(job, 'fine'))
    # livello 3
    voci = [str(x) for x in (job.get('passi_fatti') or [])]
    l3 = [{'t': maschera(x, 70), 's': 'fatto'} for x in voci]
    l3 += [{'t': maschera(x['t'], 70), 's': 'fatto'} for x in log]
    if st == 'lavoro' and passo and not (l3 and l3[-1]['t'] == passo):
        l3.append({'t': passo, 's': 'corso'})
    elif l3 and st == 'lavoro':
        l3[-1]['s'] = 'corso'
    if st == 'attesa':
        l3.append({'t': 'Aspetto una tua scelta o conferma', 's': 'attesa'})
    elif st == 'pausa':
        l3.append({'t': 'In pausa', 's': 'attesa'})
    elif st == 'coda':
        l3.append({'t': 'In coda: parto a breve', 's': 'attesa'})
    elif st == 'errore':
        l3.append({'t': maschera(job.get('errore'), 70) or 'Non e\' riuscito', 's': 'errore'})
    elif st == 'finito':
        l3.append({'t': 'Fermato' if job.get('stato') == 'annullato' else 'Finito', 's': 'fatto'})
    return {'stato': st, 'l1': l1, 'l2': l2, 'l3': l3[-12:], 'azioni': azioni(job, st), 'progresso': int(max(0, min(100, pct)))}


def da_spesa(vista):
    """La sessione della spesa assistita (vista() di motore_spesa) come lavoro: stessi livelli degli altri lavori.
    None se non c'e' nessuna sessione attiva. Non c'e' mai un passo che paga: a fine lavoro «lo paghi tu»."""
    if not isinstance(vista, dict) or not vista.get('stato'):
        return None
    voci = [v for v in (vista.get('voci') or []) if isinstance(v, dict)]
    tot = len(voci)
    fatte = len([v for v in voci if v.get('stato') not in ('da_cercare',)])
    car = vista.get('carrello') or {}
    parz = _eur(car.get('totale')) if car.get('pezzi') else ''
    stato = {'lista': 'serve_te', 'lavoro': 'in_corso', 'scelta': 'serve_te', 'riepilogo': 'finito'}.get(vista['stato'], 'in_corso')
    if vista.get('errore'):
        stato = 'errore'
    riga = str(vista.get('riga_stato') or '')
    fase = riga.split(' · ')[0]
    if stato == 'in_corso' and tot:
        frase = 'Controllo %d %s su %d' % (fatte, 'prodotto' if fatte == 1 else 'prodotti', tot) + (' · totale parziale %s' % parz if parz else '')
    elif stato == 'serve_te':
        frase = ('Scegli tra le opzioni: %d prodotti' % tot if vista['stato'] == 'scelta' and tot else 'Controlla la lista e conferma') + (' · parziale %s' % parz if parz else '')
    elif stato == 'finito':
        frase = 'Carrello pronto' + (' · totale %s' % parz if parz else '') + ': lo paghi tu'
    else:
        frase = ''
    fn, ft = int(vista.get('fase_n') or 0), int(vista.get('fasi_tot') or 0)
    return {'id': 'spesa', 'tipo': 'spesa', 'titolo': 'Spesa assistita', 'stato': stato, 'passo_corrente': fase if stato == 'in_corso' else '',
            'progresso': int(100 * fn / ft) if ft and stato == 'in_corso' else (100 if stato == 'finito' else 0),
            'frase_progresso': frase, 'errore': vista.get('errore') or '', 'passi_fatti': _fasi_fatte(vista)}


_FASI = ('Leggo l\'inventario', 'Cerco le offerte', 'Confronto i prezzi', 'Aggiungo al carrello', 'Verifico il carrello')


def _fasi_fatte(vista):
    n = int(vista.get('fase_n') or 0)
    return list(_FASI[:max(0, n - 1)]) if vista.get('stato') == 'lavoro' else (list(_FASI) if vista.get('stato') == 'riepilogo' else [])

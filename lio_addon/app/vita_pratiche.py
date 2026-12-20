"""Ciclo di vita delle pratiche: prove di completamento, pratiche ferme, "prossima azione". Logica PURA (niente database,
niente AppDaemon): chi la usa passa i dati e decide cosa fare.

Perche' esiste: una pratica resta aperta se nessuno la chiude. Qui si riconoscono i casi in cui la chiusura e' ovvia
(la bolletta e' stata segnata pagata, e' arrivata la ricevuta di pagamento, hai risposto, e' passata una scadenza senza
importo) e quelli in cui una pratica e' ferma da troppo (si propone di archiviarla).

Livelli di fiducia di una prova:
  alta   = lo hai deciso tu (bolletta segnata pagata o ignorata): si chiude e si avvisa, si puo' riaprire;
  media  = la prova e' indiretta (ricevuta, movimento in Wallet, risposta inviata, scadenza passata): si propone «chiudo?»
           con un tocco, non si chiude da sole.
Mai soldi, invii o cancellazioni: qui si parla solo dello stato di una pratica."""
import re
from datetime import date, datetime, timedelta

SOGLIE = {
    'zombie_giorni': 30,          # da_fare senza alcuna attivita' da tanti giorni: si propone di archiviarla
    'attesa_giorni': 21,          # in_attesa di una risposta che non arriva da tanti giorni
    'scaduta_giorni': 14,         # scadenza passata (senza importo) da tanti giorni: probabilmente non attuale
    'tolleranza_importo': 0.02,   # euro
}

_RE_RICEVUTA = re.compile(
    r'ricevuta (del tuo |di |del )?pagamento|hai (inviato|effettuato) un pagamento|pagamento (riuscito|completato|ricevuto|effettuato)'
    r'|conferma (del )?(pagamento|acquisto|ordine)|receipt for your payment|your payment (to|was)|payment (receipt|confirmation)'
    r'|ricevuta (di )?(acquisto|transazione|ordine|donazione)'
    # pagamenti IN USCITA gia' eseguiti (PayPal, Satispay, banca, carte...): non c'e' niente da fare
    r'|pagamento (inviato|eseguito|confermato|disposto|andato a buon fine)'
    r'|hai (inviato|pagato|effettuato|disposto) (un |il |un\' )?(pagamento|bonifico|denaro|\d)'
    r'|bonifico (eseguito|disposto|effettuato|inviato)|transazione (completata|riuscita|effettuata|approvata)'
    r'|(payment|transfer|money) (sent|completed|successful|was sent)|you (sent|paid) |your (order|purchase) (receipt|confirmation)', re.I)
_RE_NESSUNA_AZIONE = re.compile(r'^\s*(nessuna azione|non (e\' )?richiesta|nulla da fare|prendere nota|solo informativ|email informativ)', re.I)


def _d(v):
    try:
        return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def _dt(v):
    try:
        return datetime.fromisoformat(str(v).replace('Z', '+00:00')).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _euro(v):
    return ('%.2f' % float(v)).replace('.', ',') + ' €'


def e_ricevuta_pagamento(oggetto, mittente=''):
    """Vero se la mail e' la RICEVUTA di un pagamento gia' fatto (non una richiesta di pagare)."""
    t = ' '.join(str(oggetto or '').split())
    if not t or re.search(r'da pagare|in scadenza|scadut|sollecit|promemoria|richiesta di pagamento|fattura disponibile', t, re.I):
        return False
    return bool(_RE_RICEVUTA.search(t))


def e_senza_azione(azione, richiede_risposta=False, scadenza=None):
    """Vero se l'analisi stessa dice che non c'e' niente da fare (mail informativa): non merita una pratica aperta."""
    if richiede_risposta or scadenza:
        return False
    return bool(_RE_NESSUNA_AZIONE.search(str(azione or '')))


def ultima_attivita(p, tracce, oggi=None):
    """Data (date) dell'ultima cosa successa alla pratica. `tracce`: lista di date/iso (azioni tue, bozze, promemoria
    scelti, risposte). Parte dalla creazione."""
    cand = [_d(p.get('creata'))] + [_d(t) for t in (tracce or [])]
    cand = [c for c in cand if c]
    return max(cand) if cand else (oggi or date.today())


def giorni_fermi(p, tracce, oggi):
    return max(0, (oggi - ultima_attivita(p, tracce, oggi)).days)


def escalation(giorni, scaduta=False):
    """0 niente, 1 nota nella scheda (3 gg), 2 proposta/notifica (7 gg o scaduta), 3 anche nel riepilogo (14 gg)."""
    if giorni >= 14:
        return 3
    if giorni >= 7 or scaduta:
        return 2
    return 1 if giorni >= 3 else 0


def prossima_azione(p, oggi, ha_bozza=False, attesa=None, giorni=0):
    """Una frase esplicita su cosa fare adesso. Sempre valorizzata."""
    sc = _d(p.get('scadenza'))
    imp = p.get('importo')
    cifra = (' di ' + _euro(imp)) if imp else ''
    nome = (attesa or {}).get('nome') or ''
    if p.get('stato') == 'in_attesa':
        quando = ''
        try:
            quando = ' (da %d giorni)' % giorni if giorni else ''
        except TypeError:
            pass
        return 'Aspetta la risposta%s%s. Se non arriva, mando un sollecito.' % ((' di ' + nome) if nome else '', quando)
    if ha_bozza:
        return 'Rivedi la bozza di risposta e inviala (o scartala).'
    if sc is not None:
        g = (sc - oggi).days
        verbo = 'Paga' if (imp or re.search(r'bolletta|fattura|pagament', str(p.get('titolo') or ''), re.I)) else 'Fai'
        if g < 0:
            return '%s la pratica%s: e\' scaduta da %d giorni. Se e\' gia\' fatta, chiudila.' % (verbo, cifra, -g)
        if g == 0:
            return '%s oggi%s.' % (verbo, cifra)
        if g == 1:
            return '%s entro domani%s.' % (verbo, cifra)
        return '%s entro il %s%s.' % (verbo, sc.strftime('%d/%m'), cifra)
    if p.get('richiede_risposta'):
        return 'Rispondi (chiedimi una bozza) oppure segnala che non serve.'
    az = str(p.get('azione') or '').strip()
    if giorni >= 7:
        return 'Ferma da %d giorni: la chiudo o la rimando?' % giorni
    return (az[0].upper() + az[1:] if az else 'Decidi: serve ancora? Chiudila o rimandala.')[:140]


def prova_completamento(p, oggi, bolletta=None, movimenti=None, risposta_inviata=False, ricevuta=None,
                        proprio_ricevuta=False, tol=None, scaduta_giorni=None):
    """Prova che la pratica e' gia' stata fatta. Ritorna {'livello','codice','motivo'} oppure None.
    bolletta: riga bollette collegata (stato 'pagata'/'ignorata' = prova ALTA, l'hai deciso tu);
    movimenti: [{'data','importo'}] uscite di Wallet (non ancora usate da altre pratiche);
    ricevuta: {'importo','oggetto'} di una ricevuta di pagamento arrivata dopo la creazione della pratica;
    proprio_ricevuta: la mail della pratica e' essa stessa una ricevuta di pagamento (niente da fare);
    risposta_inviata: hai gia' scritto al mittente dopo la creazione."""
    tol = SOGLIE['tolleranza_importo'] if tol is None else tol
    scaduta_giorni = SOGLIE['scaduta_giorni'] if scaduta_giorni is None else scaduta_giorni
    if bolletta:
        st = str(bolletta.get('stato') or '')
        if st == 'pagata':
            return {'livello': 'alta', 'codice': 'bolletta_pagata', 'motivo': 'Hai segnato la bolletta come pagata.'}
        if st == 'ignorata':
            return {'livello': 'alta', 'codice': 'bolletta_ignorata', 'motivo': 'Hai segnato la bolletta come da ignorare.'}
    imp = p.get('importo')
    sc = _d(p.get('scadenza'))
    creata = _d(p.get('creata')) or oggi
    if proprio_ricevuta and (not sc or sc <= creata + timedelta(days=1)):
        # la mail stessa e' la ricevuta di un pagamento gia' fatto (anche se l'analisi le aveva dato la data di oggi come scadenza):
        # non c'e' niente da fare. Prova ALTA: si chiude e te lo dico; si puo' riaprire.
        return {'livello': 'alta', 'codice': 'solo_ricevuta',
                'motivo': 'E\' solo la ricevuta di un pagamento gia\' fatto: non c\'e\' niente da fare.'}
    if imp and ricevuta and ricevuta.get('importo') is not None and abs(float(ricevuta['importo']) - float(imp)) <= tol:
        return {'livello': 'media', 'codice': 'ricevuta', 'motivo': 'E\' arrivata la ricevuta di un pagamento di %s.' % _euro(imp)}
    if imp and movimenti:
        da = (sc - timedelta(days=20)) if sc else creata
        a = (sc + timedelta(days=30)) if sc else min(oggi, creata + timedelta(days=45))
        for m in movimenti:
            d = _d(m.get('data'))
            try:
                v = float(m.get('importo'))
            except (TypeError, ValueError):
                continue
            if d and da <= d <= a and abs(v - float(imp)) <= tol:
                return {'livello': 'media', 'codice': 'movimento', 'motivo': 'In Wallet c\'e\' un\'uscita di %s del %s.' % (_euro(v), d.strftime('%d/%m')),
                        'movimento': m}
    if risposta_inviata and p.get('richiede_risposta') and not sc and not imp:
        return {'livello': 'media', 'codice': 'risposta_inviata', 'motivo': 'Hai gia\' risposto al mittente.'}
    if sc and not imp and (oggi - sc).days >= scaduta_giorni:
        return {'livello': 'media', 'codice': 'scaduta', 'motivo': 'La data era il %s (%d giorni fa) e non c\'e\' un importo da pagare.' % (
            sc.strftime('%d/%m'), (oggi - sc).days)}
    return None


def e_ferma(p, giorni, oggi, soglie=None):
    """Vero se la pratica e' 'zombie': nessuna attivita' da troppo tempo e nessuna scadenza futura."""
    sc = _d(p.get('scadenza'))
    if sc is not None and sc >= oggi:
        return False
    s = soglie or SOGLIE
    soglia = s['attesa_giorni'] if p.get('stato') == 'in_attesa' else s['zombie_giorni']
    return giorni >= soglia


def scheda_ferma_testo(p, giorni):
    return 'Ferma da %d giorni. Se non serve piu\', la archivio.' % giorni


def urgenza(tipo, giorni_a_scadenza=None):
    """Punteggio per ordinare le schede di Oggi (piu' alto = prima)."""
    base = {'scadenza': 60, 'risposta': 55, 'casa': 50, 'prova': 45, 'ferma': 35, 'spese': 30, 'agenda': 25, 'promo': 10}.get(tipo, 20)
    if tipo == 'scadenza' and giorni_a_scadenza is not None:
        if giorni_a_scadenza < 0:
            return 100
        if giorni_a_scadenza == 0:
            return 95
        if giorni_a_scadenza <= 2:
            return 85
        if giorni_a_scadenza <= 7:
            return 70
    return base

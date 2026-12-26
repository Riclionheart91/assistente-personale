"""«Avvia lavoro» dalla chat (Fase 2, interruttore `lavori_chat`): riconoscere la richiesta e descriverla in una scheda.

Modulo PURO (niente rete, niente AppDaemon). Il lavoro vero lo fanno i motori che ci sono gia' (agente.py, osservatori.py);
il collegamento con la chat sta in api_chat_lavori.py.

Regole: parte da solo solo cio' che hai chiesto con parole esplicite; cio' che propone il modello diventa una scheda da approvare,
e il testo del lavoro e' sempre la TUA frase (mai quella scritta dal modello)."""
import re

TIPI = ('ricerca', 'analisi', 'compito', 'osservatore')
NOMI = {'ricerca': 'la ricerca', 'analisi': "l'analisi", 'compito': 'il compito', 'osservatore': "l'osservatore"}

ISTRUZIONE = ('\nAVVIA LAVORO (azione finale): {"azione":"avvia_lavoro","tipo":"ricerca|analisi|compito|osservatore"} quando la frase di '
              'chiede una cosa lunga: una ricerca o un confronto approfondito, un\'analisi di spese o entrate, un compito a piu\' passi, '
              'oppure di tenere d\'occhio una pagina o il web. Non usarla per domande a cui rispondi subito. Non parte da sola: '
              'viene mostrata una scheda da approvare.')
FUNZIONE = {'name': 'avvia_lavoro', 'description': 'proponi un lavoro lungo (azione finale): ricerca, analisi, compito o osservatore',
            'parameters': {'type': 'object', 'properties': {'tipo': {'type': 'string'}}}}

_PRIMA = r"^\W*(?:(?:lio|per favore|dai)\W+)?(?:(?:puoi|potresti|mi)\s+)?"
_RX = (
    ('ricerca', re.compile(_PRIMA + r"(?:fai|fammi|avvia|lancia|fare|farmi)\s+(?:una\s+)?ricerca(?:\s+approfondita)?\s+"
                           r"(?:su(?:l|llo|lla|i|gli|lle)?|sull'|per|di|riguardo(?:\s+a)?)\s*(.{3,300})$", re.I)),
    ('ricerca', re.compile(_PRIMA + r"ricerca\s+approfondita\s*(?::|su\b|per\b)\s*(.{3,300})$", re.I)),
    ('ricerca', re.compile(_PRIMA + r"(?:cercami|trovami|cerca|trova)\s+(?:il\s+|la\s+|lo\s+|i\s+|le\s+|gli\s+|l')?(miglior[ei]?\s+.{3,300})$", re.I)),
    ('analisi', re.compile(_PRIMA + r"((?:analizza(?:mi)?|(?:fai|fammi)\s+un[' ]?\s*analisi)\b.{0,200}?\b(?:spes|entrat|sold|uscit|moviment)\w*.{0,100})$", re.I)),
    ('compito', re.compile(_PRIMA + r"(?:(?:avvia|inizia|fai)\s+(?:un\s+)?)?compito\s*(?::|-)\s*(.{5,400})$", re.I)),
    ('compito', re.compile(_PRIMA + r"(?:avvia|inizia|fai)\s+un\s+compito\s+(?:per|di)\s+(.{5,400})$", re.I)),
    ('compito', re.compile(_PRIMA + r"occupati\s+(?:tu\s+)?di\s+(.{5,400})$", re.I)),
)
_RX_OSS = re.compile(_PRIMA + r"(?:tieni\s+d[' ]occhio|sorveglia|monitora|osserva)\s+(.{5,300})$", re.I)
_RX_URL = re.compile(r'https?://[^\s<>"«»]+', re.I)
_RX_QUANDO = re.compile(r"\b(?:quando|se)\s+(compare|appare|esce|c'è|c'e'|ci sono|torna|sparisce)\s+[«\"]?(.{2,60}?)[»\"]?"
                        r"(?:\s+(?:su|sul|nel|nella|in)\b|\s*[?.!]*$)", re.I)
_RX_SUL_WEB = re.compile(r"^(.{3,120}?)\s+(?:sul|nel)\s+web\b", re.I)


def args_osservatore(frase):
    """Argomenti per `osserva_crea` da una frase («tieni d'occhio https://... e avvisami quando compare X»), o None."""
    f = str(frase or '').strip()
    url = _RX_URL.search(f)
    url = url.group(0).rstrip('?!.,;:)') if url else ''
    q = _RX_QUANDO.search(f)
    parola = q.group(2).strip() if q else ''
    quando = 'sparisce' if q and q.group(1).lower() == 'sparisce' else 'compare'
    if url:
        sito = re.sub(r'^https?://(?:www\.)?', '', url, flags=re.I).split('/')[0]
        if parola:
            return {'tipo': 'parola', 'url': url, 'parola': parola, 'quando': quando, 'nome': ('%s su %s' % (parola, sito))[:80]}
        return {'tipo': 'pagina', 'url': url, 'nome': ('Pagina ' + sito)[:80]}
    m = _RX_OSS.match(f)
    w = _RX_SUL_WEB.match(m.group(1) if m else f)
    if w and parola:
        return {'tipo': 'ricerca', 'query': w.group(1).strip(), 'parola': parola, 'quando': quando, 'nome': w.group(1).strip()[:80]}
    return None


def riconosci(testo):
    """(tipo, testo del lavoro) se la frase chiede ESPLICITAMENTE un lavoro, altrimenti None. Nel dubbio None: decide la chat di sempre."""
    t = ' '.join(str(testo or '').split())
    for tipo, rx in _RX:
        m = rx.match(t)
        if m:
            return tipo, m.group(1).strip(' .!?')
    if _RX_OSS.match(t) and args_osservatore(t):
        return 'osservatore', t
    return None


def comando(tipo, testo, fonti):
    """(comando del registro, argomenti) per avviare il lavoro; (None, None) se dalla frase non si ricava."""
    if tipo == 'ricerca':
        return 'ricerca_avvia', {'domanda': testo, 'fonti': list(fonti)}
    if tipo == 'analisi':
        return 'analisi_avvia', {'domanda': testo, 'dataset': 'soldi'}
    if tipo == 'compito':
        return 'compito_avvia', {'obiettivo': testo}
    if tipo == 'osservatore':
        a = args_osservatore(testo)
        return ('osserva_crea', a) if a else (None, None)
    return None, None


def scheda(card, web_attivo, frase_oss=''):
    """Cosa fara', verso chi, con quale contenuto: quello che vedi prima di approvare."""
    tipo, testo = card['tipo'], card['testo']
    web = 'il web (esce solo la ricerca, anonimizzata, se il controllo di uscita lo consente)'
    if tipo == 'ricerca':
        cosa, verso = 'Avvio una ricerca approfondita', 'Le tue fonti e ' + web if web_attivo else 'Solo le tue fonti (ricerca web spenta)'
    elif tipo == 'analisi':
        cosa, verso = 'Analizzo i tuoi movimenti', 'I tuoi soldi: i conti li fa il codice; il modello interpreta solo la domanda, anonimizzata'
    elif tipo == 'compito':
        cosa, verso = 'Avvio un compito a passi', 'Le tue fonti' + (' e ' + web if web_attivo else '') + '; ogni azione verso l\'esterno ti viene proposta'
    else:
        a = args_osservatore(testo) or {}
        sito = re.sub(r'^https?://(?:www\.)?', '', a.get('url') or '', flags=re.I).split('/')[0]
        cosa, verso = frase_oss or 'Tengo d\'occhio e ti avviso', sito or 'Il web'
    return {'id': card['id'], 'tipo': 'lavoro', 'cosa': cosa, 'verso': verso, 'contenuto': testo, 'testo': testo}


# comandi alla casa: un lavoro legge posta, file e web, quindi le sue proposte per la casa NON si approvano dalla chat
_PREFISSI_CASA = ('casa_', 'lio_casa', 'regola_ha', 'regole_ha', 'automazioni_', 'voce_casa', 'notifiche_ha', 'notifica_ha', 'robot_')


def scheda_proposta(v, connessione):
    """Scheda di una proposta nata da un compito: gli argomenti mostrati sono esattamente quelli che si eseguirebbero."""
    az = v.get('azione') or {}
    cmd = str(az.get('comando') or '')
    args = {k: x for k, x in (az.get('args') or {}).items() if k not in ('conferma', 'conferma_controllore')}
    verso = next((str(args[k]) for k in ('to', 'dest', 'destinatario', 'a', 'email', 'chi', 'conto', 'entita', 'entity_id') if args.get(k)), '')
    casa = connessione == 'casa' or cmd.startswith(_PREFISSI_CASA)
    return {'id': v['id'], 'tipo': 'proposta', 'cosa': v.get('titolo') or cmd.replace('_', ' '), 'verso': verso or connessione or 'Dentro Lio',
            'contenuto': '\n'.join('%s: %s' % (k, x) for k, x in args.items()) or cmd.replace('_', ' '),
            'args': args, 'solo_no': casa,
            'nota': 'Comando alla casa nato da un lavoro che ha letto dati: non si approva dalla chat.' if casa else ''}


def messaggio_fine(job):
    """Il messaggio che arriva nella conversazione quando il lavoro si chiude."""
    titolo = job.get('titolo') or 'il lavoro'
    if job.get('stato') == 'finito':
        testo = str((job.get('risultato') or {}).get('testo') or '').strip()
        coda = '' if len(testo) <= 1700 else '…\nIl resto è nell\'Assistente.'
        return 'Ho finito: «%s».\n\n%s%s' % (titolo, testo[:1700], coda)
    if job.get('stato') == 'annullato':
        return 'Ho fermato «%s».' % titolo
    return 'Non sono riuscito con «%s»: %s' % (titolo, str(job.get('errore') or 'riprova')[:200])

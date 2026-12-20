"""Podcast del giorno / della settimana: copione deterministico dai dati di Lio (nessuna IA, nessuna rete).
Due versioni: `privato` (per l'ascolto nell'app, puo' avere importi e nomi) e `sicuro` (per gli altoparlanti di casa:
niente importi, IBAN, mail, link; frasi con dati sensibili sono sostituite da una frase generica)."""
import re

DURATE = {'breve': 150, 'normale': 450, 'lunga': 750}     # parole indicative
SENSIBILE = re.compile(r'(€|\beuro\b|\beur\b|\bIT\d{2}[A-Z0-9 ]{10,}|\b\d{1,3}(?:[.,]\d{2})\b|@|https?://|\bIBAN\b|\bcodice\b|\bpassword\b)', re.I)
SEZIONI = ('urgenti', 'scadenze', 'bozze', 'agenda', 'casa')
MAX_TESTO = 6000


def _pulisci(t):
    return ' '.join(str(t or '').replace('\n', ' ').split())


def _num(n, sing, plur):
    return '%d %s' % (n, sing if n == 1 else plur)


def costruisci(dati, tipo='giorno', durata='normale', sezioni=None, privato=True):
    """dati: {'saluto','urgenti':[{titolo,scadenza,importo}],'scadenze':[...],'bozze_pronte':n,'agenda':[{titolo,ora}],'casa':[str]}.
    Una sezione senza dati (o spenta, es. dal Centro permessi) non compare."""
    parole = DURATE.get(durata, DURATE['normale'])
    ammesse = set(sezioni) if sezioni else set(SEZIONI)
    righe = [str(dati.get('saluto') or 'Ciao') + '. Ecco il tuo riepilogo ' + ('della settimana.' if tipo == 'settimana' else 'di oggi.')]
    tot = len(righe[0].split())

    def aggiungi(frase):
        nonlocal tot
        f = _pulisci(frase)
        if not f:
            return
        if not privato and SENSIBILE.search(f):
            f = 'C\'e\' un elemento che richiede la tua attenzione.'
        if tot + len(f.split()) > parole * 1.2:
            return
        righe.append(f)
        tot += len(f.split())

    def elenco(chiave, intro, vuoto=None, singolare=None):
        v = [x for x in (dati.get(chiave) or []) if isinstance(x, dict)]
        if not v:
            return
        aggiungi('%s %s.' % (intro, _num(len(v), singolare or 'cosa', 'cose')))
        for x in v[:5 if durata != 'breve' else 2]:
            t = _pulisci(x.get('titolo'))
            if not t:
                continue
            extra = (' Scade il %s.' % x['scadenza']) if x.get('scadenza') else ''
            imp = (' Importo %s euro.' % x['importo']) if (privato and x.get('importo')) else ''
            aggiungi(t.rstrip('.') + '.' + extra + imp)

    if 'urgenti' in ammesse:
        elenco('urgenti', 'Urgenti:', singolare='cosa')
    if 'scadenze' in ammesse:
        elenco('scadenze', 'In scadenza:', singolare='cosa')
    n = int(dati.get('bozze_pronte') or 0)
    if 'bozze' in ammesse and n:
        aggiungi('Hai %s da rivedere.' % _num(n, 'bozza pronta', 'bozze pronte'))
    if 'agenda' in ammesse and dati.get('agenda'):
        aggiungi('In agenda: %s.' % '; '.join(_pulisci((e.get('ora') and (str(e['ora']) + ' ') or '') + str(e.get('titolo') or ''))
                                              for e in dati['agenda'][:4 if durata != 'breve' else 2] if isinstance(e, dict)))
    if 'casa' in ammesse:
        for c in (dati.get('casa') or [])[:3]:
            aggiungi(c)
    if len(righe) == 1:
        righe.append('Non c\'e\' niente di urgente. Buona giornata.')
    else:
        righe.append('Fine del riepilogo.')
    return ' '.join(righe)[:MAX_TESTO]


def blocchi(testo, massimo=1500):
    """Spezza il testo in pezzi per la sintesi vocale, sempre a fine frase."""
    fr = re.split(r'(?<=[.!?])\s+', str(testo or '').strip())
    out, cur = [], ''
    for f in fr:
        if cur and len(cur) + len(f) + 1 > massimo:
            out.append(cur)
            cur = ''
        cur = (cur + ' ' + f).strip()
    if cur:
        out.append(cur)
    return [b[:massimo] for b in out if b]

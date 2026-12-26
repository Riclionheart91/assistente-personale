"""Quando proporre uno strumento esterno (MCP). Modulo puro: guarda SOLO la frase scritta dall'utente (mai mail, documenti
o pagine, cosi' un testo ostile non puo' far proporre niente) e non collega, accende o chiama nulla: restituisce una frase.
Nessun indirizzo e nessun nome di prodotto da installare: l'utente sceglie il server, se ne ha uno di cui si fida."""
import re

DOVE = 'Impostazioni › Collegamenti › Strumenti esterni (MCP)'
# (chiave, di casa?, parole che nominano il servizio)
CATEGORIE = (
    ('appunti', False, r'obsidian|notion|joplin|evernote|onenote|logseq'),
    ('codice', False, r'github|gitlab|gitea'),
    ('attivita', False, r'trello|todoist|asana|jira'),
    ('messaggi', False, r'slack|discord'),
    ('foto', True, r'immich'),
    ('archivio', True, r'paperless(?:-ngx)?'),
    ('media', True, r'jellyfin|plex'),
)


def _nominato(parole, testo):
    m = re.search(r'(?<![\w-])(%s)(?![\w-])' % parole, testo, re.I)
    return m.group(1) if m else None


def proponi(testo, server):
    """server: elenco del registro MCP. Ritorna (chiave, frase) oppure None."""
    t = str(testo or '')
    for s in server or []:
        nome = str(s.get('nome') or '')
        if len(nome) < 3 or not _nominato(re.escape(nome), t):
            continue
        acceso = any(v.get('abilitato') for v in (s.get('strumenti') or {}).values())
        if s.get('stato') == 'attivo' and acceso:
            return None      # c'e' gia' e funziona: niente da proporre
        cosa = 'e\' sospeso' if s.get('stato') != 'attivo' else 'non ha strumenti accesi'
        return ('server:' + str(s.get('id')), '«%s» e\' collegato ma %s. Se ti serve, decidi tu in %s.' % (nome, cosa, DOVE))
    for chiave, di_casa, parole in CATEGORIE:
        trovato = _nominato(parole, t)
        if not trovato:
            continue
        if any(_nominato(parole, str(s.get('nome') or '') + ' ' + str(s.get('url') or '')) for s in server or []):
            return None
        dato = ('Resta in casa se il server gira sulla tua rete privata.' if di_casa
                else 'Attenzione: quello che gli chiedi arriva a quel servizio.')
        return (chiave, 'Per %s si potrebbe collegare un server MCP, se ne hai uno di cui ti fidi. %s Non collego niente da solo: '
                        'lo fai tu in %s.' % (trovato, dato, DOVE))
    return None

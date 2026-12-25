"""Chiamata nativa agli strumenti per la chat a piu' passi: le stesse azioni del protocollo JSON, dichiarate come funzioni.

La risposta del modello torna nella stessa forma di prima ({"azione": ..., ...}), quindi il ciclo di `_chat_pianifica`
e i suoi controlli di sicurezza non cambiano. Modulo puro."""
import chat_strumenti

_Q = {'q': 'string'}
AZIONI = {
    'cerca_posta': ('cerca nella posta gia\' letta', _Q),
    'cerca_cloud': ('cerca nei nomi dei file del cloud consentiti', _Q),
    'consigli': ('consigli pratici dai documenti del cloud', {}),
    'leggi_mail': ('riassunto di una mail e dei suoi allegati', _Q),
    'stato_pratica': ('a che punto e\' la conversazione con una persona', _Q),
    'pratiche': ('cose da fare aperte', {}),
    'agenda': ('impegni in calendario', {'data': 'string', 'giorni': 'integer', 'fascia': 'string'}),
    'spese': ('quanto e\' stato speso', {'mese': 'string'}),
    'bollette': ('bollette', {}),
    'splitwise': ('saldi Splitwise', {}),
    'condominio': ('condominio', {}),
    'importi': ('importi', {}),
    'inventario_manca': ('cosa manca in casa, lista della spesa', {}),
    'inventario_cerca': ('dove sta un prodotto in casa', _Q),
    'casa_stato': ('stato di luci, tapparelle, clima, temperature', _Q),
    'casa': ('comando per la casa (azione finale)', {'entita': 'string', 'comando': 'string', 'valore': 'number'}),
    'promemoria': ('crea un promemoria; data YYYY-MM-DD, ora HH:MM', {'titolo': 'string', 'data': 'string', 'ora': 'string'}),
    'evento': ('metti in calendario; data YYYY-MM-DD, ora HH:MM', {'titolo': 'string', 'data': 'string', 'ora': 'string'}),
    'sospeso': ('cose in sospeso', {}),
    'chiudi': ('chiudi una pratica', _Q),
    'bozza': ('prepara la risposta a una mail gia\' ricevuta', _Q),
    'scrivi': ('mail nuova a qualcuno', {'dest': 'string', 'argomento': 'string'}),
    'categorizza': ('proponi le categorie ai movimenti Wallet senza categoria', {}),
    'regola': ('regola permanente sulla posta', {'testo': 'string'}),
    'risposta': ('risposta finale breve all\'utente', {'testo': 'string'}),
}
_INTERI = ('limite', 'limit', 'giorni')
NOTA = ('\nSCEGLI CHIAMANDO UNA FUNZIONE: il nome della funzione e\' il valore di «azione» descritto sopra e i suoi '
        'argomenti sono gli altri campi. Le altre letture hanno ciascuna la propria funzione (non usare «comando»). '
        'Per rispondere chiama `risposta`.')


def _funzione(nome, descrizione, parametri):
    f = {'name': nome, 'description': descrizione}
    if parametri:     # Gemini rifiuta un oggetto senza proprieta': in quel caso ometto lo schema
        f['parameters'] = {'type': 'object', 'properties': {k: {'type': t} for k, t in parametri.items()}}
    return f


def funzioni(letture_extra=()):
    """Dichiarazioni neutre (JSON Schema) delle azioni, piu' le letture extra disponibili in questo profilo."""
    out = [_funzione(n, d, p) for n, (d, p) in AZIONI.items()]
    for n in letture_extra:
        descrizione, argomenti = chat_strumenti.LETTURE[n]
        out.append(_funzione(n, descrizione, {a: 'integer' if a in _INTERI else 'string' for a in argomenti}))
    return out


def azione(nome, args):
    """La chiamata del modello nella forma del protocollo JSON."""
    args = dict(args) if isinstance(args, dict) else {}
    if nome in chat_strumenti.LETTURE:
        return {'azione': 'comando', 'nome': nome, 'args': args}
    args.pop('azione', None)
    return dict(azione=str(nome), **args)

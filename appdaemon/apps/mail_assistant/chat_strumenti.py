"""Letture in piu' per la chat «a piu' passi» (interruttore `agente_chat`): comandi gia' esistenti del registro.

Elenco CHIUSO e di sola lettura: niente scritture, niente corpi di mail o documenti, niente chiamate a servizi esterni.
Un comando nuovo si aggiunge qui con la sua descrizione e gli unici argomenti ammessi. Modulo puro."""
import json

from orchestratore import _ripulisci

LETTURE = {
    'decisioni': ('tutto cio\' che aspetta una decisione (bozze, spese, bollette, offerte)', ()),
    'pagamenti_prossimi': ('cosa c\'e\' da pagare, per scadenza', ('limite',)),
    'mail_feed': ('le mail da gestire, a schede per urgenza', ('testo',)),
    'wallet_cerca': ('movimenti di un esercente o con una parola nella nota', ('q', 'giorni')),
    'registro': ('ultime azioni fatte da Lio', ('limit',)),
    'memorie': ('cose che Lio ricorda', ()),
    'regole': ('regole sulla posta', ()),
    'obiettivi_elenco': ('obiettivi a lungo termine con progresso e prossima azione', ()),
    'osserva_elenco': ('osservatori «avvisami se...» attivi', ()),
    'osservatori_elenca': ('richiami: cose che Lio tiene d\'occhio', ()),
}
# In piu' con «un solo cervello» (interruttore `cervello_unico`): stesso criterio, elenco chiuso e di sola lettura.
LETTURE_CERVELLO = {
    'riassunto': ('riepilogo delle pratiche', ()),
    'wallet_verifica': ('spese da verificare, con la categoria assegnata', ()),
    'wallet_regole': ('salvadanai e pagamenti ricorrenti', ()),
    'wallet_categorie_elenco': ('categorie di Wallet', ()),
    'casa_home': ('riepilogo di cosa succede in casa', ()),
    'casa_elenco': ('dispositivi di casa che Lio puo\' toccare, per stanza', ()),
}
TUTTE = dict(LETTURE, **LETTURE_CERVELLO)
MAX_VOCI, MAX_CAR = 15, 1800


def disponibili(registro, cervello=False):
    """Nomi delle letture presenti in questo profilo (l'istanza personale puo' averne meno). Mai una scrittura."""
    letture = registro.letture()
    return [n for n in (TUTTE if cervello else LETTURE) if n in letture]


def catalogo(nomi):
    return '\n'.join('  %s%s: %s' % (n, (' {%s}' % ', '.join(TUTTE[n][1])) if TUTTE[n][1] else '', TUTTE[n][0])
                     for n in nomi)


def argomenti(nome, args):
    """Solo gli argomenti previsti, solo valori semplici."""
    args = args if isinstance(args, dict) else {}
    return {k: (v[:100] if isinstance(v, str) else v) for k, v in args.items()
            if k in TUTTE[nome][1] and isinstance(v, (str, int)) and not isinstance(v, bool)}


def _leggibile(v):
    """Liste corte e importi all'italiana (45.5 -> «45,50»), cosi' il modello li ricopia e il controllo dei numeri li ritrova."""
    if isinstance(v, float):
        return ('%.2f' % v).replace('.', ',')
    if isinstance(v, dict):
        return {k: _leggibile(x) for k, x in v.items()}
    if isinstance(v, list):
        out = [_leggibile(x) for x in v[:MAX_VOCI]]
        if len(v) > MAX_VOCI:
            out.append('... altre %d voci' % (len(v) - MAX_VOCI))
        return out
    return v


def testo_risultato(res):
    if not isinstance(res, dict) or not res.get('ok'):
        return str((res or {}).get('error') or 'Non riesco a leggere questo dato.')[:200]
    t = json.dumps(_leggibile(_ripulisci(res.get('data'))), ensure_ascii=False, default=str)
    return t if len(t) <= MAX_CAR else t[:MAX_CAR] + '...[troncato]'

"""Salute delle automazioni di Home Assistant: logica PURA (nessuna rete, nessun AppDaemon).

Riceve gli stati letti da chi chiama (lista di dict {entity_id, state, attributes}) e un `adesso` con
fuso orario, e restituisce i rilievi: automazioni spente, mai scattate, ferme da troppo tempo o non
disponibili. Il motore NON modifica nulla: le proposte contengono solo una descrizione a parole
dell'azione consigliata, mai un comando eseguibile. Gli input sporchi non sollevano eccezioni.
"""
import unicodedata
from datetime import datetime, timezone

GIORNI_FERMA = 45
PAROLE_STAGIONALI = ('vacanza',)                      # automazioni normalmente ferme
STATI_NON_DISPONIBILI = ('unavailable', 'unknown')

GRAVITA = {'non_disponibile': 3, 'ferma': 2, 'mai_scattata': 2, 'spenta': 1, 'stagionale': 1}
ORDINE_TIPI = ('non_disponibile', 'ferma', 'mai_scattata', 'spenta', 'stagionale')


# ------------------------------------------------------------------ utilita'

def _norm(s):
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')


def _attributi(stato):
    a = stato.get('attributes') if isinstance(stato, dict) else None
    return a if isinstance(a, dict) else {}


def _nome(stato):
    nome = _attributi(stato).get('friendly_name')
    if isinstance(nome, str) and nome.strip():
        return nome.strip()
    return str(stato.get('entity_id') or '')


def _data(valore):
    """Converte in datetime con fuso; None se assente o non valida. Senza fuso si assume UTC."""
    if isinstance(valore, datetime):
        d = valore
    elif isinstance(valore, str) and valore.strip() and valore.strip().lower() not in ('none', 'null'):
        try:
            d = datetime.fromisoformat(valore.strip().replace('Z', '+00:00'))
        except ValueError:
            return None
    else:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _assente(valore):
    """True se l'ultimo scatto e' davvero assente (mai scattata), False se c'e' ma e' illeggibile."""
    return valore is None or (isinstance(valore, str) and valore.strip().lower() in ('', 'none', 'null'))


def _stagionale(nome):
    n = _norm(nome)
    return any(p in n for p in PAROLE_STAGIONALI)


def _rilievo(tipo, titolo, dettaglio, entita):
    return {'id': '%s:%s' % (tipo, entita), 'tipo': tipo, 'titolo': titolo, 'dettaglio': dettaglio,
            'entita': entita, 'gravita': GRAVITA[tipo]}


def _giorni_fa(d, adesso):
    return (adesso - d).days


# ------------------------------------------------------------------ controlli

def controlla(stati, adesso, giorni_ferma=GIORNI_FERMA):
    """Elenco dei rilievi sulle automazioni, dal piu' grave al meno grave."""
    if not isinstance(stati, (list, tuple)):
        return []
    adesso = _data(adesso) or datetime.now(timezone.utc)
    try:
        giorni_ferma = int(giorni_ferma)
    except (TypeError, ValueError):
        giorni_ferma = GIORNI_FERMA
    rilievi = []
    visti = set()
    for st in stati:
        if not isinstance(st, dict):
            continue
        eid = st.get('entity_id')
        if not isinstance(eid, str) or not eid.startswith('automation.') or eid in visti:
            continue
        visti.add(eid)
        nome = _nome(st)
        stato = str(st.get('state') or '').strip().lower()
        if stato in STATI_NON_DISPONIBILI or stato == '':
            rilievi.append(_rilievo('non_disponibile', 'Regola non disponibile: %s' % nome,
                                    'Home Assistant la segnala come "%s".' % (stato or 'senza stato'), eid))
        elif stato == 'off':
            rilievi.append(_rilievo('spenta', 'Regola spenta: %s' % nome, 'La regola e\' disattivata.', eid))
        elif stato == 'on':
            r = _controlla_attiva(st, eid, nome, adesso, giorni_ferma)
            if r:
                rilievi.append(r)
    rilievi.sort(key=lambda r: (-r['gravita'], ORDINE_TIPI.index(r['tipo']), _norm(r['titolo']), r['entita']))
    return rilievi


def _controlla_attiva(st, eid, nome, adesso, giorni_ferma):
    grezzo = _attributi(st).get('last_triggered')
    stagionale = _stagionale(nome) or _stagionale(eid)
    if _assente(grezzo):
        if stagionale:
            return None
        return _rilievo('mai_scattata', 'Regola mai scattata: %s' % nome,
                        'E\' attiva ma non e\' mai scattata.', eid)
    d = _data(grezzo)
    if d is None:                                    # data illeggibile: non si puo' giudicare
        return None
    giorni = _giorni_fa(d, adesso)
    if giorni <= giorni_ferma:
        return None
    if stagionale:
        return _rilievo('stagionale', 'Regola stagionale ferma: %s' % nome,
                        'Ferma da %d giorni, ma e\' normale per una regola da vacanza.' % giorni, eid)
    return _rilievo('ferma', 'Regola ferma: %s' % nome,
                    'E\' attiva ma non scatta da %d giorni.' % giorni, eid)


# ------------------------------------------------------------------ riepilogo e proposte

def riepilogo(rilievi):
    """{totale, per_tipo, testo}: conteggi e una frase italiana breve."""
    per_tipo = {}
    for r in rilievi or []:
        if isinstance(r, dict) and r.get('tipo'):
            per_tipo[r['tipo']] = per_tipo.get(r['tipo'], 0) + 1
    totale = sum(per_tipo.values())
    if not totale:
        return {'totale': 0, 'per_tipo': {}, 'testo': 'Tutte le regole sembrano in salute.'}
    parti = []
    for tipo in ORDINE_TIPI:
        n = per_tipo.get(tipo, 0)
        if not n:
            continue
        sing, plur = _FRASI[tipo]
        parti.append(sing if n == 1 else plur % n)
    testo = ', '.join(parti)
    return {'totale': totale, 'per_tipo': per_tipo, 'testo': testo[:1].upper() + testo[1:] + '.'}


_FRASI = {
    'non_disponibile': ('1 regola non e\' disponibile', '%d regole non sono disponibili'),
    'ferma': ('1 regola e\' ferma da tempo', '%d regole sono ferme da tempo'),
    'mai_scattata': ('1 regola non e\' mai scattata', '%d regole non sono mai scattate'),
    'spenta': ('1 e\' spenta', '%d sono spente'),
    'stagionale': ('1 regola stagionale e\' ferma', '%d regole stagionali sono ferme'),
}

_PROPOSTE = {
    'spenta': ('Riattivare o eliminare', 'Una regola spenta non lavora: o serve ancora o fa solo confusione.',
               'riattivare o eliminare'),
    'mai_scattata': ('Controllare la condizione', 'Non e\' mai scattata: forse la condizione non si avvera mai.',
                     'rivedere soglia e condizioni'),
    'ferma': ('Verificare che serva ancora', 'Non scatta da molto: potrebbe essere superata o rotta.',
              'rivedere soglia, sensori collegati o eliminare'),
    'non_disponibile': ('Controllare la regola', 'Home Assistant non la vede: puo\' avere un errore di configurazione.',
                        'controllare la configurazione e i log'),
    'stagionale': ('Nessun intervento', 'E\' una regola da vacanza: ferma e\' normale.',
                   'nessuna azione, tenerla per la prossima volta'),
}


def proposta_per(rilievo):
    """Proposta descrittiva {titolo, motivo, azione}. L'azione e' solo testo: il motore non esegue nulla."""
    tipo = rilievo.get('tipo') if isinstance(rilievo, dict) else None
    titolo, motivo, azione = _PROPOSTE.get(tipo, ('Da guardare', 'Rilievo non riconosciuto.', 'controllare a mano'))
    nome = (rilievo or {}).get('entita', '') if isinstance(rilievo, dict) else ''
    return {'titolo': '%s: %s' % (titolo, nome) if nome else titolo, 'motivo': motivo, 'azione': azione}

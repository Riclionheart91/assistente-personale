"""Nuovi dispositivi in Casa: logica PURA (nessuna rete, nessun Home Assistant).

Lio non aggiunge mai niente da solo: confronta cio' che Home Assistant ha con cio' che conosce, trova i dispositivi NUOVI
(tutte le loro entita' sono sconosciute), li classifica come fa la schermata Casa (casa.raggruppa) e prepara una PROPOSTA
con titolo e motivo; l'aggiunta avviene solo dopo il tocco dell'utente (comando casa_nuovi_aggiungi)."""
import json
from datetime import datetime, timedelta

import casa

KV_VISTI = 'casa_nuovi_visti'            # id delle entita' gia' note (baseline + decise)
KV_PROPOSTI = 'casa_nuovi_proposti'      # {dispositivo: iso} quando e' stato proposto
MAX_VISTI = 4000
MAX_PER_GIRO = 8
GIORNI_SILENZIO = 30                     # un dispositivo proposto non ricompare per 30 giorni
GRUPPI_ESCLUSI = ('meteo',)              # sensori di sola lettura: mai proposte

_NOMI_TIPO = {'luce': 'Nuova luce', 'tapparella': 'Nuova tapparella', 'clima': 'Nuovo clima', 'media': 'Nuovo dispositivo multimediale',
              'elettrodomestico': 'Nuovo elettrodomestico', 'presa': 'Nuova presa', 'aspirapolvere': 'Nuovo aspirapolvere',
              'sicurezza': 'Nuovo dispositivo di sicurezza', 'telecamera': 'Nuova telecamera', 'rete': 'Nuovo dispositivo di rete'}


def carica_lista(raw):
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def carica_dict(raw):
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def ids_di(d):
    """Tutti gli id di entita' di un dispositivo costruito da casa.raggruppa."""
    out = [e['id'] for e in ([d['principale']] if d.get('principale') else []) + list(d.get('controlli') or []) + list(d.get('misure') or [])]
    return list(dict.fromkeys(out))


def dispositivi(elenco):
    """Tutti i dispositivi dell'elenco (non solo le consentite): [{id, nome, tipo, stanza, gruppo, ids, sensibile, produttore, modello,
    comandabile}]. Gli oggetti tecnici o non collegati (casa.raggruppa li nasconde) non compaiono."""
    per_id = {e['id']: e for e in elenco}
    stanze, gruppi, _nasc = casa.raggruppa(elenco, None)
    out = []

    def aggiungi(d, stanza, gruppo):
        ids = ids_di(d)
        es = [per_id[i] for i in ids if i in per_id]
        if not es or all(e.get('stato') in ('unavailable', 'unknown') for e in es):
            return
        dev = next((e['dev'] for e in es if e.get('dev')), {})
        out.append({'id': str(d['id']), 'nome': str(d['nome'])[:60], 'tipo': d['tipo'], 'stanza': stanza, 'gruppo': gruppo, 'ids': ids,
                    'sensibile': d['tipo'] in ('sicurezza', 'telecamera') or any(e.get('classe') == 'sensibile' for e in es),
                    'produttore': str(dev.get('produttore') or '')[:40], 'modello': str(dev.get('modello') or '')[:40],
                    'comandabile': bool(d.get('principale') or d.get('controlli'))})

    for s in stanze:
        for d in s['dispositivi']:
            aggiungi(d, '' if s['nome'] == 'Altro' else s['nome'], None)
    for g in gruppi:
        if g['id'] in GRUPPI_ESCLUSI:
            continue
        for d in g['dispositivi']:
            aggiungi(d, '', g['id'])
    return out


def aree(elenco):
    """Nomi delle stanze note a Home Assistant (per dire dove finisce un dispositivo senza stanza)."""
    return sorted({e['area'] for e in elenco if e.get('area')}, key=casa.norm)


def nuovi(elenco, noti, proposti, adesso, massimo=MAX_PER_GIRO):
    """Dispositivi nuovi da proporre: tutte le entita' sconosciute, comandabili (o di sicurezza), non proposti negli ultimi 30 giorni.
    `noti`: set di id entita' gia' note; `proposti`: {dispositivo: iso}."""
    limite = adesso - timedelta(days=GIORNI_SILENZIO)
    out = []
    for d in dispositivi(elenco):
        if any(i in noti for i in d['ids']):
            continue                                   # almeno un'entita' gia' conosciuta: non e' nuovo
        if not (d['comandabile'] or d['tipo'] in ('sicurezza', 'telecamera')):
            continue                                   # solo sensori: utili per le notifiche, non per Casa
        try:
            ultimo = proposti.get(d['id'])
            if ultimo and datetime.fromisoformat(ultimo) > limite:
                continue
        except (ValueError, TypeError):
            pass
        out.append(d)
    out.sort(key=lambda d: (d['stanza'] == '', casa.norm(d['stanza']), casa.norm(d['nome'])))
    return out[:massimo]


def titolo(d):
    base = _NOMI_TIPO.get(d['tipo'], 'Nuovo dispositivo')
    nome = d['nome']
    if d.get('produttore') and casa.norm(d['produttore']) not in casa.norm(nome) and len(nome) + len(d['produttore']) < 40:
        nome = '%s %s' % (d['produttore'], nome)
    t = '%s %s' % (base, nome)
    t += (' in %s' % d['stanza']) if d['stanza'] else ('' if d.get('gruppo') else ' (senza stanza)')
    return (t[:90] + ': la aggiungo a Casa?')[:120]


def motivo(d, stanze_ha=()):
    p = []
    if d['sensibile']:
        p.append('Attenzione: è un dispositivo di sicurezza. Lo potrò comandare solo con la tua conferma ogni volta.')
    if not d['stanza']:
        if d.get('gruppo'):
            p.append('Entra nel gruppo «Sistema».')
        else:
            p.append('Non ha una stanza: finisce in «Altro». Assegnala in Home Assistant (%s).' % (', '.join(stanze_ha[:6]) or 'Impostazioni › Aree') )
    p.append('%d %s.' % (len(d['ids']), 'elemento' if len(d['ids']) == 1 else 'elementi'))
    return ' '.join(p)[:200]

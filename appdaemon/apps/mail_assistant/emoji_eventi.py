"""Titolo degli eventi in calendario: una sola emoji all'inizio, scelta dal tema."""
import re

# la prima regola che combacia vince
EMOJI = (
    (r'\b(f24|imu|tari|tasi|irpef|tasse?|imposte?|730|dichiarazion\w*|agenzia delle entrate)\b', '\U0001F3DB\ufe0f'),
    (r'\b(bollo|revisione|tagliando|rca|targa|patente)\b', '\U0001F697'),
    (r'\b(assicurazion\w*|polizza)\b', '\U0001F6E1\ufe0f'),
    (r'\b(luce|energia elettrica|elettric\w*)\b', '\U0001F4A1'),
    (r'\b(gas|metano)\b', '\U0001F525'),
    (r'\b(acqua|idric\w*)\b', '\U0001F4A7'),
    (r'\b(internet|fibra|wifi|telefon\w*|mobile|sim)\b', '\U0001F4F6'),
    (r'\b(affitto|condomini\w*|mutuo|casa)\b', '\U0001F3E0'),
    (r'\b(visita|medic\w*|analisi|dentista|ricetta)\b', '\U0001FA7A'),
    (r'\b(passaporto|carta d.identita|documento|tessera)\b', '\U0001FAAA'),
    (r'\b(abbonament\w*|rinnov\w*)\b', '\U0001F501'),
    (r'\b(bolletta|fattura|pagament\w*|rata|saldo|bonifico|importo)\b', '\U0001F4B6'),
    (r'\b(riunione|appuntamento|incontro|colloquio)\b', '\U0001F4C5'),
)


def titolo_evento(titolo):
    """Se il titolo comincia gia' con un'emoji lo lascio com'e'; altrimenti ne aggiungo una."""
    t = re.sub(r'\s+', ' ', str(titolo or '')).strip() or 'Scadenza'
    if ord(t[0]) > 0x2000:
        return t
    low = t.lower()
    for rx, em in EMOJI:
        if re.search(rx, low):
            return '%s %s' % (em, t)
    return '\u23F0 %s' % t

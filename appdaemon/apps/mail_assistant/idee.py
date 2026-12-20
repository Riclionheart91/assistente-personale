"""Idee: pochi suggerimenti utili ricavati solo da dati locali. Nessuna ricerca in rete, nessun invio: ogni idea e' un invito che parte
solo se l'utente lo tocca. Motore puro (nessun I/O): `genera` riceve uno snapshot gia' pronto."""
from datetime import date, datetime, timedelta

MODI = ('chat', 'ricerca', 'analisi', 'compito', 'acquisto', 'apri')
GIORNI_SCARTO = 30
SOGLIA_TIPO = 3          # dopo 3 «non mi interessa» dello stesso tipo, il tipo non si propone piu'
PENALITA_DA = 2
MAX_DEFAULT = 8


def _d(s):
    try:
        return datetime.strptime(str(s)[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def _idea(id_, tipo, titolo, motivo, emoji, modo, args, utilita):
    return {'id': id_, 'tipo': tipo, 'titolo': titolo, 'motivo': motivo, 'emoji': emoji, 'modo': modo, 'args': args, 'utilita': utilita}


def candidate(snap, oggi):
    out = []
    for p in snap.get('pratiche') or []:
        pid = p.get('id')
        titolo = str(p.get('titolo') or 'pratica')[:60]
        sc = _d(p.get('scadenza'))
        if sc is not None and 0 <= (sc - oggi).days <= 7:
            out.append(_idea('pratica_scade:%s' % pid, 'pratica_scade', 'Chiudi «%s»' % titolo,
                             'Scade tra %d giorni.' % (sc - oggi).days, '⏰', 'chat',
                             {'precompila': 'Cosa devo fare per la pratica «%s»?' % titolo}, 90 - (sc - oggi).days))
            continue
        cr = _d(p.get('creata'))
        if cr is not None and (oggi - cr).days >= 14:
            out.append(_idea('pratica_ferma:%s' % pid, 'pratica_ferma', 'Sblocca «%s»' % titolo,
                             'Ferma da %d giorni.' % (oggi - cr).days, '🧩', 'compito',
                             {'domanda': 'Aiutami a sbloccare la pratica «%s»: prepara i passi e le bozze.' % titolo}, 55 + min(20, (oggi - cr).days // 7)))
    for b in snap.get('bollette') or []:
        sc = _d(b.get('scadenza'))
        if sc is not None and sc - oggi <= timedelta(days=5):
            gg = (sc - oggi).days
            out.append(_idea('bolletta:%s' % b.get('id'), 'bolletta', 'Bolletta %s' % str(b.get('fornitore') or '')[:30],
                             ('Scaduta da %d giorni.' % -gg) if gg < 0 else ('Scade tra %d giorni.' % gg), '🧾', 'apri',
                             {'vista': 'soldi'}, 85 - max(gg, -10)))
    for dcm in snap.get('documenti') or []:
        t = ('%s %s' % (dcm.get('titolo') or '', dcm.get('categoria') or '')).lower()
        dd = _d(dcm.get('data_doc'))
        if 'garanzia' in t and dd is not None:
            fine = date(dd.year + 2, dd.month, min(dd.day, 28))
            gg = (fine - oggi).days
            if 0 <= gg <= 60:
                out.append(_idea('garanzia:%s' % dcm.get('id'), 'garanzia', 'Garanzia in scadenza: %s' % str(dcm.get('titolo') or '')[:40],
                                 'Finisce tra %d giorni: controlla che tutto funzioni.' % gg, '🛡️', 'chat',
                                 {'precompila': 'Cosa posso fare prima che scada la garanzia di «%s»?' % str(dcm.get('titolo') or '')[:40]}, 70 - gg // 10))
    n = int(snap.get('mail_da_smistare') or 0)
    if n >= 5:
        out.append(_idea('mail_smistare', 'mail', 'Smista %d mail' % n, 'Si stanno accumulando.', '✉️', 'apri', {'vista': 'posta'}, 50 + min(20, n // 5)))
    for it in snap.get('scorte') or []:
        out.append(_idea('scorta:%s' % str(it)[:30], 'scorta', 'Sta finendo: %s' % str(it)[:30], 'Dall\'inventario di casa.', '🛒', 'acquisto',
                         {'prodotto': str(it)[:60]}, 60))
    for o in snap.get('osservatori_utili') or []:
        out.append(_idea('osserva:%s' % str(o)[:30], 'osservatore', 'Tieni d\'occhio: %s' % str(o)[:40], 'Ti avviso quando cambia.', '👀', 'chat',
                         {'precompila': 'Avvisami se cambia: %s' % str(o)[:60]}, 40))
    ct = snap.get('contratti') or {}
    ult = _d(snap.get('ultimo_confronto_energia'))
    for tipo in ('luce', 'gas'):
        if tipo in ct and (ult is None or (oggi - ult).days >= 90):
            out.append(_idea('risparmio:%s' % tipo, 'risparmio', 'Costa meno la %s?' % tipo,
                             'Non confronto le offerte da un po\'.', '💡', 'ricerca',
                             {'domanda': 'Confronta le offerte attuali per la %s e dimmi se conviene cambiare.' % tipo}, 65))
    return out


def genera(snap, oggi, scartate=None, feedback=None, usate=None, max_n=MAX_DEFAULT):
    """Ordina per utilita', toglie le scartate di recente e i tipi rifiutati piu' volte, mai due idee uguali."""
    scartate, feedback, usate = scartate or {}, feedback or {}, usate or {}
    visti, out = set(), []
    for i in candidate(snap, oggi):
        if i['id'] in visti:
            continue
        visti.add(i['id'])
        sd = _d(scartate.get(i['id']))
        if sd is not None and (oggi - sd).days < GIORNI_SCARTO:
            continue
        no = int(feedback.get(i['tipo'], 0) or 0)
        if no >= SOGLIA_TIPO:
            continue
        i['utilita'] += 5 * min(3, int(usate.get(i['tipo'], 0) or 0)) - (15 if no >= PENALITA_DA else 0)
        out.append(i)
    out.sort(key=lambda x: (-x['utilita'], x['id']))
    return out[:max(0, int(max_n))]

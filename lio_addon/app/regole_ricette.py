"""Ricette di regole per la casa: logica PURA. Dato cio' che Home Assistant ha (clima, tapparelle, persone, luci, finestre),
prepara regole GIA' PRONTE (struttura chiusa di regole_ha.py) che Lio propone di creare: clima inverno/estate, presenza,
tapparelle, monitoraggio. Niente scrittura qui: la creazione passa da regole_ha_applica (con conferma, backup e annulla)."""
import regole_ha as rh

MAX_ENTITA = 4


def _comandabili(env, dominio):
    out = []
    for e in sorted(env.stati):
        if e.split('.')[0] != dominio or e not in env.consentite:
            continue
        try:
            rh._entita(e, 'x', env, (dominio,), True)
        except rh.RegolaErrore:
            continue
        out.append(e)
    return out


def _aperture(env):
    out = []
    for e in sorted(env.stati):
        if e.startswith('binary_sensor.') and env.classe(e) in ('window', 'door', 'opening') \
                and not any(p in rh.norm(e + ' ' + env.nome(e)) for p in rh.VIETATE_PAROLE):
            out.append(e)
    return out[:MAX_ENTITA]


def _nomi(env, ids):
    return ', '.join(env.nome(i) for i in ids)


def genera(env):
    """Lista di ricette applicabili a QUESTA casa: [{chiave, categoria, titolo, motivo, struttura}]."""
    clima, tapp, luci = _comandabili(env, 'climate')[:MAX_ENTITA], _comandabili(env, 'cover')[:MAX_ENTITA], _comandabili(env, 'light')[:MAX_ENTITA]
    casa = env.esiste('zone.home')
    out = []

    def add(chiave, categoria, titolo, motivo, trigger, condizioni, azioni):
        out.append({'chiave': chiave, 'categoria': categoria, 'titolo': titolo, 'motivo': motivo,
                    'struttura': {'alias': titolo, 'trigger': trigger, 'condizioni': condizioni, 'azioni': azioni}})

    if clima and casa:
        for st, risp, temp_v, temp_r in (('inverno', 'Inverno', 17, 20), ('estate', 'Estate', None, 25)):
            vuota = [{'tipo': 'clima', 'entita': c, 'comando': 'imposta', 'temperatura': temp_v} if temp_v else
                     {'tipo': 'clima', 'entita': c, 'comando': 'spegni'} for c in clima]
            add('clima_%s_vuota' % st, 'clima', '%s: clima a risparmio quando la casa è vuota' % risp,
                'Quando tutti escono e la casa resta vuota 20 minuti, %s (%s).' % (
                    'abbasso a %d°' % temp_v if temp_v else 'spengo', _nomi(env, clima)),
                {'tipo': 'casa', 'evento': 'si_svuota', 'per_minuti': 20}, [{'tipo': 'stagione', 'valore': st}], vuota)
            add('clima_%s_rientro' % st, 'clima', '%s: clima in comfort al primo rientro' % risp,
                'Quando qualcuno rientra in una casa vuota, imposto %d° (%s).' % (temp_r, _nomi(env, clima)),
                {'tipo': 'casa', 'evento': 'primo_rientro'}, [{'tipo': 'stagione', 'valore': st}],
                [{'tipo': 'clima', 'entita': c, 'comando': 'imposta', 'temperatura': temp_r} for c in clima])
    if tapp:
        add('tapparelle_sera', 'tapparelle', 'Tapparelle: chiudi al tramonto',
            'Al tramonto chiudo %s: più privacy e meno dispersione di calore.' % _nomi(env, tapp),
            {'tipo': 'sole', 'evento': 'tramonto', 'scarto_min': 0}, [],
            [{'tipo': 'tapparella', 'entita': c, 'comando': 'chiudi'} for c in tapp])
        add('tapparelle_mattina', 'tapparelle', 'Tapparelle: apri la mattina se sei in casa',
            "All'alba (+30 min) apro %s solo se in casa c'è qualcuno." % _nomi(env, tapp),
            {'tipo': 'sole', 'evento': 'alba', 'scarto_min': 30}, [{'tipo': 'casa', 'chi': 'qualcuno'}],
            [{'tipo': 'tapparella', 'entita': c, 'comando': 'apri'} for c in tapp])
        add('tapparelle_estate_sole', 'tapparelle', 'Estate: tapparelle quasi chiuse nelle ore calde',
            'Alle 11:00 in estate porto %s al 20%% per tenere fuori il sole e il caldo.' % _nomi(env, tapp),
            {'tipo': 'orario', 'ora': '11:00'}, [{'tipo': 'stagione', 'valore': 'estate'}],
            [{'tipo': 'tapparella', 'entita': c, 'comando': 'posizione', 'posizione': 20} for c in tapp])
    if luci and casa:
        add('luci_casa_vuota', 'presenza', 'Luci: spegni quando la casa è vuota',
            'Se la casa resta vuota 10 minuti spengo %s.' % _nomi(env, luci),
            {'tipo': 'casa', 'evento': 'si_svuota', 'per_minuti': 10}, [],
            [{'tipo': 'luce', 'entita': c, 'comando': 'spegni'} for c in luci])
    if casa:
        for ap in _aperture(env):
            add('aperta_casa_vuota_' + ap.split('.')[1], 'monitoraggio', 'Avvisami: %s aperta a casa vuota' % env.nome(ap)[:40],
                'Se «%s» resta aperta 30 minuti e in casa non c\'è nessuno ti mando una notifica.' % env.nome(ap),
                {'tipo': 'stato', 'entita': ap, 'a': 'on', 'per_minuti': 30}, [{'tipo': 'casa', 'chi': 'nessuno'}],
                [{'tipo': 'notifica', 'messaggio': '%s è aperta e non c\'è nessuno in casa.' % env.nome(ap)[:60]}])
    validi = []
    for r in out:
        try:
            r['struttura'] = rh.valida(r['struttura'], env)
        except rh.RegolaErrore:
            continue
        validi.append(r)
    return validi

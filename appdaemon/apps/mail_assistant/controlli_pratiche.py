"""Controlli sulle pratiche (plugin di api_controlli, dominio 'pratiche'). Fanno diventare proposte da un tocco:
1. pratiche_chiusura: c'e' una prova (ricevuta, uscita in Wallet, risposta inviata, scadenza passata senza importo)
   che la pratica e' gia' fatta -> «Chiudo?». La prova ALTA (bolletta segnata pagata da te) non passa di qui: la pratica
   si chiude subito e ti avviso (vedi api_vita.vita_dopo_bolletta e vita_chiusure_alte).
2. pratiche_ferme: nessuna attivita' da molti giorni -> «La archivio?» (con la «prossima azione» scritta).
3. pratiche_scadute: scaduta con un importo e nessuna prova di pagamento -> avviso (gravita' 3), mai chiusa da sola.
4. pratiche_doppie: due pratiche per la stessa bolletta (stesso mittente, scadenza e importo) -> propone di chiudere la piu' vecchia.
Solo database di casa e cache di Wallet gia' in memoria. Nessun invio, nessun pagamento, nessuna cancellazione: l'unica
azione e' il comando `chiudi`, che passa dalla conferma del pannello."""
import vita_pratiche as VP

DOMINIO = 'pratiche'
FONTE = 'Pratiche'

CATALOGO = [
    {'id': 'pratiche_chiusura', 'nome': 'Pratiche gia\' fatte', 'area': 'pratiche', 'attivo': True,
     'descrizione': 'Ricevuta di pagamento, uscita in Wallet, risposta gia\' inviata o scadenza passata: ti propone di chiudere la pratica.',
     'soglie': [('scaduta', 'Giorni dopo la scadenza (pratiche senza importo)', 14, 3, 90, 'giorni'),
                ('massimo', 'Proposte al massimo per giro', 3, 1, 10, 'n')]},
    {'id': 'pratiche_ferme', 'nome': 'Pratiche ferme', 'area': 'pratiche', 'attivo': True,
     'descrizione': 'Nessuna attivita\' da molti giorni: ti propone di archiviarle, cosi\' l\'elenco resta quello che conta.',
     'soglie': [('giorni', 'Giorni senza attivita\' (da fare)', 30, 7, 180, 'giorni'),
                ('giorni_attesa', 'Giorni in attesa di una risposta', 21, 7, 120, 'giorni'),
                ('massimo', 'Proposte al massimo per giro', 3, 1, 10, 'n')]},
    {'id': 'pratiche_scadute', 'nome': 'Scadute e non pagate', 'area': 'pratiche', 'attivo': True,
     'descrizione': 'Una pratica con un importo e la scadenza passata, senza prova di pagamento: te lo ricordo (non pago mai).',
     'soglie': [('massimo', 'Avvisi al massimo per giro', 2, 1, 10, 'n')]},
    {'id': 'pratiche_doppie', 'nome': 'Pratiche doppie', 'area': 'pratiche', 'attivo': True,
     'descrizione': 'Due pratiche per la stessa bolletta (stesso mittente, scadenza e importo): propone di chiudere la piu\' vecchia.',
     'soglie': [('massimo', 'Proposte al massimo per giro', 2, 1, 10, 'n')]},
]


def _ass(app):
    return getattr(app, 'assistant', None) or app


def _titolo(p):
    return str(p.get('titolo') or '(senza titolo)')[:70]


def _chiudi(pid):
    return {'comando': 'chiudi', 'args': {'id': int(pid)}}


def da_candidati(cands, attivi):
    """Pura: candidati di vita_candidati -> rilievi (dizionari) con i tetti di ogni controllo."""
    out, conta = [], {}

    def tetto(cid, n_default):
        return int((attivi.get(cid) or {}).get('massimo', n_default))

    def aggiungi(cid, r):
        if cid not in attivi:
            return
        if conta.get(cid, 0) >= tetto(cid, 3):
            return
        conta[cid] = conta.get(cid, 0) + 1
        out.append(dict(r, controllo=cid, dominio=DOMINIO, fonte=FONTE))

    ordinati = sorted(cands, key=lambda c: (-int(c.get('escalation') or 0), -int(c.get('giorni') or 0)))
    for c in ordinati:
        p, t = c['p'], c['tipo']
        if t == 'prova':
            pr = c['prova']
            aggiungi('pratiche_chiusura', {
                'tipo': 'pratica_chiudi_prova', 'titolo': 'Chiudo «%s»?' % _titolo(p),
                'dettaglio': '%s Se e\' cosi\', la chiudo con un tocco (la puoi riaprire).' % pr['motivo'],
                'gravita': 2 if pr['codice'] in ('movimento', 'ricevuta') else 1, 'azione': _chiudi(p['id'])})
        elif t in ('ferma', 'ferma_lieve'):
            if t == 'ferma_lieve':
                continue        # solo nella scheda e nel riepilogo, non una proposta
            aggiungi('pratiche_ferme', {
                'tipo': 'pratica_ferma', 'titolo': 'Ancora aperta: %s' % _titolo(p),
                'dettaglio': 'Ferma da %d giorni. Prossima azione: %s Se non serve piu\', la archivio.' % (
                    c['giorni'], c.get('prossima') or 'decidi se chiuderla.'),
                'gravita': 2 if c['giorni'] >= 60 else 1, 'azione': _chiudi(p['id'])})
        elif t == 'scaduta_importo':
            imp = p.get('importo')
            aggiungi('pratiche_scadute', {
                'tipo': 'pratica_scaduta', 'titolo': 'Scaduta e non risulta pagata: %s' % _titolo(p),
                'dettaglio': 'Scaduta da %d giorni%s. Se l\'hai gia\' pagata, segnala la bolletta come pagata e chiudo io la pratica. Lio non paga mai.' % (
                    c['giorni'], (', %s' % ('%.2f' % imp).replace('.', ',') + ' €') if imp else ''),
                'gravita': 3, 'azione': {'comando': '', 'args': {'nota': 'Controlla se e\' gia\' stata pagata; se si\', segnala la bolletta come pagata.'}}})
        elif t == 'doppia':
            altra = c['altra']
            vecchia, nuova = (c['p'], altra) if c['p']['id'] < altra['id'] else (altra, c['p'])
            aggiungi('pratiche_doppie', {
                'tipo': 'pratica_doppia', 'titolo': 'Doppione: %s' % _titolo(nuova),
                'dettaglio': 'Stessa bolletta (stesso mittente, scadenza e importo) della pratica #%d: chiudo la piu\' vecchia.' % nuova['id'],
                'gravita': 1, 'azione': _chiudi(vecchia['id'])})
    return out


def rilievi(app, adesso, attivi):
    """Rilievi sulle pratiche aperte. `attivi` = {id_controllo: soglie} dei soli controlli accesi."""
    ass = _ass(app)
    if not hasattr(ass, 'vita_candidati'):
        return []
    s = {}
    if 'pratiche_chiusura' in attivi:
        s['scaduta_giorni'] = int(attivi['pratiche_chiusura'].get('scaduta', VP.SOGLIE['scaduta_giorni']))
    if 'pratiche_ferme' in attivi:
        s['zombie_giorni'] = int(attivi['pratiche_ferme'].get('giorni', VP.SOGLIE['zombie_giorni']))
        s['attesa_giorni'] = int(attivi['pratiche_ferme'].get('giorni_attesa', VP.SOGLIE['attesa_giorni']))
    cands = ass.vita_candidati(s)
    for c in cands:
        try:
            c['prossima'] = VP.prossima_azione(c['p'], ass.now().date(), giorni=c.get('giorni') or 0)
        except Exception:
            c['prossima'] = ''
    snz = ass._lio_snoozati() if hasattr(ass, '_lio_snoozati') else {}
    cands = [c for c in cands if 'prova:%d' % c['p']['id'] not in snz and 'ferma:%d' % c['p']['id'] not in snz]
    if hasattr(ass, 'setting') and not ass.setting('pratiche_proattive'):
        return []
    return da_candidati(cands, attivi)

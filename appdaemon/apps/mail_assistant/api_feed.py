"""Feed della posta: mixin di Assistant. Trasforma le mail in schede azionabili (vedi feed.py) e gestisce le azioni.

Regole fisse, applicate qui e testate:
- Lio NON paga, NON invia, NON cambia password, NON entra negli account. «Facciamolo» produce una checklist, un'anteprima
  o una proposta; ogni scrittura (promemoria, evento, bozza, chiusura) richiede `conferma` True e rispetta il Centro permessi
  (i comandi iniziano per `mail_`: collegamento «Posta e pratiche»).
- Le ricevute e le mail senza azione sono «Solo informativa»: mai pratiche, raggruppate e collassabili.
- Niente esce da qui verso servizi esterni: la lettura delle mail e il filtro in linguaggio naturale sono locali.
- Ogni profilo ha il suo database: nessun dato di una vista passa nell'altra."""
import json
import time
import uuid
from datetime import timedelta

import feed as F

_ESCLUSE = "('duplicato','storico','cestinata','archiviata','inviata','non_attinente')"
MAX_MAIL = 400
MAX_VISTE = 12
PAGINA = 20


class FeedMixin:
    # ----- dati
    def _feed_apprese(self):
        out = {}
        for r in self.db.all("SELECT k, v FROM kv WHERE k LIKE 'feed_fb:%'"):
            try:
                v = json.loads(r['v'])
            except ValueError:
                continue
            if isinstance(v, dict):
                out[r['k'][8:]] = {'utile': int(v.get('utile') or 0), 'non_utile': int(v.get('non_utile') or 0)}
        return out

    def _feed_riga(self, k):
        m = self.db.one('SELECT key, pratica_id, oggetto, mittente, mittente_addr, ricevuto, categoria, account, meta, '
                        'SUBSTR(corpo,1,2500) AS corpo FROM messaggi WHERE key=?', (k,))
        return dict(m) if m else None

    def _feed_bolletta(self, k):
        r = self.db.one('SELECT * FROM bollette WHERE msg_key=?', (k,))
        return dict(r) if r else None

    def _feed_tutte(self):
        """Schede di tutte le mail recenti (cache per mail: si ricalcola solo se cambia qualcosa)."""
        oggi = self.now().date()
        cache = self.__dict__.setdefault('_feed_cache', {})
        if len(cache) > 1500:
            cache.clear()
        msgs = [dict(m) for m in self.db.all(
            "SELECT key, pratica_id, oggetto, mittente, mittente_addr, ricevuto, categoria, "
            "CASE WHEN categoria='rimbalzo' THEN 1 ELSE 0 END AS rimb, SUBSTR(corpo,1,2500) AS corpo FROM messaggi "
            "WHERE categoria NOT IN " + _ESCLUSE + " ORDER BY ricevuto DESC LIMIT %d" % MAX_MAIL)]
        pc = self.pratiche.per_ids({m['pratica_id'] for m in msgs if m['pratica_id']})
        boll = {}
        chiavi = [m['key'] for m in msgs]
        for i in range(0, len(chiavi), 400):
            blocco = chiavi[i:i + 400]
            for r in self.db.all('SELECT * FROM bollette WHERE msg_key IN (%s)' % ','.join('?' * len(blocco)), tuple(blocco)):
                boll[r['msg_key']] = dict(r)
        apprese = self._feed_apprese()
        fatte = {r['k'][11:] for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'feed_fatto:%' AND v<>''")}
        rifiutati = {r['k'][5:] for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'mitt:%' AND v='no'")}
        tenute = {r['k'][6:] for r in self.db.all("SELECT k FROM kv WHERE k LIKE 'tieni:%' AND v<>''")}
        dopo = {r['k'][5:]: r['v'] for r in self.db.all("SELECT k, v FROM kv WHERE k LIKE 'dopo:%' AND v<>''")}
        out = []
        for m in msgs:
            p = pc.get(m['pratica_id']) if m['pratica_id'] else None
            b = boll.get(m['key'])
            addr = (m['mittente_addr'] or '').lower()
            ap = apprese.get(addr)
            ck = (m['key'], m['ricevuto'], (p or {}).get('stato'), (p or {}).get('scadenza'), (b or {}).get('stato'),
                  tuple(sorted((ap or {}).items())), oggi.isoformat(), len(m['corpo'] or ''))
            s = cache.get(ck)
            if s is None:
                s = F.scheda(m, p, b, oggi, ap)
                cache[ck] = s
            s = dict(s)
            if m['key'] in fatte:
                s['stato'], s['priorita'], s['informativa'] = 'Fatto', 2, False
                s['azione'] = {'id': None, 'etichetta': '', 'minuti': 0}
            elif addr in rifiutati and m['key'] not in tenute and s['tipo'] not in ('sicurezza', 'bolletta', 'rimbalzo'):
                s['stato'], s['priorita'], s['informativa'] = 'Solo informativa', 1, True
                s['azione'] = {'id': None, 'etichetta': '', 'minuti': 0}
            d = dopo.get(m['key'])
            s['rimandata'] = bool(d and d > oggi.isoformat())
            out.append(s)
        return out

    # ----- elenco
    def _api_mail_feed(self, args):
        """Feed della posta: schede azionabili per urgenza. Filtri: `testo` (linguaggio naturale, locale), `filtro` (strutturato) o `vista`."""
        a = args if isinstance(args, dict) else {}
        oggi = self.now().date()
        f = None
        if a.get('vista'):
            f = next((v['filtro'] for v in self._feed_viste_lista() if v['id'] == str(a['vista'])), None)
            if f is None:
                return self._err('Non trovo questa vista.')
        elif a.get('testo'):
            f = F.filtro_da_testo(str(a['testo']), oggi)
        elif a.get('filtro'):
            f = a['filtro']
        f = F.filtro_valido(f)
        try:
            pagina = max(0, int(a.get('pagina') or 0))
            limite = max(1, min(int(a.get('limit') or PAGINA), 50))
        except (TypeError, ValueError):
            return self._err('Parametri non validi.')
        tutte = self._feed_tutte()
        visibili = [s for s in tutte if not s['rimandata'] or 'Fatto' in f['stati']]
        con_stato_fatto = 'Fatto' in f['stati']
        principali = [s for s in visibili if F.passa_filtro(s, f) and (con_stato_fatto or s['stato'] != 'Fatto')]
        F.ordina(principali)
        info = [s for s in visibili if s['informativa'] and s['stato'] == 'Solo informativa']
        F.ordina(info)
        pezzo = principali[pagina * limite:(pagina + 1) * limite]
        compatta = lambda s: {k: s[k] for k in ('key', 'tipo', 'emoji', 'titolo', 'mittente', 'giorno', 'ricevuta', 'riassunto')}  # noqa: E731
        res = {'schede': pezzo, 'pagina': pagina, 'altre': (pagina + 1) * limite < len(principali), 'totale': len(principali),
               'filtro': f, 'firma': F.firma(principali[:60]), 'rimandate': sum(1 for s in tutte if s['rimandata']),
               'oggi': oggi.isoformat()}
        if pagina == 0:
            res['informative'] = {'n': len(info), 'schede': [compatta(s) for s in info[:40]]}
        return self._ok(res)

    # ----- viste salvate
    def _feed_viste_lista(self):
        try:
            v = json.loads(self.db.kv_get('feed_viste') or '[]')
        except ValueError:
            v = []
        return [x for x in v if isinstance(x, dict) and x.get('id') and isinstance(x.get('filtro'), dict)] if isinstance(v, list) else []

    def _api_mail_feed_viste(self, args):
        """Viste salvate del feed. azione: elenco (default), salva (nome + testo o filtro), elimina (id)."""
        a = args if isinstance(args, dict) else {}
        az = str(a.get('azione') or 'elenco')
        viste = self._feed_viste_lista()
        if az == 'elenco':
            return self._ok({'viste': viste})
        if a.get('conferma') is not True:
            return self._err('Serve la tua conferma.')
        if az == 'salva':
            f = F.filtro_valido(F.filtro_da_testo(str(a['testo']), self.now().date()) if a.get('testo') else a.get('filtro'))
            if f['descrizione'] == 'tutto':
                return self._err('Descrivi cosa vuoi vedere, per esempio «solo bollette e scadenze».')
            if len(viste) >= MAX_VISTE:
                return self._err('Hai gi\u00e0 %d viste: eliminane una.' % MAX_VISTE)
            nome = (str(a.get('nome') or '').strip() or f['descrizione'])[:40]
            viste.append({'id': uuid.uuid4().hex[:8], 'nome': nome, 'filtro': f})
        elif az == 'elimina':
            n = len(viste)
            viste = [v for v in viste if v['id'] != str(a.get('id') or '')]
            if len(viste) == n:
                return self._err('Non trovo questa vista.')
        else:
            return self._err('Azione non valida.')
        self.db.kv_set('feed_viste', json.dumps(viste))
        return self._ok({'viste': viste})

    # ----- perche'
    def _api_mail_feed_perche(self, args):
        m = self._feed_riga(str((args or {}).get('key') or ''))
        if not m:
            return self._err('Non trovo la mail.')
        p = self.pratiche.get(m['pratica_id']) if m['pratica_id'] else None
        s = F.scheda(m, p, self._feed_bolletta(m['key']), self.now().date(), self._feed_apprese().get((m['mittente_addr'] or '').lower()))
        return self._ok({'key': m['key'], 'tipo': s['tipo'], 'perche': s['perche'], 'stato': s['stato'], 'priorita': s['priorita']})

    # ----- feedback e apprendimento
    def _api_mail_feed_feedback(self, args):
        """«Utile» / «non utile» su una scheda: pesa sul mittente (dopo due «non utile» le sue schede diventano informative).
        Tocca solo la tua preferenza locale: niente in Outlook. Mai per sicurezza, bollette e mail non consegnate."""
        a = args if isinstance(args, dict) else {}
        voto = {'utile': 'utile', 'non_utile': 'non_utile'}.get(str(a.get('voto') or ''))
        if not voto:
            return self._err('Voto non valido.')
        m = self._feed_riga(str(a.get('key') or ''))
        if not m:
            return self._err('Non trovo la mail.')
        addr = (m['mittente_addr'] or '').lower()[:200]
        if not addr or '@' not in addr:
            return self._err('Non riconosco il mittente.')
        try:
            v = json.loads(self.db.kv_get('feed_fb:' + addr) or '{}')
        except ValueError:
            v = {}
        v = v if isinstance(v, dict) else {}
        peso = 2 if a.get('forte') is True else 1
        v[voto] = min(50, int(v.get(voto) or 0) + peso)
        self.db.kv_set('feed_fb:' + addr, json.dumps({'utile': int(v.get('utile') or 0), 'non_utile': int(v.get('non_utile') or 0)}))
        self._feed_invalida()
        return self._ok({'voto': voto, 'mittente': addr})

    def _feed_invalida(self):
        self.__dict__.pop('_feed_cache', None)

    # ----- azioni
    def _api_mail_feed_azione(self, args):
        """Azioni di una scheda. azione: facciamolo | dopo | chiudi | non_importante.
        `facciamolo` senza `conferma` mostra solo l'anteprima di cosa farei; con `conferma` True lo prepara (mai pagare, inviare o toccare account)."""
        a = args if isinstance(args, dict) else {}
        k = str(a.get('key') or '')
        m = self._feed_riga(k)
        if not m:
            return self._err('Non trovo la mail.')
        az = str(a.get('azione') or 'facciamolo')
        conferma = a.get('conferma') is True
        p = self.pratiche.get(m['pratica_id']) if m['pratica_id'] else None
        oggi = self.now().date()
        s = F.scheda(m, p, self._feed_bolletta(k), oggi, self._feed_apprese().get((m['mittente_addr'] or '').lower()))
        if az == 'dopo':
            return self._api_mail_dopo({'key': k, 'quando': a.get('quando') or 'domani', 'conferma': conferma})
        if az == 'chiudi':
            if not conferma:
                return self._err('Serve la tua conferma.')
            self.db.kv_set('feed_fatto:' + k, '1')
            if p and p.get('stato') != 'chiusa':
                self.close_pratica(p['id'])
            self.registra('feed_chiusa', '%s' % s['titolo'][:80])
            self._feed_invalida()
            return self._ok({'msg': 'Fatto. Non tocco la mail in Outlook.', 'key': k})
        if az == 'non_importante':
            if not conferma:
                return self._err('Serve la tua conferma.')
            if s['tipo'] in ('sicurezza', 'bolletta', 'rimbalzo'):
                return self._err('Questo tipo di scheda non si pu\u00f2 silenziare: pu\u00f2 contenere cose urgenti.')
            r = self._api_mail_feed_feedback({'key': k, 'voto': 'non_utile', 'forte': True})
            return r if not r['ok'] else self._ok({'msg': 'D\'ora in poi le schede di %s contano meno.' % s['mittente']})
        if az != 'facciamolo':
            return self._err('Azione non valida.')
        ident = s['azione']['id']
        if not ident:
            return self._err('Per questa scheda non c\'\u00e8 niente da fare.')
        return getattr(self, '_feed_fa_' + ident)(s, m, p, conferma, oggi)

    # ogni «facciamolo» e' una funzione a parte; nessuna paga, invia o entra in un account
    def _feed_fa_passi_sicurezza(self, s, m, p, conferma, oggi):
        return self._ok({'tipo': 'checklist', 'titolo': s['titolo'], 'passi': F.passi_sicurezza(s['mittente']), 'campi': s['campi'],
                         'nota': 'Io non entro nei tuoi account e non cambio password: i passi li fai tu, dal sito o dall\'app ufficiale.'})

    def _coda_promemoria(self):
        try:
            c = json.loads(self.db.kv_get('promemoria_coda') or '[]')
        except ValueError:
            c = []
        return c if isinstance(c, list) else []

    def _feed_metti_in_coda(self, titolo, scadenza, nota):
        coda = self._coda_promemoria()
        if any(x.get('titolo') == titolo and x.get('scadenza') == scadenza and not x.get('fatto') for x in coda):
            return False
        coda.append({'id': uuid.uuid4().hex[:10], 'titolo': titolo[:120], 'scadenza': scadenza, 'nota': nota[:200], 'lista': 'Lio',
                     'fatto': False, 'creata': self.now().isoformat(timespec='seconds')})
        self.db.kv_set('promemoria_coda', json.dumps(coda[-200:]))
        return True

    def _feed_fa_promemoria_pagamento(self, s, m, p, conferma, oggi):
        prop = F.proposta_promemoria_pagamento(s, oggi)
        if not conferma:
            return self._ok({'tipo': 'proposta', 'serve_conferma': True, 'proposta': prop, 'campi': s['campi'],
                             'nota': 'Creo un promemoria. Il pagamento non lo faccio io: lo fai tu dal sito o dall\'app del fornitore.'})
        nuovo = self._feed_metti_in_coda(prop['titolo'], prop['scadenza'], prop['nota'])
        self.registra('feed_promemoria_pagamento', prop['titolo'][:80])
        return self._ok({'tipo': 'fatto', 'msg': ('Promemoria creato per il %s.' % prop['scadenza']) if nuovo else 'C\'\u00e8 gi\u00e0 un promemoria uguale.',
                         'proposta': prop})

    def _feed_fa_traccia(self, s, m, p, conferma, oggi):
        if not conferma:
            return self._ok({'tipo': 'proposta', 'serve_conferma': True, 'campi': s['campi'],
                             'nota': 'Tengo d\'occhio questa spedizione e ti avviso quando arriva una mail di consegna.'})
        self.db.kv_set('feed_traccia:' + m['key'], json.dumps({'campi': s['campi'], 'dal': oggi.isoformat()}))
        self.registra('feed_traccia', s['titolo'][:80])
        return self._ok({'tipo': 'fatto', 'msg': 'Segno la spedizione come seguita.', 'campi': s['campi']})

    def _feed_fa_evento(self, s, m, p, conferma, oggi):
        d = next((c['v'] for c in s['campi'] if c['k'] == 'Data'), None)
        if not d:
            return self._err('Non trovo una data sicura in questa mail: aprila e aggiungi l\'evento a mano.')
        prop = {'titolo': s['oggetto'][:80], 'campi': s['campi']}
        if not conferma:
            return self._ok({'tipo': 'proposta', 'serve_conferma': True, 'proposta': prop,
                             'nota': 'Propongo un evento nel calendario: lo aggiungo solo se confermi.'})
        if p and p.get('stato') != 'chiusa':
            res = self.handle_action('EVENT_%d' % p['id'])
            if not res['ok']:
                return self._err(res['msg'])
            return self._ok({'tipo': 'fatto', 'msg': res['msg'], 'evento': res['event']})
        dt = F.trova_data(s['oggetto'] + ' ' + (m.get('corpo') or '')[:1200], oggi)
        if not dt:
            return self._err('Non trovo una data sicura in questa mail.')
        self._feed_metti_in_coda('Evento: ' + prop['titolo'], dt.isoformat(), 'Da una mail: controlla ora e luogo.')
        self.registra('feed_evento_promemoria', prop['titolo'][:80])
        return self._ok({'tipo': 'fatto', 'msg': 'Non c\'\u00e8 una pratica collegata: ho creato un promemoria per il %s.' % dt.isoformat()})

    def _feed_fa_bozza(self, s, m, p, conferma, oggi):
        if not p:
            return self._err('Non c\'\u00e8 una pratica collegata: apri la mail e usa «Rispondi».')
        if not conferma:
            return self._ok({'tipo': 'proposta', 'serve_conferma': True, 'proposta': {'titolo': 'Bozza di risposta a %s' % s['mittente']},
                             'nota': 'Preparo una bozza di risposta. Non parte: la rivedi e la mandi tu.'})
        bid = self.make_draft(p['id'])
        if not bid:
            return self._err('Non sono riuscito a preparare la bozza, riprova pi\u00f9 tardi.')
        b = self.db.one('SELECT * FROM bozze WHERE id=?', (bid,))
        return self._ok({'tipo': 'bozza', 'msg': 'Bozza pronta: non \u00e8 stata inviata.', 'bozza': self._bozza_dict(b) if b else {'id': bid}})

    def _feed_fa_rimbalzo(self, s, m, p, conferma, oggi):
        return self._ok({'tipo': 'apri', 'key': m['key'], 'pratica_id': (p or {}).get('id')})

    def _feed_fa_pratica(self, s, m, p, conferma, oggi):
        return self._ok({'tipo': 'apri', 'key': m['key'], 'pratica_id': (p or {}).get('id')})


def modulo_feed_nota():
    """I comandi del feed sono `_api_mail_feed*`: li raccoglie da_assistente nel dominio «posta»."""
    return ('mail_feed', 'mail_feed_viste', 'mail_feed_perche', 'mail_feed_feedback', 'mail_feed_azione')

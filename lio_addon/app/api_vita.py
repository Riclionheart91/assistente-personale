"""Ciclo di vita delle pratiche e proattivita': mixin di Assistant. La logica pura sta in vita_pratiche.py.

Cosa fa:
- prove di completamento: chiude da sola (e avvisa) solo quando l'hai deciso TU (bolletta segnata pagata/ignorata);
  quando la prova e' indiretta (ricevuta, uscita in Wallet, risposta inviata, scadenza passata) propone «chiudo?»;
- pratiche ferme: nota, proposta, riepilogo; dopo molti giorni propone di archiviarle;
- «prossima azione» sempre scritta per ogni pratica;
- comandi rapidi: Rimanda (pratica_rimanda), Delega (pratica_delega), Riapri (pratica_riapri, per annullare una chiusura);
- «Cosa farei ora» (schede ordinate per urgenza) e check-in serale: vedi persona.py e api_briefing.py.
Mai soldi, invii o cancellazioni: qui cambia solo lo stato delle pratiche."""
import json
import re
from datetime import datetime, timedelta

import vita_pratiche as VP
from core_base import extract_amounts

KV_CHIUSE = 'vita_chiuse'         # ultime pratiche chiuse da me con la prova (per il check-in serale e per annullare)
KV_GIORNO = 'vita_giorno'         # contatore delle notifiche proattive del giorno
PROATTIVE_MAX_DEFAULT = 3


class VitaMixin:
    # ------------------------------------------------------------ dati di contorno
    def _vita_kv(self, chiave, default):
        try:
            v = json.loads(self.db.kv_get(chiave) or 'null')
        except ValueError:
            v = None
        return v if isinstance(v, type(default)) else default

    def vita_tocca(self, pid):
        """Una tua azione sulla pratica (rimanda, delega, riapri): conta come attivita'."""
        self.db.kv_set('vita:%d' % pid, self.now().isoformat(timespec='seconds'))

    def _vita_tracce(self, p):
        t = [self.db.kv_get('vita:%d' % p['id'])]
        try:
            t.append((json.loads(self.db.kv_get('azione:%d' % p['id']) or 'null') or {}).get('quando'))
        except ValueError:
            pass
        for b in self.db.all('SELECT creata FROM bozze WHERE pratica_id=?', (p['id'],)):
            t.append(b['creata'])
        a = self._attesa_get(p['id']) if p['stato'] == 'in_attesa' else None
        if a:
            t.append(a.get('inviata'))
        return [x for x in t if x]

    def vita_giorni_fermi(self, p):
        return VP.giorni_fermi(p, self._vita_tracce(p), self.now().date())

    def _vita_bolletta(self, p):
        b = self.db.one('SELECT * FROM bollette WHERE msg_key=? ORDER BY id DESC', (p['msg_key'],)) if p.get('msg_key') else None
        if b:
            return b
        if p.get('importo') and p.get('scadenza'):
            return self.db.one('SELECT * FROM bollette WHERE importo=? AND scadenza=? ORDER BY id DESC',
                               (p['importo'], str(p['scadenza'])[:10]))
        return None

    def _vita_ricevute(self, oggi, giorni=45):
        """Ricevute di pagamento arrivate di recente: [{importo, oggetto, ricevuto}]. Solo mittente, importo e oggetto."""
        dal = (oggi - timedelta(days=giorni)).isoformat()
        out = []
        for m in self.db.all("SELECT oggetto, ricevuto, corpo, meta FROM messaggi WHERE substr(ricevuto,1,10)>=? "
                             "AND COALESCE(categoria,'') NOT IN ('cestinata','duplicato') ORDER BY ricevuto DESC LIMIT 400", (dal,)):
            if not VP.e_ricevuta_pagamento(m['oggetto']):
                continue
            imp = None
            try:
                imp = ((json.loads(m['meta'] or '{}') or {}).get('ricevuta') or {}).get('importo')
            except ValueError:
                pass
            if imp is None:
                v = extract_amounts('%s\n%s' % (m['oggetto'] or '', (m['corpo'] or '')[:1500]))
                imp = v[0] if v else None
            out.append({'importo': imp, 'oggetto': (m['oggetto'] or '')[:100], 'ricevuto': m['ricevuto']})
        return out

    def _vita_movimenti(self, oggi):
        try:
            import controlli_soldi
            return controlli_soldi.movimenti_spesa(self, oggi)
        except Exception as e:
            self.log('vita movimenti: %s' % type(e).__name__)
            return []

    def _vita_risposta_inviata(self, p):
        m = self.db.one('SELECT mittente_addr FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
        a = str(m.get('mittente_addr') or '').strip().lower()
        if '@' not in a:
            return False
        return self.db.one('SELECT 1 x FROM inviate WHERE addr=? AND quando>=?', (a, p['creata'] or '')) is not None

    def _vita_titolo_ricevuta(self, p):
        m = self.db.one('SELECT oggetto FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
        return VP.e_ricevuta_pagamento(m.get('oggetto') or p.get('titolo'))

    # ------------------------------------------------------------ prove
    def vita_prove(self, con_wallet=True, scaduta_giorni=None):
        """[(pratica, prova)] per le pratiche aperte con una prova di completamento. Un'uscita di Wallet vale per una pratica sola."""
        oggi = self.now().date()
        movs = self._vita_movimenti(oggi) if con_wallet else []
        ricevute = self._vita_ricevute(oggi)
        usati, out = set(), []
        for p in self.open_pratiche():
            if p['stato'] == 'in_attesa':
                continue
            movs_liberi = [m for m in movs if id(m) not in usati]
            ric = None
            if p['importo']:
                ric = next((r for r in ricevute if r['importo'] is not None and abs(float(r['importo']) - float(p['importo'])) <= 0.02
                            and (r['ricevuto'] or '') > (p['creata'] or '')), None)
            pr = VP.prova_completamento(p, oggi, bolletta=self._vita_bolletta(p), movimenti=movs_liberi,
                                        risposta_inviata=self._vita_risposta_inviata(p), ricevuta=ric,
                                        proprio_ricevuta=self._vita_titolo_ricevuta(p), scaduta_giorni=scaduta_giorni)
            if pr:
                if pr.get('movimento') is not None:
                    usati.add(id(pr['movimento']))
                out.append((p, pr))
        return out

    def vita_chiudi_con_prova(self, p, prova):
        """Chiude (e ricorda perche') una pratica con prova ALTA. Annullabile con pratica_riapri."""
        self.close_pratica(p['id'], reg=False)
        self._annota(p['id'], 'chiusa_prova', None)
        self.registra('pratica_chiusa_prova', '%s (#%s): %s' % (p['titolo'][:80], p['id'], prova['motivo']))
        lista = self._vita_kv(KV_CHIUSE, [])
        lista.append({'id': p['id'], 'titolo': p['titolo'][:80], 'motivo': prova['motivo'],
                      'quando': self.now().isoformat(timespec='seconds')})
        self.db.kv_set(KV_CHIUSE, json.dumps(lista[-30:], ensure_ascii=False))

    def vita_chiusure_alte(self):
        """Chiude le pratiche con prova ALTA (l'hai deciso tu). Ritorna quante. Le prove medie restano proposte."""
        n = 0
        for p, pr in self.vita_prove(con_wallet=False):
            if pr['livello'] == 'alta':
                self.vita_chiudi_con_prova(p, pr)
                n += 1
        return n

    def vita_dopo_bolletta(self, bid):
        """Appena segni una bolletta pagata (o da ignorare) la sua pratica si chiude: ritorna il testo per il pannello o None."""
        b = self.db.one('SELECT * FROM bollette WHERE id=?', (bid,))
        if not b or b['stato'] not in ('pagata', 'ignorata'):
            return None
        pr = None
        if b['msg_key']:
            pr = self.pratiche.aperta_per_chiave(b['msg_key'])
        if not pr and b['importo'] and b['scadenza']:
            pr = self.pratiche.aperta_per_importo_scadenza(b['importo'], b['scadenza'])
        if not pr:
            return None
        prova = VP.prova_completamento(pr, self.now().date(), bolletta=b)
        if not prova or prova['livello'] != 'alta':
            return None
        self.vita_chiudi_con_prova(pr, prova)
        return 'Ho chiuso anche la pratica «%s».' % pr['titolo'][:60]

    # ------------------------------------------------------------ candidati per i controlli (proposte)
    def vita_candidati(self, soglie=None):
        """Cio' che merita una proposta: prove medie, pratiche ferme, scadute con importo non pagato, doppioni.
        Ogni voce: {tipo, p, prova?, giorni, escalation}."""
        s = dict(VP.SOGLIE)
        s.update(soglie or {})
        oggi = self.now().date()
        out, con_prova = [], set()
        for p, pr in self.vita_prove(scaduta_giorni=s['scaduta_giorni']):
            giorni = self.vita_giorni_fermi(p)
            if pr['livello'] == 'media':
                out.append({'tipo': 'prova', 'p': p, 'prova': pr, 'giorni': giorni, 'escalation': VP.escalation(giorni)})
                con_prova.add(p['id'])
        viste = {}
        for p in self.open_pratiche():
            if p['id'] in con_prova:
                continue
            giorni = self.vita_giorni_fermi(p)
            sc = VP._d(p['scadenza'])
            scaduta = sc is not None and sc < oggi
            if scaduta and p['importo'] and p['stato'] == 'da_fare' and (oggi - sc).days >= 3:
                out.append({'tipo': 'scaduta_importo', 'p': p, 'giorni': (oggi - sc).days, 'escalation': 3})
            elif VP.e_ferma(p, giorni, oggi, s):
                out.append({'tipo': 'ferma', 'p': p, 'giorni': giorni, 'escalation': VP.escalation(giorni, scaduta)})
            elif giorni >= 7 and not sc and p['stato'] == 'da_fare':
                out.append({'tipo': 'ferma_lieve', 'p': p, 'giorni': giorni, 'escalation': VP.escalation(giorni)})
            if p['importo'] and sc:
                m = self.db.one('SELECT mittente_addr FROM messaggi WHERE key=?', (p['msg_key'],)) or {}
                dom = str(m.get('mittente_addr') or '').rpartition('@')[2].lower()
                k = (str(p['scadenza'])[:10], float(p['importo']), dom)
                if dom and k in viste:
                    out.append({'tipo': 'doppia', 'p': viste[k], 'altra': p, 'giorni': giorni, 'escalation': 1})
                viste.setdefault(k, p)
        return out

    # ------------------------------------------------------------ comandi rapidi
    def _api_pratica_rimanda(self, args):
        """Rimanda una pratica: niente promemoria, schede e proposte per qualche giorno. La scadenza non cambia."""
        p, err = self._pid(args)
        if err:
            return err
        try:
            giorni = max(1, min(int(args.get('giorni', 1)), 30))
        except (TypeError, ValueError):
            return self._err('Giorni non validi.')
        fino = self.now() + timedelta(days=giorni)
        snz = self._lio_snoozati()
        for pre in ('scad', 'risp', 'ferma', 'prova', 'agen'):
            snz['%s:%d' % (pre, p['id'])] = fino.isoformat(timespec='seconds')
        self.db.kv_set('lio_snooze', json.dumps(snz))
        self.pratiche.segna_promemoria(p['id'], fino.date().isoformat())
        self.vita_tocca(p['id'])
        self.registra('pratica_rimandata', '%s (#%s) fino al %s' % (p['titolo'][:80], p['id'], fino.date().isoformat()))
        return self._ok({'msg': 'Te la riporto il %s.' % fino.strftime('%d/%m'), 'fino': fino.date().isoformat()})

    def _api_pratica_riapri(self, args):
        """Annulla una chiusura (la tua o quella fatta da me con una prova)."""
        try:
            pid = int(args.get('id'))
        except (TypeError, ValueError):
            return self._err('Identificativo non valido.')
        p = self.pratiche.get(pid)
        if not p:
            return self._err('Non trovo la pratica.')
        if p['stato'] != 'chiusa':
            return self._ok({'msg': 'E\' gia\' aperta.'})
        self.pratiche.riapri(pid, 'da_fare', azzera_promemoria=True)
        self.segna_riaperta(pid)
        self.vita_tocca(pid)
        self.registra('pratica_riaperta', '%s (#%s)' % (p['titolo'][:80], pid))
        lista = [x for x in self._vita_kv(KV_CHIUSE, []) if x.get('id') != pid]
        self.db.kv_set(KV_CHIUSE, json.dumps(lista, ensure_ascii=False))
        return self._ok({'msg': 'Pratica riaperta.'})

    def _api_pratica_delega(self, args):
        """Delega: avvisa la persona di casa (con il suo accesso) e mette la pratica «in attesa». Solo con la tua conferma."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per delegare.')
        p, err = self._pid(args)
        if err:
            return err
        fn = getattr(self, 'delega_fn', None)
        if not callable(fn):
            return self._err('Non c\'e\' nessuno a cui delegare: aggiungi una persona in Impostazioni.')
        testo = VP.prossima_azione(p, self.now().date(), giorni=0)
        try:
            n = fn(p['titolo'][:80], testo[:140])
        except Exception as e:
            self.log('delega errore: %s' % type(e).__name__)
            n = 0
        if not n:
            return self._err('Non sono riuscito ad avvisare nessuno (notifiche spente o nessun telefono collegato).')
        self.pratiche.metti_in_attesa(p['id'], self.now().date().isoformat())
        self.db.kv_set('delega:%d' % p['id'], json.dumps({'quando': self.now().isoformat(timespec='seconds')}))
        self.vita_tocca(p['id'])
        self.registra('pratica_delegata', '%s (#%s)' % (p['titolo'][:80], p['id']))
        return self._ok({'msg': 'Delegata: l\'ho avvisata.', 'avvisati': n})

    def _api_vita_stato(self, args):
        """Per Oggi e Impostazioni: chiuse da me di recente (con «annulla») e quante proposte sulle pratiche."""
        chiuse = self._vita_kv(KV_CHIUSE, [])
        dal = (self.now() - timedelta(days=3)).isoformat(timespec='seconds')
        return self._ok({'chiuse_di_recente': [x for x in chiuse if x.get('quando', '') >= dal][-5:],
                         'ultimo_giro': self.db.kv_get('vita_ultimo_giro') or None,
                         'proattive_oggi': self._vita_conta_oggi(), 'proattive_max': self._vita_max()})

    # ------------------------------------------------------------ limiti proattivi
    def _vita_max(self):
        try:
            return max(0, min(10, int(self.setting('proattive_max_giorno'))))
        except (TypeError, ValueError):
            return PROATTIVE_MAX_DEFAULT

    def _vita_conta_oggi(self):
        d = self._vita_kv(KV_GIORNO, {})
        return int(d.get('n', 0)) if d.get('giorno') == self.now().date().isoformat() else 0

    def vita_puo_avvisare(self):
        return self.setting('pratiche_proattive') and self._vita_conta_oggi() < self._vita_max()

    def vita_ho_avvisato(self):
        oggi = self.now().date().isoformat()
        self.db.kv_set(KV_GIORNO, json.dumps({'giorno': oggi, 'n': self._vita_conta_oggi() + 1}))

    # ------------------------------------------------------------ check-in serale
    def vita_checkin_sera(self, massimo=3):
        """Poche righe per la sera: cosa ho chiuso da solo e cosa proporrei di chiudere o rimandare. [] se non c'e' niente."""
        oggi = self.now().date().isoformat()
        righe, cand = [], []
        chiuse = [x for x in self._vita_kv(KV_CHIUSE, []) if str(x.get('quando', ''))[:10] == oggi]
        if chiuse:
            righe.append('Ho chiuso: ' + ', '.join('%s (%s)' % (x['titolo'][:40], x['motivo'].rstrip('.')[:50]) for x in chiuse[:2])
                         + (' e altre %d' % (len(chiuse) - 2) if len(chiuse) > 2 else '') + '.')
        try:
            for c in self.vita_candidati():
                if c['tipo'] in ('prova', 'ferma', 'scaduta_importo') and c['p']['stato'] != 'chiusa':
                    cand.append(c)
        except Exception as e:
            self.log('check-in sera: %s' % type(e).__name__)
        cand.sort(key=lambda c: (-c['escalation'], -c['giorni']))
        snz = self._lio_snoozati()
        cand = [c for c in cand if 'prova:%d' % c['p']['id'] not in snz and 'ferma:%d' % c['p']['id'] not in snz][:massimo]
        for c in cand:
            righe.append('%s: %s' % (c['p']['titolo'][:50], (c.get('prova') or {}).get('motivo') or VP.scheda_ferma_testo(c['p'], c['giorni'])))
        return righe, [c['p']['id'] for c in cand]

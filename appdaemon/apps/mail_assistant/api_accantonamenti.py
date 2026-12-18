"""Accantonamenti: una percentuale dello stipendio del mese messa da parte in un salvadanaio di Wallet.

Mixin di Assistant. Lo stipendio e' l'entrata 'nomina' del periodo di budget (dal 27); niente giroconti ne' ricariche
dei salvadanai. Ogni accantonamento ha nome, %, salvadanaio (conto Wallet) e categoria. La registrazione su Wallet
(movimento positivo sul salvadanaio) avviene solo con conferma e una sola volta per mese."""
import json
import re
import uuid
from datetime import timedelta
from core_base import inizio_periodo, periodo_budget, sanitize

KV = 'accantonamenti'
KV_FATTI = 'accantonamenti_fatti'
_NO_CAT = ('transfer', 'salvadanaio')
_PAROLE_STIP = ('nomina', 'stipendio', 'salary', 'payroll', 'wage')


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class AccantonamentiMixin:
    def _acc_lista(self):
        try:
            v = json.loads(self.db.kv_get(KV) or '[]')
        except ValueError:
            v = []
        return v if isinstance(v, list) else []

    def _acc_fatti(self):
        try:
            v = json.loads(self.db.kv_get(KV_FATTI) or '{}')
        except ValueError:
            v = {}
        return v if isinstance(v, dict) else {}

    def _acc_stipendio(self, anno, mese):
        """(importo, data) dello stipendio del periodo, None se non e' ancora arrivato."""
        dal = inizio_periodo(anno, mese)
        al = inizio_periodo(anno + (mese == 12), mese % 12 + 1)
        recs = self.wallet.records((dal - timedelta(days=3)).isoformat(), al.isoformat())
        scelte = []
        for r in recs:
            amt = _num(r.get('amount') if not isinstance(r.get('amount'), dict) else r['amount'].get('value'))
            if amt is None or amt < 500:
                continue
            cat = str((r.get('category') or {}).get('name') or r.get('categoryName') or '').lower()
            if any(cat.startswith(x) for x in _NO_CAT):
                continue
            if r.get('transfer'):
                continue
            testo = ('%s %s' % (r.get('note') or '', r.get('counterParty') or '')).lower()
            if any(p in testo for p in _PAROLE_STIP) or cat.startswith(('wage', 'income')):
                scelte.append((str(r.get('recordDate') or '')[:10], amt))
        if not scelte:
            return None
        scelte.sort()
        # il mese ha una sola nomina: se ce ne sono piu' (arretrati) si sommano quelle dello stesso giorno piu' recente
        data = scelte[-1][0]
        return round(sum(a for d, a in scelte if d == data), 2), data

    def _api_accantonamenti(self, args):
        lista = self._acc_lista()
        a, m, dal, al = periodo_budget(self.now().date())
        mese = '%04d-%02d' % (a, m)
        stip = None
        if self._wallet_ok():
            try:
                stip = self._acc_stipendio(a, m)
            except Exception as e:
                self.log('accantonamenti stipendio: %s' % e)
        fatti = self._acc_fatti().get(mese, {})
        out = []
        for x in lista:
            imp = round(stip[0] * x['perc'] / 100.0, 2) if stip else None
            out.append(dict(x, importo=imp, fatto=x['id'] in fatti, fatto_importo=(fatti.get(x['id']) or {}).get('importo')))
        conti = []
        if self._wallet_ok():
            try:
                conti = [{'id': c['id'], 'nome': c['nome']} for c in self._wallet_conti()
                         if not c['arch'] and c['nome'].lower() in self.WALLET_SALVADANAI]
            except Exception:
                conti = []
        tot = round(sum(x['perc'] for x in lista), 2)
        return self._ok({'mese': mese, 'stipendio': stip[0] if stip else None, 'stipendio_data': stip[1] if stip else None,
                         'voci': out, 'totale_perc': tot,
                         'totale_importo': round(stip[0] * tot / 100.0, 2) if stip else None, 'salvadanai': conti})

    def _api_accantonamento_salva(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per salvare un accantonamento.')
        nome = sanitize(str(args.get('nome') or ''))[:40].strip()
        perc = _num(args.get('perc'))
        if not nome:
            return self._err('Scrivi un nome.')
        if perc is None or not (0 < perc <= 100):
            return self._err('La percentuale deve essere tra 0 e 100.')
        lista = self._acc_lista()
        aid = str(args.get('id') or '')
        voce = {'id': aid or uuid.uuid4().hex[:10], 'nome': nome, 'perc': round(perc, 2),
                'conto': str(args.get('conto') or '')[:80], 'conto_nome': sanitize(str(args.get('conto_nome') or ''))[:60],
                'categoria': str(args.get('categoria') or '')[:80]}
        altri = sum(x['perc'] for x in lista if x['id'] != voce['id'])
        if altri + voce['perc'] > 100:
            return self._err('In totale non puoi superare il 100% dello stipendio.')
        if aid and any(x['id'] == aid for x in lista):
            lista = [voce if x['id'] == aid else x for x in lista]
        else:
            if len(lista) >= 20:
                return self._err('Troppi accantonamenti.')
            lista.append(voce)
        self.db.kv_set(KV, json.dumps(lista))
        return self._ok({'id': voce['id']})

    def _api_accantonamento_elimina(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per eliminare un accantonamento.')
        aid = str(args.get('id') or '')
        self.db.kv_set(KV, json.dumps([x for x in self._acc_lista() if x['id'] != aid]))
        return self._ok({})

    def _api_accantonamenti_registra(self, args):
        """Scrive su Wallet i movimenti dei salvadanai per gli accantonamenti scelti (ids) del mese. Serve conferma."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        if not self._wallet_ok():
            return self._err('Wallet non collegato.')
        a, m, _dal, _al = periodo_budget(self.now().date())
        mese = '%04d-%02d' % (a, m)
        try:
            stip = self._acc_stipendio(a, m)
        except Exception as e:
            return self._err(self._wallet_scrittura_errore(e))
        if not stip:
            return self._err('Lo stipendio di questo mese non e\' ancora arrivato.')
        ids = {str(i) for i in (args.get('ids') or [])}
        fatti = self._acc_fatti()
        gia = fatti.get(mese, {})
        da_fare = [x for x in self._acc_lista() if x['id'] in ids and x['id'] not in gia]
        if not da_fare:
            return self._err('Niente da registrare (gia\' fatti o non scelti).')
        if any(not x.get('conto') for x in da_fare):
            return self._err('Scegli il salvadanaio per ogni accantonamento.')
        oggi = self.now().date().isoformat()
        items = [{'accountId': x['conto'], 'amount': round(stip[0] * x['perc'] / 100.0, 2), 'recordDate': oggi,
                  'categoryId': x.get('categoria') or None, 'note': 'Accantonamento %s %s%%' % (x['nome'], ('%g' % x['perc']))}
                 for x in da_fare]
        try:
            self.wallet.create_records(items)
        except Exception as e:
            return self._err(self._wallet_scrittura_errore(e))
        for x, it in zip(da_fare, items):
            gia[x['id']] = {'importo': it['amount'], 'data': oggi}
        fatti[mese] = gia
        for k in sorted(fatti)[:-6]:
            fatti.pop(k)
        self.db.kv_set(KV_FATTI, json.dumps(fatti))
        self._wallet_svuota_cache()
        return self._ok({'registrati': len(items), 'totale': round(sum(i['amount'] for i in items), 2)})

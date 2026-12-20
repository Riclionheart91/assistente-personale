"""«Cosa so di te»: comandi `memoria_*`. Mixin di MailAssistant; il motore sta in memoria.py (condiviso con persona.py).
Ogni scrittura vuole la tua conferma; i dati personali passano da un'anteprima; password, PIN e dati sensibili non si salvano."""
import json

import memoria as MEM
from moduli import Comando, Modulo, LETTURA, SCRITTURA


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class MemoriaMixin:
    def _m(self):
        return self.assistant._mem()

    def _mem_derivate(self):
        """Cio' che Lio ha imparato per altre strade, in sola lettura (si corregge dove e' nato)."""
        out = []
        try:
            for r in json.loads(self.db.kv_get('memorie') or '[]')[-20:]:
                out.append({'id': 'bozza:' + str(r.get('id')), 'testo': str(r.get('regola') or '')[:200], 'cat': 'regole', 'fonte': 'correzioni delle bozze', 'sola_lettura': True})
        except (ValueError, AttributeError):
            pass
        try:
            for r in self.db.all("SELECT k, v FROM kv WHERE k LIKE 'feed_fb:%'")[:40]:
                v = json.loads(r['v'] if isinstance(r, dict) else r[1] or '{}')
                if int(v.get('non_utile') or 0) >= 3:
                    ind = (r['k'] if isinstance(r, dict) else r[0])[8:]
                    out.append({'id': 'feed:' + ind, 'testo': 'Le mail di %s di solito non ti servono' % ind[:80], 'cat': 'mittenti', 'fonte': 'Feed', 'sola_lettura': True})
        except Exception:      # noqa: BLE001
            pass
        return out

    def memoria_elenco(self, args=None):
        m = self._m()
        per = m.per_categoria(self._mem_derivate())
        return _ok({'categorie': [{'cat': c, 'nome': MEM.NOMI[c], 'voci': per[c]} for c in MEM.CATEGORIE if per[c]],
                    'tutte_le_categorie': [{'cat': c, 'nome': MEM.NOMI[c]} for c in MEM.CATEGORIE],
                    'esclusi': m.esclusi(), 'proposte': m.proposte(), 'totale': len(m.voci())})

    def memoria_aggiungi(self, args):
        a = args or {}
        m = self._m()
        v = m.valuta(a.get('testo'), a.get('cat'))
        if a.get('anteprima'):
            return _ok({'anteprima': v})
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        if v['esito'] == 'generica' and a.get('solo_generica') is True:
            # si salva la nota generica, mai la frase originale
            return self._mem_salva_generica(m, v)
        if v['esito'] == 'ok' and v.get('personale') and a.get('personale_ok') is not True:
            return _err('Contiene dati personali (contatti o indirizzi): guarda l\'anteprima e conferma.')
        voce, v2 = m.aggiungi(a.get('testo'), a.get('cat'))
        if not voce:
            return _err(v2.get('messaggio') or 'Scrivi una frase un po\' piu\' lunga.')
        self.registra('memoria', voce['testo'][:100])
        return _ok({'voce': voce})

    def _mem_salva_generica(self, m, v):
        voci = m.voci()
        voce = {'id': 'g' + str(len(voci)) + m._oggi().replace('-', ''), 'testo': v['testo'], 'cat': v['cat'], 'creato': m._oggi(), 'fonte': 'tu'}
        if not any(x['testo'] == voce['testo'] for x in voci):
            m._salva('mem_voci', voci + [voce])
            m._specchio()
        return _ok({'voce': voce})

    def memoria_modifica(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        voce, v = self._m().modifica(str(a.get('id') or ''), a.get('testo'), a.get('cat'))
        if not voce:
            return _err((v or {}).get('messaggio') or 'Non trovo questa voce o il testo non si puo\' salvare.')
        return _ok({'voce': voce})

    def memoria_dimentica(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        if not self._m().dimentica(str(a.get('id') or '')):
            return _err('Non trovo questa voce.')
        self.registra('memoria_eliminata', 'Voce dimenticata')
        return _ok({})

    def memoria_escludi(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        r = self._m().escludi(a.get('cosa'))
        if r is None:
            return _err('Scrivi cosa non devo ricordare (almeno 3 lettere).')
        return _ok(r)

    def memoria_escludi_togli(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        return _ok({'tolto': self._m().togli_esclusione(a.get('cosa'))})

    def memoria_proposta_accetta(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        voce = self._m().proposta_accetta(str(a.get('id') or ''))
        return _ok({'voce': voce}) if voce else _err('Non trovo questa proposta.')

    def memoria_proposta_ignora(self, args):
        a = args or {}
        return _ok({}) if self._m().proposta_ignora(str(a.get('id') or '')) else _err('Non trovo questa proposta.')

    def memoria_esporta(self, args=None):
        return _ok({'nome': 'cosa-so-di-te.md', 'testo': self._m().esporta()})

    def memoria_dimentica_tutto(self, args):
        a = args or {}
        if a.get('conferma') is not True or a.get('conferma2') is not True:
            return _err('Per dimenticare tutto servono due conferme.')
        n = self._m().dimentica_tutto()
        self.registra('memoria_eliminata', 'Dimenticato tutto (%d voci)' % n)
        return _ok({'dimenticate': n})


def modulo_memoria(app):
    c = Comando
    return Modulo('memoria', [
        c('memoria_elenco', app.memoria_elenco, LETTURA, descrizione='Cosa so di te, per categoria'),
        c('memoria_aggiungi', app.memoria_aggiungi, SCRITTURA, conferma=True, descrizione='Salva una cosa su di te (con anteprima)'),
        c('memoria_modifica', app.memoria_modifica, SCRITTURA, conferma=True, descrizione='Corregge una voce'),
        c('memoria_dimentica', app.memoria_dimentica, SCRITTURA, conferma=True, descrizione='Dimentica una voce, anche dai dati derivati'),
        c('memoria_escludi', app.memoria_escludi, SCRITTURA, conferma=True, descrizione='Non ricordare mai una cosa'),
        c('memoria_escludi_togli', app.memoria_escludi_togli, SCRITTURA, conferma=True, descrizione='Toglie un divieto di ricordare'),
        c('memoria_proposta_accetta', app.memoria_proposta_accetta, SCRITTURA, conferma=True, descrizione='Accetta una cosa che Lio propone di ricordare'),
        c('memoria_proposta_ignora', app.memoria_proposta_ignora, SCRITTURA, descrizione='Ignora una proposta'),
        c('memoria_esporta', app.memoria_esporta, LETTURA, descrizione='Esporta tutto in Markdown'),
        c('memoria_dimentica_tutto', app.memoria_dimentica_tutto, SCRITTURA, conferma=True, descrizione='Dimentica tutto (doppia conferma)'),
    ], 'Cosa so di te: la memoria di Lio, visibile e cancellabile')

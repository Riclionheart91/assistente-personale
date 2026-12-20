"""Comandi della personalita' di Lio. Cambiano solo il modo di parlare: mai conferme, permessi o anonimizzazione."""
import json

import personalita as PE
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV = 'personalita'


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class PersonalitaMixin:
    def _pers_cfg(self):
        try:
            return PE.valida(json.loads(self.db.kv_get(KV) or '{}'))
        except (ValueError, TypeError, PE.ErrorePersonalita):
            return dict(PE.DEFAULT)

    def _pers_sistema(self, sistema):
        try:
            return PE.applica(sistema, self._pers_cfg())
        except Exception:      # noqa: BLE001  (la personalita' non deve mai rompere una risposta)
            return sistema

    def personalita_stato(self, args=None):
        c = self._pers_cfg()
        return _ok({'config': c, 'predefinita': dict(PE.DEFAULT), 'toni': list(PE.TONI), 'lingue': PE.LINGUE,
                    'proattivita': list(PE.PROATTIVITA),
                    'nota': 'La personalita\' cambia solo il tono. Conferme, permessi e privacy restano uguali.'})

    def personalita_anteprima(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            c = PE.valida(dict(self._pers_cfg(), **{k: v for k, v in a.items() if k in PE.DEFAULT}))
        except PE.ErrorePersonalita as e:
            return _err(str(e))
        esempio = {'breve': 'Hai 2 scadenze questa settimana.', 'discorsivo': 'Questa settimana hai due scadenze: ti spiego quali sono e cosa conviene fare.',
                   'formale': 'La informo che questa settimana vi sono due scadenze.', 'amichevole': 'Ehi, questa settimana hai due scadenze: ci pensiamo insieme?'}[c['tono']]
        return _ok({'config': c, 'saluto': PE.saluto(c, 'Buongiorno'), 'esempio': '%s: %s' % (c['nome'], esempio)})

    def personalita_imposta(self, args=None):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la conferma.')
        try:
            c = PE.valida(dict(self._pers_cfg(), **{k: v for k, v in a.items() if k in PE.DEFAULT}))
        except PE.ErrorePersonalita as e:
            return _err(str(e))
        self.db.kv_set(KV, json.dumps(c, ensure_ascii=False))
        try:
            tetto = int(self.assistant.setting('proattive_max_giorno'))
        except Exception:      # noqa: BLE001
            tetto = 3
        return _ok({'config': c, 'tetto_proattivo': PE.tetto_proattivo(c, tetto)})

    def personalita_ripristina(self, args=None):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la conferma.')
        self.db.kv_set(KV, json.dumps(PE.DEFAULT))
        return _ok({'config': dict(PE.DEFAULT)})

    def personalita_da_frase(self, args=None):
        """«chiamati Rino», «sii piu' breve»: restituisce l'anteprima, NON applica. Applica solo personalita_imposta con conferma."""
        a = args if isinstance(args, dict) else {}
        cambi = PE.interpreta(a.get('testo'))
        if not cambi:
            return _ok({'capito': False})
        r = self.personalita_anteprima(cambi)
        if not r['ok']:
            return r
        return _ok({'capito': True, 'cambi': cambi, 'anteprima': r['data']})


def modulo_personalita(app):
    c = Comando
    return Modulo('personalita', [
        c('personalita_stato', app.personalita_stato, LETTURA, descrizione='Nome, tono, lingua e proattivita\' di Lio'),
        c('personalita_anteprima', app.personalita_anteprima, LETTURA, descrizione='Mostra come parlerebbe Lio con le scelte indicate'),
        c('personalita_da_frase', app.personalita_da_frase, LETTURA, descrizione='Capisce frasi come «chiamati Rino» e mostra l\'anteprima'),
        c('personalita_imposta', app.personalita_imposta, SCRITTURA, conferma=True, descrizione='Salva la personalita\' di Lio'),
        c('personalita_ripristina', app.personalita_ripristina, SCRITTURA, conferma=True, descrizione='Torna alla personalita\' predefinita'),
    ], 'Personalita\': nome, tono, lingua e proattivita\' di Lio (non cambia mai le regole di sicurezza)')

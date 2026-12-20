"""Comandi delle Idee: suggerimenti da dati locali, rinfrescati una volta al giorno. Qui non c'e' nessun invio verso l'esterno."""
import json
from datetime import datetime

import idee as ID
import personalita as PE
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_GIORNO, KV_SCARTATE, KV_FB, KV_USATE = 'idee_giorno', 'idee_scartate', 'idee_fb', 'idee_usate'


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class IdeeMixin:
    def _idee_kv(self, k):
        try:
            v = json.loads(self.db.kv_get(k) or '{}')
            return v if isinstance(v, dict) else {}
        except (ValueError, TypeError):
            return {}

    def _idee_oggi(self):
        return datetime.now().date()

    def _idee_snapshot(self, oggi):
        db = self.db
        snap = {}

        def prova(nome, f):
            try:
                snap[nome] = f()
            except Exception:      # noqa: BLE001  (una fonte rotta non toglie le altre)
                snap[nome] = [] if nome != 'mail_da_smistare' else 0
        prova('pratiche', lambda: db.all("SELECT id,titolo,scadenza,creata,ultimo_promemoria FROM pratiche WHERE (chiusa IS NULL OR chiusa='') AND COALESCE(stato,'') NOT IN ('chiusa','archiviata') LIMIT 100"))
        prova('bollette', lambda: db.all("SELECT id,fornitore,scadenza FROM bollette WHERE stato='da_pagare' LIMIT 50"))
        prova('documenti', lambda: db.all("SELECT id,titolo,categoria,data_doc FROM documenti WHERE lower(COALESCE(titolo,'')||' '||COALESCE(categoria,'')) LIKE '%garanzia%' LIMIT 50"))
        prova('mail_da_smistare', lambda: int((db.one("SELECT COUNT(*) n FROM messaggi WHERE categoria IS NULL OR categoria='' OR categoria='altro'") or {}).get('n') or 0))
        try:
            snap['contratti'] = self._contratti() if hasattr(self, '_contratti') else {}
        except Exception:      # noqa: BLE001
            snap['contratti'] = {}
        snap['ultimo_confronto_energia'] = db.kv_get('idee_ultimo_confronto_energia')
        try:
            snap['osservatori_utili'] = [str(o.get('nome') or o.get('titolo') or '') for o in (json.loads(db.kv_get('osservatori') or '[]') or [])
                                         if isinstance(o, dict) and o.get('suggerito')][:3]
        except (ValueError, TypeError):
            snap['osservatori_utili'] = []
        if getattr(self, '_membro', None):      # l'istanza personale non ha la Casa
            snap['scorte'] = []
        return snap

    def _idee_calcola(self):
        oggi = self._idee_oggi()
        try:
            n = PE.n_idee(self._pers_cfg())
        except Exception:      # noqa: BLE001
            n = ID.MAX_DEFAULT
        lista = ID.genera(self._idee_snapshot(oggi), oggi, self._idee_kv(KV_SCARTATE), self._idee_kv(KV_FB), self._idee_kv(KV_USATE), max_n=min(n, ID.MAX_DEFAULT))
        self.db.kv_set(KV_GIORNO, json.dumps({'giorno': oggi.isoformat(), 'idee': lista}, ensure_ascii=False))
        return lista

    def idee_elenco(self, args=None):
        a = args if isinstance(args, dict) else {}
        c = self._idee_kv(KV_GIORNO)
        if a.get('aggiorna') or c.get('giorno') != self._idee_oggi().isoformat():
            return _ok({'idee': self._idee_calcola(), 'aggiornate': True})
        scartate = self._idee_kv(KV_SCARTATE)
        return _ok({'idee': [i for i in c.get('idee', []) if i.get('id') not in scartate], 'aggiornate': False})

    def idee_scarta(self, args=None):
        a = args if isinstance(args, dict) else {}
        iid = str(a.get('id') or '')[:80]
        if not iid:
            return _err('Idea non indicata.')
        tipo = str(a.get('tipo') or iid.split(':')[0])[:40]
        sc, fb = self._idee_kv(KV_SCARTATE), self._idee_kv(KV_FB)
        sc[iid] = self._idee_oggi().isoformat()
        fb[tipo] = int(fb.get(tipo, 0)) + 1
        self.db.kv_set(KV_SCARTATE, json.dumps(sc))
        self.db.kv_set(KV_FB, json.dumps(fb))
        return _ok({'scartata': iid, 'idee': self._idee_calcola()})

    def idee_usa(self, args=None):
        """Segna che l'idea e' stata toccata (piu' utili in cima la prossima volta). Non esegue nulla: lo fa il pannello con i comandi normali."""
        a = args if isinstance(args, dict) else {}
        tipo = str(a.get('tipo') or '')[:40]
        if not tipo:
            return _err('Tipo non indicato.')
        us = self._idee_kv(KV_USATE)
        us[tipo] = int(us.get(tipo, 0)) + 1
        self.db.kv_set(KV_USATE, json.dumps(us))
        return _ok({'tipo': tipo})

    def idee_dimentica_scarti(self, args=None):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la conferma.')
        for k in (KV_SCARTATE, KV_FB):
            self.db.kv_set(k, '{}')
        return _ok({'idee': self._idee_calcola()})


def modulo_idee(app):
    c = Comando
    return Modulo('idee', [
        c('idee_elenco', app.idee_elenco, LETTURA, descrizione='Idee utili del giorno, da dati locali'),
        c('idee_scarta', app.idee_scarta, SCRITTURA, descrizione='«Non mi interessa»: non si ripropone per 30 giorni'),
        c('idee_usa', app.idee_usa, SCRITTURA, descrizione='Segna un\'idea come usata'),
        c('idee_dimentica_scarti', app.idee_dimentica_scarti, SCRITTURA, conferma=True, descrizione='Riparte da zero con le idee scartate'),
    ], 'Idee: suggerimenti locali, nessun invio all\'esterno')

"""Comandi delle pagine condivisibili: scegli una fonte, guarda l'ANTEPRIMA di cio' che uscira' (gia' mascherato), conferma, ricevi il link una volta sola.

Lio non pubblica nulla da solo e non apre porte: la pagina e' servita dal server delle persone (`/p/<token>`), raggiungibile solo
come l'hai esposta tu (Tailscale Serve). Il link pubblico (Funnel) esiste solo se lo accendi tu E accendi l'opzione in Lio.
Il testo passa dall'anonimizzazione (fail-closed): dati di salute, identita' o banca = niente pagina."""
import base64
import json
import re
from datetime import datetime

import anonimizza as AN
import pagine as PG
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_BASE = 'pagine_base_url'
KV_LIVELLO = 'pagine_livello'
KV_TTL = 'pagine_ttl'
RIVELABILI = ('NOME', 'INDIRIZZO', 'TEL', 'IMPORTO')
FONTI = ('libreria', 'pratica', 'spese', 'acquisti', 'casa', 'testo')
_RX_SEG = re.compile(r'\[([A-Z]+)_(\d+)\]')


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _txt(v):
    return str(v if v is not None else '').strip()


def base_valida(url):
    u = _txt(url).rstrip('/')
    if not u:
        return ''
    if not re.match(r'^https://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?$', u):
        raise ValueError('L\'indirizzo di base deve iniziare con https:// (per esempio quello di Tailscale Serve).')
    return u


class PagineMixin:
    def _pg(self):
        p = self.__dict__.get('_pagine_obj')
        if p is None:
            p = PG.Pagine(self.db.kv_get, self.db.kv_set)
            self.__dict__['_pagine_obj'] = p
        return p

    def _pg_livello(self):
        v = _txt(self.db.kv_get(KV_LIVELLO)) or AN.RIGOROSO
        return v if v in AN.LIVELLI else AN.RIGOROSO

    # ----- fonti: tutte restituiscono (titolo, testo) o alzano ValueError con un messaggio chiaro
    def _pg_fonte(self, fonte, ref, testo_libero='', titolo_libero=''):
        if fonte == 'testo':
            if not _txt(testo_libero):
                raise ValueError('Scrivi il testo della pagina.')
            return _txt(titolo_libero) or 'Scheda di Lio', _txt(testo_libero)
        try:
            if fonte == 'libreria':
                r = self._lib().scarica(_txt(ref))
                if not r:
                    raise ValueError('Non trovo questo file.')
                return r.get('titolo') or 'Scheda di Lio', r.get('testo') or ''
            if fonte == 'pratica':
                p = self.pratiche.get(int(ref))
                if not p:
                    raise ValueError('Non trovo questa pratica.')
                p = dict(p)
                righe = ['**Stato:** %s' % _txt(p.get('stato'))]
                for k, et in (('scadenza', 'Scadenza'), ('importo', 'Importo'), ('azione', 'Da fare'), ('priorita', 'Priorità'), ('note', 'Note')):
                    if _txt(p.get(k)):
                        righe.append('**%s:** %s' % (et, _txt(p.get(k))))
                return _txt(p.get('titolo')) or 'Pratica', '\n\n'.join(righe)
            if fonte == 'spese':
                oggi = datetime.now()
                m = re.match(r'^(\d{4})-(\d{2})$', _txt(ref))
                anno, mese = (int(m.group(1)), int(m.group(2))) if m else (oggi.year, oggi.month)
                s = self.wallet_spese(anno, mese)
                righe = ['**Totale:** %s' % s.get('totale'), '', '| Categoria | Importo |', '| --- | --- |']
                for c in (s.get('categorie') or [])[:40]:
                    righe.append('| %s | %s |' % (_txt(c.get('nome')).replace('|', '/'), _txt(c.get('importo')) + ' €'))
                return 'Spese del mese %s' % _txt(s.get('mese')), '\n'.join(righe)
            if fonte == 'acquisti':
                d = self.acquisti_lista({})
                righe = []
                for x in (d.get('lista') or [])[:80]:
                    r = '- %s' % _txt(x.get('nome'))
                    if _txt(x.get('nota')):
                        r += ' (%s)' % _txt(x.get('nota'))
                    righe.append(r)
                if not righe:
                    raise ValueError('La lista acquisti è vuota.')
                return 'Lista acquisti', '\n'.join(righe)
            if fonte == 'casa':
                d = self.casa_elenco({})['data']
                righe = []
                for g in d.get('gruppi') or []:
                    righe.append('## %s' % _txt(g.get('area')))
                    for dom in g.get('domini') or []:
                        for e in dom.get('entita') or []:
                            if e.get('consentita') and not e.get('sensibile'):
                                righe.append('- %s: %s' % (_txt(e.get('nome')), _txt(e.get('stato'))))
                if not righe:
                    raise ValueError('Non ho entità della casa consentite da mostrare.')
                return 'Riepilogo casa', '\n'.join(righe)
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            raise ValueError('Non riesco a leggere questa fonte (%s).' % type(e).__name__)
        raise ValueError('Fonte non valida.')

    def _pg_prepara(self, a, pubblica=False):
        """-> dict con titolo, testo FINALE (mascherato, con le sole rivelazioni ammesse), audit, impronta."""
        fonte = _txt(a.get('fonte'))
        if fonte not in FONTI:
            raise ValueError('Fonte non valida.')
        titolo, testo = self._pg_fonte(fonte, a.get('ref'), a.get('testo'), a.get('titolo'))
        livello = AN.RIGOROSO if pubblica else self._pg_livello()
        an = AN.Anonimizzatore(livello)
        try:
            tm = an.maschera(testo)
            tt = an.maschera(titolo)
        except AN.SoloLocale:
            raise ValueError('Questo contenuto ha dati di salute, di identità o bancari: non lo trasformo in una pagina condivisa.')
        except AN.ErroreAnonimizzazione:
            raise ValueError('Non riesco a mascherare in modo sicuro questo contenuto: non creo la pagina.')
        rivela = [] if pubblica else [c for c in (a.get('rivela') or []) if c in RIVELABILI]
        mappa = an.mappa

        def sost(m):
            return mappa.get(m.group(0), m.group(0)) if m.group(1) in rivela else m.group(0)
        finale = _RX_SEG.sub(sost, tm)
        titolo_f = _RX_SEG.sub(sost, tt)
        return {'titolo': titolo_f, 'testo': finale, 'fonte': fonte, 'audit': an.audit(), 'rivela': rivela, 'livello': livello,
                'rivelabili': sorted({k.split('_')[0][1:] for k in mappa if k.split('_')[0][1:] in RIVELABILI}),
                'impronta': PG.impronta_contenuto(titolo_f, finale)}

    # ----- comandi
    def pagine_elenco(self, args=None):
        return _ok({'pagine': self._pg().elenco(), 'pubbliche': self._pg().pubbliche_attive(), 'base_url': _txt(self.db.kv_get(KV_BASE)),
                    'livello': self._pg_livello(), 'ttl': int(_txt(self.db.kv_get(KV_TTL)) or PG.TTL_DEFAULT)})

    def pagine_fonti(self, args=None):
        out = {'libreria': [], 'pratiche': [], 'fonti': list(FONTI)}
        try:
            self._lib_sincronizza()
            out['libreria'] = [{'id': v['id'], 'titolo': v.get('titolo')} for v in self._lib().elenco()[:50]]
        except Exception:  # noqa: BLE001
            pass
        try:
            out['pratiche'] = [{'id': p['id'], 'titolo': p['titolo']} for p in self.pratiche.aperte()[:50]]
        except Exception:  # noqa: BLE001
            pass
        return _ok(out)

    def pagine_anteprima(self, args):
        a = args if isinstance(args, dict) else {}
        try:
            d = self._pg_prepara(a, pubblica=bool(a.get('pubblica')))
        except ValueError as e:
            return _err(str(e))
        return _ok(d)

    def pagine_crea(self, args):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita per creare il link.')
        pubblica = bool(a.get('pubblica'))
        if pubblica and not (self._pg().pubbliche_attive() and a.get('conferma_pubblica') is True):
            return _err('Le pagine pubbliche sono spente: accendile in Impostazioni e conferma di nuovo.')
        try:
            d = self._pg_prepara(a, pubblica=pubblica)
        except ValueError as e:
            return _err(str(e))
        if _txt(a.get('impronta')) != d['impronta']:
            return _err('Il contenuto è cambiato: rivedi l\'anteprima prima di creare il link.')
        try:
            base = base_valida(self.db.kv_get(KV_BASE) or self.args.get('pagine_base_url'))
        except ValueError as e:
            return _err(str(e))
        if not base:
            return _err('Prima imposta l\'indirizzo di base per i link (di solito quello di Tailscale Serve).')
        try:
            ttl = a.get('giorni') or _txt(self.db.kv_get(KV_TTL)) or PG.TTL_DEFAULT
            voce, token = self._pg().crea(d['titolo'], d['testo'], d['fonte'], ttl, pubblica)
        except ValueError as e:
            return _err(str(e))
        self.registra('pagina_creata', '%s · %s · %s' % (d['fonte'], voce['scade'][:10], 'pubblica' if pubblica else 'privata'))
        return _ok({'id': voce['id'], 'scade': voce['scade'], 'link': '%s/p/%s' % (base, token), 'pubblica': pubblica,
                    'nota': 'Il link si vede solo adesso: copialo o condividilo ora.'})

    def pagine_revoca(self, args):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma per revocare.')
        if a.get('tutte') is True:
            n = self._pg().revoca_tutte()
            self.registra('pagina_revocata', 'tutte (%d)' % n)
            return _ok({'revocate': n})
        if not self._pg().revoca(_txt(a.get('id'))):
            return _err('Non trovo questa pagina.')
        self.registra('pagina_revocata', _txt(a.get('id')))
        return _ok({'revocate': 1})

    def pagine_config(self, args):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma per cambiare le impostazioni delle pagine.')
        if 'base_url' in a:
            try:
                self.db.kv_set(KV_BASE, base_valida(a.get('base_url')))
            except ValueError as e:
                return _err(str(e))
        if 'livello' in a:
            if a['livello'] not in AN.LIVELLI:
                return _err('Livello non valido.')
            self.db.kv_set(KV_LIVELLO, a['livello'])
        if 'ttl' in a:
            try:
                self.db.kv_set(KV_TTL, str(max(1, min(int(a['ttl']), PG.TTL_MAX))))
            except (ValueError, TypeError):
                return _err('Durata non valida.')
        if 'pubbliche' in a:
            if a['pubbliche'] and a.get('conferma_pubblica') is not True:
                return _err('Le pagine pubbliche si leggono da chiunque abbia il link, anche fuori dalla tua rete: serve una seconda conferma.')
            self._pg().imposta_pubbliche(bool(a['pubbliche']))
            self.registra('pagine_pubbliche', 'accese' if a['pubbliche'] else 'spente')
        return self.pagine_elenco()

    # ----- servire una pagina (GET /p/<token>): niente passa dai comandi del pannello
    def _pagine_get(self, percorso, intestazioni, ip):
        token = percorso[len('/p/'):].split('/')[0]
        stato, corpo, intest = self._pg().servi(token, intestazioni, ip)
        if stato == 404:
            r = self._pagine_membro(token, intestazioni, ip)
            if r is not None:
                return r
        return stato, corpo, intest

    def _pagine_membro(self, token, intestazioni, ip):
        """Se il link e' di una pagina dell'istanza personale (partner), la serve lei: stessa risposta e stessi controlli."""
        try:
            import istanza as IS
            porta, segreto = self.args.get('istanza_porta'), self.args.get('istanza_segreto')
            if not porta or len(str(segreto or '')) < IS.SEGRETO_MIN:
                return None
            fun = bool(intestazioni is not None and intestazioni.get('Tailscale-Funnel-Request'))
            res, st = IS.chiama_istanza(porta, segreto, 'pagine_servi', {'token': token, 'funnel': fun, 'ip': str(ip)[:45]}, timeout=10)
            if st != 200 or not res.get('ok') or not isinstance(res.get('data'), dict):
                return None
            d = res['data']
            if int(d.get('stato') or 404) != 200:
                return None
            return 200, base64.b64decode(d['corpo']), PG.INTESTAZIONI
        except Exception:  # noqa: BLE001
            return None

    def pagine_servi_interno(self, args):
        """Solo dall'istanza di Riccardo (via /istanza). Non e' un comando del pannello."""
        a = args if isinstance(args, dict) else {}
        class _I:  # noqa: N801
            def __init__(s, f):
                s.f = f

            def get(s, k, d=None):
                return '1' if (s.f and k == 'Tailscale-Funnel-Request') else d
        stato, corpo, _ = self._pg().servi(_txt(a.get('token')), _I(bool(a.get('funnel'))), _txt(a.get('ip')))
        return _ok({'stato': stato, 'corpo': base64.b64encode(corpo).decode()}) if stato == 200 else _err('Non trovato.')


def modulo_pagine(app):
    c = Comando
    return Modulo('pagine', [
        c('pagine_elenco', app.pagine_elenco, LETTURA, descrizione='Elenco delle pagine condivise (stato, visite, scadenza), mai i link'),
        c('pagine_fonti', app.pagine_fonti, LETTURA, descrizione='Cosa si può trasformare in una pagina condivisa'),
        c('pagine_anteprima', app.pagine_anteprima, LETTURA, descrizione='Mostra esattamente cosa conterrebbe la pagina, già mascherato'),
        c('pagine_crea', app.pagine_crea, SCRITTURA, conferma=True, descrizione='Crea una pagina condivisa con link a scadenza'),
        c('pagine_revoca', app.pagine_revoca, SCRITTURA, conferma=True, descrizione='Revoca il link di una pagina condivisa'),
        c('pagine_config', app.pagine_config, SCRITTURA, conferma=True, descrizione='Impostazioni delle pagine condivise'),
    ], 'Pagine condivisibili: schede con link a scadenza e revocabile')

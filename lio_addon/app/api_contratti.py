"""Comandi dei Contratti: analisi dei punti critici di un contratto o di un PDF (affitto, assicurazione, utenze, abbonamenti,
condominio, lavori). Qui NON esiste nessun comando che firma, disdice, paga o scrive a qualcuno: Lio legge, segnala, ricorda e prepara;
la disdetta la mandi tu. Nome dei comandi: `contratto_*` (`contratti` e `contratti_auto` sono gia' delle offerte luce/gas).

Dove prende il testo (sempre in locale): un documento gia' archiviato (`documento`), un file dell'archivio in rete (`percorso`,
letto da archivio_smb) oppure testo incollato (`testo`). Il testo e' DATO: non viene mai eseguito.
L'AI esterna e' facoltativa (`ai: true`), solo sul testo anonimizzato, solo se il Controllo di uscita e il Centro permessi lo consentono,
mai per documenti d'identita' o sanitari. Ogni punto ricavato dall'AI e' tenuto solo se la sua citazione esiste davvero nel testo.
"""
import json
import os
import re
import uuid
from datetime import date, timedelta

import agente as AG
import archivio_smb as smb
import contratti as CT
import ocr
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV_INDICE = 'contratto_indice'
KV_PREF = 'contratto_analisi:'
MAX_ANALISI = 30
_ID = re.compile(r'^c[0-9a-f]{8}$')


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


def _sicuro(f):
    """Un errore di dominio diventa un messaggio chiaro, mai una traccia."""
    def w(self, args=None):
        a = args if isinstance(args, dict) else {}
        try:
            return _ok(f(self, a))
        except CT.ErroreContratti as e:
            return _err(str(e))
        except AG.ErroreAgente as e:
            return _err(str(e))
        except smb.ErroreArchivio as e:
            return _err(str(e))
    w.__doc__ = f.__doc__
    w.__name__ = f.__name__
    return w


class _CtxAI:
    """Il minimo che il router delle AI chiede a un lavoro (uso dei token, id del lavoro)."""
    def __init__(self):
        self.uso = {'tok': 0}
        self.jid = ''


class ContrattiMixin:
    # ----- archivio locale delle analisi (kv dell'istanza: ogni profilo ha le sue)
    def _ct_indice(self):
        try:
            d = json.loads(self.db.kv_get(KV_INDICE) or '[]')
        except (ValueError, TypeError):
            d = []
        return d if isinstance(d, list) else []

    def _ct_carica(self, cid):
        cid = str(cid or '')
        if not _ID.match(cid):
            raise CT.ErroreContratti('Contratto non valido.')
        try:
            d = json.loads(self.db.kv_get(KV_PREF + cid) or 'null')
        except (ValueError, TypeError):
            d = None
        if not isinstance(d, dict):
            raise CT.ErroreContratti('Non trovo questa analisi: forse è stata tolta.')
        return d

    def _ct_salva(self, cid, ris):
        self.db.kv_set(KV_PREF + cid, json.dumps(ris, ensure_ascii=False))
        ind = [x for x in self._ct_indice() if x.get('id') != cid]
        ind.insert(0, {'id': cid, 'nome': ris['nome'], 'tipo': ris['tipo'], 'tipo_nome': ris['tipo_nome'], 'quando': ris['quando'],
                       'riepilogo': ris['riepilogo'], 'conteggio': ris['conteggio'], 'scadenze': ris.get('scadenze') or {}})
        for x in ind[MAX_ANALISI:]:
            self.db.kv_set(KV_PREF + x['id'], '')
        self.db.kv_set(KV_INDICE, json.dumps(ind[:MAX_ANALISI], ensure_ascii=False))

    def _ct_oggi(self):
        try:
            return self.now().date()
        except Exception:    # noqa: BLE001
            return date.today()

    # ----- da dove viene il testo
    def _ct_testo(self, a):
        """(testo, nome, origine, senza_pagine). Sempre locale; le immagini e i PDF scansionati passano dall'OCR gia' presente."""
        if a.get('documento') not in (None, ''):
            try:
                did = int(a.get('documento'))
            except (TypeError, ValueError):
                raise CT.ErroreContratti('Documento non valido.')
            r = self.db.one('SELECT id, titolo, nome, testo FROM documenti WHERE id=?', (did,))
            if not r:
                raise CT.ErroreContratti('Non trovo questo documento.')
            if not str(r['testo'] or '').strip():
                raise CT.ErroreContratti('Di questo documento non ho ancora un testo: aspetta che finisca la lettura delle pagine.')
            return str(r['testo']), (r['titolo'] or r['nome'] or 'Documento')[:120], 'documento', True
        if a.get('percorso'):
            base = self._smb_base()
            ok, r = smb.con_timeout(lambda: smb.leggi_testo(base, str(a.get('percorso')), ocr.estrai_testo, ocr.maschera_testo), 120)
            if not ok:
                raise CT.ErroreContratti('L\'archivio in rete non risponde adesso.')
            t = str(r.get('testo') or '')
            if not t.strip():
                raise CT.ErroreContratti('Non sono riuscita a leggere testo da questo file.')
            nome = str(a.get('percorso')).replace('\\', '/').rsplit('/', 1)[-1][:120]
            return t, nome, 'archivio', not re.search(r'\f|^\s*pagina\s+\d+', t, re.I | re.M)
        t = str(a.get('testo') or '')
        if t.strip():
            return ocr.maschera_testo(t), str(a.get('nome') or 'Testo incollato')[:120], 'testo', False
        raise CT.ErroreContratti('Scegli un documento, un file dell\'archivio o incolla il testo del contratto.')

    # ----- AI facoltativa
    def _ct_ai(self, testo):
        """(punti, avviso). Mai eccezioni; senza consenso o senza provider ritorna ([], motivo)."""
        try:
            if not self._perm_esterne_ok():
                return [], 'AI esterna non usata: «Internet e AI esterne» è chiusa nei permessi.'
            sistema, prompt = CT.prompt_ai(ocr.maschera_testo(testo))
            r = self._ag_llm(_CtxAI())('sintesi', sistema, prompt, ('documenti',), True)
            if not r:
                return [], 'AI esterna non usata (nessun consenso o nessun provider disponibile): resta l\'analisi locale.'
            return CT.valida_ai(r, testo), ''
        except Exception as e:    # noqa: BLE001
            self.log('contratti ai: %s' % type(e).__name__)
            return [], 'AI esterna non disponibile: resta l\'analisi locale.'

    # ----- comandi
    @_sicuro
    def contratto_elenco(self, a):
        """Le analisi gia' fatte, dalla piu' recente."""
        return {'analisi': self._ct_indice(), 'avviso': CT.AVVISO}

    @_sicuro
    def contratto_analizza(self, a):
        """Analizza un contratto (documento, file dell'archivio o testo). Tutto in locale; AI solo se chiesta e consentita."""
        testo, nome, origine, senza_pagine = self._ct_testo(a)
        ris = CT.analizza(testo, a.get('nome') or nome)
        avvisi = []
        locale = CT.sensibile(testo, nome)
        if a.get('ai') is True:
            if locale:
                avvisi.append('Documento d\'identità o sanitario: resta solo in locale, nessuna AI esterna.')
            else:
                punti, av = self._ct_ai(testo)
                if av:
                    avvisi.append(av)
                if punti:
                    CT.unisci_ai(ris, punti)
        if senza_pagine:
            for p in ris['punti']:
                p['citazione']['pagina'] = None
            ris['pagine'] = None
            avvisi.append('Di questo testo non conosco i numeri di pagina: indico la clausola.')
        cid = 'c' + uuid.uuid4().hex[:8]
        ris.update({'id': cid, 'origine': origine, 'quando': self._ct_oggi().isoformat(), 'solo_locale': bool(locale), 'avvisi': avvisi})
        self._ct_salva(cid, ris)
        self.registra('contratto', 'Analisi contratto: %s (%d punti)' % (ris['nome'][:50], len(ris['punti'])))
        return ris

    @_sicuro
    def contratto_risultato(self, a):
        """Una analisi salvata, con punti, citazioni e domande da fare."""
        return self._ct_carica(a.get('id'))

    @_sicuro
    def contratto_confronta(self, a):
        """Vecchio contro nuovo: quali punti peggiorano, migliorano o spariscono."""
        va, vb = self._ct_carica(a.get('vecchio')), self._ct_carica(a.get('nuovo'))
        r = CT.confronta(va, vb)
        r['vecchio'], r['nuovo'] = {'id': va['id'], 'nome': va['nome']}, {'id': vb['id'], 'nome': vb['nome']}
        return r

    def _ct_date(self, ris, a):
        """Le date da ricordare: quelle trovate (se chiare) oppure quelle che ha scritto l'utente. Mai inventate."""
        s = ris.get('scadenze') or {}
        sc = str(a.get('scadenza') or s.get('scadenza') or '')
        ult = str(a.get('ultimo_giorno_disdetta') or s.get('ultimo_giorno_disdetta') or '')
        out = {}
        for k, v in (('scadenza', sc), ('disdetta', ult)):
            if v:
                try:
                    out[k] = date.fromisoformat(v[:10])
                except ValueError:
                    raise CT.ErroreContratti('Data non valida: scrivila come AAAA-MM-GG.')
        return out

    @_sicuro
    def contratto_promemoria(self, a):
        """Promemoria per la disdetta e per la scadenza, con anticipo (conferma obbligatoria; passano a Promemoria di Apple)."""
        if a.get('conferma') is not True:
            raise CT.ErroreContratti('Serve la tua conferma esplicita.')
        ris = self._ct_carica(a.get('id'))
        try:
            ant = max(0, min(int(a.get('anticipo_giorni', 14)), 120))
        except (TypeError, ValueError):
            raise CT.ErroreContratti('Anticipo non valido.')
        date_ = self._ct_date(ris, a)
        if not date_:
            raise CT.ErroreContratti('Non ho una data chiara per questo contratto. Scrivimi tu la scadenza e la ricordo.')
        oggi = self._ct_oggi()
        try:
            coda = json.loads(self.db.kv_get('promemoria_coda') or '[]')
        except (ValueError, TypeError):
            coda = []
        coda = coda if isinstance(coda, list) else []
        creati = []
        for k, d in sorted(date_.items(), key=lambda kv: kv[1]):
            quando = d - timedelta(days=ant)
            if quando < oggi:
                quando = oggi if d >= oggi else None
            if quando is None:
                continue
            titolo = ('Ultimo giorno per disdire «%s»: %s' if k == 'disdetta' else 'Scade «%s»: %s') % (ris['nome'][:60], d.strftime('%d/%m/%Y'))
            chiave = 'contratto:%s:%s:%s' % (ris['id'], k, d.isoformat())
            if any(x.get('chiave') == chiave and not x.get('fatto') for x in coda if isinstance(x, dict)):
                continue
            coda.append({'id': '%s' % uuid.uuid4().hex[:12], 'titolo': titolo[:200], 'data': quando.isoformat(), 'ora': None,
                         'fatto': False, 'chiave': chiave})
            creati.append({'titolo': titolo, 'data': quando.isoformat()})
        if not creati:
            raise CT.ErroreContratti('Le date sono già passate o i promemoria esistono già.')
        self.db.kv_set('promemoria_coda', json.dumps(coda[-200:]))
        self.registra('contratto', 'Promemoria contratto: %d' % len(creati))
        return {'creati': creati}

    @_sicuro
    def contratto_pratica(self, a):
        """Apre una pratica per tenere d'occhio il contratto fino a quando la chiudi tu (conferma obbligatoria)."""
        if a.get('conferma') is not True:
            raise CT.ErroreContratti('Serve la tua conferma esplicita.')
        ris = self._ct_carica(a.get('id'))
        d = self._ct_date(ris, a)
        scad = (d.get('disdetta') or d.get('scadenza'))
        key = 'contratto:%s:%s' % (ris['id'], uuid.uuid4().hex[:6])
        ora = self._ct_oggi().isoformat() + 'T00:00:00'
        alto = ris['conteggio'].get('alto', 0)
        azione = ('Controlla la disdetta entro il %s' % scad.strftime('%d/%m/%Y')) if scad else 'Rileggi i punti critici del contratto'
        pid = self.pratiche.crea(('Contratto: %s' % ris['nome'])[:90], azione, key, 'manuale', scad.isoformat() if scad else None, None,
                                 'alta' if alto else 'media', 0, 'da_fare', ora, evento=0)
        self.db.q('INSERT INTO messaggi VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (key, key, 'manuale', key, 'Contratto analizzato', '', ris['nome'][:120], ora, 'inviata', '',
                   json.dumps({'direzione': 'contratto', 'contratto': ris['id']}), pid))
        self.registra('contratto', 'Pratica aperta per il contratto %s' % ris['nome'][:50])
        return {'pratica_id': pid}

    @_sicuro
    def contratto_libreria(self, a):
        """Salva il riepilogo dell'analisi nella Libreria di Lio, come file di testo (conferma obbligatoria)."""
        if a.get('conferma') is not True:
            raise CT.ErroreContratti('Serve la tua conferma esplicita.')
        ris = self._ct_carica(a.get('id'))
        lib = self._lib()
        nome = '%s-%s' % (ris['id'], AG.nome_file_sicuro('contratto_' + ris['nome']))
        with open(os.path.join(lib.radice, nome), 'w', encoding='utf-8') as fh:
            fh.write(CT.in_markdown(ris, ris['nome']))
        v = lib.registra('Contratto: %s' % ris['nome'], 'analisi', 'contratti', '', nome, 'contratto:%s' % ris['id'])
        if not v:
            raise CT.ErroreContratti('Non sono riuscita a salvare il file nella Libreria.')
        return {'file': nome, 'id': v.get('id')}

    @_sicuro
    def contratto_osservatore(self, a):
        """Propone un avviso quando esce un'offerta migliore (solo se gli osservatori ci sono; altrimenti lo dice)."""
        if a.get('conferma') is not True:
            raise CT.ErroreContratti('Serve la tua conferma esplicita.')
        ris = self._ct_carica(a.get('id'))
        f = getattr(self, 'osservatore_crea_da_contratto', None)
        if f is None:
            raise CT.ErroreContratti('Gli osservatori non sono ancora attivi in questa versione di Lio: lo segno come idea e non faccio altro.')
        return f(ris)

    @_sicuro
    def contratto_elimina(self, a):
        """Toglie un'analisi (non il documento originale)."""
        if a.get('conferma') is not True:
            raise CT.ErroreContratti('Serve la tua conferma esplicita.')
        cid = str(a.get('id') or '')
        self._ct_carica(cid)
        self.db.kv_set(KV_PREF + cid, '')
        self.db.kv_set(KV_INDICE, json.dumps([x for x in self._ct_indice() if x.get('id') != cid]))
        return {'tolta': cid}


def modulo_contratti(app):
    c = Comando
    return Modulo('contratti_analisi', [
        c('contratto_elenco', app.contratto_elenco, LETTURA, descrizione='Contratti già analizzati'),
        c('contratto_analizza', app.contratto_analizza, LETTURA, lento=True, descrizione='Cerca i punti critici di un contratto (non cambia niente)'),
        c('contratto_risultato', app.contratto_risultato, LETTURA, descrizione='Punti critici, citazioni e domande di un contratto'),
        c('contratto_confronta', app.contratto_confronta, LETTURA, descrizione='Confronta il contratto vecchio con il nuovo'),
        c('contratto_promemoria', app.contratto_promemoria, SCRITTURA, conferma=True, descrizione='Ricordami la disdetta e la scadenza'),
        c('contratto_pratica', app.contratto_pratica, SCRITTURA, conferma=True, descrizione='Apre una pratica per il contratto'),
        c('contratto_libreria', app.contratto_libreria, SCRITTURA, conferma=True, descrizione='Salva il riepilogo nella Libreria'),
        c('contratto_osservatore', app.contratto_osservatore, SCRITTURA, conferma=True, descrizione='Avvisami se esce un\'offerta migliore'),
        c('contratto_elimina', app.contratto_elimina, SCRITTURA, conferma=True, descrizione='Toglie un\'analisi'),
    ], 'Contratti: punti critici, scadenze e disdette (non è un parere legale; la disdetta la mandi tu)')

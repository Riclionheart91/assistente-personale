"""Lavori dalla chat (Fase 2): avvio, schede di approvazione, risultato nella stessa conversazione. Base di ChatMixin.

Interruttore `lavori_chat` (spento di default). Il riconoscimento sta in chat_lavori.py; i motori sono quelli dell'Assistente.
Un lavoro avviato da qui passa dagli stessi permessi e dallo stesso controllore del pannello."""
import json
import time
import uuid

import agente as AG
import chat_lavori as CL
import permessi as PM
import thread as TH
from moduli import Comando, LETTURA, SCRITTURA

KV = 'chat_lavori'
MAX_SCHEDE = 40
RECENTI_S, MAX_CONSEGNE = 48 * 3600, 5


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class LavoriChatMixin:
    def _lav_attivo(self):
        try:
            return bool(self.assistant.setting('lavori_chat'))
        except Exception:      # noqa: BLE001  - nel dubbio resta la chat di sempre
            return False

    # ----- archivio delle schede (kv dell'istanza). Si legge e si scrive solo tenendo il blocco della chat.
    def _lav_blocco(self):
        self._thread()      # crea il blocco della chat se non c'e'
        return self.__dict__['_chat_lock_obj']

    def _lav_carica(self):
        try:
            d = json.loads(self.db.kv_get(KV) or '[]')
        except (ValueError, TypeError):
            d = []
        return [c for c in d if isinstance(c, dict) and c.get('id')] if isinstance(d, list) else []

    def _lav_salva(self, lst):
        if len(lst) > MAX_SCHEDE:
            vivi = [c for c in lst if c.get('stato') == 'avviato' and not c.get('consegnato')]
            altri = [c for c in lst if c not in vivi]
            lst = altri[-max(0, MAX_SCHEDE - len(vivi)):] + vivi
        self.db.kv_set(KV, json.dumps(lst, ensure_ascii=False))

    def _lav_aggiorna(self, cid, **campi):
        lst = self._lav_carica()
        for c in lst:
            if c['id'] == cid:
                c.update(campi)
        self._lav_salva(lst)

    def _lav_nuova(self, tipo, testo, richiesta):
        c = {'id': 's' + uuid.uuid4().hex[:8], 'thread': getattr(self, '_chat_thread', TH.PRINCIPALE), 'tipo': tipo,
             'testo': testo[:500], 'richiesta': richiesta[:500], 'stato': 'da_approvare', 'lavoro': None, 'consegnato': False,
             'creato': time.time()}
        self._lav_salva(self._lav_carica() + [c])
        return c

    # ----- avvio
    def _lav_esegui(self, nome, args, richiesta, confermato):
        """Il comando come se l'avessi toccato nel pannello: permessi, controllore, poi il registro.
        `confermato` solo se hai toccato «Approva»: se il controllore chiede conferma, la frase da sola non basta."""
        try:
            self._perm_controlla(nome, 'utente')
        except Exception as e:      # noqa: BLE001  (NonPermesso)
            return _err(getattr(e, 'messaggio', 'Non posso: controlla i Permessi.'))
        blocco = self._ctl_gate(nome, args, 'utente', confermato=confermato, richiesta=richiesta)
        return blocco or self.moduli.esegui(nome, args)

    def _lav_avvia(self, card, confermato=False):
        """Avvia il lavoro di una scheda. (True, frase), (False, motivo) o (None, frase) se serve la tua conferma."""
        cmd, args = CL.comando(card['tipo'], card['testo'], AG.FONTI)
        if not cmd:
            return False, 'Scrivimi il sito, oppure «cosa sul web e avvisami quando compare parola».'
        res = self._lav_esegui(cmd, args, card['richiesta'], confermato)
        if (res.get('data') or {}).get('serve_conferma'):
            return None, 'Prima di partire mi serve il tuo ok: guarda la scheda qui sotto.'
        if not res.get('ok'):
            return False, res.get('error') or 'Non riesco ad avviarlo adesso.'
        if card['tipo'] == 'osservatore':
            self._lav_aggiorna(card['id'], stato='avviato', consegnato=True)
            return True, 'Fatto. ' + str((res.get('data') or {}).get('frase') or 'Ti avviso io.')
        self._lav_aggiorna(card['id'], stato='avviato', lavoro=res['data']['id'])
        return True, ('Avvio %s «%s». Ci lavoro in sottofondo: puoi chiudere l\'app, il risultato arriva in questa chat.'
                      % (CL.NOMI[card['tipo']], res['data'].get('titolo') or card['testo'][:60]))

    def _lav_da_frase(self, text):
        """Richiesta esplicita di un lavoro: parte subito. L'osservatore resta in attesa del tuo si' (e' una regola che dura)."""
        r = CL.riconosci(text)
        if not r:
            return None
        card = self._lav_nuova(r[0], r[1], text)
        if r[0] == 'osservatore':
            return 'Ti ho preparato la scheda qui sotto: parte solo se la approvi.'
        ok, frase = self._lav_avvia(card)
        if ok is False:
            self._lav_aggiorna(card['id'], stato='rifiutato')
        return frase

    def _lav_proponi(self, tipo, text):
        """Il modello pensa che serva un lavoro: non parte da solo, scheda con la tua frase."""
        if tipo not in CL.TIPI or not CL.comando(tipo, text, AG.FONTI)[0]:
            return 'Posso farne un lavoro, ma mi serve detto meglio: per esempio «fai una ricerca su …».'
        self._lav_nuova(tipo, text, text)
        return 'Posso farne un lavoro in sottofondo: guarda la scheda qui sotto e decidi.'

    # ----- risultato nella conversazione
    def _lav_consegna(self, job):
        """Chiamata a fine lavoro (e in riconciliazione): un solo messaggio nella chat da cui era partito."""
        with self._lav_blocco():
            self._lav_consegna_bloccata(job)

    def _lav_consegna_bloccata(self, job):
        for c in self._lav_carica():
            if c.get('lavoro') != job.get('id') or c.get('consegnato'):
                continue
            th = self._thread()
            tid = c['thread'] if th.esiste(c['thread']) else TH.PRINCIPALE
            th.aggiungi(tid, 'lio', CL.messaggio_fine(job), lavoro=job['id'], richiesta=c.get('richiesta'), ts=time.time())
            self._lav_aggiorna(c['id'], consegnato=True, thread=tid)

    def _lav_riconcilia(self):
        """Lavori chiusi senza passare dalla fine normale (annullati in coda, riavvio). Non aspetta una chat occupata."""
        blocco = self._lav_blocco()
        if not blocco.acquire(blocking=False):
            return
        try:
            for c in self._lav_carica():
                if c.get('stato') != 'avviato' or c.get('consegnato') or not c.get('lavoro'):
                    continue
                j = self._ag_lavori().get(c['lavoro'])
                if not j:
                    self._lav_aggiorna(c['id'], consegnato=True)
                elif j.get('stato') in AG.FINALI:
                    self._lav_consegna_bloccata(j)
        finally:
            blocco.release()

    # ----- comandi per il pannello
    def lavori_chat_stato(self, args=None):
        tid = str((args or {}).get('thread') or TH.PRINCIPALE)
        if not self._lav_attivo():
            return _ok({'attivo': False, 'schede': [], 'consegne': [], 'uscite': [], 'in_corso': 0})
        self._lav_riconcilia()
        schede, uscite, in_corso = [], [], 0
        web = self._ag_web().attivo()
        aperte = {v['id']: v for v in self.proposte().aperte()}
        for c in self._lav_carica():
            if c.get('thread') != tid:
                continue
            if c['stato'] == 'da_approvare':
                frase = ''
                if c['tipo'] == 'osservatore':
                    a = CL.args_osservatore(c['testo'])
                    r = self.moduli.esegui('osserva_crea', dict(a, anteprima=True)) if a else {}
                    frase = (r.get('data') or {}).get('frase', '')
                schede.append(CL.scheda(c, web, frase))
                continue
            j = self._ag_lavori().get(c['lavoro']) if c.get('lavoro') else None
            if not j:
                continue
            if j.get('stato') not in AG.FINALI:
                in_corso += 1
            if j.get('stato') == 'serve_te':
                u = self._ag_scheda(j).get('uscita')
                if u:
                    uscite.append(u)
            for pid in j.get('proposte') or []:
                v = aperte.get(pid)
                if v:
                    cmd = str((v.get('azione') or {}).get('comando') or '')
                    schede.append(CL.scheda_proposta(v, PM.connessione_di(cmd) or ''))
        adesso = time.time()
        consegne = [{'lavoro': m['lavoro'], 'testo': m['testo'], 'richiesta': m.get('richiesta') or ''}
                    for m in self._thread().messaggi(tid) if m.get('lavoro') and adesso - float(m.get('ts') or 0) < RECENTI_S]
        return _ok({'attivo': True, 'schede': schede, 'consegne': consegne[-MAX_CONSEGNE:], 'uscite': uscite, 'in_corso': in_corso})

    def lavori_chat_rispondi(self, args):
        a = args if isinstance(args, dict) else {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma.')
        if not self._lav_attivo():
            return _err('I lavori dalla chat sono spenti.')
        risposta = str(a.get('risposta') or '')
        with self._lav_blocco():
            c = next((x for x in self._lav_carica() if x['id'] == str(a.get('id') or '') and x['stato'] == 'da_approvare'), None)
            if not c:
                return _err('Questa scheda non è più in attesa.')
            if risposta == 'no':
                self._lav_aggiorna(c['id'], stato='rifiutato')
                return _ok({'testo': 'Ok, lascio stare.'})
            if risposta == 'modifica':
                testo = ' '.join(str(a.get('testo') or '').split())[:500]
                if c['tipo'] == 'osservatore' and not CL.args_osservatore(testo):
                    return _err('Scrivi il sito, oppure «cosa sul web e avvisami quando compare parola».')
                if len(testo) < 5:
                    return _err('Scrivi cosa vuoi che faccia.')
                self._lav_aggiorna(c['id'], testo=testo)
                return _ok({'testo': 'Scheda aggiornata: controllala e approva.'})
            if risposta != 'approva':
                return _err('Risposta non valida.')
            ok, frase = self._lav_avvia(c, confermato=True)
            if not ok:
                return _err(frase)
            self._thread().aggiungi(c['thread'], 'lio', frase)
        return _ok({'testo': frase})


def comandi_lavori_chat(app):
    return [Comando('lavori_chat_stato', app.lavori_chat_stato, LETTURA,
                    descrizione='Schede da approvare e risultati dei lavori partiti da questa chat'),
            Comando('lavori_chat_rispondi', app.lavori_chat_rispondi, SCRITTURA, lento=True, conferma=True,
                    descrizione='Approva, modifica o rifiuta un lavoro proposto in chat')]

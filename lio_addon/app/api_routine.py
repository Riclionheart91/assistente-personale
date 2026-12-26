"""Iniziativa e routine: comandi, frasi in chat, giro delle routine e filtro delle notifiche (mixin di MailAssistant).
Tutto dietro l'interruttore «iniziativa», spento di default. Una routine non invia, non scrive, non paga e non comanda la casa."""
import json
import re
import threading
from datetime import datetime

import battito as BT
import core_base
import push
import routine as RT
import thread as TH
from moduli import Comando, Modulo, LETTURA, SCRITTURA

_LOCK = threading.RLock()

_RX_FREQUENZA = re.compile(r"^(?:(?:avvisami|avvisarmi|scrivimi|disturbami|notificami|notifiche|mandami (?:le )?notifiche|devi avvisarmi)\s+)?"
                           r"(?:un po'?\s+)?(meno|pi[uù]'?)\s+spesso\W*$", re.I)
_RX_ELENCO = re.compile(r"^(?:(?:quali|mostra(?:mi)?|elenco|elenca|vedi|fammi vedere|dimmi)\s+)?(?:sono\s+)?(?:le\s+)?(?:mie\s+)?"
                        r"(?:routine|programmat[ei]|attivit[aà] (?:programmate|ricorrenti))(?:\s+(?:hai|ho|attive|ci sono))?\W*$", re.I)
_RX_GESTIONE = re.compile(r"^(metti in pausa|pausa|sospendi|riprendi|riattiva|elimina|cancella|togli)\s+(?:la\s+)?"
                          r"(?:routine|attivit[aà] programmata)(?:\s+(?:numero\s+|del(?:la|l')?\s*|di\s+)?(.*?))?\W*$", re.I)
_SENSIBILE = re.compile(r'€|\beuro\b|\biban\b|\d{6,}', re.I)

_TITOLI = {'punto': 'Il punto', 'agenda': 'Agenda', 'bollette': 'Bollette', 'spese': 'Spese', 'sospeso': 'In sospeso',
           'manca': 'Cosa manca', 'condominio': 'Condominio', 'splitwise': 'Splitwise'}


def _ok(d):
    return {'ok': True, 'data': d, 'error': None}


def _err(m):
    return {'ok': False, 'data': None, 'error': m}


class RoutineMixin:
    def _battito(self):
        return BT.Battito(self.db.kv_get, self.db.kv_set)

    def _routine(self):
        return RT.Routine(self.db.kv_get, self.db.kv_set)

    def battito_attivo(self):
        try:
            return self._battito().attiva()
        except Exception:      # noqa: BLE001  - nel dubbio le notifiche restano come prima
            return False

    # ================================================================ il battito
    def _bt_silenzio(self, adesso):
        return not core_base.can_notify(adesso) or push.in_silenzio(push.prefs(self.assistant.db), adesso)

    def _bt_riepiloghi(self):
        out = []
        for tag, chiave in (('brief', 'briefing'), ('sera', 'riepilogo_sera')):
            try:
                if self.assistant.setting(chiave):
                    out.append(tag)
            except Exception:      # noqa: BLE001
                pass
        return out

    def battito_notifica(self, title, text, actions=None, tag=None, now=None, categoria=None, vai='oggi', chiave=None, data=None):
        """Filtro davanti a notify(). True = gestita (inviata, nel riepilogo o gia' detta). False = non inviata: chi chiama
        ritenta (riepiloghi in silenzio, proposte con i bottoni che non devono risultare «mostrate»)."""
        adesso = now or datetime.now()
        if categoria and not push.prefs(self.assistant.db)['categorie'].get(categoria, False):
            return False          # categoria spenta dall'utente: come prima, niente
        riepilogo = tag if tag in BT.DIGEST else None
        k = chiave or (('riepilogo:%s:%s' % (tag, adesso.date().isoformat())) if riepilogo
                       else BT.impronta(categoria, tag, title, text))
        in_chat = None
        with _LOCK:
            bt = self._battito()
            if bt.visto(k):
                return not actions
            silenzio = self._bt_silenzio(adesso)
            if riepilogo:
                if silenzio:
                    return False
                if bt.inviati(adesso) >= bt.prefs()['tetto']:     # tetto pieno: il riepilogo si legge in chat
                    bt.segna([k], adesso)
                    bt.conta(adesso, inviata=False, digest=riepilogo)
                    ok, in_chat = True, '%s\n%s' % (title, text)
                else:
                    ok = self.notify(title, text, actions, tag, adesso, categoria, vai, chiave, data=data, diretto=True)
                    if ok:
                        bt.segna([k], adesso)
                        bt.conta(adesso, digest=riepilogo)
            else:
                if silenzio or BT.peso(tag, categoria, title) < bt.soglia() or not bt.liberi(adesso, self._bt_riepiloghi()):
                    bt.rinvia(k, title, text, adesso)
                    if actions:
                        return False
                    bt.segna([k], adesso)
                    return True
                ok = self.notify(title, text, actions, tag, adesso, categoria, vai, chiave, data=data, diretto=True)
                if ok:
                    bt.segna([k], adesso)
                    bt.conta(adesso)
        if ok and riepilogo:
            self._bt_allega(adesso, in_chat)
        return ok

    def _bt_allega(self, adesso, prima=None):
        """Con un riepilogo, cio' che e' rimasto in attesa finisce in chat (una volta sola)."""
        with _LOCK:
            bt = self._battito()
            voci = bt.lista(adesso)
            bt.svuota()
        parti = [prima] if prima else []
        if voci:
            parti.append('Senza notifica, per il riepilogo:\n' + '\n'.join(
                '- %s%s' % (v['titolo'], (': ' + v['testo']) if v['testo'] else '') for v in voci))
        if parti:
            self._rt_in_chat('\n\n'.join(parti))

    def battito_push_giro(self, now=None):
        """Il giro dei dieci minuti (scadenze, bollette, mail urgenti, proposte) passato dal battito. Ritorna quante inviate."""
        adesso = now or datetime.now()
        db = self.assistant.db
        if self._bt_silenzio(adesso):
            return 0
        p = push.prefs(db)
        with _LOCK:
            bt = self._battito()
            avvisi = []
            for a in push.avvisi_da_inviare(db, adesso):
                if not p['categorie'].get(a['categoria'], False) or bt.visto(a['chiave']):
                    continue
                peso = BT.peso(a['tag'], a['categoria'], a['titolo'])
                parti = a['chiave'].split(':')
                if parti[0] == 'bol' and parti[2] <= adesso.date().isoformat():
                    peso = 3          # bolletta che scade oggi o gia' scaduta: non puo' aspettare
                if peso < bt.soglia():
                    bt.rinvia(a['chiave'], a['titolo'], a['testo'], adesso)
                    bt.segna([a['chiave']], adesso)
                else:
                    avvisi.append(a)
            n = 0
            for av in push.raggruppa(avvisi, p['dettagli']):
                if n >= push.MAX_GIRO or not bt.liberi(adesso, self._bt_riepiloghi()) or push._inviati_oggi(db, adesso) >= push.MAX_GIORNO:
                    bt.rinvia(av['chiavi'][0], av['titolo'], av['testo'], adesso)
                    bt.segna(av['chiavi'], adesso)
                    continue
                if push.invia(db, av, lambda t, x: self._notifica_ha(t, x, 'lio'), adesso) in ('webpush', 'ha'):
                    push._conta_oggi(db, adesso)
                    bt.segna(av['chiavi'], adesso)
                    bt.conta(adesso)
                    n += 1
        return n

    # ================================================================ routine
    def _rt_in_chat(self, testo):
        try:
            th = self._thread()
            with self.__dict__['_chat_lock_obj']:
                th.aggiungi(TH.PRINCIPALE, 'lio', testo)
        except Exception as e:      # noqa: BLE001
            self.log('routine: messaggio non scritto (%s)' % type(e).__name__)

    def _rt_rapporto(self, tipo, adesso):
        """Sola lettura, con le stesse risposte della chat e senza IA. Non tocca la conversazione in corso."""
        agenda = lambda: self._chat_agenda({'data': adesso.date(), 'giorni': 1, 'fascia': None})   # noqa: E731
        fonti = {'agenda': [agenda], 'bollette': [self._chat_bollette], 'sospeso': [self._chat_sospeso],
                 'punto': [agenda, self._chat_sospeso, self._chat_bollette],
                 'spese': [lambda: self._chat_spese({'tipo': 'spese', 'scorso': False, 'mese_n': None})],
                 'manca': [self._chat_inv_manca], 'condominio': [self._chat_condominio],
                 'splitwise': [lambda: self._chat_splitwise({'tipo': 'splitwise'})]}[tipo]
        self._thread()
        with self.__dict__['_chat_lock_obj']:
            prima = {k: self.db.kv_get(k) or '' for k in ('chat_ctx', 'chat_pending')}
            parti = []
            try:
                for f in fonti:
                    try:
                        parti.append(str(f()))
                    except Exception as e:      # noqa: BLE001
                        self.log('routine: lettura non riuscita (%s)' % type(e).__name__)
                        parti.append('Una parte dei dati adesso non si legge.')
            finally:
                for k, v in prima.items():
                    self.db.kv_set(k, v)
                self._chat_scelte = None
        return '\n\n'.join(parti)

    def _rt_esegui(self, r, adesso):
        tipo = r.get('tipo')
        if tipo in _TITOLI:
            titolo, corpo = _TITOLI[tipo], self._rt_rapporto(tipo, adesso)
            breve = 'È pronto in chat.'
        elif tipo == 'proposta':
            titolo = 'Aspetto te'
            corpo = 'È il momento di «%s». Non faccio niente da solo: se vuoi procedere scrivimelo adesso e confermi.' % r['azione']
            breve = r['azione']
        else:
            titolo, corpo, breve = 'Promemoria', 'Promemoria: %s' % r['azione'], r['azione']
        testo = '%s (%s)\n%s' % (titolo, RT.quando_testo(r), corpo)
        self._routine().esito(r['id'], testo)
        self._rt_in_chat(testo)
        if _SENSIBILE.search(breve):
            breve = 'Apri Lio per leggere.'
        self.notify(titolo, breve[:140], tag='rtn-' + r['id'], now=adesso, categoria='proposte', vai='oggi',
                    chiave='rtn:%s:%s' % (r['id'], r.get('ultima')))

    def routine_giro(self, kwargs=None, now=None):
        """Ogni minuto: esegue le routine arrivate all'ora."""
        if not self.battito_attivo():
            return
        adesso = now or datetime.now()
        with _LOCK:
            dovute = self._routine().dovute(adesso)
        for r in dovute:
            try:
                self._rt_esegui(r, adesso)
            except Exception as e:      # noqa: BLE001
                self.log('routine errore: %s' % type(e).__name__)

    # ================================================================ comandi del pannello
    def _rt_pubblica(self, r, adesso):
        o = {k: r.get(k) for k in ('id', 'azione', 'tipo', 'ora', 'giorni', 'mese_giorno', 'stato', 'ultima', 'ultimo_testo')}
        o['quando'] = RT.quando_testo(r)
        p = RT.prossima_occorrenza(r, adesso) if r.get('stato') == 'attiva' else None
        o['prossima'] = p.isoformat(timespec='minutes') if p else None
        o['effetto'] = RT.effetto_testo(r.get('tipo'))
        return o

    def iniziativa_stato(self, args=None):
        adesso = datetime.now()
        bt = self._battito()
        return _ok(dict(bt.prefs(), oggi=bt.inviati(adesso), livelli=list(BT.LIVELLI), riepilogo=bt.lista(adesso),
                        routine=[self._rt_pubblica(r, adesso) for r in self._routine().elenco()]))

    def iniziativa_imposta(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita.')
        attiva, freq = a.get('attiva'), a.get('frequenza')
        if (attiva is not None and not isinstance(attiva, bool)) or freq not in (None, 'meno', 'piu') or (attiva is None and freq is None):
            return _err('Valore non valido.')
        with _LOCK:
            if attiva and not self.battito_attivo():      # accendendo: niente arretrati delle routine
                adesso = datetime.now()
                for r in self._routine().elenco():
                    if r.get('stato') == 'attiva':
                        self._routine().riprendi(r['id'], adesso)
            self._battito().imposta(attiva, freq)
        return self.iniziativa_stato()

    def _rt_dalla_frase(self, frase):
        d = RT.riconosci(frase)
        if not d:
            raise RT.ErroreRoutine('Scrivila così: «ogni lunedì alle 8 fammi il punto».')
        return d

    def _rt_anteprima(self, d):
        nota = ''
        h, m = d['ora'].split(':')
        if self._bt_silenzio(datetime.now().replace(hour=int(h), minute=int(m))):
            nota = ' A quell\'ora c\'è il silenzio: la trovi in chat, senza notifica.'
        ora = '' if d.get('ora_detta') else ' Non hai detto l\'ora: ho messo le %s.' % d['ora']
        return 'Ripeto %s: «%s». %s%s%s' % (RT.quando_testo(d), d['azione'], RT.effetto_testo(d['tipo']), ora, nota)

    def routine_crea(self, args):
        a = args or {}
        if not self.battito_attivo():
            return _err('Accendi prima «Iniziativa e routine».')
        try:
            d = self._rt_dalla_frase(a.get('frase'))
            if a.get('anteprima'):
                return _ok({'frase': self._rt_anteprima(d)})
            if a.get('conferma') is not True:
                return _err('Serve la tua conferma esplicita.')
            with _LOCK:
                r = self._routine().crea(d, datetime.now())
        except RT.ErroreRoutine as e:
            return _err(str(e))
        return _ok({'routine': self._rt_pubblica(r, datetime.now())})

    def _rt_azione(self, f):
        try:
            with _LOCK:
                f()
        except RT.ErroreRoutine as e:
            return _err(str(e))
        return self.iniziativa_stato()

    def routine_pausa(self, args):
        return self._rt_azione(lambda: self._routine().pausa(str((args or {}).get('id'))))

    def routine_riprendi(self, args):
        return self._rt_azione(lambda: self._routine().riprendi(str((args or {}).get('id')), datetime.now()))

    def routine_elimina(self, args):
        a = args or {}
        if a.get('conferma') is not True:
            return _err('Serve la tua conferma esplicita per eliminare.')
        return self._rt_azione(lambda: self._routine().elimina(str(a.get('id'))))

    # ================================================================ chat
    def _rt_elenco_testo(self):
        lst = self._routine().elenco()
        if not lst:
            return 'Non hai routine. Per esempio: «ogni lunedì alle 8 fammi il punto».'
        return 'Le tue routine:\n' + '\n'.join('%d. %s: %s%s' % (i + 1, RT.quando_testo(r), r['azione'],
                                                                    ' (in pausa)' if r.get('stato') == 'pausa' else '')
                                             for i, r in enumerate(lst))

    def _chat_routine(self, t, now=None):
        """Frasi sulle routine. None se non riguarda le routine o se l'interruttore e' spento."""
        if not self.battito_attivo():
            return None
        m = _RX_FREQUENZA.match(t)
        if m:
            p = self._battito().imposta(frequenza='meno' if m.group(1).lower() == 'meno' else 'piu')
            return 'Va bene: al massimo %d notifiche al giorno. Il resto va nel riepilogo.' % p['tetto']
        if _RX_ELENCO.match(t):
            return self._rt_elenco_testo()
        m = _RX_GESTIONE.match(t)
        if m:
            return self._rt_gestisci(m.group(1).lower(), (m.group(2) or '').strip())
        try:
            d = RT.riconosci(t)
        except RT.ErroreRoutine as e:
            return str(e)
        if not d:
            return None
        self.db.kv_set('chat_pending', json.dumps({'tipo': 'routine', 'frase': d['frase']}))
        return self._rt_anteprima(d) + ' Rispondi sì per confermare.'

    def _rt_gestisci(self, verbo, quale):
        lst = self._routine().elenco()
        if quale.isdigit():
            trovate = [lst[int(quale) - 1]] if 0 < int(quale) <= len(lst) else []
        else:
            parole = [p for p in re.findall(r'\w{3,}', RT._norm(quale)) if p not in ('del', 'della', 'delle', 'dei', 'alle')]
            trovate = [r for r in lst if all(p in RT._norm(r['azione'] + ' ' + RT.quando_testo(r)) for p in parole)]
        if len(trovate) != 1:
            return 'Dimmi quale, con il numero.\n' + self._rt_elenco_testo() if lst else self._rt_elenco_testo()
        r = trovate[0]
        if verbo in ('elimina', 'cancella', 'togli'):
            self.db.kv_set('chat_pending', json.dumps({'tipo': 'routine_elimina', 'id': r['id'], 'titolo': r['azione']}))
            return 'Elimino la routine «%s» (%s)? Rispondi sì per confermare.' % (r['azione'], RT.quando_testo(r))
        if verbo in ('riprendi', 'riattiva'):
            self.routine_riprendi({'id': r['id']})
            return 'Riattivata: «%s».' % r['azione']
        self.routine_pausa({'id': r['id']})
        return 'In pausa: «%s».' % r['azione']

    def _routine_conferma(self, p):
        if p.get('tipo') == 'routine_elimina':
            r = self.routine_elimina({'id': p.get('id'), 'conferma': True})
            return 'Routine eliminata.' if r['ok'] else r['error']
        r = self.routine_crea({'frase': p.get('frase'), 'conferma': True})
        return ('Fatto: %s. La vedi in Impostazioni > Notifiche, «Iniziativa e routine».' % r['data']['routine']['quando']) if r['ok'] else r['error']


def modulo_routine(app):
    c = Comando
    return Modulo('routine', [
        c('iniziativa_stato', app.iniziativa_stato, LETTURA, descrizione='Routine, frequenza delle notifiche e cose per il riepilogo'),
        c('iniziativa_imposta', app.iniziativa_imposta, SCRITTURA, conferma=True, descrizione='Accende o spegne iniziativa e routine, meno o più spesso'),
        c('routine_crea', app.routine_crea, SCRITTURA, conferma=True, descrizione='Nuova routine da una frase (mai azioni automatiche)'),
        c('routine_pausa', app.routine_pausa, SCRITTURA, descrizione='Mette in pausa una routine'),
        c('routine_riprendi', app.routine_riprendi, SCRITTURA, descrizione='Riattiva una routine'),
        c('routine_elimina', app.routine_elimina, SCRITTURA, conferma=True, descrizione='Elimina una routine'),
    ], 'Iniziativa e routine')

"""«Memoria che cresce»: aggancia memoria_cresce.py a chat, idee, obiettivi e proposte. Mixin di MailAssistant: va messo PRIMA degli altri,
perche' estende i loro metodi con super(). Con l'interruttore `memoria_cresce` spento (default) ogni metodo e' quello di sempre.
Non salva mai niente in memoria: prepara proposte che diventano voci solo col tuo tocco (memoria_proposta_accetta, con conferma)."""
import json
import time

import memoria_cresce as MC

KV_RIFIUTATE = 'mem_rifiutate'        # solo impronte, mai il testo
KV_FONTE = 'mem_ultima_fonte'         # per chat: solo id delle voci, cosi' cio' che dimentichi sparisce anche da qui
MAX_RIFIUTATE = 200


class MemoriaCresceMixin:
    def _cresce_attiva(self):
        try:
            return hasattr(self.assistant, '_mem') and bool(self.assistant.setting('memoria_cresce'))
        except Exception:      # noqa: BLE001  - nel dubbio resta spenta
            return False

    def _cresce_voci(self):
        """Le voci utilizzabili: quelle vietate con «non ricordare mai» non contano."""
        m = self.assistant._mem()
        ok = set(m.testo_prompt(300))
        return [v for v in m.voci() if v['testo'] in ok]

    def _cresce_kv(self, k, vuoto):
        try:
            v = json.loads(self.db.kv_get(k) or '')
            return v if isinstance(v, type(vuoto)) else vuoto
        except (ValueError, TypeError):
            return vuoto

    def registra(self, *a):
        """I comandi `memoria_*` scrivono nel registro con self.registra, che qui mancava: dopo il salvataggio andavano in errore."""
        return self.assistant.registra(*a)

    # ------------------------------------------------------------ chat
    def _chat_core(self, args):
        if not self._cresce_attiva():
            return super()._chat_core(args)
        testo = str(args.get('text', '')).strip()[:500]
        chat = str(args.get('thread') or 'principale')
        if MC.vuole_sapere_perche(testo):
            return self._cresce_perche(testo, chat)
        self._chat_fonti = []
        res = super()._chat_core(args)
        if res.get('ok'):
            try:
                self._cresce_dopo(testo, chat, res['data'])
            except Exception as e:      # noqa: BLE001  - la risposta vale anche se la memoria inciampa
                self.assistant.log('memoria che cresce: %s' % type(e).__name__)
        return res

    def _cresce_dopo(self, testo, chat, data):
        voci = self._cresce_voci()
        con_ia = self._chat_via in ('ia', 'libera')
        usate = MC.pertinenti(voci, '%s %s' % (testo, data.get('testo', ''))) if con_ia else []
        fonti = self._cresce_kv(KV_FONTE, {})
        fonti[chat] = {'via': self._chat_via, 'voci': [v['id'] for v in usate], 'memoria': con_ia and bool(voci),
                       'mail': list(dict.fromkeys(getattr(self, '_chat_fonti', None) or []))[:3], 'quando': int(time.time())}
        self.db.kv_set(KV_FONTE, json.dumps(dict(list(fonti.items())[-20:]), ensure_ascii=False))
        if usate:
            data['perche'] = True
        if self._chat_via in ('persona', 'tocco') or self._RX_MEMORIA.match(testo):
            return
        trovata = MC.estrai(testo)
        if not trovata:     # frase libera: la legge l'IA della chat (mascherata come sempre); si salva solo col tuo tocco
            frase = MC.da_chiedere(testo)
            if frase:
                trovata = MC.dalla_ia(self.assistant._gen(MC.ISTRUZIONE_IA, frase, True, 'analisi') or '', frase)
        if not trovata or MC.impronta(trovata[0]) in self._cresce_kv(KV_RIFIUTATE, []):
            return
        m = self.assistant._mem()
        v = m.valuta(*trovata)
        if v['esito'] != 'ok' or v.get('personale'):      # contatti e indirizzi: solo se li scrivi tu in «Cosa so di te»
            return
        p = m.proponi(trovata[0], trovata[1], motivo='Me l\'hai detto in chat.')
        if p:
            data['memoria_proposta'] = {'id': p['id'], 'testo': p['testo']}

    def _cresce_perche(self, testo, chat):
        f = self._cresce_kv(KV_FONTE, {}).get(chat)
        if not f:
            out = 'Non ho una risposta recente da spiegarti.'
        else:
            per_id = {v['id']: v for v in self._cresce_voci()}
            righe = ['• ' + MC.fonte(per_id[i]) for i in f.get('voci', []) if i in per_id]
            parti = []
            if righe:
                parti.append('Nel rispondere avevo presente questo, che mi hai detto tu:\n%s\nSi corregge o si cancella in Impostazioni > Cosa so di te.' % '\n'.join(righe))
            if f.get('mail'):
                parti.append('Ho letto dalla posta: %s.' % '; '.join(f['mail']))
            if not parti:
                if f.get('voci'):
                    parti.append('Quella risposta usava una cosa che nel frattempo hai cancellato: non la tengo più.')
                elif f.get('memoria'):
                    parti.append('La risposta viene dall\'IA, che aveva davanti le cose che so di te, ma non vedo un legame con nessuna in particolare.')
                elif f.get('via') in ('ia', 'libera'):
                    parti.append('La risposta viene dall\'IA sui dati di casa: non ha usato cose che mi hai detto.')
                else:
                    parti.append('Era una risposta a regole sui tuoi dati di casa, senza usare la memoria.')
            out = '\n'.join(parti)
        self._chat_via = 'regola'
        self._storia(testo, out)
        self._chat_registra(testo, out, 0)
        return self._ok_testo(out)

    # ------------------------------------------------------------ proposte rifiutate: non le ripeto
    def memoria_proposta_ignora(self, args):
        a = args or {}
        m = self.assistant._mem()
        p = next((x for x in m.proposte() if x['id'] == str(a.get('id') or '')), None)
        res = super().memoria_proposta_ignora(args)
        if p and res.get('ok') and self._cresce_attiva():
            lista = self._cresce_kv(KV_RIFIUTATE, []) + [MC.impronta(p['testo'])]
            self.db.kv_set(KV_RIFIUTATE, json.dumps(lista[-MAX_RIFIUTATE:]))
        return res

    def memoria_dimentica_tutto(self, args):
        res = super().memoria_dimentica_tutto(args)
        if res.get('ok'):
            self.db.kv_set(KV_RIFIUTATE, '[]')
            self.db.kv_set(KV_FONTE, '{}')
        return res

    # ------------------------------------------------------------ idee
    def _cresce_idee(self, res):
        if not (self._cresce_attiva() and res.get('ok')):
            return res
        try:
            idee = MC.guida_idee(res['data'].get('idee'), self._cresce_voci(), self._idee_oggi(),
                                 self._idee_kv('idee_scartate'), self._idee_kv('idee_fb'))
        except Exception as e:      # noqa: BLE001
            self.assistant.log('memoria e idee: %s' % type(e).__name__)
            return res
        return dict(res, data=dict(res['data'], idee=idee))

    def idee_elenco(self, args=None):
        return self._cresce_idee(super().idee_elenco(args))

    def idee_scarta(self, args=None):
        return self._cresce_idee(super().idee_scarta(args))

    # ------------------------------------------------------------ obiettivi
    def obiettivo_anteprima(self, args=None):
        res = super().obiettivo_anteprima(args)
        r = (res.get('data') or {}).get('anteprima') if res.get('ok') else None
        if r and self._cresce_attiva():
            vicine = MC.pertinenti(self._cresce_voci(), '%s %s' % ((args or {}).get('testo'), r.get('titolo')))
            if vicine:
                r['testo'] = '%s\nTengo presente: %s.' % (r.get('testo', ''), '; '.join(MC.fonte(v) for v in vicine))
        return res

    def obiettivi_piano(self, args=None):
        res = super().obiettivi_piano(args)
        if res.get('ok') and self._cresce_attiva():
            voci = self._cresce_voci()
            for o in res['data'].get('voci', []):
                vicine = MC.pertinenti(voci, o.get('titolo'), 2)
                if vicine:
                    o['perche'] = [MC.fonte(v) for v in vicine]
        return res

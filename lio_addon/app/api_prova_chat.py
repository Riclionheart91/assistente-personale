"""Prova della chat con il modello vero, avviata dall'app: confronta la chat di adesso con «un solo cervello».

Frasi inventate, database vuoto in memoria, strumenti finti: non legge e non scrive niente di tuo. Usa la quota del provider."""
import json
import threading
import time
from datetime import datetime

import assistant_core as core
from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV, PAUSA = 'prova_chat', 5      # secondi fra le chiamate: i piani gratuiti hanno un limite al minuto
CASI = (
    ('cosa mi ha scritto l\'architetto?', ('cerca_posta', 'leggi_mail')),
    ('quanto ho speso a ottobre', ('spese',)),
    ('ricordami di chiamare il dentista domani alle 15', ('promemoria',)),
    ('scrivi a Marco per il preventivo', ('scrivi',)),
    ('che bollette ho da pagare', ('bollette',)),
    ('cosa ho in agenda domani', ('agenda',)),
    ('fissami una visita dal medico venerdì alle 10', ('evento',)),
    ('cosa devo ancora fare?', ('pratiche', 'sospeso')),
    ('quanto devo a Giulia su Splitwise', ('splitwise',)),
    ('ci sono movimenti senza categoria?', ('categorizza',)),
    ('raccontami una barzelletta', ('risposta',)),
    ('cosa manca in casa?', ('inventario_manca',)),
)


class _Contatore:
    def __init__(self, llm, pausa):
        self.llm, self.pausa, self.n = llm, pausa, 0
        self.providers = getattr(llm, 'providers', [1])
        self.strumenti_nativi = getattr(llm, 'strumenti_nativi', False)

    def generate(self, system, prompt, want_json=False, purpose='analisi', **extra):
        if self.n:
            time.sleep(self.pausa)
        self.n += 1
        return self.llm.generate(system, prompt, want_json, purpose, **extra)


def misura(app, llm, cervello, pausa=PAUSA):
    """Quanti casi fanno scegliere al modello lo strumento giusto al primo passo."""
    ok, muti, sbagli = 0, 0, []
    for frase, attesi in CASI:
        a = core.Assistant(core.DB(':memory:'), _Contatore(llm, pausa), {'nome': 'Riccardo'}, {}, {}, now=datetime.now, log=lambda *x: None)
        prova = type(app).__new__(type(app))
        prova.assistant, prova.db, prova.args, prova.log = a, a.db, {}, lambda *x, **k: None
        prova._agente_attivo = lambda c=cervello: c
        prova._cervello_attivo = lambda c=cervello: c
        prova._strumento = lambda nome, j, now: '(dato di prova)'
        viste, vero = [], a._gen

        def gen(system, prompt, want_json=False, purpose='analisi', strumenti=None, vero=vero, viste=viste):
            out = vero(system, prompt, want_json, purpose, strumenti)
            viste.append(out)
            return out
        a._gen = gen
        time.sleep(pausa)
        try:
            prova._chat_pianifica(frase, datetime.now())
        except Exception:      # noqa: BLE001  - un caso rotto non ferma la prova
            pass
        scelta = ''
        for out in viste:
            try:
                scelta = str(json.loads(out).get('azione') or '')
                break
            except (TypeError, ValueError, AttributeError):
                continue
        if not scelta:
            muti += 1
        elif scelta in attesi:
            ok += 1
        else:
            sbagli.append('%s → %s' % (frase, scelta[:30]))
    return {'giusti': ok, 'totale': len(CASI), 'senza_risposta': muti, 'sbagli': sbagli}


class ProvaChatMixin:
    def _prova_stato(self):
        try:
            return json.loads(self.db.kv_get(KV) or '{}')
        except ValueError:
            return {}

    def ia_prova_chat(self, args=None):
        s = self._prova_stato()
        if s.get('in_corso') and time.time() - s.get('inizio', 0) < 1800:
            return {'ok': False, 'data': None, 'error': 'La prova è già in corso.'}
        if not getattr(self.assistant.llm, 'providers', None):
            return {'ok': False, 'data': None, 'error': 'Nessun modello collegato.'}
        self.db.kv_set(KV, json.dumps({'in_corso': True, 'inizio': time.time()}))

        def lavoro():
            try:
                llm = self.assistant.llm
                esito = {'adesso': misura(self, llm, False), 'cervello': misura(self, llm, True)}
                self.db.kv_set(KV, json.dumps(dict(esito, quando=datetime.now().isoformat(timespec='minutes')), ensure_ascii=False))
            except Exception as e:      # noqa: BLE001
                self.db.kv_set(KV, json.dumps({'errore': type(e).__name__}))
        threading.Thread(target=lavoro, daemon=True).start()
        return {'ok': True, 'data': {'avviata': True}, 'error': None}

    def ia_prova_chat_stato(self, args=None):
        return {'ok': True, 'data': self._prova_stato(), 'error': None}


def modulo_prova_chat(app):
    return Modulo('prova_chat', [
        Comando('ia_prova_chat', app.ia_prova_chat, SCRITTURA, conferma=True, descrizione='Prova la chat con il modello vero (usa quota)'),
        Comando('ia_prova_chat_stato', app.ia_prova_chat_stato, LETTURA, descrizione='Esito dell\'ultima prova della chat'),
    ])

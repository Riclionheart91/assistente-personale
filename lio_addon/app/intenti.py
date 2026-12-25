"""Tabella unica degli intenti della chat (router, fase 1). Dietro l'interruttore `router_intenti` (spento di default).
Ogni intento dichiara: nome, a cosa serve, frasi d'esempio (che sono anche i test), se legge o scrive, e chi lo riconosce.
Le frasi d'esempio devono essere riconosciute dal proprio intento: lo verifica tests/test_intenti.py.
Per ora qui vivono gli intenti nuovi; quelli storici restano in core_base.chat_intent e si spostano uno alla volta."""
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Callable

import meteo
from casa import norm
from core_base import parse_when

LETTURA, SCRITTURA = 'lettura', 'scrittura'


@dataclass
class Intento:
    id: str
    descrizione: str
    esempi: list = field(default_factory=list)
    tipo: str = LETTURA                 # LETTURA non cambia niente; SCRITTURA si (e chiede sempre conferma)
    riconosci: Callable = None          # (testo, now) -> dict intento oppure None


def _ora(testo, now):
    t = norm(testo)
    if re.match(r'^(che ora e|che ore sono|che ora fa|dimmi l ora|sai che ore sono)\b', t) and len(t) < 40:
        return {'tipo': 'ora'}
    return None


_RX_AGENDA = re.compile(r'^(?:cosa|che cosa|che)\s+(?:ho|c e|ce|devo fare)\s+(?:in agenda\s+|in calendario\s+)?(oggi|domani|dopodomani|stasera|questa settimana|la prossima settimana|nei prossimi giorni)\s*$')


def _agenda(testo, now):
    t = norm(testo)
    m = _RX_AGENDA.match(t)
    if not m:
        return None
    quando = m.group(1)
    sett = 'settiman' in quando or 'prossimi giorni' in quando
    d = now.date()
    if not sett:
        d, _, _ = parse_when(quando, now)
        d = d or now.date()
    return {'tipo': 'agenda', 'data': d, 'giorni': 7 if sett else 1, 'fascia': 'sera' if quando == 'stasera' else None}


_RX_POSTA = re.compile(r'^(?:cerca|trova|cercami|trovami|guarda|controlla)\s+(?:nella|nelle|nei|in|dentro)\s+(?:la\s+|le\s+)?(?:posta|mail|email)\s+(?:se c e |se ho |di |per )?(.{2,80}?)\s*$')


def _cerca_posta(testo, now):
    m = _RX_POSTA.match(norm(testo))
    if not m:
        return None
    return {'tipo': 'strumento', 'nome': 'cerca_posta', 'j': {'q': m.group(1)}}


REGISTRO = [
    Intento('meteo', 'Che tempo fa o farà (dal meteo di Home Assistant)',
            ['che tempo fa oggi', 'piove domani?', 'quanti gradi ci sono fuori', 'previsioni per sabato'], LETTURA, lambda t, n: meteo.riconosci(t)),
    Intento('ora', "Che ore sono", ['che ore sono', 'che ora è'], LETTURA, _ora),
    Intento('agenda', "Cosa c'è in calendario in un giorno o in una settimana", ['cosa ho oggi', 'che cosa ho domani', 'cosa ho in agenda questa settimana'],
            LETTURA, _agenda),
    Intento('cerca_posta', 'Cerca nella posta già letta (non scrive e non invia niente)', ['cerca nella posta fattura Enel', 'trova nelle mail Agcom'],
            LETTURA, _cerca_posta),
]


def riconosci(testo, now):
    """Primo intento che riconosce la frase, oppure None (allora vale la lettura di sempre)."""
    for i in REGISTRO:
        try:
            r = i.riconosci(testo or '', now)
        except Exception:      # noqa: BLE001  - un riconoscitore difettoso non deve fermare la chat
            r = None
        if r:
            return r
    return None


def catalogo():
    return [{'id': i.id, 'descrizione': i.descrizione, 'esempi': list(i.esempi), 'tipo': i.tipo} for i in REGISTRO]

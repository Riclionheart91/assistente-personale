"""Tabella unica degli intenti: gli esempi sono i test, e una rete di ~35 frasi tiene ferme le regole storiche."""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import core_base as C  # noqa: E402
import intenti as I  # noqa: E402

NOW = datetime(2026, 12, 25, 13, 0)


def _id(r):
    return r['nome'] if r['tipo'] == 'strumento' else r['tipo']


class Tabella(unittest.TestCase):
    def test_ogni_esempio_e_riconosciuto_dal_suo_intento(self):
        for i in I.REGISTRO:
            self.assertTrue(i.esempi, i.id)
            for e in i.esempi:
                r = I.riconosci(e, NOW)
                if r is None:
                    # gli esempi con una parola in piu' possono non essere ancora coperti: li segnalo con il nome dell'intento
                    self.fail('%s: «%s» non riconosciuto' % (i.id, e))
                self.assertEqual(_id(r), i.id, e)

    def test_catalogo(self):
        c = I.catalogo()
        self.assertEqual(len({x['id'] for x in c}), len(c), 'id doppi')
        self.assertTrue(all(x['descrizione'] and x['tipo'] in ('lettura', 'scrittura') for x in c))

    def test_le_scritture_non_stanno_nella_tabella_senza_conferma(self):
        # per ora la tabella ha solo letture: una scrittura deve chiedere conferma (regola ferma di Lio)
        self.assertTrue(all(i.tipo == 'lettura' for i in I.REGISTRO))

    def test_non_rubano_le_frasi_degli_altri(self):
        for t in ["che temperatura c'è in casa", 'accendi la luce del soggiorno', 'scrivi una mail a Marco per il preventivo',
                  'ricordami di chiamare Marco domani alle 10', 'mettimi in calendario dentista domani alle 9', 'mettila nel calendario',
                  'sì', 'no', 'annulla', 'ciao', 'ho tempo domani?', 'quanto ho speso a novembre', 'cosa manca in casa',
                  'cerca la ricetta della carbonara', 'che appuntamenti ho domani']:
            self.assertIsNone(I.riconosci(t, NOW), t)

    def test_agenda_con_i_dati_giusti(self):
        r = I.riconosci('cosa ho domani', NOW)
        self.assertEqual((r['tipo'], r['data'].isoformat(), r['giorni']), ('agenda', '2026-12-26', 1))
        r = I.riconosci('cosa ho in agenda questa settimana', NOW)
        self.assertEqual((r['giorni'],), (7,))

    def test_cerca_posta_estrae_la_ricerca(self):
        r = I.riconosci('cerca nella posta fattura Enel', NOW)
        self.assertEqual(r['j']['q'], 'fattura enel')
        self.assertEqual(I.riconosci('trova nelle mail Agcom', NOW)['j']['q'], 'agcom')

    def test_un_riconoscitore_rotto_non_ferma_la_chat(self):
        rotto = I.Intento('rotto', 'x', ['x'], I.LETTURA, lambda t, n: 1 / 0)
        I.REGISTRO.insert(0, rotto)
        try:
            self.assertIsNotNone(I.riconosci('che ore sono', NOW))
        finally:
            I.REGISTRO.remove(rotto)


class RegoleStoriche(unittest.TestCase):
    """Rete di sicurezza: la lettura di sempre (router spento) non deve cambiare mentre si migrano gli intenti."""
    CASI = {
        'che appuntamenti ho domani': 'agenda', 'cosa ho in agenda questa settimana': 'agenda',
        'mettimi in calendario dentista domani alle 9': 'evento', 'mettila nel calendario': 'evento',
        'ricordami di chiamare Marco domani alle 10': 'promemoria',
        'accendi la luce del soggiorno': 'casa', 'spegni tutte le luci': 'casa', 'spegni la luce della camera': 'casa',
        'imposta il clima a 21 gradi': 'casa', 'chiudi le tapparelle': 'casa', "che temperatura c'è in casa": 'casa_stato',
        'cosa manca in casa': 'inv_manca', 'dove ho messo il trapano': 'inv_cerca', 'quante uova abbiamo': 'inv_cerca',
        'scrivi una mail a Marco per chiedere il preventivo': 'scrivi', 'riassumi la mail del condominio': 'riassumi',
        'quali bollette devo pagare': 'bollette', 'quanto ho speso a novembre': 'spese', 'fammi vedere le pratiche aperte': 'sospeso',
        'ok': 'conferma', 'sì': 'conferma', 'invia': 'conferma', 'no': 'annulla', 'annulla': 'annulla',
        'ciao': 'altro', 'come stai': 'altro', 'grazie': 'altro',
    }

    def test_rete(self):
        for t, atteso in self.CASI.items():
            self.assertEqual(C.chat_intent(t, NOW)['tipo'], atteso, t)


if __name__ == '__main__':
    unittest.main()

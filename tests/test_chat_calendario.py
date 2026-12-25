"""«Mettila nel calendario» e' un'azione (con la data si chiede conferma), non la lettura dell'agenda."""
import os
import sys
import unittest
from datetime import datetime, date, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import core_base as C  # noqa: E402
import api_chat  # noqa: E402

NOW = datetime(2026, 12, 25, 13, 0)


class Intento(unittest.TestCase):
    def test_mettila_nel_calendario_e_un_evento_senza_titolo(self):
        for t in ['Ok riesci a metterla nel calendario?', 'mettila nel calendario', 'puoi aggiungerlo al calendario?']:
            it = C.chat_intent(t, NOW)
            self.assertEqual(it['tipo'], 'evento', t)
            self.assertEqual(it['titolo'], '', t)
            self.assertIsNone(it['data'], t)

    def test_con_data_e_titolo(self):
        it = C.chat_intent("aggiungi al calendario l'udienza Agcom del 28 gennaio alle 10", NOW)
        self.assertEqual((it['tipo'], it['data'], it['ora']), ('evento', date(2027, 1, 28), time(10, 0)))
        self.assertEqual(it['titolo'], "L'udienza Agcom")

    def test_leggere_l_agenda_resta_lettura(self):
        for t in ['che appuntamenti ho domani', 'cosa ho in calendario oggi', 'cosa ho in agenda']:
            self.assertEqual(C.chat_intent(t, NOW)['tipo'], 'agenda', t)


class Contesto(unittest.TestCase):
    def _app(self, hist):
        class Db:
            def kv_get(self, k, d=None):
                import json
                return json.dumps(hist)

        class A(api_chat.ChatMixin if hasattr(api_chat, 'ChatMixin') else object):
            pass
        a = A.__new__(A)
        a.db = Db()
        return a

    def test_titolo_dall_ultima_risposta(self):
        risposta = ("Trovata, c'è la mail di DoNotReply del 10 dicembre sulla conciliazione Agcom UG/879473/2026. "
                    "L'udienza o il seguito a fine gennaio non spuntano nel calendario.")
        a = self._app([["Cercala nella mail", risposta, 1]])
        self.assertEqual(a._titolo_da_contesto(), 'Conciliazione Agcom UG/879473/2026')

    def test_senza_contesto_resta_vuoto(self):
        self.assertEqual(self._app([["ciao", "Ciao!", 1]])._titolo_da_contesto(), '')


if __name__ == '__main__':
    unittest.main()


class TempEsterna(unittest.TestCase):
    def test_sensore_esterno_non_e_una_stanza(self):
        import casa
        stanza = {'id': 'sensor.camera_temperatura', 'nome': 'Camera da letto Temperatura', 'area': 'Camera da letto'}
        self.assertTrue(casa._temp_ambiente(stanza, 10.5))
        esterno = dict(stanza, dev={'id': 'x', 'nome': 'Camera da letto', 'modello': 'Smart Outdoor Module', 'produttore': 'Netatmo'})
        self.assertFalse(casa._temp_ambiente(esterno, 10.5))
        self.assertFalse(casa._temp_ambiente(dict(stanza, nome='Temperatura esterna'), 10.5))
        self.assertFalse(casa._temp_ambiente(dict(stanza, id='sensor.giardino_temp'), 10.5))

"""Meteo in chat: riconoscimento, testo dalle previsioni di Home Assistant, interruttore del router (spento di default)."""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import meteo as M  # noqa: E402

ORA = datetime(2026, 12, 25, 12, 0)
PREV = [
    {'datetime': '2026-12-25T00:00:00+01:00', 'condition': 'cloudy', 'temperature': 8, 'templow': 2, 'precipitation_probability': 10},
    {'datetime': '2026-12-26T00:00:00+01:00', 'condition': 'rainy', 'temperature': 9.4, 'templow': 4, 'precipitation_probability': 80},
    {'datetime': '2026-12-27T00:00:00+01:00', 'condition': 'sunny', 'temperature': 11, 'templow': 1, 'precipitation_probability': 0},
    {'datetime': '2026-12-24T00:00:00+01:00', 'condition': 'snowy', 'temperature': 0, 'templow': -3},
]
ATTRS = {'temperature': 6.2, 'humidity': 71, 'wind_speed': 25, 'wind_speed_unit': 'km/h', 'temperature_unit': '°C'}


class Riconosci(unittest.TestCase):
    def test_frasi_meteo(self):
        casi = {
            'Che tempo fa oggi': ('oggi', 'generico'), 'che tempo farà domani?': ('domani', 'generico'),
            'piove domani?': ('domani', 'pioggia'), 'mi serve l\'ombrello?': ('oggi', 'pioggia'),
            'quanti gradi ci sono fuori': ('ora', 'temp'), 'fa freddo fuori?': ('ora', 'temp'),
            'previsioni per sabato': ('weekend', 'generico'), 'meteo della settimana': ('settimana', 'generico'),
            'nevica dopodomani?': ('dopodomani', 'neve'),
        }
        for t, (q, c) in casi.items():
            r = M.riconosci(t)
            self.assertIsNotNone(r, t)
            self.assertEqual((r['tipo'], r['quando'], r['chiede']), ('meteo', q, c), t)

    def test_frasi_che_non_sono_meteo(self):
        for t in ['non ho tempo', 'quanto tempo ci vuole', 'poco tempo fa ho scritto a Marco', 'che temperatura c\'è in casa',
                  'accendi la luce', 'ho tempo domani?', 'hai tempo libero venerdì', 'cosa devo comprare', '']:
            self.assertIsNone(M.riconosci(t), t)


class Descrivi(unittest.TestCase):
    def test_oggi_con_stato_attuale(self):
        t = M.descrivi('partlycloudy', ATTRS, PREV, {'quando': 'oggi', 'chiede': 'generico'}, ORA)
        self.assertIn('Adesso fuori: parzialmente nuvoloso, 6 °C', t)
        self.assertIn('umidità 71%', t)
        self.assertIn('vento 25 km/h', t)
        self.assertIn('Oggi: nuvoloso, tra 2 e 8 °C', t)

    def test_domani_pioggia(self):
        t = M.descrivi('cloudy', ATTRS, PREV, {'quando': 'domani', 'chiede': 'pioggia'}, ORA)
        self.assertTrue(t.startswith('Sì.'))
        self.assertIn('pioggia 80%', t)

    def test_nessuna_pioggia(self):
        t = M.descrivi('cloudy', ATTRS, PREV, {'quando': 'dopodomani', 'chiede': 'pioggia'}, ORA)
        self.assertTrue(t.startswith('No'))

    def test_i_giorni_passati_non_contano(self):
        t = M.descrivi('cloudy', ATTRS, PREV, {'quando': 'settimana', 'chiede': 'generico'}, ORA)
        self.assertNotIn('neve', t)
        self.assertEqual(len(t.splitlines()), 3)

    def test_senza_previsioni_dice_lo_stato_attuale(self):
        t = M.descrivi('sunny', ATTRS, [], {'quando': 'domani', 'chiede': 'generico'}, ORA)
        self.assertIn('Adesso fuori: sereno', t)
        self.assertIn('Le previsioni non sono disponibili', t)

    def test_nessun_dato(self):
        self.assertIn('non mi dà dati', M.descrivi('unavailable', {}, [], {'quando': 'ora'}, ORA))


class RouterSpento(unittest.TestCase):
    def test_default_spento(self):
        import assistant_core as core
        self.assertFalse(core.Assistant.SETTING_DEFAULTS['router_intenti'])


if __name__ == '__main__':
    unittest.main()

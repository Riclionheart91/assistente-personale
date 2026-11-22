import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
from bus import EventBus  # noqa: E402


class TestBus(unittest.TestCase):
    def test_emit_chiama_tutti_e_un_errore_non_ferma_gli_altri(self):
        visti, log = [], []
        b = EventBus(log.append)
        b.on('x', lambda a: visti.append(('1', a)))
        b.on('x', lambda a: 1 / 0)
        b.on('x', lambda a: visti.append(('3', a)))
        self.assertEqual(b.emit('x', a=5), 2)
        self.assertEqual(visti, [('1', 5), ('3', 5)])
        self.assertEqual(len(log), 1)

    def test_evento_senza_iscritti(self):
        self.assertEqual(EventBus().emit('niente', a=1), 0)


if __name__ == '__main__':
    unittest.main()

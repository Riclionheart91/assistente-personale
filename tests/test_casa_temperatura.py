"""«Fa molto caldo»: solo per l'aria di una stanza, mai per scaldabagno, caldaia o elettrodomestici."""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import casa  # noqa: E402


def sensore(eid, nome, valore, area='Antibagno'):
    return {'id': eid, 'dominio': 'sensor', 'nome': nome, 'classe': 'lettura', 'stato': str(valore), 'area': area,
            'attrs': {'device_class': 'temperature', 'unit_of_measurement': '°C'}}


def schede(*ents):
    return [s for s in casa.schede_casa(list(ents), datetime(2026, 12, 23, 12, 0)) if s['id'].startswith('casa:temp.')]


def test_scaldabagno_non_e_una_stanza():
    assert schede(sensore('sensor.antibagno_scaldabagno_temperatura', 'Scaldabagno temperatura', 50)) == []


def test_valore_impossibile_per_l_aria():
    assert schede(sensor_alto := sensore('sensor.sensore_x', 'Sensore X', 52)) == []
    assert sensor_alto


def test_stanza_vera_resta_segnalata():
    r = schede(sensore('sensor.soggiorno_temperatura', 'Soggiorno temperatura', 30, 'Soggiorno'))
    assert len(r) == 1 and r[0]['titolo'] == 'Fa molto caldo'
    r = schede(sensore('sensor.camera_temperatura', 'Camera temperatura', 12, 'Camera'))
    assert len(r) == 1 and r[0]['titolo'] == 'Fa freddo'

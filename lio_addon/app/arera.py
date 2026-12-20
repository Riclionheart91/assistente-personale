"""Offerte luce e gas dal Portale Offerte di ARERA (dati aperti, un file XML al giorno).
Passo 1: scarica i file, ne tiene un campione leggibile e dice cosa ha trovato; il confronto si costruisce sopra questi dati."""
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timedelta

BASE = 'https://www.ilportaleofferte.it'
PAGINA = BASE + '/portaleOfferte/it/open-data.page'
MAX_BYTE = 90 * 1024 * 1024
CAMPIONE = 400 * 1024
_SOLARE = re.compile(r'fotovolt|pannell|solar|autoprodu|\\bfv\\b|prosumer')
UA = {'User-Agent': 'Mozilla/5.0 (assistente-personale; dati aperti ARERA)'}


def _get(url, limite=MAX_BYTE, timeout=60):
    """(stato, byte). Stato 0 se la rete non risponde."""
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(limite + 1)[:limite]
    except urllib.error.HTTPError as e:
        return e.code, b''
    except Exception:
        return 0, b''


def url_possibili(tipo, oggi, giorni=6):
    """Indirizzi dei file XML delle offerte del mercato libero (E luce, G gas) per gli ultimi giorni."""
    out = []
    for n in range(giorni):
        d = oggi - timedelta(days=n)
        for mese in ('%d_%02d' % (d.year, d.month), '%d_%d' % (d.year, d.month)):
            out.append('%s/portaleOfferte/resources/opendata/csv/offerteML/%s/PO_Offerte_%s_MLIBERO_%s.xml'
                       % (BASE, mese, tipo, d.strftime('%Y%m%d')))
    return out


def link_dalla_pagina(html):
    """Collegamenti ai file XML/CSV nella pagina Open Data."""
    t = html.decode('utf-8', 'replace') if isinstance(html, bytes) else html
    urls = re.findall(r'(?:href|src)=["\']([^"\']+\.(?:xml|csv|zip)(?:\?[^"\']*)?)["\']', t, re.I)
    out = []
    for u in urls:
        if u.startswith('/'):
            u = BASE + u
        if u.startswith('http') and u not in out:
            out.append(u)
    return out


def aggiorna(cartella, oggi):
    """Scarica i file del giorno e salva un campione in cartella. Ritorna un riepilogo senza dati personali."""
    os.makedirs(cartella, exist_ok=True)
    esito = {'quando': oggi.isoformat(), 'file': []}
    st, pagina = _get(PAGINA, 2_000_000, 30)
    esito['pagina'] = st
    trovati = link_dalla_pagina(pagina) if st == 200 else []
    if pagina:
        with open(os.path.join(cartella, 'pagina_opendata.html'), 'wb') as f:
            f.write(pagina[:80_000])
    esito['link_pagina'] = trovati[:12]
    for tipo in ('E', 'G'):
        cand = [u for u in trovati if re.search(r'Offerte_%s_MLIBERO' % tipo, u)] + url_possibili(tipo, oggi)
        ok = None
        for u in cand:
            st, dati = _get(u)
            if st == 200 and b'<' in dati[:200]:
                ok = (u, dati)
                break
        if not ok:
            esito['file'].append({'tipo': tipo, 'trovato': False, 'provati': len(cand)})
            continue
        u, dati = ok
        with open(os.path.join(cartella, 'campione_%s.xml' % tipo), 'wb') as f:
            f.write(dati[:CAMPIONE])
        completo = os.path.join(cartella, 'completo_%s.xml' % tipo)
        n_fisse = 0
        try:
            with open(completo, 'wb') as f:
                f.write(dati)
            riep = {}
            fisse = leggi_offerte(completo, tipo, riepilogo=riep)
            try:  # le condizioni limitanti piu' frequenti, per vedere quali zone/requisiti esistono davvero
                with open(os.path.join(cartella, 'condizioni_%s.json' % tipo), 'w') as fh:
                    json.dump(sorted(riep.items(), key=lambda kv: -kv[1])[:150], fh, ensure_ascii=False)
            except OSError:
                pass
            salva_offerte(cartella, tipo, fisse)
            n_fisse = len(fisse)
        except Exception as e:
            esito['errore_lettura_%s' % tipo] = type(e).__name__
        finally:
            try:
                os.remove(completo)
            except OSError:
                pass
        esito['file'].append({'tipo': tipo, 'trovato': True, 'url': u, 'byte': len(dati), 'offerte': dati.count(b'<offerta') or dati.count(b':offerta'), 'fisse': n_fisse})
    return esito


def _nome(tag):
    return tag.rsplit('}', 1)[-1].upper()


def _num(t):
    try:
        t = str(t).strip()
        return float(t.replace(',', '.')) if t else None
    except ValueError:
        return None


# Codici del Portale Offerte: unita' di misura 01 = euro/anno, 03 = euro/kWh, 04 = euro/Smc
_UM_ANNO, _UM_KWH, _UM_SMC = '01', '03', '04'


def _condizioni_limitanti(el):
    """Testi delle condizioni contrattuali segnate come limitanti (LIMITANTE 01): e' li' che si legge una zona o un requisito."""
    out = []
    for c in el.iter():
        if _nome(c.tag) != 'CONDIZIONICONTRATTUALI':
            continue
        if (c.findtext('{*}LIMITANTE') or '').strip() == '01':
            d = re.sub(r'\s+', ' ', c.findtext('{*}DESCRIZIONE') or '').strip()
            if d and d[:200] not in out:
                out.append(d[:200])
    return out[:3]


def _offerta(el, tipo):
    """Offerta compatta, o None se non e' un'offerta domestica a prezzo fisso confrontabile (niente solare, niente variabili)."""
    def t(k):
        return (el.findtext('.//{*}' + k) or '').strip()
    if t('TIPO_CLIENTE') != '01' or t('TIPO_OFFERTA') != '01':  # 01 domestico, 01 prezzo fisso
        return None
    comp = el.findall('{*}ComponenteImpresa')
    descr = ' '.join([t('NOME_OFFERTA'), t('DESCRIZIONE')] + [(c.findtext('{*}NOME') or '') + ' ' + (c.findtext('{*}DESCRIZIONE') or '') for c in comp]).lower()
    if _SOLARE.search(descr):  # legate a pannelli solari / fotovoltaico: non confrontabili con chi non li ha
        return None
    prezzo, quota = 0.0, 0.0
    um_energia = _UM_KWH if tipo == 'E' else _UM_SMC
    trovato = False
    for c in comp:
        per_fascia = []
        for iv in c.findall('{*}IntervalloPrezzi'):
            v = _num(iv.findtext('{*}PREZZO'))
            um = (iv.findtext('{*}UNITA_MISURA') or '').strip()
            if v is None or (iv.findtext('{*}CONSUMO_A') or '').strip() not in ('', None):
                continue
            if um == um_energia:
                per_fascia.append(v)
            elif um == _UM_ANNO:
                quota += v
        if per_fascia:
            prezzo += sum(per_fascia) / len(per_fascia)  # piu' fasce orarie: uso la media
            trovato = True
    if not trovato:
        return None
    fine = t('DATA_FINE')
    m = re.match(r'(\d{2})/(\d{2})/(\d{4})', fine)
    fine = '%s-%s-%s' % (m.group(3), m.group(2), m.group(1)) if m else ''
    sito = t('URL_SITO_VENDITORE') or t('URL_OFFERTA')
    url = t('URL_OFFERTA') or sito
    if url and not url.startswith('http'):
        url = 'https://' + url
    cmin, cmax = _num(t('CONSUMO_MIN')), _num(t('CONSUMO_MAX'))
    lim = _condizioni_limitanti(el)
    return {'nome': t('NOME_OFFERTA'), **({'lim': lim} if lim else {}), 'venditore': re.sub(r'^https?://(www\.)?', '', sito).split('/')[0] or t('PIVA_UTENTE'),
            'prezzo': round(prezzo, 5), 'quota_anno': round(quota, 2), 'fine': fine, 'durata': t('DURATA'), 'url': url,
            'cod': t('COD_OFFERTA'), 'cmin': cmin if cmin else None, 'cmax': cmax if cmax and cmax < 9e7 else None}


def leggi_offerte(percorso, tipo, max_offerte=4000, riepilogo=None):
    """Legge il file XML a pezzi (senza caricarlo tutto in memoria) e tiene le offerte fisse domestiche, le piu' economiche."""
    out = []
    try:
        for _, el in ET.iterparse(percorso, events=('end',)):
            if _nome(el.tag) == 'OFFERTA':
                o = _offerta(el, tipo)
                if o:
                    out.append(o)
                    if riepilogo is not None:
                        for x in o.get('lim', []):
                            riepilogo[x[:140]] = riepilogo.get(x[:140], 0) + 1
                el.clear()
    except ET.ParseError:  # file troncato: tengo quello che ho letto
        if not out:
            raise
    ref = 2500 if tipo == 'E' else 1000
    out.sort(key=lambda o: o['prezzo'] * ref + o['quota_anno'])
    return out[:max_offerte]


def salva_offerte(cartella, tipo, offerte):
    with open(os.path.join(cartella, 'offerte_%s.json' % tipo), 'w') as f:
        json.dump(offerte, f, ensure_ascii=False)


def carica_offerte(cartella, tipo):
    try:
        with open(os.path.join(cartella, 'offerte_%s.json' % tipo)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []

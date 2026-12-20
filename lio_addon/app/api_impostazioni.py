"""Impostazioni del pannello e stato dei servizi: mixin di Assistant."""
import re
import ocr



class ImpostazioniMixin:
    def setting(self, key):
        v = self.db.kv_get('setting:' + key)
        if key in self.STR_DEFAULTS:
            return v if v else self.STR_DEFAULTS[key]
        if key in self.NUM_DEFAULTS:
            try:
                return float(v) if v is not None else self.NUM_DEFAULTS[key]
            except ValueError:
                return self.NUM_DEFAULTS[key]
        if v is None:
            return self.SETTING_DEFAULTS[key]
        if key in self.NUM_SETTINGS:
            lo, hi = self.NUM_SETTINGS[key]
            try:
                n = int(v)
            except ValueError:
                return self.SETTING_DEFAULTS[key]
            return n if lo <= n <= hi else self.SETTING_DEFAULTS[key]
        return v == '1'

    def auto_move_enabled(self):
        return self.setting('auto_move')

    def brief_enabled(self):
        return self.setting('briefing')

    def _tutte_impostazioni(self):
        d = {k: self.setting(k) for k in self.SETTING_DEFAULTS}
        d.update({k: self.setting(k) for k in self.NUM_DEFAULTS})
        d.update({k: self.setting(k) for k in self.STR_DEFAULTS})
        d['ocr_stato'] = ocr.stato()
        return d

    def _api_settings_get(self, args):
        return self._ok(self._tutte_impostazioni())

    def _api_settings_set(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per cambiare un\'impostazione.')
        k, v = args.get('key'), args.get('value')
        if k in self.STR_DEFAULTS:
            t = re.sub(r'\s+', ' ', str(v or '')).strip().strip('/')
            if not t:  # vuoto = torna al valore di fabbrica
                self.db.q('DELETE FROM kv WHERE k=?', ('setting:' + k,))
            elif len(t) > 120 or '..' in t.split('/') or re.search(r'[\\:*?"<>|\x00-\x1f]', t):
                return self._err('Percorso non valido.')
            else:
                self.db.kv_set('setting:' + k, t)
            return self._ok(self._tutte_impostazioni())
        if k in self.NUM_DEFAULTS:
            try:
                n = float(str(v).replace(',', '.')) if not isinstance(v, bool) else None
            except ValueError:
                n = None
            if n is None or not (0 <= n <= 10000):
                return self._err('Valore non valido.')
            self.db.kv_set('setting:' + k, repr(int(n)) if n == int(n) else repr(round(n, 2)))
            return self._ok(self._tutte_impostazioni())
        if k not in self.SETTING_DEFAULTS:
            return self._err('Impostazione sconosciuta.')
        if k in self.NUM_SETTINGS:
            lo, hi = self.NUM_SETTINGS[k]
            try:
                n = int(v) if not isinstance(v, bool) and str(v).strip().lstrip('-').isdigit() else None
            except (TypeError, ValueError):
                n = None
            if n is None or not lo <= n <= hi:
                return self._err('Scegli un numero di giorni da %d a %d.' % (lo, hi))
            self.db.kv_set('setting:' + k, str(n))
            return self._ok({kk: self.setting(kk) for kk in self.SETTING_DEFAULTS})
        if isinstance(v, str) and v.lower() in ('true', 'false', '1', '0'):
            v = v.lower() in ('true', '1')
        elif isinstance(v, int) and v in (0, 1):
            v = bool(v)
        if not isinstance(v, bool):
            return self._err('Valore non valido.')
        self.db.kv_set('setting:' + k, '1' if v else '0')
        return self._ok(self._tutte_impostazioni())

    def _api_servizio_stato(self, args):
        return self._ok(self._servizi())

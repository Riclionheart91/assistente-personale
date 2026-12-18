"""Copie di sicurezza e MEGA (rclone): mixin di Assistant."""
import json
import os
import threading
import backup


class BackupMixin:
    # ----- copie di sicurezza e MEGA (rclone sul Raspberry; MEGA solo se configurato da te)
    def _dir_dati(self):
        return getattr(self, 'data_dir', None) or self.settings.get('data_dir')

    def _mega_esito(self, cosa, ok, testo=''):
        self.db.kv_set('mega_ultimo', json.dumps({'cosa': cosa, 'ok': bool(ok), 'testo': testo[:120],
                                                  'quando': self.now().isoformat(timespec='seconds')}))

    def _invia_mega(self, backup_anche=True, archivio=True):
        base = self._dir_dati()
        try:
            pres, conf = backup.rclone_pronto(base)
            if not (pres and conf):
                return
            n = ''
            if backup_anche:
                n += 'copie %.1f MB' % backup.invia_backup(base)
            if archivio:
                n += (' ' if n else '') + '%d file archivio' % backup.invia_archivio(base)
            self._mega_esito('invio', True, n)
        except Exception as e:
            self.log('mega errore: %s' % str(e)[:100])
            self._mega_esito('invio', False, str(e)[:100])

    def backup_notte(self):
        """Copia di sicurezza (rotazione 7 giornaliere, 4 settimanali, 6 mensili) e invio a MEGA se disponibile."""
        base = self._dir_dati()
        if not base:
            return {'ok': False}
        try:
            backup.crea(base, self.now().date())
            tolti = backup.ruota(os.path.join(base, 'backup'), self.now().date())
        except Exception as e:
            self.log('backup errore: %s' % type(e).__name__)
            self._mega_esito('copia', False, type(e).__name__)
            return {'ok': False}
        self.registra('backup', 'Copia di sicurezza fatta (%d vecchie tolte)' % len(tolti))
        threading.Thread(target=self._invia_mega, daemon=True).start()
        if hasattr(self, 'smb_copie_notte'):
            threading.Thread(target=self.smb_copie_notte, daemon=True).start()
        return {'ok': True, 'tolti': len(tolti)}

    def _api_mega_stato(self, args):
        base = self._dir_dati()
        if not base:
            return self._err('Cartella dati non configurata.')
        d = backup.stato(base)
        try:
            d['ultimo_invio'] = json.loads(self.db.kv_get('mega_ultimo') or 'null')
        except ValueError:
            d['ultimo_invio'] = None
        return self._ok(d)

    def _api_backup_ora(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        r = self.backup_notte()
        return self._ok(r) if r.get('ok') else self._err('Non sono riuscita a fare la copia.')

    def _api_mega_invia(self, args):
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita.')
        base = self._dir_dati()
        pres, conf = backup.rclone_pronto(base) if base else (False, False)
        if not pres:
            return self._err('rclone non e\' installato sul Raspberry.')
        if not conf:
            return self._err('MEGA non e\' ancora configurato in rclone.')
        threading.Thread(target=self._invia_mega, daemon=True).start()
        self.registra('mega_invio', 'Invio a MEGA avviato')
        return self._ok({'msg': 'Invio avviato.'})

"""Linux regression checks for security-sensitive plugin boundaries (no live services)."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from postgresManager.credentials import admin_password
from postgresManager import utils as pg
from redisManager import utils as redis
from fail2ban import ssh_alerts


class SecurityContracts(unittest.TestCase):
    def test_existing_admin_password_migrates_without_rotation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'admin'
            path.write_bytes(b'legacy-test-fixture\n')
            self.assertEqual(admin_password(str(path)), 'legacy-test-fixture')
            self.assertNotIn(b'legacy-test-fixture', path.read_bytes())
            stored = path.read_bytes()
            self.assertEqual(admin_password(str(path), True), 'legacy-test-fixture')
            self.assertEqual(stored, path.read_bytes())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.with_suffix('.key').unlink()
            with self.assertRaises(FileNotFoundError):
                admin_password(str(path), True)
            self.assertEqual(stored, path.read_bytes())

    def test_new_admin_login_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'admin')
            self.assertEqual('', admin_password(path))
            password = admin_password(path, create=True)
            self.assertGreaterEqual(len(password), 32)
            self.assertEqual(password, admin_password(path))

    def test_sql_transport_and_connection_name(self):
        self.assertEqual(pg.quote_literal("a\\b'c"), "E'a\\\\b''c'")
        with patch.object(pg.subprocess, 'run') as run:
            self.assertFalse(pg._psql("SELECT 1", "invalid db")[0])
            run.assert_not_called()
            run.return_value.returncode = 0
            run.return_value.stdout = '1\n'
            self.assertTrue(pg._scalar("SELECT 1"))
            argv = run.call_args.args[0]
            self.assertNotIn('SELECT 1', argv)
            self.assertEqual(run.call_args.kwargs['input'], 'SELECT 1')
            self.assertEqual(run.call_args.kwargs['env']['PGDATABASE'], 'postgres')

    def test_redis_uses_only_service_or_known_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            active = Path(directory) / 'active.conf'
            active.touch()
            alias = Path(directory) / 'alias.conf'
            alias.symlink_to(active)
            with patch.object(redis, 'get_redis_info', return_value=('config_file:'+str(active), None)):
                self.assertEqual(redis._approved_config(str(active)), str(active))
                self.assertIsNone(redis._approved_config(str(alias)))
                self.assertIsNone(redis._approved_config('/etc/unrelated.conf'))

    def test_application_root_boundaries(self):
        with patch.dict(sys.modules, {'plogical.CPNLogFileWriter': Mock()}):
            from pm2Manager.utils import _application_path
        with tempfile.TemporaryDirectory() as directory:
            trusted = Path(directory) / 'apps'
            outside = Path(directory) / 'apps-other'
            trusted.mkdir()
            outside.mkdir()
            (trusted / 'link').symlink_to(outside, target_is_directory=True)
            with patch.dict(os.environ, {'CPN_PM2_APP_ROOTS': str(trusted)}):
                self.assertEqual(_application_path(str(trusted)), str(trusted))
                self.assertEqual(_application_path(str(trusted / 'app.js')), str(trusted / 'app.js'))
                self.assertIsNone(_application_path(str(outside)))
                self.assertIsNone(_application_path(str(trusted / 'link' / 'app.js')))
                self.assertIsNone(_application_path('../relative'))

    def test_ssh_alerts_contain_only_normalized_addresses(self):
        lines = ['Failed password for root from 2001:0db8::1 port 22',
                 'Failed password for root from unknown port 22']
        with patch.object(ssh_alerts, '_read_log_lines', return_value=lines):
            alerts = ssh_alerts.analyze_ssh_security_alerts()
            self.assertEqual(len(alerts), 1)
            self.assertEqual(alerts[0]['ips'], ['2001:db8::1'])


if __name__ == '__main__':
    unittest.main()

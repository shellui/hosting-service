"""tools/healthcheck.py worker-mode marker."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


def _load_healthcheck():
    path = Path(settings.BASE_DIR) / 'tools' / 'healthcheck.py'
    spec = importlib.util.spec_from_file_location('tools_healthcheck', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class HealthcheckWorkerModeTests(SimpleTestCase):
    def setUp(self):
        self.module = _load_healthcheck()
        self.marker = Path(tempfile.mkdtemp()) / 'hosting-worker-mode'
        self.module.WORKER_MODE_MARKER = str(self.marker)

    def tearDown(self):
        if self.marker.exists():
            self.marker.unlink()
        if self.marker.parent.exists():
            self.marker.parent.rmdir()

    def test_marker_file_is_worker_mode(self):
        self.assertFalse(self.module._is_worker_mode())
        self.marker.write_text('')
        self.assertTrue(self.module._is_worker_mode())

    def test_main_passes_when_the_marker_is_present(self):
        self.marker.write_text('')
        self.assertEqual(self.module.main(), 0)

    def test_script_passes_as_root_and_as_non_root(self):
        """Docker runs this as root when USER is unset, and as the container uid otherwise.

        The checkout is not world-readable on GitHub runners, so the script and marker
        are copied under a public temp directory before the non-root run.
        """
        if not shutil.which('sudo') or not os.path.isfile('/usr/bin/python3'):
            self.skipTest('sudo and /usr/bin/python3 are required')
        probe = subprocess.run(['sudo', '-n', 'true'], capture_output=True)
        if probe.returncode != 0:
            self.skipTest('passwordless sudo is required')
        public = Path(tempfile.mkdtemp(prefix='healthcheck-uid-'))
        self.addCleanup(shutil.rmtree, public, ignore_errors=True)
        public.chmod(0o755)
        script = public / 'healthcheck.py'
        shutil.copyfile(Path(settings.BASE_DIR) / 'tools' / 'healthcheck.py', script)
        script.chmod(0o644)
        marker = public / 'hosting-worker-mode'
        for user, expect_root in (('root', True), ('nobody', False)):
            with self.subTest(user=user):
                uid = subprocess.run(
                    ['sudo', '-n', '-u', user, '/usr/bin/python3', '-c', 'import os; print(os.geteuid())'],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=True,
                )
                self.assertEqual(uid.stdout.strip() == '0', expect_root, uid.stdout)
                if marker.exists():
                    marker.unlink()
                missing = self._run_healthcheck(user, script, marker)
                self.assertEqual(missing.returncode, 1, missing.stderr)
                self.assertIn('healthcheck failed:', missing.stderr)
                marker.write_text('')
                marker.chmod(0o644)
                present = self._run_healthcheck(user, script, marker)
                self.assertEqual(present.returncode, 0, present.stderr)

    def _run_healthcheck(self, user, script, marker):
        return subprocess.run(
            [
                'sudo',
                '-n',
                '-u',
                user,
                'env',
                f'WORKER_MODE_MARKER={marker}',
                '/usr/bin/python3',
                str(script),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )

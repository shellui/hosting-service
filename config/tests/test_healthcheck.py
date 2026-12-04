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
        """The installed script is root-owned. Docker runs it as root, and a non-root uid can still run it.

        The image path is /usr/local/libexec/shellui-healthcheck.py. This copy uses that
        file name under a root-owned directory, because the checkout is not world-readable
        and the runner has no appuser. nobody stands in for that non-root uid.
        """
        if not shutil.which('sudo') or not os.path.isfile('/usr/bin/python3'):
            self.skipTest('sudo and /usr/bin/python3 are required')
        probe = subprocess.run(['sudo', '-n', 'true'], capture_output=True)
        if probe.returncode != 0:
            self.skipTest('passwordless sudo is required')
        public = Path(tempfile.mkdtemp(prefix='healthcheck-uid-'))
        self.addCleanup(lambda: subprocess.run(['sudo', '-n', 'rm', '-rf', str(public)], check=False))
        script = public / 'shellui-healthcheck.py'
        shutil.copyfile(Path(settings.BASE_DIR) / 'tools' / 'healthcheck.py', script)
        subprocess.run(['sudo', '-n', 'chown', 'root:root', str(public), str(script)], check=True)
        subprocess.run(['sudo', '-n', 'chmod', '0755', str(public), str(script)], check=True)
        self._assert_root_owned_and_not_writable(script)
        marker_dir = Path(tempfile.mkdtemp(prefix='healthcheck-marker-'))
        self.addCleanup(shutil.rmtree, marker_dir, ignore_errors=True)
        marker_dir.chmod(0o755)
        marker = marker_dir / 'hosting-worker-mode'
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

    def _assert_root_owned_and_not_writable(self, script):
        probe = subprocess.run(
            [
                'sudo',
                '-n',
                '-u',
                'nobody',
                '/usr/bin/python3',
                '-c',
                (
                    'import os, stat\n'
                    f'path = {str(script)!r}\n'
                    'st = os.stat(path)\n'
                    'parent = os.stat(os.path.dirname(path))\n'
                    'mode = stat.S_IMODE(st.st_mode)\n'
                    'assert st.st_uid == 0 and st.st_gid == 0, (st.st_uid, st.st_gid)\n'
                    'assert mode == 0o755, oct(mode)\n'
                    'assert parent.st_uid == 0\n'
                    'assert not stat.S_IMODE(parent.st_mode) & (stat.S_IWGRP | stat.S_IWOTH)\n'
                    'assert not os.access(path, os.W_OK)\n'
                    'assert not os.access(os.path.dirname(path), os.W_OK)\n'
                    'try:\n'
                    '    open(path, "a")\n'
                    'except PermissionError:\n'
                    '    pass\n'
                    'else:\n'
                    '    raise SystemExit("non-root uid can write the healthcheck")\n'
                ),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)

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

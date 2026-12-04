"""Workflow supply-chain checks: pinned actions and the gitleaks checksum."""

from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

_WORKFLOWS = Path(settings.BASE_DIR) / '.github' / 'workflows'
_USES = re.compile(r"""uses:\s*['"]?([^'"#\s]+)""")
_SHA = re.compile(r'^[0-9a-f]{40}$')


class WorkflowPinTests(SimpleTestCase):
    def test_uses_are_commit_shas(self):
        failures = []
        for path in sorted(_WORKFLOWS.glob('*.yml')):
            for number, line in enumerate(path.read_text().splitlines(), start=1):
                match = _USES.search(line)
                if match is None:
                    continue
                ref = match.group(1)
                if ref.startswith('./'):
                    continue
                action, sep, pin = ref.rpartition('@')
                if not sep or not action or _SHA.fullmatch(pin) is None:
                    failures.append(f'{path.relative_to(settings.BASE_DIR)}:{number}: {ref}')
        self.assertEqual(failures, [])

    def test_gitleaks_checksum_runs_before_extract(self):
        text = (_WORKFLOWS / 'ci.yml').read_text()
        checksum = text.find('sha256sum -c -')
        extract = text.find('tar -xz')
        self.assertGreater(checksum, 0)
        self.assertGreater(extract, checksum)
        self.assertNotIn('| tar ', text)
        self.assertRegex(
            text,
            r'expected="[0-9a-f]{64}"',
        )

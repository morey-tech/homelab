"""Exercise the one-time HTTP migration on a temporary configuration volume."""

import json
from pathlib import Path
import stat
import tempfile
import unittest

from migrate_http import migrate

BEFORE = b"# User settings\ndefault_config:\nautomation: !include automations.yaml\n\n"
HTTP = b"""http:
  use_x_forwarded_for: true
  trusted_proxies:
    - 192.168.0.0/16
    - 10.0.0.0/8

"""
AFTER = b"homekit:\n  name: !secret bridge_name\n"


class TestHttpMigration(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = self.root / "configuration.yaml"
        self.config.write_bytes(BEFORE + HTTP + AFTER)
        self.config.chmod(0o664)
        self.backup = self.root / "configuration.yaml.pre-http-migration"
        self.storage = self.root / ".storage/http"
        self.storage.parent.mkdir()
        self.stable = {
            "server_port": 8123,
            "use_x_forwarded_for": True,
            "trusted_proxies": ["192.168.0.0/16", "10.0.0.0/8"],
            "error": None,
        }
        self.write_storage()

    def write_storage(self, **changes):
        data = {"yaml_migration_done": True, "pending": None, "stable": self.stable}
        self.storage.write_text(json.dumps({"data": data | changes}))

    def test_removes_only_http_once(self):
        original_store = self.storage.read_bytes()
        migrate(self.root)
        self.assertEqual(self.config.read_bytes(), BEFORE + AFTER)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o664)
        self.assertEqual(self.backup.read_bytes(), BEFORE + HTTP + AFTER)
        self.assertEqual(self.storage.read_bytes(), original_store)
        # A deliberate rollback must survive the next restart.
        self.config.write_bytes(self.backup.read_bytes())
        migrate(self.root)
        self.assertEqual(self.config.read_bytes(), BEFORE + HTTP + AFTER)

    def test_requires_matching_stable_import(self):
        for changes in (
            {"yaml_migration_done": False},
            {"pending": self.stable},
            {"stable": None},
            {"stable": self.stable | {"error": "apply_failed"}},
            {"stable": self.stable | {"trusted_proxies": []}},
            {"stable": self.stable | {"use_x_forwarded_for": False}},
        ):
            with self.subTest(changes=changes):
                self.write_storage(**changes)
                migrate(self.root)
                self.assertEqual(self.config.read_bytes(), BEFORE + HTTP + AFTER)
                self.assertFalse(self.backup.exists())

    def test_skips_missing_ambiguous_or_changed_section(self):
        for section in (
            b"",
            HTTP * 2,
            HTTP + b"  server_port: 8123\n",
            HTTP + b"  use_x_forwarded_for: true\n",
            HTTP + b"# Keep this comment\n",
            b"http: !include http.yaml\n",
        ):
            with self.subTest(section=section):
                self.config.write_bytes(BEFORE + section + AFTER)
                migrate(self.root)
                self.assertEqual(self.config.read_bytes(), BEFORE + section + AFTER)
                self.assertFalse(self.backup.exists())

import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest

import yaml

from security_dashboard import install, REGISTRATION


class SecurityDashboardTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".storage").mkdir()
        self.config = self.root / "configuration.yaml"
        self.backup = self.root / "configuration.yaml.pre-security-dashboard"
        self.output = self.root / "home-security.yaml"
        self.original = b"# Keep this\ndefault_config:\nautomation: !include automations.yaml\nkey: !secret local"
        self.config.write_bytes(self.original)
        self.config.chmod(0o640)
        self.entities = [
            {"entity_id": "person.one"},
            {"entity_id": "person.two"},
            {"entity_id": "person.hidden", "hidden_by": "user"},
            {"entity_id": "camera.one", "platform": "unifiprotect", "device_id": "a"},
            {"entity_id": "camera.two", "platform": "unifiprotect", "device_id": "b"},
            {"entity_id": "camera.three", "platform": "unifiprotect"},
            {"entity_id": "camera.other", "platform": "generic"},
            {
                "entity_id": "camera.off",
                "platform": "unifiprotect",
                "disabled_by": "user",
            },
            {"entity_id": "event.one", "platform": "unifiprotect"},
        ]
        self.registry("core.entity_registry", entities=self.entities)
        self.registry(
            "core.device_registry",
            devices=[
                {"id": "a", "name": "Camera 1", "name_by_user": "Front"},
                {"id": "b", "name": "Side"},
            ],
        )
        self.registry("lovelace_dashboards", items=[{"url_path": "map"}])

    def registry(self, filename, **data):
        (self.root / ".storage" / filename).write_text(json.dumps({"data": data}))

    def test_people_and_live_cameras(self):
        install(self.root)
        (view,) = yaml.safe_load(self.output.read_bytes())["views"]
        self.assertEqual((view["type"], view["max_columns"]), ("sections", 3))
        self.assertEqual(
            [b["entity"] for b in view["badges"]], ["person.one", "person.two"]
        )
        self.assertTrue(all(b["show_name"] and b["show_state"] for b in view["badges"]))
        cards = [s["cards"][0] for s in view["sections"]]
        self.assertEqual(
            [c["entity"] for c in cards], ["camera.one", "camera.two", "camera.three"]
        )
        self.assertEqual([c.get("name") for c in cards], ["Front", "Side", None])
        for card in cards:
            self.assertEqual(card["camera_view"], "live")
            self.assertEqual(card["tap_action"], {"action": "more-info"})

    def test_register_once_and_refresh_entities(self):
        install(self.root)
        self.assertEqual(self.backup.read_bytes(), self.original)
        self.assertEqual(self.config.read_bytes(), self.original + b"\n" + REGISTRATION)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640)
        before = self.output.stat().st_ino
        install(self.root)
        self.assertEqual(self.output.stat().st_ino, before)
        updated = self.config.read_bytes().replace(
            b"show_in_sidebar: true", b"show_in_sidebar: false"
        )
        self.config.write_bytes(updated)
        self.entities[0]["entity_id"] = "person.renamed"
        self.registry("core.entity_registry", entities=self.entities)
        install(self.root)
        self.assertIn("person.renamed", self.output.read_text())
        self.assertEqual(self.config.read_bytes(), updated)
        self.assertEqual(self.backup.read_bytes(), self.original)

    def test_preserve_existing_dashboard(self):
        self.output.write_text("views: []")
        install(self.root)
        self.assertEqual(self.output.read_text(), "views: []")
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_skip_ui_dashboard_with_same_url(self):
        self.registry("lovelace_dashboards", items=[{"url_path": "home-security"}])
        install(self.root)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_skip_existing_lovelace_section(self):
        original = self.original + b"\nlovelace: !include lovelace.yaml\n"
        self.config.write_bytes(original)
        install(self.root)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.config.read_bytes(), original)

    def test_do_not_reregister_after_removal(self):
        install(self.root)
        self.config.write_bytes(self.original)
        self.output.unlink()
        install(self.root)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.config.read_bytes(), self.original)

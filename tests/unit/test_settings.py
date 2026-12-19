from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from app.config import ROOT, ConfigurationError, Settings, load_settings, local_settings_path


class ConfigurationTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.local.json"

    def test_defaults_and_example(self):
        self.assertEqual(load_settings(self.path), Settings())
        self.assertEqual(load_settings(ROOT / "config" / "settings.example.json"), Settings())

    def test_partial_override(self):
        self.path.write_text('{"server_port": 8111, "recent_limit": 12}', encoding="utf-8-sig")
        settings = load_settings(self.path)
        self.assertEqual(settings.origin, "http://127.0.0.1:8111")
        self.assertEqual(settings.recent_limit, 12)
        self.assertEqual(settings.database, Settings().database)

    def test_valid_and_invalid_lan_ip(self):
        self.path.write_text('{"lan_ip": "192.168.1.224"}', encoding="utf-8")
        self.assertEqual(load_settings(self.path).lan_ip, "192.168.1.224")
        for bad in ("127.0.0.1", "0.0.0.0", "8.8.8.8", "224.0.0.1", "not-an-ip"):
            with self.subTest(lan_ip=bad):
                self.path.write_text(f'{{"lan_ip": "{bad}"}}', encoding="utf-8")
                with self.assertRaises(ConfigurationError):
                    load_settings(self.path)

    def test_reject_invalid_settings(self):
        for raw in ('{', '[]', '{"unknown":1}', '{"server_port":0}', '{"server_port":"8020"}',
                    '{"database":"local"}', '{"database":"a/b"}', '{"timeout_ms":-1}',
                    '{"mongo_port":8010}', '{"server_port":8020,"server_port":8021}',
                    '{"device_access":true}', '{"host":"0.0.0.0"}', '{"recent_limit":101}'):
            with self.subTest(raw=raw):
                self.path.write_text(raw, encoding="utf-8")
                with self.assertRaises(ConfigurationError):
                    load_settings(self.path)

    def test_existing_root_settings_still_load(self):
        self.path.write_text('{"recent_limit": 7}', encoding="utf-8")
        self.assertEqual(load_settings(local_settings_path(self.path.parent)).recent_limit, 7)

    def test_new_settings_directory_and_ambiguous_override(self):
        root = self.path.parent
        current = root / "config" / "settings.local.json"
        self.assertEqual(local_settings_path(root), current)
        current.parent.mkdir()
        current.write_text('{"server_port": 8023}', encoding="utf-8")
        self.assertEqual(load_settings(local_settings_path(root)).server_port, 8023)
        self.path.write_text('{"server_port": 8040}', encoding="utf-8")
        with self.assertRaises(ConfigurationError):
            local_settings_path(root)

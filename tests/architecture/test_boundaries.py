"""Check the whole package tree, including nested feature modules."""

import ast
from importlib.util import find_spec
from sys import stdlib_module_names
from unittest import TestCase

from app.config import ROOT

PACKAGE = ROOT / "app"
ALLOWED = {
    "domain": {"app.domain"},
    "application": {"app.domain", "app.application"},
    "api": {"app.application", "app.api", "fastapi", "pydantic"},
    "infrastructure": {"app.application", "app.domain", "app.config", "app.infrastructure", "pymongo", "win32crypt", "win32api", "win32com", "xlsxwriter", "bson"},
}


class ArchitectureTests(TestCase):
    def test_dependency_direction(self):
        checked = set()
        for path in PACKAGE.rglob("*.py"):
            layer = path.relative_to(PACKAGE).parts[0]
            imports = set()
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    imports.update(item.name for item in node.names)
                elif isinstance(node, ast.ImportFrom):
                    self.assertEqual(node.level, 0, path)
                    imports.add(node.module)
            for module in imports:
                with self.subTest(path=path.relative_to(ROOT), module=module):
                    top = module.split(".")[0]
                    self.assertNotIn(top, {"zk", "pyzk"})
                    if layer in ALLOWED:
                        checked.add(layer)
                        if top not in stdlib_module_names:
                            self.assertTrue(any(
                                module == name or module.startswith(name + ".")
                                for name in ALLOWED[layer]
                            ), f"{layer} cannot depend on {module}")
        self.assertEqual(checked, set(ALLOWED))

    def test_no_hardware_driver(self):
        self.assertIsNone(find_spec("zk"), "Use the isolated project environment")

"""User-facing runtime strings use the English UI consistently."""
import ast
from pathlib import Path
import re
import unittest


class EnglishUiTests(unittest.TestCase):
    def test_runtime_labels_statuses_and_dialogs_have_no_cyrillic_literals(self):
        root = Path(__file__).resolve().parents[1]
        files = [root / "display_terms.py"]
        for folder in ("ui", "routine", "mouse_events", "event_monitor", "hid_controller", "vision"):
            files.extend((root / folder).rglob("*.py"))
        remaining = []
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"[А-Яа-яЁё]", node.value):
                    remaining.append(f"{path.relative_to(root)}:{node.lineno}: {node.value}")
        self.assertEqual(remaining, [])


if __name__ == "__main__":
    unittest.main()

import csv
import json
import re
from collections import Counter
from pathlib import Path
from string import Formatter
from unittest import TestCase

from frappe.translate import extract_messages_from_javascript_code, extract_messages_from_python_code
from frappe.gettext.extractors.utils import extract_messages_from_code

APP_ROOT = Path(__file__).resolve().parents[1]


def source_messages():
    messages = set()

    def metadata(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"label", "title", "description", "report_name"} and isinstance(child, str) and child:
                    messages.add(child)
                elif key == "options" and value.get("fieldtype") == "Select" and isinstance(child, str):
                    messages.update(option for option in child.splitlines() if option)
                metadata(child)
            if value.get("doctype") == "DocType":
                messages.add(value["name"])
        elif isinstance(value, list):
            for child in value:
                metadata(child)

    for path in APP_ROOT.rglob("*"):
        if {"tests", "__pycache__", "translations"}.intersection(path.parts):
            continue
        if path.suffix == ".json":
            metadata(json.loads(path.read_text()))
        elif path.suffix in {".py", ".js"}:
            extract = extract_messages_from_python_code if path.suffix == ".py" else extract_messages_from_javascript_code
            messages.update(message for _, message, _ in extract(path.read_text()))
        elif path.suffix == ".html":
            messages.update(message for _, message, _ in extract_messages_from_code(path.read_text()))
    return messages


class TestTranslations(TestCase):
    def test_language_coverage_and_translation_integrity(self):
        def fields(text):
            return Counter(name for _, name, _, _ in Formatter().parse(text) if name is not None)

        required = source_messages()
        catalogs = {}
        for language in ("en", "it", "ar"):
            with (APP_ROOT / "translations" / f"{language}.csv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.reader(stream))
            for row in rows:
                self.assertEqual(len(row), 2, (language, row))
                self.assertTrue(all(value.strip() for value in row), (language, row))
            catalog = catalogs[language] = dict(rows)
            self.assertEqual(len(catalog), len(rows), f"Duplicate keys in {language}")
            self.assertEqual(list(catalog), sorted(catalog), f"Unsorted keys in {language}")
            self.assertFalse(required - catalog.keys(), f"Missing {language}: {sorted(required - catalog.keys())}")
            for source, translation in rows:
                with self.subTest(language=language, source=source):
                    self.assertEqual(fields(source), fields(translation), "Format placeholders changed")
                    self.assertEqual(Counter(re.findall(r"</?[a-zA-Z][^>]*>", source)),
                                     Counter(re.findall(r"</?[a-zA-Z][^>]*>", translation)), "HTML tags changed")
        self.assertEqual(catalogs["en"].keys(), catalogs["it"].keys())
        self.assertEqual(catalogs["en"].keys(), catalogs["ar"].keys())
        self.assertEqual(catalogs["en"]["Nos"], "Piece")
        self.assertEqual(catalogs["en"]["Kg"], "Kilogram")
        self.assertEqual(catalogs["en"]["Tonne"], "Metric Ton")

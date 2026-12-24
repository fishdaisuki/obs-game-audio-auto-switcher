"""Tests for the small runtime translation layer."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import i18n  # noqa: E402


class I18nTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language(i18n.DEFAULT_LANGUAGE)

    def test_supported_languages_and_normalization(self):
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(i18n.LANGUAGE_ORDER, ("zh-TW", "zh-CN", "en"))
        self.assertEqual(i18n.LANGUAGE_NAMES["en"], "English")
        self.assertEqual(i18n.normalize_language("en"), "en")
        self.assertEqual(i18n.normalize_language("unknown"), "en")

    def test_translate_all_three_languages(self):
        i18n.set_language("zh-TW")
        self.assertEqual(i18n.tr("一鍵設定"), "一鍵設定")
        i18n.set_language("zh-CN")
        self.assertEqual(i18n.tr("一鍵設定"), "一键设置")
        i18n.set_language("en")
        self.assertEqual(i18n.tr("一鍵設定"), "One-click setup")

    def test_translate_format_arguments(self):
        i18n.set_language("en")
        self.assertEqual(
            i18n.tr("來源：{source}", source="Game Audio"),
            "Source: Game Audio",
        )
        i18n.set_language("zh-CN")
        self.assertEqual(
            i18n.tr("來源：{source}", source="Game Audio"),
            "来源：Game Audio",
        )

    def test_unknown_key_falls_back_to_source(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("not-a-translated-key"), "not-a-translated-key")

    def test_both_translation_tables_have_same_keys(self):
        self.assertEqual(
            set(i18n.TRANSLATIONS["en"]),
            set(i18n.TRANSLATIONS["zh-CN"]),
        )

    def test_placeholders_are_preserved_in_every_translation(self):
        import string

        fields = lambda text: {
            field for _, field, _, _ in string.Formatter().parse(text) if field
        }
        for language in ("en", "zh-CN"):
            for source, translated in i18n.TRANSLATIONS[language].items():
                self.assertEqual(
                    fields(source),
                    fields(translated),
                    f"{language}: {source}",
                )


if __name__ == "__main__":
    unittest.main()

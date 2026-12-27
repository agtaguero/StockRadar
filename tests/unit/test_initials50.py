"""Index parity, fallback and concurrent first use in the quote and monitor processes."""

import gc
import os
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from radar.app import package_checks as check41
from radar.base import name_initials as initials50
from radar.market import snapshots as market50


class Initials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        for name in ("phrases_dict.json", "pinyin_dict.json"):
            shutil.copyfile(initials50._location() / name, cls.root / name)
        initials50.build(cls.root)

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"PYPINYIN_NO_PHRASES": ""}))
        self.enterContext(patch.object(initials50, "_data", None))
        self.enterContext(patch.object(initials50, "_location", return_value=self.root))

    def test_first_letters_match_upstream_including_polyphonic_phrases(self):
        from pypinyin import Style, lazy_pinyin

        data = initials50.read(self.root)
        self.assertEqual(len(data), 89034)
        self.assertFalse(gc.is_tracked(data))
        # The fast market filter assumes readings cannot add digits or Han characters.
        self.assertTrue(all(v.isascii() and v.isalpha() for v in data.values()))
        for name in list(data) + [
            "重庆钢铁",
            "平安银行",
            "中国长城",
            "万科A",
            "*ST长安A",
            "XD重庆银行",
            "银行A+零壹  B",
            "ST测试-U",
            "12/3",
            "ＡＢ壹",
            "〇",
            "🚀",
            "",
        ]:
            reference = "".join(lazy_pinyin(name, style=Style.FIRST_LETTER))
            self.assertEqual(initials50.letters(name), reference, name)
        self.assertEqual(market50.initials("平安银行"), "PAYH")

    def test_warm_never_waits_for_a_first_load_or_reads_a_second_copy(self):
        started = threading.Event()
        release = threading.Event()
        loaded = threading.Event()
        load = initials50._load

        def hold():
            started.set()
            self.assertTrue(release.wait(8))
            result = load()
            loaded.set()
            return result

        with patch.object(initials50, "_load", side_effect=hold) as trigger:
            try:
                initials50.warm()
                self.assertTrue(started.wait(4))
                initials50.warm()
                self.assertFalse(loaded.is_set())
            finally:
                release.set()
                with initials50._lock:
                    pass
            self.assertTrue(loaded.is_set())
            self.assertEqual(initials50.letters("重庆银行"), "cqyh")
            initials50.warm()
            trigger.assert_called_once_with()

    def test_no_background_thread_still_resolves_pinyin_on_demand(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("busy")):
            initials50.warm()
            self.assertIsNone(initials50._data)
            self.assertEqual(initials50.letters("重庆钢铁"), "cqgt")

    def test_concurrent_first_use_reads_flat_table_once(self):
        with (
            patch.object(initials50, "read", wraps=initials50.read) as read,
            patch.object(
                initials50,
                "_compile",
                side_effect=AssertionError("packaged build must not parse all dictionaries"),
            ),
            ThreadPoolExecutor(6) as workers,
        ):
            self.assertEqual(
                list(workers.map(initials50.letters, ["平安银行", "重庆钢铁"] * 24)),
                ["payh", "cqgt"] * 24,
            )
            read.assert_called_once()
            self.assertEqual(check41.initials(), "89,034 项")

    def test_missing_damaged_or_nonstandard_data_keep_search_available(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for source in ("phrases_dict.json", "pinyin_dict.json"):
                shutil.copyfile(self.root / source, root / source)
            with patch.object(initials50, "_location", return_value=root):
                self.assertEqual(initials50.letters("重庆银行"), "cqyh")
                self.assertFalse((root / initials50.NAME).exists())
                (root / initials50.NAME).write_text('{"fake":"test"}', encoding="utf-8")
                with self.assertRaises(ValueError):
                    check41.initials()
                with patch.object(initials50, "_data", None):
                    self.assertEqual(initials50.letters("重庆银行"), "cqyh")
                (root / "phrases_dict.json").write_bytes(b"[]")
                with patch.object(initials50, "_data", None):
                    self.assertEqual(initials50.letters("重庆银行"), "cqyh")
                    self.assertEqual(initials50._data, ({}, 0))

    def test_build_requires_the_pinned_source_and_never_writes_a_partial_table(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            for source in ("phrases_dict.json", "pinyin_dict.json"):
                (path / source).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "锁定"):
                initials50.build(path)
            self.assertFalse((path / initials50.NAME).exists())

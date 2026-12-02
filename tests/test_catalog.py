import io
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from aihubeasytool.catalog import list_remote, parse_list, parse_tree

ROOT = Path(__file__).resolve().parents[1]
TREE = (ROOT / "tests/fixtures/tree_593.txt").read_text(encoding="utf-8")


class CatalogTests(unittest.TestCase):
    def test_seed_and_commas(self):
        rows = parse_list((ROOT / "aihubdatasets.list").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 867)
        self.assertEqual(len({row["key"] for row in rows}), 867)
        self.assertIn({"key": "479", "name": "수식, 도형, 낙서기호 OCR 데이터"}, rows)
        self.assertEqual(
            parse_list("1, 첫 항목\n2, 언어, 학습, 평가")[1]["name"], "언어, 학습, 평가"
        )

    def test_actual_tree_preserves_all_paths(self):
        rows = parse_tree(TREE)
        suffixes = [
            ("51937", "1.Training/라벨링데이터/TL1.zip", "108 MB"),
            ("51938", "1.Training/원천데이터/TS1.zip", "11 GB"),
            ("51939", "2.Validation/라벨링데이터/VL1.zip", "14 MB"),
            ("51940", "2.Validation/원천데이터/VS1.zip", "1 GB"),
        ]
        prefix = "111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/"
        self.assertEqual(
            [(r["id"], r["path"], r["display_size"]) for r in rows],
            [(key, prefix + suffix, size) for key, suffix, size in suffixes],
        )
        self.assertEqual(rows[0]["size_bytes"], 108 * 1024**2)
        self.assertEqual({r["size_status"] for r in rows}, {"estimate"})

    def test_standard_tree_and_notice(self):
        rows = parse_tree(
            "===공지 사항===\n└─공지 | 9GB | 999\n==========\n"
            "폴더\n├── 첫째\n│   └── 이름|공백 있는.zip | 1.5 MB | 9\n"
            "└── 둘째\n    └── 한글.txt | 120 Bytes | 11"
        )
        self.assertEqual(
            [r["path"] for r in rows], ["폴더/첫째/이름|공백 있는.zip", "폴더/둘째/한글.txt"]
        )
        self.assertEqual(rows[0]["size_bytes"], 1572864)

    def test_bad_responses_rejected(self):
        for body in (
            "<html>\n1, 거짓 항목\n</html>",
            "502 Bad Gateway",
            "",
            "1, x\n1, y",
            "1, ok\n2, ",
            "1, 정상\n깨진 항목",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_list(body)
        for body in (
            "<!doctype html>\n└─x | 1MB | 1",
            "Error",
            "└─폴더",
            "└─x | 1 MB | 1\n└─y | 2 MB | 1",
            "└─../a | 1 MB | 1",
            "└─..\n  └─example | 1B | 9",
            "└─x | xx | 1",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_tree(body)

    @patch("aihubeasytool.catalog.shutil.which", return_value=None)
    @patch("aihubeasytool.catalog.urlopen")
    def test_502_must_contain_valid_metadata(self, get_url, _shell):
        def response(content):
            return HTTPError(
                "https://api.aihub.or.kr/info/593.do", 502, "Bad Gateway", {}, io.BytesIO(content)
            )

        get_url.side_effect = response(TREE.encode())
        self.assertEqual(len(list_remote("593")), 4)
        get_url.side_effect = response(b"<html>bad gateway</html>")
        with self.assertRaises(ValueError):
            list_remote("593")

    def test_non_numeric_id(self):
        with self.assertRaises(ValueError):
            list_remote("x")

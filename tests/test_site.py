import json
import unittest

from requests.structures import CaseInsensitiveDict

from aihubeasytool.adapters.site import detail_url, open_attachment, parse_detail, probe

PAGE = """
<input type="hidden" name="dataSetSn" value="593">
<ul class="fold dataContent">
  <li data-accordion-key="content"><h3><button>데이터 개요</button></h3><div>
    <p>양식장 표본 <strong>소개</strong></p>
    <table><tr><td colspan="2">제공 항목</td></tr></table>
    <img src="/editor/example.png" alt="설명 그림" style="width: 5px">
    <img src="https://example.org/advert.png">
    <form><input value="irrelevant"></form><script>unused()</script>
  </div></li>
  <li data-accordion-key="mvp"><h3><button>교육활용 동영상</button></h3>
    <div><iframe src="https://www.youtube.com/embed/dTExXJo6bg4" title="교육 영상"></iframe>
    <iframe src="https://example.org/index.html"></iframe></div></li>
  <li data-accordion-key="autool"><h3><button>저작도구</button></h3><div>
    <a href="#" onclick="javascript:fnDwldTool('aifile','AUTOOL001');">저작도구 설명서 다운로드</a>
    <a href="#" onclick="javascript:fnDwldTool('aifile','AUTOOL002');">저작도구 다운로드</a>
  </div></li>
  <li data-accordion-key="prcuseAi"><h3><button>활용 AI 모델 및 코드</button></h3><div>
    <a href="/file/down.do?fileSn=11" data-file-size="3.5 MB">AI 모델 다운로드</a>
    <a href="/file/down.do?fileSn=12">AI 모델 상세 설명서 다운로드</a>
  </div></li>
</ul>
"""


class HeaderReply:
    def __init__(self, status=200, **headers):
        self.status_code = status
        self.headers = CaseInsensitiveDict(headers)
        self.is_redirect = status in (301, 302, 303, 307, 308) and "Location" in self.headers
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.closed = True

    def iter_content(self, *args):
        raise AssertionError("크기 조회에서 파일 본문을 읽었습니다.")


class RecordedSession:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests = []

    def request(self, method, url, **options):
        self.requests.append((method, url, options))
        return next(self.replies)


class PublicDetails(unittest.TestCase):
    def test_public_detail_and_stable_ids(self):
        detail = parse_detail(PAGE, 593)
        resources = {row["kind"]: row for row in detail["resources"]}
        self.assertEqual(set(resources), {"video", "tool", "tool_manual", "model", "model_manual"})
        self.assertEqual(resources["video"]["url"], "https://www.youtube.com/watch?v=dTExXJo6bg4")
        self.assertEqual(resources["tool_manual"]["method"], "button")
        self.assertIsNone(resources["tool_manual"]["url"])
        self.assertEqual(resources["model"]["size_bytes"], 3_500_000)
        self.assertEqual(resources["model"]["size_status"], "estimate")
        self.assertEqual(resources["model"]["source_url"], detail_url("593"))
        self.assertEqual(detail, parse_detail(PAGE, "593"))

    def test_preserves_text_table_and_figure_only(self):
        info = parse_detail(PAGE, 593)["sections"][0]["html"]
        self.assertIn("양식장 표본", info)
        self.assertIn('colspan="2"', info)
        self.assertIn("https://aihub.or.kr/editor/example.png", info)
        for removed in ("example.org", "<script", "<form", "style=", "unused"):
            self.assertNotIn(removed, info)

    def test_empty_error_and_different_dataset(self):
        with self.assertRaises(ValueError):
            parse_detail("<html>로그인</html>", 593)
        with self.assertRaises(ValueError):
            parse_detail(PAGE, 479)

    def test_expiring_urls_not_returned(self):
        signed = PAGE.replace("/file/down.do?fileSn=11", "/file/down.do?token=tempkey")
        detail = parse_detail(signed, 593)
        self.assertNotIn("tempkey", json.dumps(detail))
        self.assertEqual(
            next(r for r in detail["resources"] if r["kind"] == "model")["method"], "button"
        )


class AttachmentMetadata(unittest.TestCase):
    def setUp(self):
        self.item = next(r for r in parse_detail(PAGE, 593)["resources"] if r["kind"] == "model")

    def test_head_verifies_exact_length_without_reading(self):
        reply = HeaderReply(**{"Content-Type": "application/zip", "Content-Length": "12345"})
        session = RecordedSession(reply)
        result = probe(self.item, session)
        self.assertEqual((result["size_status"], result["size_bytes"]), ("exact", 12345))
        self.assertEqual(len(session.requests), 1)
        self.assertTrue(reply.closed)

    def test_range_length_is_total_and_ignored_range_closes_stream(self):
        for response, expected in (
            (
                HeaderReply(
                    206,
                    **{
                        "Content-Range": "bytes 0-0/2500000",
                        "Content-Length": "1",
                        "Content-Type": "application/pdf",
                    },
                ),
                2_500_000,
            ),
            (
                HeaderReply(
                    200, **{"Content-Length": "18000000000", "Content-Type": "application/zip"}
                ),
                18_000_000_000,
            ),
        ):
            head = HeaderReply(405)
            session = RecordedSession(head, response)
            result = probe(self.item, session)
            self.assertEqual(result["size_bytes"], expected)
            self.assertEqual(session.requests[-1][2]["headers"]["Range"], "bytes=0-0")
            self.assertTrue(session.requests[-1][2]["stream"])
            self.assertTrue(response.closed and head.closed)

    def test_missing_evidence_uses_estimate_and_invalidates_obsolete_exact(self):
        for reply in (
            HeaderReply(**{"Content-Type": "text/html", "Content-Length": "145"}),
            HeaderReply(
                206,
                **{
                    "Content-Type": "application/pdf",
                    "Content-Length": "1",
                    "Content-Range": "bytes 7-7/500",
                },
            ),
            HeaderReply(
                **{
                    "Content-Type": "application/pdf",
                    "Content-Encoding": "gzip",
                    "Content-Length": "9",
                }
            ),
        ):
            session = RecordedSession(HeaderReply(403), reply)
            self.assertEqual(probe(self.item, session)["size_status"], "estimate")
        old = dict(self.item, size_status="exact", size_bytes=5)
        result = probe(old, RecordedSession(HeaderReply(403), HeaderReply(403)))
        self.assertEqual((result["size_status"], result["size_bytes"]), ("unknown", None))

    def test_redirect_is_checked_before_reuse_of_session(self):
        redirect = HeaderReply(302, Location="https://example.org/asset")
        session = RecordedSession(redirect)
        with self.assertRaises(ValueError):
            open_attachment(self.item["url"], session)
        self.assertEqual(len(session.requests), 1)
        self.assertTrue(redirect.closed)

    def test_html_file_and_partial_response_not_saved(self):
        for response in (
            HeaderReply(**{"Content-Type": "text/html", "Content-Disposition": "attachment"}),
            HeaderReply(206, **{"Content-Type": "application/pdf"}),
        ):
            with self.assertRaises(ValueError):
                open_attachment(self.item["url"], RecordedSession(response))
            self.assertTrue(response.closed)
        raw = HeaderReply(**{"Content-Type": "application/pdf"})
        result = open_attachment(self.item["url"], RecordedSession(raw))
        self.assertIs(result, raw)
        self.assertFalse(raw.closed)
        result.close()

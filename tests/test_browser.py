"""로컬 Chromium이 있으면 공식 사이트와 통신하지 않고 첨부 경로를 끝까지 검증한다."""

import importlib.util
import os
import shutil
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from aihubeasytool.adapters import browser, site

CHROME = shutil.which("google-chrome") or shutil.which("chromium")


class BrowserLaunchDiagnostics(unittest.TestCase):
    def test_ssh_without_display_gets_forwarding_instructions(self):
        with patch.dict(os.environ, {}, clear=True):
            hint = browser._launch_hint("Missing X server or $DISPLAY")
        self.assertIn("ssh -X", hint)
        self.assertIn("DISPLAY 미설정", hint)

    def test_invalid_display_and_missing_executable_get_distinct_hints(self):
        with patch.dict(os.environ, {"DISPLAY": "localhost:11.0"}):
            self.assertIn("설정된 그래픽 화면", browser._launch_hint("Cannot open display"))
        self.assertIn(
            "playwright install chromium", browser._launch_hint("Executable doesn't exist at /path")
        )


@unittest.skipUnless(
    CHROME and importlib.util.find_spec("playwright"), "Chrome과 선택 의존성 browser가 필요합니다."
)
class BrowserTests(unittest.TestCase):
    def test_native_download_and_external_client_picker(self):
        from playwright.sync_api import sync_playwright

        html = """<html><script>
        function fnDwldTool() {
          const a = document.createElement('a');
          a.href = URL.createObjectURL(new Blob(['sample attachment']));
          a.download = 'manual.txt';
          a.click();
        }
        </script><ul class=dataContent><li data-accordion-key=tool><h3>저작도구</h3><div>
        <button onclick="fnDwldTool()">저작도구 설명서 다운로드</button></div></li></ul></html>"""
        item = site.parse_detail(html, "593")["resources"][0]
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            folder = Path(tmp)
            (folder / "browser-session.json").write_text("{}")
            chrome = pw.chromium.launch(executable_path=CHROME, headless=True)

            @contextmanager
            def local_context(*args, **kwargs):
                ctx = chrome.new_context(accept_downloads=True)

                def reply(route):
                    if "/file/down.do" in route.request.url:
                        route.fulfill(
                            status=200,
                            headers={
                                "Content-Disposition": "attachment; filename=manual.txt",
                                "Content-Type": "application/octet-stream",
                            },
                            body=b"sample attachment",
                        )
                    else:
                        route.fulfill(
                            status=200, content_type="text/html; charset=utf-8", body=html
                        )

                ctx.route("**/*", reply)
                try:
                    yield ctx
                finally:
                    ctx.close()

            try:
                with patch.object(browser, "browser_context", local_context):
                    result = browser.download_button(folder, "593", item, folder)
                self.assertEqual(result.read_bytes(), b"sample attachment")
                with local_context() as ctx:
                    helper = browser._result_picker(ctx)
                    helper.locator("input[type=file]").set_input_files(str(result))
                    self.assertEqual(browser._picked_file(ctx, helper), result)
            finally:
                chrome.close()

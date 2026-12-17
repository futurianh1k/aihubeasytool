import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from aihubeasytool import jobs
from aihubeasytool.catalog import parse_tree
from aihubeasytool.cli import main
from aihubeasytool.downloads import preview, size_limit
from aihubeasytool.service import Service
from aihubeasytool.web.app import create_app

FIXTURE = Path(__file__).parent / "fixtures/tree_593.txt"
HEADERS = {"X-Requested-With": "AIHubDesk"}
SELECTION = {"files": ["51937"]}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.service = Service(self.base / "state" / "aihubeasytool", self.base / "out")
        self.files = parse_tree(FIXTURE.read_text())
        self.service.store.save_snapshot("593", "files", self.files)
        self.file = Path(self.files[0]["path"])
        self.web = TestClient(create_app(self.service))
        self.addCleanup(self.web.close)

    def attachments(self):
        items = []
        for key, size in [("one", 1000), ("two", 1001), ("three", None)]:
            items.append(
                dict(
                    id=key,
                    title=key,
                    method="link",
                    kind="document",
                    url=f"https://aihub.or.kr/{key}",
                    size_status="exact" if size else "unknown",
                    size_bytes=size,
                    display_size=None,
                )
            )
        self.service.store.save_snapshot("593", "resources", items, [])
        return items

    def test_web_and_cli_read_the_same_preview_and_create_no_job(self):
        web = self.web.post("/api/datasets/593/preview", json=SELECTION, headers=HEADERS)
        self.assertEqual(web.status_code, 200, web.text)
        out = io.StringIO()
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.base / "state")), redirect_stdout(out):
            code = main(
                [
                    "download",
                    "593",
                    "--files",
                    "51937",
                    "--dry-run",
                    "--json",
                    "--output",
                    str(self.service.output),
                ]
            )
        self.assertEqual(code, 0)
        cli = json.loads(out.getvalue())
        for field in ("items", "output", "estimated_bytes", "unknown_count", "required_bytes"):
            self.assertEqual(cli[field], web.json()[field])
        self.assertEqual(jobs.history(self.service), [])
        self.assertFalse(self.service.output.exists())
        self.assertEqual(self.web.get("/api/datasets?q=가리비").json()["items"][0]["key"], "593")

    def test_stale_cache_and_failed_empty_refresh(self):
        with patch("aihubeasytool.catalog.list_remote", side_effect=ValueError("잘못된 응답")):
            listing = self.service.listing("593", "files", refresh=True)
        self.assertIn("마지막", listing["warning"])
        self.assertEqual(listing["items"], self.files)
        with self.assertRaises(ValueError):
            self.service.store.sync([])
        self.assertEqual(self.service.store.search()["total"], 867)
        with patch("aihubeasytool.adapters.site.fetch_detail", side_effect=ValueError("조회 실패")):
            with self.assertRaises(RuntimeError):
                self.service.listing("593", "resources")
        self.assertTrue(self.service.store.search("593")["items"][0]["resources_error"])

    def test_size_limit_and_actual_stream_growth(self):
        self.attachments()
        selection = {"resources": ["one", "two", "three"], "max_file_size": "1KB"}
        with patch("aihubeasytool.adapters.site.probe", side_effect=lambda v, session: v):
            plan = preview(self.service, "593", selection)
            self.assertEqual(plan["unknown_count"], 1)
            self.assertEqual(plan["unknown_transfer_count"], 0)
            self.assertEqual([r["id"] for r in plan["items"]], ["one"])
            self.assertEqual([r["id"] for r in plan["held"]], ["two", "three"])
            response = requests.Response()
            response.status_code = 200
            response._content = b"a" * 1001
            response._content_consumed = True
            with patch("aihubeasytool.adapters.site.open_attachment", return_value=response):
                job = jobs.submit(self.service, "593", selection)
            self.assertEqual(job["status"], "failed")
            self.assertIn("상한", job["error"])
            self.assertFalse((self.service.output / "593" / "attachments").exists())
        self.assertEqual(size_limit("1GB"), 1_000_000_000)
        self.assertEqual(size_limit("1GiB"), 1_073_741_824)

    def test_successful_attachment_and_no_clobber(self):
        self.attachments()

        def response(*args, **kwargs):
            r = requests.Response()
            r._content = b"file"
            r._content_consumed = True
            r.headers.update(
                {"Content-Disposition": "attachment; filename=manual.pdf", "Content-Length": "4"}
            )
            return r

        with patch("aihubeasytool.adapters.site.open_attachment", side_effect=response):
            a = jobs.submit(self.service, "593", {"resources": ["one"]})
            self.assertEqual(a["status"], "done", a)
            target = Path(a["results"][0])
            self.assertEqual(target.read_bytes(), b"file")
            b = jobs.submit(self.service, "593", {"resources": ["one"]})
            self.assertEqual(b["status"], "failed")
            self.assertEqual(target.read_bytes(), b"file")

    @unittest.skipIf(os.name == "nt", "가짜 aihubshell 스크립트(shebang)는 POSIX에서만 실행된다")
    def test_folder_lock_failure_retry_and_background_worker(self):
        # 독립 워커가 가짜 공식 셸을 통해 실제 ZIP 파일을 생성한다.
        binaries = self.base / "bin"
        binaries.mkdir()
        script = binaries / "aihubshell"
        script.write_text(
            "#!" + sys.executable + "\nimport os,sys,zipfile,pathlib\n"
            "assert os.environ['AIHUB_APIKEY']=='test-only'\n"
            "assert sys.argv[1:]==['-mode','d','-datasetkey','593','-filekey','51937']\n"
            "p=pathlib.Path(" + repr(str(self.file)) + ")\np.parent.mkdir(parents=True)\n"
            "with zipfile.ZipFile(p,'w') as z: z.writestr('sample.txt','ok')\n"
        )
        script.chmod(0o700)
        env = {"PATH": str(binaries) + os.pathsep + os.environ["PATH"], "AIHUBAPIKEY": "test-only"}
        with patch.dict(os.environ, env):
            with jobs.dataset_lock(self.service.output / "593"):
                a = jobs.submit(self.service, "593", SELECTION)
            self.assertEqual(a["status"], "failed")
            self.assertIn("다른 다운로드", a["error"])
            response = self.web.post(f"/api/jobs/{a['id']}/retry", json={}, headers=HEADERS)
            self.assertEqual(response.status_code, 202, response.text)
            job_id = response.json()["id"]
            for _ in range(100):
                result = jobs.get_job(self.service, job_id)
                if result["status"] in ("done", "interrupted", "failed"):
                    break
                time.sleep(0.1)
        self.assertEqual(result["status"], "done", result)
        self.assertEqual(result["results"], [str(self.service.output / "593" / self.file)])
        self.assertTrue(zipfile.is_zipfile(result["results"][0]))
        self.assertNotIn("test-only", json.dumps(jobs.history(self.service)))

    def test_missing_target_and_cross_origin_requests(self):
        self.assertEqual(self.web.get("/api/datasets/0").status_code, 404)
        self.assertEqual(
            self.web.post("/api/datasets/593/download", json=SELECTION).status_code, 403
        )
        r = self.web.post(
            "/api/datasets/593/download",
            json=SELECTION,
            headers={**HEADERS, "Origin": "https://other.example"},
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(jobs.history(self.service), [])
        self.assertIn("AI Hub", self.web.get("/").text)

    def test_attachment_with_html_notice_in_binary_response(self):
        self.attachments()
        r = requests.Response()
        r._content = b"<script>alert('login required')</script>"
        r._content_consumed = True
        r.headers.update(
            {
                "Content-Type": "application/octet-stream",
                "Content-Disposition": "attachment; filename=manual.pdf",
            }
        )
        with patch("aihubeasytool.adapters.site.open_attachment", return_value=r):
            job = jobs.submit(self.service, "593", {"resources": ["one"]})
        self.assertEqual(job["status"], "failed")
        self.assertIn("안내 페이지", job["error"])
        self.assertFalse((self.service.output / "593" / "attachments").exists())

    def test_interrupted_publication_preserves_existing_files(self):
        with jobs.dataset_lock(self.service.output / "593"):
            job = jobs.submit(self.service, "593", SELECTION)
        target = self.service.output / "593"
        partial = self.service.output / ".aihub-work" / job["id"]
        partial.mkdir(parents=True)
        (partial / "ours").write_bytes(b"x")
        os.link(partial / "ours", target / "ours")
        (target / "existing").write_bytes(b"keep")
        with self.service.store.connect() as db:
            db.execute(
                "UPDATE jobs SET owner='99999999:0:old',status='running' WHERE id=?", (job["id"],)
            )
        self.assertEqual(jobs.history(self.service)[0]["status"], "interrupted")
        self.assertFalse((target / "ours").exists())
        self.assertEqual((target / "existing").read_bytes(), b"keep")

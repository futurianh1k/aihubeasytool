"""합성 데이터 모드 E2E 검증: 계정·API 키·네트워크 없이 전체 흐름이 동작해야 한다."""

import io
import json
import os
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from aihubeasytool import jobs, osutil, synthetic
from aihubeasytool.catalog import parse_list, parse_tree
from aihubeasytool.cli import main
from aihubeasytool.downloads import preview, publish
from aihubeasytool.service import Service
from aihubeasytool.storage import Store
from aihubeasytool.web.app import create_app

HEADERS = {"X-Requested-With": "AIHubDesk"}


def no_network(*args, **kwargs):
    raise AssertionError("합성 데이터 모드에서 외부 네트워크를 호출했습니다.")


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        env = patch.dict(
            os.environ, {"AIHUB_SYNTHETIC_RATE": "0", "XDG_STATE_HOME": str(self.base / "state")}
        )
        env.start()
        self.addCleanup(env.stop)
        for target in (
            "aihubeasytool.catalog.list_remote",
            "aihubeasytool.adapters.site.fetch_detail",
            "aihubeasytool.adapters.site.probe",
            "aihubeasytool.adapters.browser.session",
            "aihubeasytool.adapters.shell.transfer",
            "requests.sessions.Session.request",
        ):
            guard = patch(target, side_effect=no_network)
            guard.start()
            self.addCleanup(guard.stop)
        self.service = Service(self.base / "synthetic-state", self.base / "out", synthetic=True)
        self.web = TestClient(create_app(self.service))
        self.addCleanup(self.web.close)

    def resource(self, key, kind, probe=None):
        for item in self.service.listing(key, "resources")["items"]:
            spec = synthetic._attachment_spec(key, item) if item["method"] == "link" else {}
            if item["kind"] == kind and (probe is None or spec.get("probe") == probe):
                return item
        raise AssertionError((key, kind, probe))

    def test_catalog_and_tree_use_the_real_parsers(self):
        rows = parse_list(synthetic.catalog_text())
        self.assertEqual([r["key"] for r in rows], [d["key"] for d in synthetic.DATASETS])
        self.assertTrue(all(r["name"].startswith(synthetic.PREFIX) for r in rows))
        for spec in synthetic.DATASETS:
            files = parse_tree(synthetic.tree_text(spec["key"]))
            self.assertEqual([f["id"] for f in files], [f[1] for f in spec["files"]])
            self.assertTrue(all(f["size_status"] == "estimate" for f in files))

    def test_state_is_seeded_indexed_and_marked(self):
        found = self.service.store.search()
        self.assertEqual(found["total"], len(synthetic.DATASETS))
        self.assertEqual(found["indexed"], len(synthetic.DATASETS))
        self.assertIsNotNone(found["synced_at"])
        models = self.service.store.search(kind="model")["items"]
        self.assertEqual({m["key"] for m in models}, {"900001", "900002", "900006"})
        status = self.web.get("/api/status").json()
        self.assertTrue(status["synthetic"])
        self.assertEqual(status["mode"], "synthetic")
        info = self.web.get("/api/datasets/900001").json()
        self.assertIsNone(info["url"])
        self.assertEqual(info["notice"], synthetic.NOTICE)
        self.assertEqual(self.service.sync()["count"], len(synthetic.DATASETS))

    def test_mode_is_recorded_per_state_folder(self):
        directory = self.service.store.directory
        self.assertTrue(Store(directory).synthetic)
        with self.assertRaises(RuntimeError):
            Store(directory, "aihub")
        real = Store(self.base / "real-state")
        self.assertFalse(real.synthetic)
        self.assertGreater(real.search()["total"], 100)

    def test_generated_files_are_deterministic_and_close_to_listed_size(self):
        files = {f["id"]: f for f in self.service.listing("900002", "files")["items"]}
        for file_id, kind in (("920001", "label"), ("920004", "timeseries")):
            a, b = self.base / f"{file_id}-a.zip", self.base / f"{file_id}-b.zip"
            size = synthetic.write_dataset_file("900002", file_id, a)
            synthetic.write_dataset_file("900002", file_id, b)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertEqual(size, a.stat().st_size)
            with zipfile.ZipFile(a) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
            self.assertIn("README_합성데이터.md", names)
            listed = files[file_id]["size_bytes"]
            self.assertLess(abs(size - listed) / listed, 0.06, (file_id, size, listed))

    def test_file_download_through_web_and_cli(self):
        selection = {"files": ["920003"]}
        web = self.web.post("/api/datasets/900002/preview", json=selection, headers=HEADERS).json()
        self.assertTrue(web["can_start"], web)
        job = jobs.submit(self.service, "900002", selection)
        self.assertEqual(job["status"], "done", job)
        result = Path(job["results"][0])
        listed = self.service.listing("900002", "files")["items"]
        path = next(f["path"] for f in listed if f["id"] == "920003")
        self.assertEqual(result, self.service.output / "900002" / path)
        self.assertTrue(zipfile.is_zipfile(result))
        again = jobs.submit(self.service, "900002", selection)
        self.assertEqual(again["status"], "failed")
        self.assertIn("보존", again["error"])

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--synthetic", "download", "900006", "--files", "960001",
                         "--output", str(self.base / "cli-out"), "--json"])
        self.assertEqual(code, 0, err.getvalue())
        data = json.loads(out.getvalue())
        self.assertEqual(data["status"], "done")
        self.assertTrue(zipfile.is_zipfile(data["results"][0]))

    def test_attachment_cap_hold_and_login_failure(self):
        model = self.resource("900001", "model", "exact")
        estimated = self.resource("900001", "document", "none")
        login = self.resource("900001", "document", "login")
        button = self.resource("900001", "tool")
        selection = {"resources": [model["id"], estimated["id"], button["id"]], "max_file_size": "3MB"}
        plan = preview(self.service, "900001", selection)
        self.assertEqual([i["id"] for i in plan["items"]], [model["id"]])
        held = {h["id"]: h["reason"] for h in plan["held"]}
        self.assertEqual(held[estimated["id"]], "정확한 파일 크기 미확인")
        self.assertIn("합성 데이터", held[button["id"]])
        self.assertEqual(plan["items"][0]["size_status"], "exact")

        small = preview(self.service, "900001", {"resources": [model["id"]], "max_file_size": "1MB"})
        self.assertEqual(small["held"][0]["reason"], "파일당 상한 초과")

        done = jobs.submit(self.service, "900001", selection)
        self.assertEqual(done["status"], "done", done)
        self.assertTrue(zipfile.is_zipfile(done["results"][0]))
        self.assertEqual(Path(done["results"][0]).stat().st_size, plan["items"][0]["size_bytes"])

        failed = jobs.submit(self.service, "900001", {"resources": [login["id"]]})
        self.assertEqual(failed["status"], "failed")
        self.assertIn("HTTP 403", failed["error"])
        self.assertFalse((self.service.output / "900001" / "attachments" / login["id"]).exists())

        pdf = self.resource("900001", "model_manual")
        doc = jobs.submit(self.service, "900001", {"resources": [pdf["id"]]})
        self.assertEqual(doc["status"], "done", doc)
        self.assertTrue(Path(doc["results"][0]).read_bytes().startswith(b"%PDF-1.4"))

    def test_background_worker_and_retry_infer_synthetic_mode(self):
        selection = {"files": ["960003"]}
        with jobs.dataset_lock(self.service.output / "900006"):
            first = jobs.submit(self.service, "900006", selection)
        self.assertEqual(first["status"], "failed")
        response = self.web.post(f"/api/jobs/{first['id']}/retry", json={}, headers=HEADERS)
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        for _ in range(200):
            result = jobs.get_job(self.service, job_id)
            if result["status"] in ("done", "failed", "interrupted"):
                break
            time.sleep(0.1)
        self.assertEqual(result["status"], "done", result)
        self.assertTrue(zipfile.is_zipfile(result["results"][0]))

    def test_cli_requires_no_login_and_marks_output(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--synthetic", "search", "합성"])
        self.assertEqual(code, 0)
        self.assertIn("합성 데이터 모드", err.getvalue())
        self.assertIn("900001", out.getvalue())
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            self.assertEqual(main(["--synthetic", "login"]), 1)
        self.assertIn("로그인이 필요하지 않습니다", err.getvalue())


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_file_lock_is_exclusive(self):
        path = self.base / "x.lock"
        with osutil.FileLock(path):
            with self.assertRaises(osutil.LockBusy):
                osutil.FileLock(path).acquire()
        with osutil.FileLock(path):
            pass

    def test_process_token_identifies_live_process(self):
        token = osutil.process_token(os.getpid())
        self.assertTrue(token)
        self.assertEqual(token, osutil.process_token(os.getpid()))

    def test_publish_falls_back_to_copy_without_hard_links(self):
        staging, target = self.base / "staging", self.base / "target"
        (staging / "a").mkdir(parents=True)
        (staging / "a" / "f.bin").write_bytes(b"data")
        with patch("aihubeasytool.downloads.os.link", side_effect=OSError("no links")):
            created = publish(staging, target, [Path("a/f.bin")])
        self.assertEqual(Path(created[0]).read_bytes(), b"data")
        with self.assertRaises(FileExistsError):
            publish(staging, target, [Path("a/f.bin")])

    def test_worker_command_matches_runtime(self):
        command = osutil.worker_command(self.base, "job")
        self.assertEqual(command[-2:], [str(self.base), "job"])
        self.assertIn("aihubeasytool.worker", command)


if __name__ == "__main__":
    unittest.main()

"""빌드한 단일 실행 파일을 실제로 구동해 합성 데이터 흐름을 검증한다.

사용법: python packaging/smoke_test.py dist/AIHubExplorer.exe
검증 항목: CLI 검색·다운로드, 웹 서버 기동·상태 API, 백그라운드 작업 실행기(--worker), 첨부 다운로드.
외부 네트워크와 AI Hub 계정은 사용하지 않는다.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

HEADERS = {"X-Requested-With": "AIHubDesk", "Content-Type": "application/json"}


def call(exe, *args, env):
    result = subprocess.run(
        [str(exe), *args], capture_output=True, env=env, timeout=180, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise AssertionError(f"{args} 실패 ({result.returncode})\n{result.stdout}\n{result.stderr}")
    return result.stdout


def request(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, body, HEADERS if data is not None else {})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode())


def main(exe):
    exe = Path(exe).resolve()
    work = Path(tempfile.mkdtemp(prefix="aihub-smoke-"))
    env = {
        **os.environ,
        "XDG_STATE_HOME": str(work / "state"),
        "AIHUB_SYNTHETIC_RATE": "0",
        "PYTHONIOENCODING": "utf-8",
    }
    env.pop("AIHUB_SYNTHETIC", None)
    started = time.monotonic()

    found = json.loads(call(exe, "search", "합성", "--json", env=env))
    assert found["total"] == 6, found
    print(f"[1] CLI 검색 · 합성 데이터셋 {found['total']}건")

    out = json.loads(
        call(exe, "download", "900002", "--files", "920003", "--output", str(work / "cli"), "--json", env=env)
    )
    assert out["status"] == "done" and zipfile.is_zipfile(out["results"][0]), out
    print(f"[2] CLI 다운로드 · {Path(out['results'][0]).name} {Path(out['results'][0]).stat().st_size:,} B")

    port = "18765"
    server = subprocess.Popen(
        [str(exe), "--no-browser", "--port", port, "--output", str(work / "web")],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                status = request(base + "/api/status")
                break
            except OSError:
                if server.poll() is not None:
                    raise AssertionError(server.stdout.read().decode("utf-8", "replace"))
                time.sleep(0.5)
        else:
            raise AssertionError("웹 서버가 시작되지 않았습니다.")
        assert status["synthetic"] is True, status
        page = urllib.request.urlopen(base + "/", timeout=10).read().decode()
        assert "AI Hub 탐색기" in page
        print(f"[3] 웹 서버 · 모드 {status['mode']} · {base}")

        resources = request(base + "/api/datasets/900001/resources")["items"]
        model = next(r for r in resources if r["kind"] == "model")
        plan = request(base + "/api/datasets/900001/preview", {"resources": [model["id"]], "max_file_size": "3MB"})
        assert plan["can_start"] and plan["items"][0]["size_status"] == "exact", plan
        jobs = [
            request(base + "/api/datasets/900004/download", {"files": ["940003"]}),
            request(base + "/api/datasets/900001/download", {"resources": [model["id"]], "max_file_size": "3MB"}),
        ]
        for job in jobs:
            for _ in range(240):
                current = next(j for j in request(base + "/api/jobs")["items"] if j["id"] == job["id"])
                if current["status"] in ("done", "failed", "interrupted"):
                    break
                time.sleep(0.5)
            assert current["status"] == "done", current
            result = Path(current["results"][0])
            assert zipfile.is_zipfile(result), result
            print(f"[4] 백그라운드 작업 · {result.name} {result.stat().st_size:,} B")
    finally:
        if os.name == "nt":
            # 단일 실행 파일은 부트로더와 Python 프로세스 2개로 동작하므로 트리 전체를 종료한다.
            subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
    print(f"스모크 테스트 통과 · {time.monotonic() - started:.1f}초")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))

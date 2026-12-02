import getpass
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


def api_key(interactive=False):
    value = os.environ.get("AIHUBAPIKEY") or os.environ.get("AIHUB_APIKEY")
    if value:
        return value
    key_file = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "aihub/api-key.gpg"
    )
    if key_file.is_file():
        args = ["gpg", "--quiet"]
        if not interactive:
            args += ["--batch", "--pinentry-mode", "error"]
        try:
            r = subprocess.run(
                [*args, "--decrypt", "--", str(key_file)],
                capture_output=True,
                text=True,
                timeout=90,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError(
                "GPG 키를 열 수 없습니다. AIHUBAPIKEY 또는 GPG 잠금 해제를 확인하세요."
            ) from None
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
        raise RuntimeError(
            "GPG 키 잠금 해제가 필요합니다. 터미널에서 키를 준비하거나 AIHUBAPIKEY를 설정하세요."
        )
    if interactive and sys.stdin.isatty():
        value = getpass.getpass("AI Hub API 키 (숨김 입력)> ").strip()
        if value:
            return value
    raise RuntimeError(
        "AI Hub API 키가 필요합니다. AIHUBAPIKEY 또는 ./aihub-download.sh --save-key를 사용하세요."
    )


def transfer(key, items, full, directory, update, secret):
    if full:
        _transfer(key, None, directory, update, secret)
        return
    # 공식 셸은 파일 키를 URL 쿼리로 전송한다. 긴 선택 목록은 같은 작업 안에서 나눈다.
    batch = []
    length = completed = 0

    def send(rows, offset):
        _transfer(
            key,
            [r["id"] for r in rows],
            directory,
            lambda stage, n: update(stage, offset + n),
            secret,
        )

    for row in items:
        width = len(row["id"]) + 1
        if batch and length + width > 3500:
            send(batch, completed)
            completed += sum((directory / r["path"]).stat().st_size for r in batch)
            batch, length = [], 0
        batch.append(row)
        length += width
    if batch:
        send(batch, completed)


def _transfer(key, file_ids, directory, update, secret):
    executable = shutil.which("aihubshell")
    if not executable:
        raise RuntimeError("공식 aihubshell을 설치하고 PATH에 추가하세요.")
    args = [executable, "-mode", "d", "-datasetkey", key]
    if file_ids is not None:
        args += ["-filekey", ",".join(file_ids)]
    env = {**os.environ, "AIHUB_APIKEY": secret}
    env.pop("AIHUBAPIKEY", None)
    fault = []
    merging = threading.Event()

    def observe(pipe):
        # 원격 오류 본문이나 인증 정보를 로그·DB에 기록하지 않는다.
        for line in pipe:
            if "병합중" in line or "Merging" in line or "병합이 완료" in line:
                merging.set()
            if "Download failed" in line or line.startswith(("tar:", "cat:")):
                code = re.search(r"HTTP status (\d+)", line)
                msg = (
                    f"공식 셸 HTTP {code[1]} · 데이터셋 승인 및 키를 확인하세요."
                    if code
                    else "공식 셸이 전송 또는 병합 오류를 보고했습니다."
                )
                if not fault:
                    fault.append(msg)

    received = 0
    with subprocess.Popen(
        args,
        cwd=directory,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as proc:
        reader = threading.Thread(target=observe, args=(proc.stdout,), daemon=True)
        reader.start()
        try:
            while proc.poll() is None:
                try:
                    received = max(received, (directory / "download.tar").stat().st_size)
                except FileNotFoundError:
                    pass
                update("병합" if merging.is_set() else "전송", received)
                time.sleep(0.5)
        finally:
            if proc.poll() is None:
                proc.terminate()
            reader.join(timeout=3)
            proc.stdout.close()
        if proc.returncode or fault:
            raise RuntimeError(
                fault[0] if fault else "공식 셸이 중단됐습니다. 키와 사용 승인을 확인하세요."
            )
    update("산출물 확인", received)

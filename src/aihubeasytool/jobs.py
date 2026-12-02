import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from contextlib import contextmanager
from email.message import Message
from pathlib import Path

import requests

from .adapters import browser, shell, site
from .downloads import preview, publish, secure_path
from .storage import now


def process_token(pid):
    try:
        # 프로세스 ID가 재사용된 경우와 이전 부팅에서 남은 기록도 구별한다.
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return f"{pid}:{fields[19]}:{boot}"
    except (OSError, IndexError):
        return None


@contextmanager
def dataset_lock(target):
    if target.is_symlink():
        raise ValueError("결과 경로에는 심볼릭 링크를 사용할 수 없습니다.")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("같은 데이터셋 폴더에서 다른 다운로드가 실행 중입니다.") from None
        yield
    finally:
        os.close(fd)


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _decode(row):
    value = dict(row)
    for key in ("results", "selection"):
        value[key] = json.loads(value[key])
    value.pop("owner", None)
    if value["status"] in ("failed", "interrupted"):
        temp = Path(value["output"]).parent / ".aihub-work" / value["id"]
        if temp.is_dir():
            value["partial_dir"] = str(temp)
    return value


def recover(service):
    with service.store.connect() as db:
        active = db.execute("SELECT * FROM jobs WHERE status IN ('queued','running')").fetchall()
        for row in active:
            token = row["owner"]
            if token and process_token(int(token.split(":")[0])) == token:
                continue
            target = Path(row["output"])
            staging = target.parent / ".aihub-work" / row["id"]
            # 게시 도중 중단된 경우 이 시도에서 만든 하드 링크만 회수한다.
            if staging.is_dir():
                try:
                    with dataset_lock(target):
                        for src in staging.rglob("*"):
                            if src.is_symlink() or not src.is_file():
                                continue
                            dst = secure_path(target, src.relative_to(staging))
                            if dst.is_file() and src.samefile(dst):
                                dst.unlink()
                except RuntimeError:
                    continue
            db.execute(
                """UPDATE jobs SET status='interrupted',stage='중단',error=?,updated_at=?
                          WHERE id=? AND owner=? AND status IN ('queued','running')""",
                ("실행 프로세스가 종료됐습니다. 재시도할 수 있습니다.", now(), row["id"], token),
            )


def history(service):
    recover(service)
    with service.store.connect() as db:
        return [
            _decode(r)
            for r in db.execute("SELECT * FROM jobs ORDER BY created_at DESC,rowid DESC LIMIT 200")
        ]


def get_job(service, job_id):
    with service.store.connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise KeyError("해당 작업이 없습니다.")
        return _decode(row)


def submit(service, key, selection, *, background=False, interactive=False):
    plan = preview(service, key, selection)
    if not plan["can_start"]:
        raise ValueError(plan["reason"])
    # 미리보기에서 보류한 자료가 이후 값 변경으로 자동 포함되지 않도록 대상 고정.
    chosen = dict(selection)
    if chosen.get("resources"):
        chosen["resources"] = [v["id"] for v in plan["items"]]
    if chosen.get("all"):
        chosen["confirmed_files"] = [v["id"] for v in plan["items"]]
    job_id = uuid.uuid4().hex
    owner = process_token(os.getpid())
    with service.store.connect() as db:
        db.execute(
            """INSERT INTO jobs(id,dataset_key,status,stage,output,created_at,updated_at,owner,selection)
                      VALUES(?,?,'queued','대기',?,?,?,?,?)""",
            (job_id, key, plan["output"], now(), now(), owner, _json(chosen)),
        )
    if background:
        try:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "aihubeasytool.worker",
                    str(service.store.directory),
                    job_id,
                ],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with service.store.connect() as db:
                db.execute(
                    "UPDATE jobs SET owner=? WHERE id=? AND status='queued'",
                    (process_token(proc.pid) or f"{proc.pid}:exited", job_id),
                )
            # 운영 중인 웹 프로세스에서 종료된 자식 프로세스를 회수한다.
            import threading

            threading.Thread(target=proc.wait, daemon=True).start()
        except OSError:
            finish(service, job_id, "failed", "실행 실패", "작업 실행기를 시작할 수 없습니다.")
            raise
    else:
        run(service, job_id, interactive=interactive)
    return get_job(service, job_id)


def retry(service, job_id, *, background=False, interactive=False):
    recover(service)
    old = get_job(service, job_id)
    if old["status"] not in ("failed", "interrupted"):
        raise ValueError("실패 또는 중단된 작업만 재시도할 수 있습니다.")
    from .service import Service

    original = Service(service.store.directory, Path(old["output"]).parent)
    return submit(
        original,
        old["dataset_key"],
        old["selection"],
        background=background,
        interactive=interactive,
    )


def finish(service, job_id, status, stage, error=None, results=()):
    with service.store.connect() as db:
        db.execute(
            "UPDATE jobs SET status=?,stage=?,error=?,results=?,updated_at=? WHERE id=?",
            (status, stage, error, _json(results), now(), job_id),
        )


def _filename(response, fallback):
    header = Message()
    header["Content-Disposition"] = response.headers.get("Content-Disposition", "")
    filename = str(header.get_filename() or fallback)
    name = Path(filename.replace("\\", "/")).name.strip()
    name = re.sub(r"[\x00-\x1f\x7f]", "_", name)
    if name in ("", ".", "..") or len(name.encode()) > 240:
        name = fallback
    return name


def _verify_attachment(path):
    with path.open("rb") as stream:
        prefix = stream.read(4096).decode("utf-8-sig", "ignore").lstrip().lower()
    if prefix.startswith(("<!doctype html", "<html", "<script", "<head", "<body")):
        raise RuntimeError(
            "첨부파일 대신 웹 안내 페이지가 반환되었습니다. 로그인 및 다운로드 승인을 확인하세요."
        )
    if path.suffix.lower() == ".zip" and not zipfile.is_zipfile(path):
        raise RuntimeError("첨부 ZIP 파일이 완성되지 않았습니다.")


def _attachments(service, key, plan, staging, update):
    paths = []
    received = 0
    limit = plan["max_file_size"]
    with browser.session(service.store.directory) as http:
        for item in plan["items"]:
            sub = secure_path(staging, Path("attachments") / item["id"])
            sub.mkdir(parents=True)
            response = None
            if item["method"] == "link":
                try:
                    response = site.open_attachment(
                        item["url"], session=http, referer=site.detail_url(key)
                    )
                except site.AttachmentAccessError:
                    if (
                        limit is not None
                        or not (service.store.directory / "browser-session.json").is_file()
                    ):
                        raise
            if response is None:
                update("브라우저에서 첨부 선택", received)
                if limit is not None:
                    raise ValueError("이 첨부의 전송 상한을 보장할 수 없습니다.")
                path = browser.download_button(service.store.directory, key, item, sub)
                received += path.stat().st_size
            else:
                with response:
                    length = response.headers.get("Content-Length")
                    expected = (
                        int(length)
                        if length
                        and length.isdecimal()
                        and response.headers.get("Content-Encoding", "identity").lower()
                        == "identity"
                        else None
                    )
                    if limit is not None and expected is not None and expected > limit:
                        raise ValueError("첨부 응답 크기가 파일당 상한을 초과했습니다.")
                    path = secure_path(sub, _filename(response, item["id"] + ".bin"))
                    written = 0
                    with path.open("xb") as f:
                        for chunk in response.iter_content(256 * 1024):
                            if limit is not None and written + len(chunk) > limit:
                                raise ValueError(
                                    "실제 첨부 크기가 상한을 넘어 전송을 중단했습니다."
                                )
                            f.write(chunk)
                            written += len(chunk)
                            update("전송", received + written)
                    if expected is not None and written != expected:
                        raise RuntimeError("첨부 응답의 크기와 저장된 바이트 수가 다릅니다.")
                    received += written
            _verify_attachment(path)
            update("산출물 확인", received)
            paths.append(path.relative_to(staging))
    return paths


def run(service, job_id, *, interactive=False):
    job = get_job(service, job_id)
    key = job["dataset_key"]
    target = Path(job["output"])
    selection = job["selection"]
    with service.store.connect() as db:
        changed = db.execute(
            """UPDATE jobs SET owner=?,status='running',stage='준비',updated_at=?
                              WHERE id=? AND status='queued'""",
            (process_token(os.getpid()), now(), job_id),
        )
        if changed.rowcount != 1:
            return
    last = ("", time.monotonic(), 0)

    def update(stage, received):
        nonlocal last
        current = time.monotonic()
        if stage == last[0] and current - last[1] < 0.8:
            return
        rate = int(max(0, received - last[2]) / max(0.001, current - last[1]))
        last = (stage, current, received)
        if interactive and sys.stderr.isatty():
            print(f"{stage} · {received:,} B · {rate:,} B/s", file=sys.stderr)
        with service.store.connect() as db:
            db.execute(
                "UPDATE jobs SET stage=?,received=?,speed_bps=?,updated_at=? WHERE id=?",
                (stage, received, rate, now(), job_id),
            )

    try:
        plan = preview(service, key, selection)
        if selection.get("all") and set(selection["confirmed_files"]) != {
            v["id"] for v in plan["items"]
        }:
            raise ValueError("전체 파일 목록이 바뀌었습니다. 미리보기에서 다시 선택하세요.")
        if not plan["can_start"] or plan["held"]:
            raise ValueError(
                plan["reason"] or "선택 자료의 크기 또는 접근 상태가 바뀌었습니다. 다시 확인하세요."
            )
        with dataset_lock(target):
            staging = secure_path(target.parent, Path(".aihub-work") / job_id)
            staging.mkdir(mode=0o700, parents=True)
            if selection.get("resources"):
                paths = _attachments(service, key, plan, staging, update)
            else:
                paths = [Path(item["path"]) for item in plan["items"]]
                for path in paths:
                    if secure_path(target, path).exists():
                        raise FileExistsError(f"기존 결과 파일을 보존했습니다. {path}")
                shell.transfer(
                    key,
                    plan["items"],
                    selection.get("all", False),
                    staging,
                    update,
                    shell.api_key(interactive),
                )
                for path in paths:
                    result = secure_path(staging, path)
                    if not result.is_file() or result.stat().st_size == 0:
                        raise RuntimeError(f"공식 셸에서 요청 파일을 완성하지 못했습니다. {path}")
                    if result.suffix.lower() == ".zip" and not zipfile.is_zipfile(result):
                        raise RuntimeError(f"병합한 ZIP 파일의 형식 확인에 실패했습니다. {path}")
            results = publish(staging, target, paths)
            update("저장", sum(Path(p).stat().st_size for p in results))
            finish(service, job_id, "done", "완료", results=results)
            shutil.rmtree(staging, ignore_errors=True)
    except requests.RequestException:
        finish(
            service,
            job_id,
            "failed",
            "실패",
            "첨부 전송에 실패했습니다. 로그인·승인 상태와 네트워크를 확인하세요.",
        )
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        finish(service, job_id, "failed", "실패", str(exc))
    except Exception:
        finish(
            service,
            job_id,
            "failed",
            "실패",
            "작업 실행 중 오류가 발생했습니다. 공식 상세 페이지와 작업 폴더를 확인하세요.",
        )

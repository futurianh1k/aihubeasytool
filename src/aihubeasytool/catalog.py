"""AI Hub의 공개 목록 및 파일 트리를 읽는다. 조회에는 API 키가 필요 없다."""

import os
import re
import shutil
import subprocess
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

_DATASET = re.compile(r"([0-9]+)\s*,\s*(\S.*)")
_LIST_TITLE = re.compile(r"^=+\s*dataset\s*목록\s*=+$", re.I)
_BRANCH = re.compile(r"^([ \t│]*)(?:├|└)─+\s*(.+?)\s*$")
_SIZE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*([KMGTPE]?)(?:i?B|Bytes?)", re.I)
_HTML = re.compile(r"<(?:!doctype\s+html|html\b|head\b|body\b)", re.I)


def _text_lines(text: str) -> list[str]:
    if not isinstance(text, str) or not text.strip() or _HTML.search(text):
        raise ValueError("AI Hub에서 유효한 텍스트 목록을 받지 못했습니다.")
    return text.lstrip("\ufeff").splitlines()


def parse_list(text: str) -> list[dict]:
    """날짜·버전 배너를 제외하고 이름 속의 쉼표와 원래 순서를 보존한다."""
    lines = _text_lines(text)
    start = next((i + 1 for i, line in enumerate(lines) if _LIST_TITLE.fullmatch(line.strip())), 0)
    rows = []
    seen = set()
    for line in lines[start:]:
        line = line.strip()
        if not line or line.strip("=") == "":
            continue
        if line.startswith(("aihubshell version ", "Fetching dataset information...")) and not rows:
            continue
        row = _DATASET.fullmatch(line)
        if not row or row[1] in seen:
            raise ValueError("데이터셋 목록의 형식이 잘못되었거나 번호가 중복됩니다.")
        seen.add(row[1])
        rows.append({"key": row[1], "name": row[2]})
    if not rows:
        raise ValueError("데이터셋 목록이 비어 있습니다.")
    return rows


def _component(name: str) -> str:
    if name in ("", ".", "..") or "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
        raise ValueError("파일 트리에 잘못된 경로 요소가 있습니다.")
    return name


def parse_tree(text: str) -> list[dict]:
    """각 가지가 시작하는 열을 사용한다. 공식 출력의 들여쓰기 폭은 일정하지 않다."""
    lines = _text_lines(text)
    rows = []
    dirs = []
    seen_keys = set()
    seen_paths = set()
    in_notice = False
    started = False
    preamble = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if re.fullmatch(r"=+\s*공지\s*사항\s*=+", stripped):
            in_notice = True
            continue
        if not stripped.strip("="):
            in_notice = False
            continue
        if in_notice:
            continue
        branch = _BRANCH.fullmatch(line.expandtabs(4))
        if not branch:
            if started:
                raise ValueError("파일 트리에 인식할 수 없는 행이 있습니다.")
            if not stripped.startswith(
                (
                    "aihubshell version ",
                    "Fetching file tree structure",
                    "The contents are encoded",
                    "If the following contents",
                    "Please modify the character",
                )
            ):
                preamble.append(stripped)
            continue
        if not started and len(preamble) == 1:
            # 표준 tree 출력은 최초 디렉터리 이름을 가지 기호 없이 표시하기도 한다.
            dirs.append((-1, _component(preamble[0])))
        started = True
        column = len(branch[1])
        while dirs and dirs[-1][0] >= column:
            dirs.pop()
        label = branch[2]
        if "|" not in label:
            dirs.append((column, _component(label)))
            continue
        fields = [field.strip() for field in label.rsplit("|", 2)]
        if len(fields) != 3 or not re.fullmatch(r"[0-9]+", fields[2]):
            raise ValueError("파일 트리의 파일 번호를 확인할 수 없습니다.")
        name, display_size, file_id = fields
        size = _SIZE.fullmatch(display_size)
        if not size:
            raise ValueError(f"파일 {file_id}의 용량 표기를 읽을 수 없습니다.")
        path = "/".join([directory for _, directory in dirs] + [_component(name)])
        if file_id in seen_keys or path in seen_paths:
            raise ValueError("파일 트리에 중복된 파일 번호 또는 경로가 있습니다.")
        seen_keys.add(file_id)
        seen_paths.add(path)
        multiplier = 1024 ** (" KMGTPE".index(size[2].upper()) if size[2] else 0)
        rows.append(
            {
                "id": file_id,
                "path": path,
                "display_size": display_size,
                "size_bytes": int(Decimal(size[1]) * multiplier),
                "size_status": "estimate",
            }
        )
    if not rows:
        raise ValueError("조회 결과에 파일 번호가 있는 파일이 없습니다.")
    return rows


def list_remote(key=None) -> list[dict]:
    """공식 셸을 우선 사용하고, 설치되지 않은 경우 같은 공개 조회 주소를 사용한다."""
    if key is not None and not re.fullmatch(r"[0-9]+", str(key)):
        raise ValueError("데이터셋 번호는 숫자여야 합니다.")
    shell = shutil.which("aihubshell")
    try:
        if shell:
            command = [shell, "-mode", "l"]
            if key is not None:
                command.extend(["-datasetkey", str(key)])
            env = os.environ.copy()
            env.pop("AIHUBAPIKEY", None)
            env.pop("AIHUB_APIKEY", None)
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=35,
                check=True,
                env=env,
            )
            body = result.stdout
        else:
            name = "dataset" if key is None else str(key)
            url = f"https://api.aihub.or.kr/info/{name}.do"
            try:
                response = urlopen(url, timeout=30)
            except HTTPError as exc:
                if exc.code != 502:
                    exc.close()
                    raise
                # AI Hub가 502 본문에 정상 트리를 반환하는 경우가 있어 아래에서 형식을 검증한다.
                response = exc
            with response:
                limit = 32 * 1024 * 1024
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ValueError("공개 조회 응답이 허용 범위를 초과했습니다.")
        text = body.decode("utf-8-sig")
    except (subprocess.SubprocessError, URLError, OSError, UnicodeError) as exc:
        raise RuntimeError(
            "AI Hub 공개 목록 조회에 실패했습니다. 네트워크 연결을 확인하세요."
        ) from exc
    return parse_list(text) if key is None else parse_tree(text)

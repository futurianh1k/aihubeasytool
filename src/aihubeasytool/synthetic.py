"""시연·교육용 합성 데이터 원천.

AI Hub에 접속하거나 API 키 없이 검색 → 파일 선택 → 용량 미리보기 → 전송 → 작업 이력을
끝까지 재현한다. 실제 AI Hub 데이터와 섞이지 않도록 다음을 지킨다.

* 데이터셋 이름은 모두 ``[합성]``으로 시작하고 번호는 900001부터 쓴다.
* 공식 사이트 주소를 만들지 않는다. 첨부 주소는 ``synthetic://`` 형식이다.
* 목록과 파일 트리는 공식 셸과 같은 텍스트 형식으로 만든 뒤 실제 파서(``catalog``)로 읽는다.
* 파일 내용은 (데이터셋, 파일 번호) 시드로 결정되므로 어느 PC에서 받아도 같다.

생성되는 내용은 모두 무작위 규칙으로 만든 가상 값이며 실제 관측·개인정보가 아니다.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import random
import struct
import time
import wave
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from .catalog import parse_list, parse_tree

PREFIX = "[합성]"
NOTICE = "합성 데이터 · 실제 AI Hub 데이터가 아닌 시연용 생성 자료"
_EPOCH = datetime(2026, 1, 5, tzinfo=timezone.utc)

# --------------------------------------------------------------------------- 명세
# files: (상대경로, 파일 번호, 생성 방식, 목표 바이트)
# resources: 공개 상세 페이지의 부속 자료를 흉내 낸다.
#   probe   exact → 크기 확인 시 정확한 바이트 확인
#           login → 로그인이 필요한 첨부(크기 미확인, 전송 시 접근 거절)
#           none  → 크기 정보를 주지 않는 링크(전송은 가능)
#   page    페이지에 표시된 용량(추정치). 없으면 None
DATASETS: list[dict] = [
    {
        "key": "900001",
        "name": "[합성] 스마트양식장 가리비 생육 이미지",
        "domain": "수산",
        "modality": "image",
        "classes": ["가리비", "가리비(폐사)", "부착생물"],
        "palette": ((24, 78, 110), (214, 170, 120)),
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL1.zip", "910001", "label", 420_000),
            ("01.데이터/1.Training/원천데이터/TS1.zip", "910002", "image", 5_200_000),
            ("01.데이터/2.Validation/라벨링데이터/VL1.zip", "910003", "label", 90_000),
            ("01.데이터/2.Validation/원천데이터/VS1.zip", "910004", "image", 1_100_000),
        ],
        "resources": [
            {"kind": "video", "title": "가리비 생육 데이터 교육활용 동영상 (합성 시연: 재생 링크 없음)"},
            {"kind": "tool_manual", "title": "저작도구 설명서 다운로드", "method": "button"},
            {"kind": "tool", "title": "저작도구 다운로드", "method": "button"},
            {"kind": "model", "title": "AI 모델 다운로드", "file": "scallop_detector.zip",
             "format": "model", "bytes": 2_400_000, "probe": "exact", "page": "2.3 MB"},
            {"kind": "model_manual", "title": "AI 모델 상세 설명서 다운로드",
             "file": "model_manual.pdf", "format": "pdf", "bytes": 180_000, "probe": "exact"},
            {"kind": "document", "title": "데이터 설명서 다운로드", "file": "data_manual.pdf",
             "format": "pdf", "bytes": 260_000, "probe": "none", "page": "254 KB"},
            {"kind": "document", "title": "구축활용가이드 다운로드", "file": "build_guide.pdf",
             "format": "pdf", "bytes": 140_000, "probe": "login"},
        ],
    },
    {
        "key": "900002",
        "name": "[합성] 제조 설비 진동 센서 시계열",
        "domain": "제조",
        "modality": "timeseries",
        "classes": ["정상", "베어링 마모", "축 정렬 불량"],
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL_진동.zip", "920001", "label", 60_000),
            ("01.데이터/1.Training/원천데이터/TS_진동.zip", "920002", "timeseries", 2_600_000),
            ("01.데이터/2.Validation/라벨링데이터/VL_진동.zip", "920003", "label", 20_000),
            ("01.데이터/2.Validation/원천데이터/VS_진동.zip", "920004", "timeseries", 700_000),
        ],
        "resources": [
            {"kind": "model", "title": "이상탐지 AI 모델 다운로드", "file": "vibration_ad.zip",
             "format": "model", "bytes": 900_000, "probe": "exact"},
            {"kind": "document", "title": "데이터 설명서 다운로드", "file": "data_manual.pdf",
             "format": "pdf", "bytes": 120_000, "probe": "none", "page": "117 KB"},
        ],
    },
    {
        "key": "900003",
        "name": "[합성] 고객 상담 대화 텍스트",
        "domain": "서비스",
        "modality": "text",
        "classes": ["요금 문의", "배송 지연", "환불 요청", "계정 보안"],
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL_상담.zip", "930001", "label", 140_000),
            ("01.데이터/1.Training/원천데이터/TS_상담.zip", "930002", "text", 1_400_000),
            ("01.데이터/2.Validation/라벨링데이터/VL_상담.zip", "930003", "label", 40_000),
            ("01.데이터/2.Validation/원천데이터/VS_상담.zip", "930004", "text", 300_000),
        ],
        "resources": [
            {"kind": "video", "title": "상담 대화 데이터 활용 영상 (합성 시연: 재생 링크 없음)"},
            {"kind": "model_manual", "title": "의도 분류 모델 설명서 다운로드",
             "file": "intent_model_manual.pdf", "format": "pdf", "bytes": 150_000, "probe": "exact"},
        ],
    },
    {
        "key": "900004",
        "name": "[합성] 스마트홈 음성 명령",
        "domain": "생활",
        "modality": "audio",
        "classes": ["조명 켜기", "조명 끄기", "온도 올리기", "온도 내리기", "커튼 열기"],
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL_음성.zip", "940001", "label", 50_000),
            ("01.데이터/1.Training/원천데이터/TS_음성.zip", "940002", "audio", 3_000_000),
            ("01.데이터/2.Validation/라벨링데이터/VL_음성.zip", "940003", "label", 15_000),
            ("01.데이터/2.Validation/원천데이터/VS_음성.zip", "940004", "audio", 800_000),
        ],
        "resources": [
            {"kind": "tool", "title": "음성 전사 저작도구 다운로드", "method": "button"},
            {"kind": "tool_manual", "title": "저작도구 설명서 다운로드", "file": "tool_manual.pdf",
             "format": "pdf", "bytes": 200_000, "probe": "exact"},
        ],
    },
    {
        "key": "900005",
        "name": "[합성] 농작물 잎 병해 이미지",
        "domain": "농업",
        "modality": "image",
        "classes": ["정상 잎", "탄저병", "흰가루병"],
        "palette": ((40, 96, 44), (170, 200, 90)),
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL_잎.zip", "950001", "label", 260_000),
            ("01.데이터/1.Training/원천데이터/TS_잎.zip", "950002", "image", 3_400_000),
            ("01.데이터/2.Validation/라벨링데이터/VL_잎.zip", "950003", "label", 60_000),
            ("01.데이터/2.Validation/원천데이터/VS_잎.zip", "950004", "image", 800_000),
        ],
        "resources": [],
    },
    {
        "key": "900006",
        "name": "[합성] 물류 창고 AMR 주행 로그",
        "domain": "물류",
        "modality": "timeseries",
        "classes": ["정상 주행", "장애물 회피", "경로 이탈"],
        "files": [
            ("01.데이터/1.Training/라벨링데이터/TL_주행.zip", "960001", "label", 40_000),
            ("01.데이터/1.Training/원천데이터/TS_주행.zip", "960002", "timeseries", 1_800_000),
            ("01.데이터/2.Validation/원천데이터/VS_주행.zip", "960003", "timeseries", 400_000),
        ],
        "resources": [
            {"kind": "model", "title": "경로 이탈 예측 모델 다운로드", "file": "amr_route.zip",
             "format": "model", "bytes": 1_300_000, "probe": "login"},
            {"kind": "document", "title": "주행 로그 명세서 다운로드", "file": "log_spec.pdf",
             "format": "pdf", "bytes": 90_000, "probe": "exact"},
        ],
    },
]

_BY_KEY = {d["key"]: d for d in DATASETS}


def is_synthetic_key(key) -> bool:
    return str(key) in _BY_KEY


def _dataset(key) -> dict:
    try:
        return _BY_KEY[str(key)]
    except KeyError:
        raise KeyError("합성 데이터에 없는 데이터셋 번호입니다.") from None


def _root(spec) -> str:
    return f"{spec['key']}.{spec['name']}"


# --------------------------------------------------------------- 공식 형식 텍스트
def catalog_text() -> str:
    """`aihubshell -mode l`과 같은 형식의 목록."""
    lines = ["aihubshell version 25.09.19 v0.6", "", "=========== dataset 목록 ==========="]
    lines += [f"{d['key']}, {d['name']}" for d in DATASETS]
    return "\n".join(lines) + "\n"


def catalog_rows() -> list[dict]:
    return parse_list(catalog_text())


def display_size(size: int) -> str:
    """공식 파일 트리처럼 1024 단위 근사 표기."""
    for unit, power in (("GB", 3), ("MB", 2), ("KB", 1)):
        value = size / 1024**power
        if value >= 1:
            return f"{value:.0f} {unit}" if value >= 10 else f"{value:.1f} {unit}"
    return f"{size} B"


def tree_text(key) -> str:
    """`aihubshell -mode l -datasetkey`와 같은 가지 기호 형식의 파일 트리."""
    spec = _dataset(key)
    tree: dict = {}
    for path, file_id, _, size in spec["files"]:
        node = tree
        *dirs, name = path.split("/")
        for part in dirs:
            node = node.setdefault(part, {})
        node[f"{name} | {display_size(size)} | {file_id}"] = None
    lines = [
        "==========================================",
        "aihubshell version 25.09.19 v0.6",
        "==========================================",
        "Fetching file tree structure...",
        "=================공지사항===================",
        f"{NOTICE}",
        "==========================================",
        "",
        f"    └─{_root(spec)}",
    ]

    def walk(node, prefix):
        entries = list(node.items())
        for i, (name, child) in enumerate(entries):
            last = i == len(entries) - 1
            lines.append(f"{prefix}{'└─' if last else '├─'}{name}")
            if child is not None:
                walk(child, prefix + ("    " if last else "│  "))

    walk(tree, "        ")
    return "\n".join(lines) + "\n"


def list_files(key) -> list[dict]:
    return parse_tree(tree_text(key))


# --------------------------------------------------------------- 상세 정보
def _resource_id(key, res) -> str:
    digest = hashlib.sha256(f"{key}\n{res['kind']}\n{res['title']}".encode()).hexdigest()[:12]
    return f"{res['kind']}-{digest}"


def _resource(key, res) -> dict:
    if res["kind"] == "video":
        method, url, access = "video", None, "영상 링크(합성 시연)"
    elif res.get("method") == "button":
        method, url, access = "button", None, "사이트 확인 필요"
    else:
        method, url, access = "link", f"synthetic://{key}/{res['file']}", "직접 링크"
    page = res.get("page")
    estimate = None
    if page:
        number, unit = page.split()
        estimate = int(float(number) * 1024 ** {"KB": 1, "MB": 2, "GB": 3}[unit])
    section = {"video": "교육활용 동영상", "tool": "저작도구", "tool_manual": "저작도구",
               "model": "활용 AI 모델 및 코드", "model_manual": "활용 AI 모델 및 코드"}
    return {
        "id": _resource_id(key, res),
        "title": res["title"],
        "kind": res["kind"],
        "method": method,
        "url": url,
        "source_url": None,
        "section_title": section.get(res["kind"], "데이터 설명서"),
        "size_status": "estimate" if page else "unknown",
        "size_bytes": estimate,
        "display_size": page,
        "size_source": "페이지 표시" if page else None,
        "access": access,
        "checked_at": None,
        "synthetic": True,
    }


def _sections(spec) -> list[dict]:
    rows = "".join(
        f"<tr><td>{p.split('/')[1]}</td><td>{p.split('/')[2]}</td><td>{p.rsplit('/', 1)[1]}</td>"
        f"<td>{display_size(s)}</td><td>{kind}</td></tr>"
        for p, _, kind, s in spec["files"]
    )
    classes = ", ".join(spec["classes"])
    method = {
        "image": "도형·질감 규칙으로 그린 PNG 이미지와 그 위치를 그대로 기록한 JSON 라벨",
        "timeseries": "주기 신호에 잡음과 고장 패턴을 더한 CSV 시계열과 이상 구간 라벨",
        "text": "상담 유형별 문장 틀을 조합한 JSONL 대화와 의도·감정 라벨",
        "audio": "명령별 주파수 패턴으로 합성한 16 kHz WAV와 전사 라벨",
    }[spec["modality"]]
    return [
        {
            "title": "데이터 개요",
            "html": (
                f"<p><strong>{NOTICE}</strong>입니다. 실제 관측값이나 개인정보를 포함하지 않습니다.</p>"
                f"<p>분야: {spec['domain']} · 클래스: {classes}</p>"
                f"<p>생성 방식: {method}. 같은 파일 번호는 어느 PC에서 받아도 같은 내용으로 생성됩니다.</p>"
            ),
        },
        {
            "title": "데이터 구성",
            "html": (
                "<table><caption>파일 구성 (표시 용량은 추정치)</caption>"
                "<thead><tr><th>구분</th><th>유형</th><th>파일</th><th>용량</th><th>생성 방식</th></tr></thead>"
                f"<tbody>{rows}</tbody></table>"
            ),
        },
        {
            "title": "시연 시나리오",
            "html": (
                "<ul><li>학습 파일에서 라벨 파일 하나만 골라 용량·경로를 미리 본다.</li>"
                "<li>부속 자료에서 크기 확인 후 파일당 상한(예: 1MB)을 적용해 보류 항목을 확인한다.</li>"
                "<li>로그인이 필요한 첨부는 전송이 실패하고 작업 내역에 원인이 남는 과정을 확인한다.</li></ul>"
            ),
        },
    ]


def fetch_detail(key) -> dict:
    spec = _dataset(key)
    return {
        "resources": [_resource(key, r) for r in spec["resources"]],
        "sections": _sections(spec),
    }


def _attachment_spec(key, item) -> dict:
    for res in _dataset(key)["resources"]:
        if _resource_id(key, res) == item["id"]:
            return res
    raise KeyError("합성 첨부 명세를 찾을 수 없습니다.")


def probe(key, item) -> dict:
    """HEAD 요청 대신 명세로 서버 응답을 재현한다."""
    result = dict(item)
    if result.get("method") != "link":
        return result
    res = _attachment_spec(key, item)
    result["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if res["probe"] == "exact":
        size = len(attachment_bytes(key, item["id"]))
        result.update(size_status="exact", size_bytes=size, display_size=f"{size:,} B",
                      size_source="Content-Length", access="파일 응답 확인")
    elif res["probe"] == "login":
        result.update(access="로그인·권한 또는 파일 응답 확인 필요")
        if result["size_status"] == "exact":
            result.update(size_status="unknown", size_bytes=None, display_size=None, size_source=None)
    return result


class SyntheticAccessError(ValueError):
    """로그인이 필요한 첨부를 재현한다."""


# --------------------------------------------------------------- 파일 생성
def _rng(*parts) -> random.Random:
    seed = int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")
    return random.Random(seed)


def _png(width, height, rows) -> bytes:
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _image_sample(spec, split, index):
    """이미지와 라벨이 같은 기하 정보를 공유하도록 표본 단위로 결정한다."""
    rng = _rng(spec["key"], split, "sample", index)
    size = 96
    cls = rng.randrange(len(spec["classes"]))
    w = rng.randint(24, 52)
    h = rng.randint(20, 46)
    x = rng.randint(2, size - w - 2)
    y = rng.randint(2, size - h - 2)
    return {
        "file_name": f"{split}_{index:05d}.png",
        "width": size,
        "height": size,
        "class": spec["classes"][cls],
        "bbox": [x, y, w, h],
        "captured_at": (_EPOCH + timedelta(minutes=17 * index)).isoformat(),
        "attributes": {
            "length_mm": round(rng.uniform(28, 96), 1),
            "water_temp_c": round(rng.uniform(9, 21), 1),
            "camera": f"CAM-{rng.randint(1, 8):02d}",
        },
    }


def _draw(spec, sample) -> bytes:
    rng = _rng(spec["key"], sample["file_name"], "pixels")
    (br, bg, bb), (fr, fg, fb) = spec["palette"]
    size = sample["width"]
    x, y, w, h = sample["bbox"]
    cx, cy, rx, ry = x + w / 2, y + h / 2, w / 2, h / 2
    noise = rng.randbytes(size * size)
    rows = []
    for j in range(size):
        row = bytearray()
        dy = ((j - cy) / ry) ** 2
        shade = j * 40 // size
        for i in range(size):
            n = noise[j * size + i] & 0x1F
            if ((i - cx) / rx) ** 2 + dy <= 1.0:
                row += bytes(((fr + n) & 255, (fg + n) & 255, (fb + n // 2) & 255))
            else:
                row += bytes(((br + shade + n) & 255, (bg + shade + n) & 255, (bb + n) & 255))
        rows.append(bytes(row))
    return _png(size, size, rows)


def _series_meta(spec, split, index):
    """라벨에 필요한 값을 신호 생성 전에 먼저 뽑아 라벨만 빠르게 만들 수 있게 한다."""
    rng = _rng(spec["key"], split, "series", index)
    cls = rng.randrange(len(spec["classes"]))
    n, hz = 1024, 512
    start = rng.randint(200, 700) if cls else None
    base = rng.uniform(20, 60)
    label = {
        "file_name": f"{split}_{index:05d}.csv",
        "sampling_hz": hz,
        "class": spec["classes"][cls],
        "anomaly_interval_sec": None if start is None else [round(start / hz, 4), round(n / hz, 4)],
        "asset_id": f"EQ-{rng.randint(100, 999)}",
    }
    return rng, n, hz, start, base, label


def _series(spec, split, index):
    rng, n, hz, start, base, label = _series_meta(spec, split, index)
    lines = io.StringIO()
    writer = csv.writer(lines)
    writer.writerow(["t_sec", "ch1", "ch2", "ch3"])
    for k in range(n):
        t = k / hz
        fault = 0.0 if start is None or k < start else 0.8 * math.sin(2 * math.pi * base * 3.3 * t)
        values = [
            math.sin(2 * math.pi * base * t) + fault + rng.gauss(0, 0.15),
            0.5 * math.sin(2 * math.pi * base * 2 * t + 1) + rng.gauss(0, 0.1),
            rng.gauss(0, 0.05) + (0.3 * fault),
        ]
        writer.writerow([f"{t:.5f}", *(f"{v:.4f}" for v in values)])
    return lines.getvalue().encode("utf-8"), label


_TEXT = {
    "요금 문의": ["이번 달 요금이 평소보다 많이 나왔어요.", "청구서 항목을 확인해 보겠습니다."],
    "배송 지연": ["주문한 상품이 아직 도착하지 않았어요.", "배송 조회 결과를 안내해 드리겠습니다."],
    "환불 요청": ["상품을 반품하고 환불받고 싶어요.", "환불 접수와 처리 기간을 안내해 드리겠습니다."],
    "계정 보안": ["로그인 알림이 와서 걱정돼요.", "비밀번호 변경과 기기 확인 방법을 안내해 드리겠습니다."],
}
_FILLER = ["확인 부탁드립니다.", "잠시만 기다려 주세요.", "다른 문의도 있으신가요?", "감사합니다."]


def _dialog(spec, split, index):
    rng = _rng(spec["key"], split, "dialog", index)
    intent = spec["classes"][rng.randrange(len(spec["classes"]))]
    turns = []
    for t in range(rng.randint(4, 9)):
        speaker = "고객" if t % 2 == 0 else "상담사"
        text = _TEXT[intent][0 if speaker == "고객" else 1] if t < 2 else rng.choice(_FILLER)
        turns.append({"turn": t + 1, "speaker": speaker, "text": text})
    record = {"dialog_id": f"{split}_{index:05d}", "turns": turns}
    label = {
        "dialog_id": record["dialog_id"],
        "intent": intent,
        "sentiment": rng.choice(["긍정", "중립", "부정"]),
        "resolved": rng.random() > 0.2,
    }
    return record, label


def _audio_meta(spec, split, index):
    rng = _rng(spec["key"], split, "audio", index)
    cls = rng.randrange(len(spec["classes"]))
    seconds = rng.uniform(0.8, 1.6)
    label = {
        "file_name": f"{split}_{index:05d}.wav",
        "command": spec["classes"][cls],
        "transcript": f"{spec['classes'][cls]} 해 줘",
        "duration_sec": round(seconds, 3),
        "speaker": f"SPK-{rng.randint(1, 40):03d}",
    }
    return rng, cls, seconds, label


def _audio(spec, split, index):
    rng, cls, seconds, label = _audio_meta(spec, split, index)
    rate = 16000
    f0 = 180 + 60 * cls
    frames = bytearray()
    for k in range(int(rate * seconds)):
        t = k / rate
        env = min(1.0, t * 8) * min(1.0, (seconds - t) * 8)
        value = env * (0.55 * math.sin(2 * math.pi * f0 * t) + 0.25 * math.sin(2 * math.pi * f0 * 2.01 * t))
        value += rng.gauss(0, 0.02)
        frames += struct.pack("<h", int(max(-1, min(1, value)) * 32000))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buffer.getvalue(), label


def _split(path) -> str:
    return "train" if "/1.Training/" in f"/{path}" else "valid"


def _source_kind(spec) -> str:
    return {"image": "image", "timeseries": "timeseries", "text": "text", "audio": "audio"}[spec["modality"]]


def _members(spec, split, kind):
    """(이름, 바이트, 압축 여부) 표본을 끝없이 만든다."""
    index = 0
    while True:
        if kind == "label":
            if spec["modality"] == "image":
                yield f"labels/{split}_{index:05d}.json", _json(_image_sample(spec, split, index)), True
            elif spec["modality"] == "timeseries":
                yield f"labels/{split}_{index:05d}.json", _json(_series_meta(spec, split, index)[5]), True
            elif spec["modality"] == "text":
                yield f"labels/{split}_{index:05d}.json", _json(_dialog(spec, split, index)[1]), True
            else:
                yield f"labels/{split}_{index:05d}.json", _json(_audio_meta(spec, split, index)[3]), True
        elif kind == "image":
            sample = _image_sample(spec, split, index)
            yield f"images/{sample['file_name']}", _draw(spec, sample), False
        elif kind == "timeseries":
            yield f"signals/{split}_{index:05d}.csv", _series(spec, split, index)[0], True
        elif kind == "text":
            record, _ = _dialog(spec, split, index)
            yield f"dialogs/{split}_{index:05d}.json", _json(record), True
        elif kind == "audio":
            yield f"audio/{split}_{index:05d}.wav", _audio(spec, split, index)[0], False
        index += 1


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=1).encode("utf-8")


def _entry(name) -> zipfile.ZipInfo:
    """고정 시각을 기록해 같은 파일 번호는 언제 만들어도 같은 바이트가 되게 한다."""
    info = zipfile.ZipInfo(name, date_time=_EPOCH.timetuple()[:6])
    info.external_attr = 0o644 << 16
    return info


def _readme(spec, path, count) -> bytes:
    text = (
        f"# {spec['name']}\n\n{NOTICE}입니다.\n\n"
        f"- 파일: {path}\n- 표본 수: {count}\n- 클래스: {', '.join(spec['classes'])}\n"
        "- 생성기: aihubeasytool.synthetic (결정적 시드)\n"
        "- 실제 관측값·개인정보를 포함하지 않으며 학습 결과를 실제 성능 근거로 사용할 수 없습니다.\n"
    )
    return text.encode("utf-8")


def write_dataset_file(key, file_id, destination: Path, update=None, rate=None) -> int:
    """파일 번호에 해당하는 ZIP을 목표 크기 근처까지 생성한다. 저장한 바이트 수를 반환한다."""
    spec = _dataset(key)
    entry = next((f for f in spec["files"] if f[1] == str(file_id)), None)
    if entry is None:
        raise KeyError("합성 데이터에 없는 파일 번호입니다.")
    path, _, kind, target = entry
    split = _split(path)
    if kind != "label":
        kind = _source_kind(spec)
    destination.parent.mkdir(parents=True, exist_ok=True)
    rate = _rate() if rate is None else rate
    started = time.monotonic()
    count = directory = 0
    with destination.open("xb") as raw, zipfile.ZipFile(raw, "w") as archive:
        for name, data, compress in _members(spec, split, kind):
            archive.writestr(_entry(name), data, zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED)
            count += 1
            # 닫을 때 기록되는 중앙 디렉터리(항목당 46바이트 + 이름)를 포함해 크기를 맞춘다.
            directory += 46 + len(name.encode("utf-8"))
            written = raw.tell() + directory
            if update:
                update(written)
            if rate:
                # 화면에서 진행 단계와 속도를 확인할 수 있도록 전송 속도를 흉내 낸다.
                delay = written / rate - (time.monotonic() - started)
                if delay > 0:
                    time.sleep(delay)
            if written >= target * 0.97:
                break
        archive.writestr(_entry("README_합성데이터.md"), _readme(spec, path, count), zipfile.ZIP_DEFLATED)
    return destination.stat().st_size


def _rate() -> float:
    try:
        return max(0.0, float(os.environ.get("AIHUB_SYNTHETIC_RATE", 6_000_000)))
    except ValueError:
        return 6_000_000.0


def transfer(key, items, staging: Path, update) -> None:
    """공식 셸 전송을 대신해 작업 폴더에 원래 상대경로로 파일을 만든다."""
    done = 0
    for item in items:
        dest = staging / item["path"]
        size = write_dataset_file(key, item["id"], dest, lambda n: update("전송", done + n))
        done += size
    update("산출물 확인", done)


# --------------------------------------------------------------- 첨부 생성
def _pdf(title: str, lines: list[str], target: int) -> bytes:
    """외부 라이브러리 없이 읽을 수 있는 다중 페이지 PDF를 만든다(본문은 ASCII)."""
    pages, objects = [], []
    body = list(lines)
    filler = 0
    while True:
        content_lines = [title, ""] + body[:40]
        body = body[40:]
        stream = "BT /F1 10 Tf 50 780 Td 14 TL " + " ".join(
            "(" + line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '"
            for line in content_lines
        ) + " ET"
        pages.append(stream.encode("latin-1", "replace"))
        size = sum(len(p) for p in pages) + 600 * len(pages)
        if not body:
            if size >= target:
                break
            filler += 1
            body = [f"Appendix {filler}.{k:02d}  field_{k:02d}: synthetic value range and unit description"
                    for k in range(40)]
    n = len(pages)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, stream in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>".encode()
        )
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _model_zip(spec, res) -> bytes:
    rng = _rng(spec["key"], res["file"], "weights")
    target = res["bytes"]
    config = {
        "name": res["file"].rsplit(".", 1)[0],
        "task": {"image": "object-detection", "timeseries": "anomaly-detection",
                 "text": "intent-classification", "audio": "keyword-spotting"}[spec["modality"]],
        "classes": spec["classes"],
        "framework": "synthetic-demo",
        "note": NOTICE,
    }
    weights = struct.pack(f"<{target // 4}f", *(rng.gauss(0, 0.05) for _ in range(target // 4)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(_entry("config.json"), _json(config), zipfile.ZIP_DEFLATED)
        archive.writestr(_entry("weights.bin"), weights, zipfile.ZIP_STORED)
        archive.writestr(_entry("README_합성데이터.md"), _readme(spec, res["file"], 1), zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


@lru_cache(maxsize=32)
def attachment_bytes(key, resource_id) -> bytes:
    spec = _dataset(key)
    res = next((r for r in spec["resources"] if _resource_id(key, r) == resource_id), None)
    if res is None or "file" not in res:
        raise KeyError("합성 첨부 명세를 찾을 수 없습니다.")
    if res["format"] == "model":
        return _model_zip(spec, res)
    lines = [
        f"Synthetic dataset {spec['key']} - {res['file']}",
        "This document is generated for demonstration only.",
        "It contains no real observation or personal data.",
        "",
        f"Classes: {len(spec['classes'])}",
        f"Files: {len(spec['files'])}",
    ] + [f"  {p.encode('ascii', 'replace').decode()}  ~{s:,} bytes  id {i}" for p, i, _, s in spec["files"]]
    return _pdf(f"Synthetic manual {spec['key']}", lines, res["bytes"])


def write_attachment(key, item, directory: Path, limit, update) -> Path:
    """첨부 전송을 재현한다. 상한·접근 거절 규칙은 실제 전송과 같다."""
    if item.get("method") != "link":
        raise ValueError("합성 데이터에서는 클릭형 첨부를 받을 수 없습니다.")
    res = _attachment_spec(key, item)
    if res["probe"] == "login":
        raise SyntheticAccessError(
            "파일 응답을 받지 못했습니다 (HTTP 403). 합성 데이터의 로그인 필요 첨부를 재현한 항목입니다."
        )
    data = attachment_bytes(key, item["id"])
    if limit is not None and len(data) > limit:
        raise ValueError("첨부 응답 크기가 파일당 상한을 초과했습니다.")
    path = directory / res["file"]
    rate = _rate()
    started = time.monotonic()
    with path.open("xb") as handle:
        for offset in range(0, len(data), 256 * 1024):
            handle.write(data[offset:offset + 256 * 1024])
            written = handle.tell()
            update(written)
            if rate:
                delay = written / rate - (time.monotonic() - started)
                if delay > 0:
                    time.sleep(delay)
    return path

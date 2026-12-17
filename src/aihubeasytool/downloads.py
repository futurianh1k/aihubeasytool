import os
import re
import shutil
from decimal import Decimal
from pathlib import Path


def size_limit(value):
    if value in (None, ""):
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(B|[KMGT]I?B)?", str(value).strip().upper())
    if not m:
        raise ValueError("상한을 1GB, 500MB 또는 바이트 정수로 입력하세요.")
    unit = m[2] or "B"
    exponent = 0 if unit == "B" else "KMGT".index(unit[0]) + 1
    size = Decimal(m[1]) * (1024 if "I" in unit else 1000) ** exponent
    if not 0 < size <= 2**63 - 1 or size != int(size):
        raise ValueError("유효한 양의 정수 바이트 상한을 입력하세요.")
    return int(size)


def disk_free(path):
    while not path.exists():
        path = path.parent
    return shutil.disk_usage(path).free


def preview(service, key, selection):
    files = selection.get("files", [])
    resources = selection.get("resources", [])
    full = selection.get("all", False)
    if sum(map(bool, (files, resources, full))) != 1:
        raise ValueError("파일 번호, 전체 또는 첨부 자료 중 하나를 선택하세요.")
    limit = size_limit(selection.get("max_file_size"))
    if limit is not None and not resources:
        raise ValueError("파일당 상한은 첨부자료 선택에 적용됩니다.")
    group = "resources" if resources else "files"
    snapshot = service.listing(
        key, group, check_size=bool(resources and limit is not None), probe_ids=set(resources)
    )
    indexed = {item["id"]: item for item in snapshot["items"]}
    ids = list(indexed) if full else list(dict.fromkeys(resources or files))
    if any(i not in indexed for i in ids):
        raise ValueError("이 데이터셋에 없는 파일 또는 자료 ID가 포함되어 있습니다.")
    items, held = [], []
    confirmed = estimated = unknown = unknown_transfer = 0
    for i in ids:
        item = indexed[i]
        status, size = item["size_status"], item["size_bytes"]
        unmeasured = size is None or status == "unknown"
        if unmeasured and item.get("method") != "video":
            unknown += 1
        reason = None
        if item.get("method") == "video":
            reason = "교육 영상은 상세 페이지의 재생 링크를 사용하세요."
        elif getattr(service, "synthetic", False) and item.get("method") == "button":
            reason = "합성 데이터는 브라우저 클릭형 첨부 전송을 재현하지 않습니다."
        elif limit is not None:
            if status != "exact" or size is None:
                reason = "정확한 파일 크기 미확인"
            elif size > limit:
                reason = "파일당 상한 초과"
            elif item.get("method") == "button":
                reason = "브라우저 전송의 파일당 상한을 확인할 수 없습니다."
        if reason:
            held.append({"id": i, "title": item.get("title", i), "reason": reason})
            continue
        items.append(item)
        if unmeasured:
            unknown_transfer += 1
        elif status == "exact":
            confirmed += size
        else:
            estimated += size
    output = service.output / key
    free = disk_free(output)
    required = (confirmed + estimated) * (1 if resources else 2)
    reason = "" if items else "전송 가능한 선택 항목이 없습니다."
    if required > free:
        reason = "저장 장치의 여유 공간이 부족합니다."
    return dict(
        items=items,
        held=held,
        confirmed_bytes=confirmed,
        estimated_bytes=estimated,
        unknown_count=unknown,
        unknown_transfer_count=unknown_transfer,
        free_bytes=free,
        required_bytes=required,
        output=str(output),
        can_start=not reason,
        reason=reason,
        warning=snapshot.get("warning"),
        max_file_size=limit,
    )


def secure_path(base, relative):
    relative = Path(relative)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ValueError("안전하지 않은 결과 경로입니다.")
    dest = base / relative
    if any(p.is_symlink() for p in (dest, *dest.parents) if p == base or base in p.parents):
        raise ValueError("저장 경로에 심볼릭 링크가 있습니다.")
    return dest


def _exclusive_copy(src, dst):
    try:
        with src.open("rb") as reader, dst.open("xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
    except FileExistsError:
        raise
    except BaseException:
        dst.unlink(missing_ok=True)
        raise


def publish(staging, target, paths):
    # 같은 파일시스템의 하드 링크는 기존 파일을 원자적으로 보호한다.
    for rel in paths:
        src = secure_path(staging, rel)
        if not src.is_file():
            raise RuntimeError(f"결과 파일을 찾을 수 없습니다. {rel}")
        dst = secure_path(target, rel)
        if dst.exists():
            raise FileExistsError(f"기존 파일을 보존했습니다. {rel}")
    created = []
    try:
        for rel in paths:
            dst = secure_path(target, rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(staging / rel, dst)
            except FileExistsError:
                raise
            except OSError:
                # FAT·exFAT, 네트워크 드라이브 등 하드 링크가 없는 저장소는 새 파일로만 복사한다.
                _exclusive_copy(staging / rel, dst)
            created.append(dst)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return [str(p) for p in created]

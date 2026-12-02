"""Public AI Hub detail pages and streaming attachment metadata."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup, Comment

ORIGIN = "https://aihub.or.kr"
TIMEOUT = (5, 20)
MAX_HTML = 12 * 1024 * 1024
SIZE_PATTERN = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)*)\s*(bytes?|[KMGT]i?B|B)\b", re.I)
YOUTUBE = {
    "youtu.be",
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}


def detail_url(key: str | int) -> str:
    if not re.fullmatch(r"[0-9]+", str(key)):
        raise ValueError("데이터셋 번호가 올바르지 않습니다.")
    return f"{ORIGIN}/aihubdata/data/view.do?" + urlencode(
        {"aihubDataSe": "data", "dataSetSn": str(key)}
    )


def _trusted(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (
            parts.scheme == "https"
            and parts.port in (None, 443)
            and not parts.username
            and not parts.password
            and (host == "aihub.or.kr" or host.endswith(".aihub.or.kr"))
            and not re.search(r"[\\\x00-\x20\x7f]", url)
        )
    except ValueError:
        return False


def _request(method, url, session=None, *, referer=None, headers=None):
    """Check every redirect before making another request with the session."""
    request_headers = {"Accept-Encoding": "identity", **(headers or {})}
    if referer and _trusted(referer):
        request_headers["Referer"] = referer
    sender = session if session is not None else requests
    for _ in range(6):
        if not _trusted(url):
            raise ValueError("AI Hub 공식 HTTPS 주소를 확인할 수 없습니다.")
        try:
            response = sender.request(
                method,
                url,
                headers=request_headers,
                stream=True,
                timeout=TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise ValueError("AI Hub에 연결할 수 없습니다. 네트워크 상태를 확인하세요.") from exc
        if not response.is_redirect:
            return response
        try:
            url = urljoin(url, response.headers["Location"])
        finally:
            response.close()
    raise ValueError("AI Hub 연결 경로를 확인할 수 없습니다.")


def _video_url(raw, base):
    if not raw:
        return None
    try:
        url = urlsplit(urljoin(base, raw))
        if url.scheme not in ("http", "https") or url.hostname not in YOUTUBE:
            return None
        parts = url.path.strip("/").split("/")
        if url.hostname == "youtu.be":
            video_id = parts[0]
        elif parts[0] == "watch":
            video_id = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in {"embed", "shorts", "live"}:
            video_id = parts[1]
        else:
            return None
    except ValueError:
        return None
    if re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
        return f"https://www.youtube.com/watch?v={video_id}"
    return None


def _kind(label):
    text = re.sub(r"\s+", "", label).lower()
    manual = any(word in text for word in ("설명", "사용법", "매뉴얼", "가이드"))
    if "저작도구" in text:
        return "tool_manual" if manual else "tool"
    if "모델" in text:
        return "model_manual" if manual else "model"
    return "document"


def _display_size(element, title):
    for value in [element.get(k, "") for k in ("data-file-size", "data-size", "data-filesize")] + [
        title
    ]:
        match = SIZE_PATTERN.search(value)
        if match:
            number, unit = match.groups()
            prefix = unit[0].upper()
            exponent = {"K": 1, "M": 2, "G": 3, "T": 4}.get(prefix, 0)
            base = 1024 if "i" in unit.lower() else 1000
            return match[0], int(Decimal(number.replace(",", "")) * base**exponent)
    return None, None


def _ephemeral_url(url):
    keys = {name.lower() for name in parse_qs(urlsplit(url).query, keep_blank_values=True)}
    return (
        any(
            k.startswith(("x-amz-", "x-goog-"))
            or k
            in {
                "token",
                "sig",
                "signature",
                "access_token",
                "dwldtkn",
                "expires",
                "policy",
                "key-pair-id",
                "jsessionid",
            }
            for k in keys
        )
        or ";jsessionid=" in url.lower()
    )


def read_control(element, page_url, section_title):
    raw = element.get("src") or element.get("href") or ""
    title = (
        " ".join(element.stripped_strings) or element.get("aria-label") or element.get("title", "")
    )
    video = _video_url(raw, page_url)
    if video:
        method, kind, url = "video", "video", video
        title = title or "교육활용 동영상"
    elif title and (
        "다운로드" in title
        or "/file/down.do?" in raw
        or element.has_attr("download")
        or "fnDwldTool(" in (element.get("onclick", "") + raw)
    ):
        kind = _kind(title)
        if kind == "document" and ("저작도구" in section_title or "모델" in section_title):
            kind = _kind(section_title + title)
        if raw.strip() and not raw.startswith("#") and _trusted(urljoin(page_url, raw)):
            url = urljoin(page_url, raw)
            method = "link"
            if _ephemeral_url(url):
                method, url = "button", None
        elif element.has_attr("onclick") or "fnDwldTool(" in raw:
            method, url = "button", None
        else:
            return None
    else:
        return None
    # File serial numbers/onclick handlers distinguish same-titled attachments.
    target = url or element.get("onclick") or (raw if raw.lower().startswith("javascript:") else "")
    identity = hashlib.sha256(f"{kind}\n{title}\n{target}".encode()).hexdigest()[:12]
    display, estimated = _display_size(element, title)
    return {
        "id": f"{kind}-{identity}",
        "title": title,
        "kind": kind,
        "method": method,
        "url": url,
        "source_url": page_url,
        "section_title": section_title,
        "size_status": "estimate" if display else "unknown",
        "size_bytes": estimated,
        "display_size": display,
        "size_source": "페이지 표시" if display else None,
        "access": {"video": "영상 링크", "button": "사이트 확인 필요", "link": "직접 링크"}[method],
        "checked_at": None,
    }


_ALLOWED = set(
    "p div span h3 h4 h5 h6 br ul ol li figure figcaption img table caption thead "
    "tbody tfoot tr th td strong em b i sub sup pre code blockquote dl dt dd".split()
)


def _safe_html(body, page_url):
    """Rebuild presentational markup, allowing only passive AI Hub images."""
    safe = BeautifulSoup(str(body), "html.parser")
    for el in safe.find_all(
        [
            "script",
            "style",
            "template",
            "iframe",
            "svg",
            "math",
            "form",
            "object",
            "embed",
            "noscript",
            "button",
            "input",
            "link",
            "meta",
        ]
    ):
        if el.parent is not None:
            el.decompose()
    for comment in safe.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for el in list(safe.find_all(True)):
        if el.parent is None:
            continue
        if el.name == "a" and (el.has_attr("onclick") or "다운로드" in el.get_text(strip=True)):
            el.decompose()
        elif el.name not in _ALLOWED:
            el.unwrap()
        elif el.name == "img":
            src = urljoin(page_url, el.get("src", ""))
            if (
                _trusted(src)
                and not _ephemeral_url(src)
                and re.search(r"\.(png|jpe?g|gif|webp|avif)$", urlsplit(src).path, re.I)
            ):
                el.attrs = {
                    "src": src,
                    "alt": el.get("alt", ""),
                    "loading": "lazy",
                    "referrerpolicy": "no-referrer",
                }
            else:
                el.decompose()
        else:
            keep = {}
            if el.name in ("th", "td"):
                for attr in ("colspan", "rowspan"):
                    value = el.get(attr, "")
                    if re.fullmatch(r"[1-9]\d{0,2}", value):
                        keep[attr] = value
            el.attrs = keep
    if safe.get_text(strip=True) or safe.find("img"):
        return safe.decode_contents()
    return ""


def parse_detail(html, key):
    page_url = detail_url(key)
    soup = BeautifulSoup(html, "html.parser")
    source_key = soup.select_one('input[name="dataSetSn"][value]')
    if source_key and str(source_key["value"]) != str(key):
        raise ValueError("다른 데이터셋의 상세 페이지가 반환되었습니다.")
    panels = soup.select("ul.dataContent > li, li[data-accordion-key]")
    if not panels:
        raise ValueError("데이터셋 상세 페이지의 본문을 찾지 못했습니다.")
    resources, sections = {}, []
    for panel in panels:
        heading = panel.find(["h3", "h4"], recursive=False)
        if not heading:
            continue
        title = " ".join(heading.stripped_strings)
        for body in panel.find_all("div", recursive=False):
            for element in body.select("a, button, iframe"):
                resource = read_control(element, page_url, title)
                if resource:
                    resources.setdefault(resource["id"], resource)
            html = _safe_html(body, page_url)
            if html:
                sections.append({"title": title, "html": html})
    if not resources and not sections:
        raise ValueError("데이터셋의 공개 정보를 판독할 수 없습니다.")
    return {"resources": list(resources.values()), "sections": sections}


def fetch_detail(key):
    with _request("GET", detail_url(key)) as response:
        if response.status_code != 200:
            raise ValueError(f"상세 페이지 조회에 실패했습니다 (HTTP {response.status_code}).")
        data = bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_HTML:
                raise ValueError("상세 페이지 HTML 크기가 판독 한도를 넘었습니다.")
    return parse_detail(data.decode("utf-8-sig", "replace"), key)


def _is_file(response):
    mime = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if mime in {
        "text/html",
        "application/xhtml+xml",
        "application/json",
        "application/xml",
        "text/xml",
    } or mime.endswith(("+json", "+xml")):
        return False
    disposition = response.headers.get("Content-Disposition", "").split(";")[0].strip().lower()
    return (
        disposition == "attachment"
        or mime.startswith(("image/", "audio/", "video/"))
        or mime
        in {
            "application/octet-stream",
            "application/zip",
            "application/x-zip-compressed",
            "application/pdf",
            "application/gzip",
            "application/x-gzip",
            "application/x-tar",
            "application/x-7z-compressed",
            "application/download",
            "application/x-download",
        }
    )


class AttachmentAccessError(ValueError):
    """The official link returned an access page instead of the file."""


def open_attachment(url, session=None, referer=None):
    """Return an unconsumed, full file response. The caller must close it."""
    response = _request("GET", url, session, referer=referer)
    if response.status_code == 200 and _is_file(response):
        return response
    status = response.status_code
    response.close()
    raise AttachmentAccessError(
        f"파일 응답을 받지 못했습니다 (HTTP {status}). 공식 페이지에서 로그인 및 권한을 확인하세요."
    )


def _exact_size(response):
    if (
        not _is_file(response)
        or response.headers.get("Content-Encoding", "identity").lower() != "identity"
    ):
        return None
    length = response.headers.get("Content-Length", "")
    if response.status_code == 206:
        match = re.fullmatch(
            r"bytes 0-0/([1-9]\d*)", response.headers.get("Content-Range", ""), re.I
        )
        if match and length in ("", "1"):
            return int(match.group(1))
    elif (
        response.status_code == 200
        and not response.headers.get("Transfer-Encoding")
        and re.fullmatch(r"\d+", length)
        and not response.headers.get("Content-Range")
    ):
        return int(length)
    return None


def probe(resource, session=None):
    """Read headers only. Never infer file size from an HTML/login response."""
    result = dict(resource)
    if result["method"] != "link" or not result.get("url"):
        return result
    result["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if result["size_status"] == "exact":
        result.update(size_status="unknown", size_bytes=None, size_source=None, display_size=None)
    for method, headers in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        try:
            with _request(
                method, result["url"], session, referer=result.get("source_url"), headers=headers
            ) as response:
                size = _exact_size(response)
                if size is not None:
                    result.update(
                        size_status="exact",
                        size_bytes=size,
                        display_size=f"{size:,} B",
                        size_source="Content-Range"
                        if response.status_code == 206
                        else "Content-Length",
                        access="파일 응답 확인",
                    )
                    return result
                if response.status_code in (401, 403) or not _is_file(response):
                    result["access"] = "로그인·권한 또는 파일 응답 확인 필요"
        except ValueError as exc:
            result["access"] = str(exc)
            break
    return result

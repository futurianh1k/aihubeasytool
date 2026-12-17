"""사용자가 연 브라우저 세션을 이용하는 첨부자료 처리."""

import json
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import requests


def hub_host(host):
    return host == "aihub.or.kr" or host.endswith(".aihub.or.kr")


def _launch_hint(error):
    message = str(error).lower()
    if "executable doesn't exist" in message:
        return "브라우저 실행 파일을 찾을 수 없습니다. 가상환경에서 playwright install chromium을 실행하세요."
    if any(
        marker in message
        for marker in (
            "missing x server",
            "without having a xserver",
            "cannot open display",
            "failed to connect to wayland",
        )
    ):
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            return "설정된 그래픽 화면에 연결할 수 없습니다. 데스크톱 터미널에서 실행하거나 로컬 X 서버와 SSH X11 전달 연결을 확인하세요."
        return (
            "브라우저 창을 표시할 화면이 없습니다 (DISPLAY 미설정). "
            "로컬 PC에서 X 서버를 실행한 뒤 ssh -X 사용자@서버로 새로 접속하세요. "
            '새 SSH 터미널에서 echo "$DISPLAY"에 값이 표시되면 다시 실행하세요.'
        )
    return "Chrome 실행에 실패했습니다. 같은 터미널에서 Chrome 또는 Playwright Chromium의 실행 상태를 확인하세요."


@contextmanager
def session(directory):
    """서버가 설정한 AI Hub 도메인 범위를 유지한다."""
    with requests.Session() as http:
        path = directory / "browser-session.json"
        if path.is_file():
            state = json.loads(path.read_text(encoding="utf-8"))
            for cookie in state.get("cookies", []):
                host = cookie["domain"].lstrip(".").lower()
                expires = cookie.get("expires", -1)
                if expires > 0 and expires <= time.time():
                    continue
                if hub_host(host):
                    http.cookies.set(
                        cookie["name"],
                        cookie["value"],
                        domain=cookie["domain"],
                        path=cookie.get("path", "/"),
                        secure=cookie.get("secure", True),
                    )
        yield http


@contextmanager
def browser_context(directory, *, load_session):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        raise RuntimeError(
            "프로젝트 폴더에서 python -m pip install -e '.[browser]'를 실행하세요."
        ) from None
    with sync_playwright() as pw:
        executable = shutil.which("google-chrome") or shutil.which("chromium")
        try:
            browser = pw.chromium.launch(headless=False, executable_path=executable)
        except Error as exc:
            raise RuntimeError(_launch_hint(exc)) from None
        try:
            state = directory / "browser-session.json"
            options = {"storage_state": str(state)} if load_session and state.is_file() else {}
            context = browser.new_context(accept_downloads=True, **options)
            yield context
        except Error:
            raise RuntimeError(
                "브라우저 작업을 완료하지 못했습니다. 공식 페이지와 그래픽 세션을 확인하세요."
            ) from None
        finally:
            browser.close()


def login(directory):
    with browser_context(directory, load_session=True) as context:
        page = context.new_page()
        page.goto("https://aihub.or.kr", wait_until="domcontentloaded")
        input("열린 AI Hub 브라우저에서 로그인한 뒤 이 터미널에서 Enter를 누르세요. ")
        if not any(
            tab.url.startswith(("https://aihub.or.kr/", "https://www.aihub.or.kr/"))
            and tab.get_by_text("로그아웃", exact=True).count()
            for tab in context.pages
        ):
            raise RuntimeError(
                "AI Hub 로그인 상태를 확인하지 못했습니다. 로그인한 화면에서 다시 시도하세요."
            )
        state = context.storage_state()
        state["cookies"] = [
            c for c in state["cookies"] if hub_host(c["domain"].lstrip(".").lower())
        ]
        state["origins"] = [
            o for o in state["origins"] if hub_host(urlsplit(o["origin"]).hostname or "")
        ]
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
            json.dump(state, f)
        os.replace(f.name, directory / "browser-session.json")


def _result_picker(context):
    # 이 로컬 문서에서 사용자가 선택한 파일만 Chromium이 경로 조회를 허용한다.
    helper = context.new_page()
    helper.set_content("""<!doctype html><html lang="ko"><meta charset="utf-8">
        <title>AI Hub 첨부파일 저장</title><main style="font:18px/1.7 sans-serif;max-width:40em;margin:4em auto">
        <h1>첨부파일 저장</h1><p>AI Hub 공식 창에서 다운로드를 진행하세요.
        일반 브라우저 다운로드는 자동으로 작업 폴더에 저장됩니다.</p>
        <p>전용 전송기(INNORIX)가 별도 폴더에 저장했다면, 다운로드가 완료된 후 그 파일을 선택하세요.
        선택한 파일을 이 장비의 작업 폴더로 복사합니다.</p>
        <label>전송 완료 파일 <input id="picker" type="file"></label>
        <p>작업을 취소하려면 이 창을 닫으세요.</p></main></html>""")
    return helper


def _picked_file(context, helper):
    cdp = context.new_cdp_session(helper)
    try:
        obj = cdp.send(
            "Runtime.evaluate", {"expression": "document.querySelector('#picker').files[0]"}
        )
        path = cdp.send("DOM.getFileInfo", {"objectId": obj["result"]["objectId"]})["path"]
        file = Path(path)
        if not file.is_file():
            raise ValueError("선택한 파일을 읽을 수 없습니다.")
        return file
    finally:
        cdp.detach()


def download_button(directory, key, item, staging):
    from bs4 import BeautifulSoup

    from .site import detail_url, read_control

    if not (directory / "browser-session.json").is_file():
        raise RuntimeError("브라우저 로그인이 필요합니다. 같은 장비에서 aihub login을 실행하세요.")
    with browser_context(directory, load_session=True) as context:
        downloads = []

        def watch(page):
            page.on("download", lambda download: downloads.append(download))

        context.on("page", watch)
        page = context.new_page()
        page.goto(detail_url(key), wait_until="domcontentloaded", timeout=45000)
        target = None
        for candidate in page.locator("a,button").filter(has_text=item["title"]).all():
            control = BeautifulSoup(candidate.evaluate("el => el.outerHTML"), "html.parser").find()
            parsed = read_control(control, detail_url(key), item.get("section_title", ""))
            if parsed and parsed["id"] == item["id"]:
                target = candidate
                break
        # 접힌 섹션의 제목 버튼을 먼저 열어 실제 다운로드 버튼을 노출한다.
        if target is None:
            raise RuntimeError("공식 페이지의 첨부 버튼이 변경됐습니다. 상세 정보를 갱신하세요.")
        if not target.is_visible():
            section = target.locator("xpath=ancestor::li[@data-accordion-key][1]")
            if section.count():
                section.locator("h3 button, h3 a, h3, button").first.click(timeout=5000)
        helper = _result_picker(context)
        page.bring_to_front()
        target.click(timeout=10000)
        while not downloads and not helper.is_closed():
            if helper.locator("#picker").evaluate("el => el.files.length"):
                source = _picked_file(context, helper)
                path = staging / source.name
                shutil.copyfile(source, path)
                return path
            if not any(tab != helper for tab in context.pages):
                helper.bring_to_front()
            helper.wait_for_timeout(500)
        if not downloads:
            raise RuntimeError("첨부파일 저장 창이 닫혀 전송을 중단했습니다.")
        download = downloads[0]
        name = Path(download.suggested_filename).name
        if name in ("", ".", ".."):
            raise ValueError("첨부 파일명이 유효하지 않습니다.")
        path = staging / name
        download.save_as(path)
        if download.failure() or not path.is_file():
            raise RuntimeError("브라우저 첨부 전송이 중단됐습니다.")
        return path

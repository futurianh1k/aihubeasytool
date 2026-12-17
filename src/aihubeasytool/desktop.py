"""Windows 단일 실행 파일(AIHubExplorer.exe)의 진입점.

- 인수 없이 실행(더블클릭): 합성 데이터 모드 웹 탐색기를 열고 브라우저를 띄운다.
- ``--real``: 실제 AI Hub 모드로 실행한다(목록·상세 조회는 인터넷 연결 필요).
- ``--port 9000``, ``--output D:\\data``, ``--no-browser``: 웹 실행 옵션.
- 그 밖의 인수: ``aihub`` CLI와 같은 명령 (예: ``AIHubExplorer.exe search 가리비``).
- ``--worker``: 백그라운드 다운로드 작업 실행기(내부용).
"""

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import osutil

CLI_COMMANDS = {
    "search", "sync", "index", "info", "files", "resources", "download", "jobs", "retry", "login", "web",
}


def _utf8_console():
    # Windows 기본 콘솔 코드페이지(cp949)에서도 한글·기호 출력이 깨지거나 실패하지 않게 한다.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def available_port(preferred=8765):
    for port in (preferred, *range(preferred + 1, preferred + 20), 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return probe.getsockname()[1]
    raise RuntimeError("사용 가능한 로컬 포트를 찾지 못했습니다.")


def default_output():
    return Path.home() / "AIHub-Downloads"


def run_web(*, synthetic=True, port=8765, output=None, open_browser=True):
    import uvicorn

    from .service import Service
    from .web.app import create_app

    service = Service(output=output or default_output(), synthetic=synthetic)
    port = available_port(port)
    url = f"http://127.0.0.1:{port}/"
    mode = "합성 데이터 (AI Hub 계정·API 키 불필요)" if service.synthetic else "실제 AI Hub"
    print("AI Hub 탐색기")
    print(f"  모드      {mode}")
    print(f"  주소      {url}")
    print(f"  저장 위치 {service.output}")
    print(f"  상태 폴더 {service.store.directory}")
    print("이 창을 닫거나 Ctrl+C를 누르면 종료됩니다.", flush=True)
    server = uvicorn.Server(
        uvicorn.Config(create_app(service), host="127.0.0.1", port=port, log_level="warning")
    )

    def launch():
        for _ in range(200):
            if server.started:
                webbrowser.open(url)
                return
            time.sleep(0.05)

    if open_browser:
        threading.Thread(target=launch, daemon=True).start()
    server.run()
    return 0


def _web_args(argv):
    parser = argparse.ArgumentParser(prog="AIHubExplorer", description=__doc__.splitlines()[0])
    parser.add_argument("--real", action="store_true", help="실제 AI Hub 모드")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--no-browser", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _utf8_console()
    if argv[:1] == ["--worker"]:
        from .worker import main as worker

        worker(argv[1:])
        return 0
    if any(arg in CLI_COMMANDS for arg in argv):
        real = "--real" in argv
        argv = [arg for arg in argv if arg != "--real"]
        if not real and "--synthetic" not in argv:
            # 실행 파일은 기본으로 합성 데이터 모드를 사용한다. 실제 모드는 --real.
            os.environ["AIHUB_SYNTHETIC"] = "1"
        from .cli import main as cli

        return cli(argv)
    args = _web_args(argv)
    try:
        return run_web(
            synthetic=not args.real,
            port=args.port,
            output=args.output,
            open_browser=not args.no_browser,
        )
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # 더블클릭 실행에서 창이 바로 닫히지 않도록 원인을 보여 준다.
        print(f"오류  {exc}", file=sys.stderr)
        if osutil.frozen() and sys.stdin and sys.stdin.isatty():
            input("Enter 키를 누르면 종료합니다.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

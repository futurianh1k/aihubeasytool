import argparse
import json
import sys
from pathlib import Path

from . import indexing, jobs
from .adapters import browser
from .downloads import preview
from .service import Service


def parser():
    cli = argparse.ArgumentParser(prog="aihub", description="AI Hub 데이터셋 검색·선택 다운로드")
    cli.add_argument(
        "--synthetic",
        action="store_true",
        help="AI Hub 계정·API 키 없이 시연용 합성 데이터로 실행 (환경변수 AIHUB_SYNTHETIC=1과 같음)",
    )
    sub = cli.add_subparsers(dest="command", required=True)

    def command(name, help_text, key=False):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--json", action="store_true", help="JSON으로 출력")
        if key:
            p.add_argument("key", metavar="DATASET")
        return p

    p = command("search", "로컬 데이터셋 검색")
    p.add_argument("query", nargs="?", default="")
    p.add_argument(
        "--kind", choices=["tool", "tool_manual", "model", "model_manual", "video", "document"]
    )
    p.add_argument("--page", type=int, default=1)
    command("sync", "공식 데이터셋 목록 갱신")
    p = command("index", "공개 부속 자료를 순차적으로 색인")
    p.add_argument("--limit", type=int)
    p.add_argument("--refresh", action="store_true")
    command("info", "데이터셋 정보와 공식 페이지", True)
    for name, title in (("files", "학습 파일과 용량"), ("resources", "부속 자료·영상·설명")):
        p = command(name, title, True)
        p.add_argument("--refresh", action="store_true")
        if name == "resources":
            p.add_argument("--check-size", action="store_true")
    p = command("download", "미리보기 또는 선택 다운로드", True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--files", metavar="ID,ID")
    group.add_argument("--all", action="store_true")
    group.add_argument("--resource", "--resources", metavar="ID,ID")
    p.add_argument("--max-file-size", metavar="1GB")
    p.add_argument("--output", type=Path)
    p.add_argument("--dry-run", action="store_true")
    command("jobs", "최근 다운로드 작업")
    command("retry", "실패한 작업 재시도").add_argument("job_id")
    command("login", "브라우저에서 AI Hub 직접 로그인")
    p = command("web", "로컬 웹 탐색기 시작")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--output", type=Path)
    return cli


def human(result):
    if "items" in result:
        for item in result["items"]:
            fields = [
                item.get("key") or item.get("id"),
                item.get("name") or item.get("path") or item.get("title") or item.get("stage"),
                item.get("display_size"),
                item.get("access"),
                item.get("url"),
                item.get("error"),
                item.get("output"),
            ]
            print("  ".join(str(v) for v in fields if v is not None and v != ""))
        if "total" in result:
            print(f"총 {result['total']}건 · {result['page']}/{result['pages']} 페이지")
        if "held" in result:
            print(
                f"확인 {result['confirmed_bytes']:,} B · 추정 {result['estimated_bytes']:,} B · 미확인 {result['unknown_count']}개"
            )
            additional = " + 미확인분" if result["unknown_transfer_count"] else ""
            print(
                f"작업 공간 {result['required_bytes']:,} B{additional} · 여유 공간 {result['free_bytes']:,} B · 저장 위치 {result['output']}"
            )
            for item in result["held"]:
                print(f"보류  {item['id']}  {item['reason']}")
            if result["reason"]:
                print(result["reason"])
        if result.get("warning"):
            print(result["warning"], file=sys.stderr)
        return
    for key in (
        "name",
        "key",
        "url",
        "count",
        "synced_at",
        "processed",
        "failed",
        "id",
        "stage",
        "error",
        "output",
        "partial_dir",
    ):
        if result.get(key) is not None:
            print(f"{key}  {result[key]}")
    for path in result.get("results", []):
        print(path)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        service = Service(output=getattr(args, "output", None), synthetic=args.synthetic or None)
        cmd = args.command
        if service.synthetic and not args.json and cmd != "web":
            print("[합성 데이터 모드] 실제 AI Hub 데이터가 아닌 시연용 생성 자료입니다.", file=sys.stderr)
        if cmd == "web":
            import uvicorn

            from .web.app import create_app

            uvicorn.run(create_app(service), host="127.0.0.1", port=args.port)
            return 0
        if cmd == "login":
            if service.synthetic:
                raise ValueError("합성 데이터 모드에는 AI Hub 로그인이 필요하지 않습니다.")
            browser.login(service.store.directory)
            print("AI Hub 브라우저 세션을 저장했습니다.")
            return 0
        if cmd == "search":
            result = service.store.search(args.query, args.page, args.kind)
        elif cmd == "sync":
            result = service.sync()
        elif cmd == "index":
            if args.limit is not None and args.limit < 1:
                raise ValueError("색인 개수는 1 이상이어야 합니다.")
            result = indexing.start(service, args.limit, args.refresh)
        elif cmd == "info":
            result = service.info(args.key)
        elif cmd in ("files", "resources"):
            result = service.listing(
                args.key, cmd, args.refresh, getattr(args, "check_size", False)
            )
        elif cmd == "jobs":
            result = {"items": jobs.history(service)}
        elif cmd == "retry":
            result = jobs.retry(service, args.job_id, interactive=True)
        else:

            def ids(raw):
                return [v.strip() for v in raw.split(",")] if raw else []

            selection = dict(
                files=ids(args.files),
                resources=ids(args.resource),
                all=args.all,
                max_file_size=args.max_file_size,
            )
            result = (
                preview(service, args.key, selection)
                if args.dry_run
                else jobs.submit(service, args.key, selection, interactive=True)
            )
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            human(result)
        return int(
            result.get("status") in ("failed", "interrupted")
            or result.get("can_start") is False
            or bool(result.get("failed"))
        )
    except (ValueError, KeyError, RuntimeError, OSError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"오류  {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

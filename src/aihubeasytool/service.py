import os
from pathlib import Path

import requests

from . import catalog, synthetic
from .adapters import browser, site
from .storage import Store


def synthetic_requested():
    return os.environ.get("AIHUB_SYNTHETIC", "").strip().lower() in ("1", "true", "yes", "on")


class Service:
    """synthetic=None이면 상태 폴더에 기록된 출처를 따른다(작업 실행기·재시도 경로)."""

    def __init__(self, directory=None, output=None, synthetic=None):
        if synthetic is None and directory is None and synthetic_requested():
            synthetic = True
        source = {True: "synthetic", False: "aihub", None: None}[synthetic]
        self.store = Store(directory, source)
        self.synthetic = self.store.synthetic
        self.output = Path(output or Path.cwd() / "aihub-downloads").expanduser().resolve()

    def status(self):
        return {
            "mode": self.store.source,
            "synthetic": self.synthetic,
            "notice": synthetic.NOTICE if self.synthetic else None,
            "state_dir": str(self.store.directory),
            "output": str(self.output),
        }

    def info(self, key):
        item = self.store.info(key)
        if self.synthetic:
            return {**item, "url": None, "synthetic": True, "notice": synthetic.NOTICE}
        return {**item, "url": site.detail_url(key)}

    def sync(self):
        rows = synthetic.catalog_rows() if self.synthetic else catalog.list_remote()
        self.store.sync(rows)
        return {"count": len(rows), "synced_at": self.store.search(limit=1)["synced_at"]}

    def _remote(self, key, group):
        if self.synthetic:
            if group == "files":
                return synthetic.list_files(key), None
            detail = synthetic.fetch_detail(key)
            return detail["resources"], detail["sections"]
        if group == "files":
            return catalog.list_remote(key), None
        detail = site.fetch_detail(key)
        return detail["resources"], detail["sections"]

    def listing(self, key, group, refresh=False, check_size=False, probe_ids=None):
        snapshot = self.store.snapshot(key, group)
        if refresh or not snapshot["checked_at"]:
            try:
                items, sections = self._remote(key, group)
                self.store.save_snapshot(key, group, items, sections)
                snapshot = self.store.snapshot(key, group)
            except (ValueError, RuntimeError, OSError, requests.RequestException) as exc:
                if group == "resources":
                    self.store.resource_error(key, str(exc))
                if not snapshot["checked_at"]:
                    source = "합성 데이터" if self.synthetic else "AI Hub"
                    raise RuntimeError(f"{source} 조회 실패 · {exc}") from None
                snapshot["warning"] = f"갱신 실패 · 마지막 성공 자료를 표시합니다. {exc}"
        if group == "resources" and check_size:
            targets = [
                (i, item)
                for i, item in enumerate(snapshot["items"])
                if item["method"] == "link" and (probe_ids is None or item["id"] in probe_ids)
            ]
            if self.synthetic:
                for i, item in targets:
                    updated = synthetic.probe(key, item)
                    self.store.update_probe(key, item, updated)
                    snapshot["items"][i] = updated
            else:
                with browser.session(self.store.directory) as http:
                    for i, item in targets:
                        updated = site.probe(item, session=http)
                        self.store.update_probe(key, item, updated)
                        snapshot["items"][i] = updated
        return snapshot

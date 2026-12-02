from pathlib import Path

import requests

from . import catalog
from .adapters import browser, site
from .storage import Store


class Service:
    def __init__(self, directory=None, output=None):
        self.store = Store(directory)
        self.output = Path(output or Path.cwd() / "aihub-downloads").expanduser().resolve()

    def info(self, key):
        return {**self.store.info(key), "url": site.detail_url(key)}

    def sync(self):
        rows = catalog.list_remote()
        self.store.sync(rows)
        return {"count": len(rows), "synced_at": self.store.search(limit=1)["synced_at"]}

    def listing(self, key, group, refresh=False, check_size=False, probe_ids=None):
        snapshot = self.store.snapshot(key, group)
        if refresh or not snapshot["checked_at"]:
            try:
                if group == "files":
                    self.store.save_snapshot(key, group, catalog.list_remote(key))
                else:
                    detail = site.fetch_detail(key)
                    self.store.save_snapshot(key, group, detail["resources"], detail["sections"])
                snapshot = self.store.snapshot(key, group)
            except (ValueError, RuntimeError, OSError, requests.RequestException) as exc:
                if group == "resources":
                    self.store.resource_error(key, str(exc))
                if not snapshot["checked_at"]:
                    raise RuntimeError(f"AI Hub 조회 실패 · {exc}") from None
                snapshot["warning"] = f"갱신 실패 · 마지막 성공 자료를 표시합니다. {exc}"
        if group == "resources" and check_size:
            with browser.session(self.store.directory) as http:
                for i, item in enumerate(snapshot["items"]):
                    if item["method"] == "link" and (probe_ids is None or item["id"] in probe_ids):
                        updated = site.probe(item, session=http)
                        self.store.update_probe(key, item, updated)
                        snapshot["items"][i] = updated
        return snapshot

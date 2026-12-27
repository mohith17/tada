"""Read-only transport and local archive for INDstocks market data."""

import csv
import io
import json
import time
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://api.indstocks.com/market/"


class FetchError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Never forward Authorization to a redirect target.


class Client:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirect)
        self.next_request = 0

    def get(self, path, params):
        url = BASE + path + "?" + urlencode(params)
        req = Request(url, headers={"Authorization": self.token})
        for attempt in range(3):
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + 0.25
            delay = 2**attempt
            try:
                with self.opener.open(req, timeout=30) as response:
                    return response.read()
            except HTTPError as exc:
                exc.close()
                if exc.code in (401, 403):
                    raise FetchError("Access denied. Check token expiry and permissions.") from None
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise FetchError(f"HTTP {exc.code} from {path}") from None
                retry = exc.headers.get("Retry-After", "")
                if retry:
                    if not retry.isdigit() or int(retry) > 60:
                        raise FetchError("Rate limited. Retry later.") from None
                    delay = max(delay, int(retry))
            except (OSError, HTTPException):
                if attempt == 2:
                    raise FetchError(f"Network failure fetching {path}") from None
            time.sleep(delay)


def utc_now():
    return datetime.now(timezone.utc)


class Archive:
    def __init__(self, client, root=Path("data/raw")):
        self.client = client
        self.folder = root / utc_now().strftime("%Y%m%dT%H%M%S.%fZ")
        self.folder.mkdir(mode=0o700, parents=True)
        self.files = []
        self.issues = []
        self.update("running")

    def update(self, status):
        manifest = dict(status=status, files=self.files, issues=self.issues)
        tmp = self.folder / "manifest.tmp"
        tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
        tmp.replace(self.folder / "manifest.json")

    def fetch(self, path, **params):
        raw = self.client.get(path, params)
        received = utc_now().isoformat()
        try:
            text = raw.decode("utf-8-sig")
            if path == "instruments":
                header = next(csv.reader(io.StringIO(text)), [])
                if header[:3] != ["EXCH", "SEGMENT", "SECURITY_ID"]:
                    raise FetchError("Expected instruments CSV. Check access and schema.")
                if len(text.splitlines()) < 2:
                    raise FetchError("Empty instruments master")
                data = text
                ext = "csv"
            else:
                body = json.loads(text)
                if not isinstance(body, dict):
                    raise FetchError(f"Unexpected response from {path}")
                ok = (body.get("success") is True if path.startswith("historical/")
                      else body.get("status") == "success")
                if not ok or body.get("data") is None:
                    raise FetchError(f"Unsuccessful {path} response. Check token and parameters.")
                if body.get("errors"):
                    self.issues.append(f"{path} reported partial errors")
                data = body["data"]
                ext = "json"
        except (ValueError, csv.Error):
            raise FetchError(f"Invalid response from {path}") from None

        name = f"{len(self.files)+1:03d}-{path.replace('/', '-')}.{ext}"
        with (self.folder / name).open("xb") as out:
            out.write(raw)
        self.files.append(dict(file=name, endpoint=path, query=params, received_utc=received))
        self.update("running")
        return data

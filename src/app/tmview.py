"""TMview client: the same request the TMview web app makes, sent via a proxy.

Found in the browser Network tab while searching "nike":
  POST https://www.tmdn.org/tmview/api/search/results?translate=true
  Accept: application/json
  Content-Type: application/json; charset=utf-8
  body: {"page":"1","pageSize":"30","criteria":"C","basicSearch":"nike",
         "fields":["ST13","markImageURI","tmName",...]}
  -> {"tradeMarks":[...], "page":1, "totalPages":533, "totalResults":15989}
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import config

SEARCH_PATH = "/api/search/results?translate=true"
FIELDS = ["ST13", "tmName", "tmOffice", "applicationNumber", "applicationDate",
          "tradeMarkStatus", "niceClass", "applicantName"]
SOURCE_URL = "https://www.tmdn.org/tmdsview-cdc/trademark/data/{st13}"


class UpstreamError(RuntimeError):
    """TMview did not give us JSON (WAF rejection, outage, bad proxy...)."""


# ---- politeness: at most one upstream call every MIN_INTERVAL_S per container ----
_last_call = 0.0
_gate = threading.Lock()


def _polite_wait():
    global _last_call
    with _gate:
        gap = config.MIN_INTERVAL_S - (time.monotonic() - _last_call)
        if gap > 0:
            time.sleep(gap)
        _last_call = time.monotonic()


def _headers():
    return {
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": config.USER_AGENT,
        "Origin": "https://www.tmdn.org",
        "Referer": config.TMVIEW_BASE + "/",
    }


def prime_session(opener):
    """Load the TMview app page once so the session gets the cookies a browser
    would have (traefik_persistence, TS*) before calling the JSON API."""
    _polite_wait()
    req = urllib.request.Request(config.TMVIEW_BASE + "/",
                                 headers={"User-Agent": config.USER_AGENT, "Accept": "text/html"})
    with opener.open(req, timeout=config.TIMEOUT_S) as r:
        r.read()


def search(opener, query, page):
    body = json.dumps({
        "page": str(page),
        "pageSize": str(config.PAGE_SIZE),
        "criteria": "C",
        "basicSearch": query,
        "fields": FIELDS,
    }).encode()
    req = urllib.request.Request(config.TMVIEW_BASE + SEARCH_PATH, data=body,
                                 headers=_headers(), method="POST")
    _polite_wait()
    try:
        with opener.open(req, timeout=config.TIMEOUT_S) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise UpstreamError(f"TMview HTTP {e.code}") from e

    if "json" not in ctype:
        # The F5 WAF answers 200 text/html "Request Rejected ... support ID is: <n>"
        m = re.search(rb"support ID is: <?(\d+)", raw)
        raise UpstreamError("TMview returned HTML instead of JSON"
                            + (f" (WAF support ID {m.group(1).decode()})" if m else ""))
    return json.loads(raw)


def _date(value):
    return value[:10] if value else None  # "2002-01-10T12:00:00.000Z" -> "2002-01-10"


def map_result(tm):
    st13 = tm.get("ST13")
    applicants = tm.get("applicantName") or []
    return {
        "name": tm.get("tmName"),
        "office": tm.get("tmOffice"),
        "status": tm.get("tradeMarkStatus"),
        "application_number": tm.get("applicationNumber"),
        "nice_classes": sorted(tm.get("niceClass") or []),
        "applicant": "; ".join(applicants) if applicants else None,
        "application_date": _date(tm.get("applicationDate")),
        "st13": st13,
        "source_url": SOURCE_URL.format(st13=st13) if st13 else None,
    }

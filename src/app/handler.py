"""AWS Lambda entry point (API Gateway HTTP API, payload v2).

GET /search?q=<term>&page=<n>
GET /health
"""
import json
import logging
from datetime import datetime, timezone

from . import config, tmview
from .proxy import NoProxyConfigured, ProxyPool, build_opener, egress_ip, redact

log = logging.getLogger()
log.setLevel(logging.INFO)

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        urls = config.PROXY_URLS
        if not urls and config.PROXY_SECRET_ARN:
            import boto3  # bundled in the Lambda runtime
            secret = boto3.client("secretsmanager").get_secret_value(
                SecretId=config.PROXY_SECRET_ARN)["SecretString"]
            urls = [p.strip() for p in secret.split(",") if p.strip()]
        _pool = ProxyPool(urls)
    return _pool


def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def _with_proxy(work):
    """Run `work(opener)` through a proxy; on failure retry once on the NEXT proxy."""
    pool = _get_pool()
    last_err = None
    for attempt in range(1, config.MAX_ATTEMPTS + 1):
        proxy_url = pool.next()
        try:
            return work(build_opener(proxy_url))
        except Exception as e:  # noqa: BLE001 - log and rotate
            last_err = e
            log.warning("attempt %d via %s failed: %s", attempt, redact(proxy_url), e)
    raise last_err


def health(_params):
    ip = _with_proxy(egress_ip)
    return _resp(200, {"status": "ok", "egress_ip": ip})


def search(params):
    q = (params.get("q") or "").strip()
    if not q:
        return _resp(400, {"error": "query parameter 'q' is required"})
    if len(q) > config.MAX_QUERY_LEN:
        return _resp(400, {"error": f"'q' must be at most {config.MAX_QUERY_LEN} characters"})
    try:
        page = int(params.get("page") or 1)
    except ValueError:
        return _resp(400, {"error": "'page' must be an integer"})
    if not 1 <= page <= config.MAX_PAGE:
        return _resp(400, {"error": f"'page' must be between 1 and {config.MAX_PAGE}"})

    def work(opener):
        # Same opener (same proxy, same cookies) for the IP check and the search,
        # so egress_ip really is the IP the TMview request left from.
        ip = egress_ip(opener)
        tmview.prime_session(opener)
        data = tmview.search(opener, q, page)
        return ip, data

    ip, data = _with_proxy(work)
    results = [tmview.map_result(t) for t in data.get("tradeMarks") or []]
    return _resp(200, {
        "query": q,
        "page": page,
        "total_results": data.get("totalResults", 0),
        "count": len(results),
        "results": results,
        "egress_ip": ip,
        "fetched_live_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


ROUTES = {"/search": search, "/health": health}


def lambda_handler(event, _context):
    path = event.get("rawPath") or event.get("path") or "/"
    method = (event.get("requestContext", {}).get("http", {}).get("method")
              or event.get("httpMethod") or "GET")
    route = ROUTES.get(path.rstrip("/") or "/")
    if route is None:
        return _resp(404, {"error": "not found", "endpoints": list(ROUTES)})
    if method != "GET":
        return _resp(405, {"error": "only GET is supported"})
    try:
        return route(event.get("queryStringParameters") or {})
    except NoProxyConfigured as e:
        return _resp(503, {"error": str(e)})
    except Exception as e:  # noqa: BLE001
        log.exception("upstream failure")
        return _resp(502, {"error": "upstream fetch failed", "detail": str(e)})

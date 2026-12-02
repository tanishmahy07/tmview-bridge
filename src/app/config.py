"""All runtime settings come from environment variables (no secrets in code)."""
import os


def _float(name, default):
    return float(os.environ.get(name, default))


def _int(name, default):
    return int(os.environ.get(name, default))


# Comma-separated proxy URLs, e.g.
#   http://user:pass@1.2.3.4:8080,http://user:pass@5.6.7.8:8080
# or a single rotating gateway, e.g. http://user-rotate:pass@p.webshare.io:80
PROXY_URLS = [p.strip() for p in os.environ.get("PROXY_URLS", "").split(",") if p.strip()]
# In AWS, the list lives in Secrets Manager instead of a plain env var.
PROXY_SECRET_ARN = os.environ.get("PROXY_SECRET_ARN", "")

TMVIEW_BASE = os.environ.get("TMVIEW_BASE", "https://www.tmdn.org/tmview")
IP_ECHO_URL = os.environ.get("IP_ECHO_URL", "https://api.ipify.org?format=json")

PAGE_SIZE = _int("PAGE_SIZE", 30)            # same as the TMview UI
MAX_PAGE = _int("MAX_PAGE", 50)              # don't let callers walk deep pages
MAX_QUERY_LEN = _int("MAX_QUERY_LEN", 100)

MIN_INTERVAL_S = _float("MIN_INTERVAL_S", 1.5)  # min gap between upstream calls per container
TIMEOUT_S = _float("TIMEOUT_S", 15)
MAX_ATTEMPTS = _int("MAX_ATTEMPTS", 2)       # 1 try + 1 retry on a different proxy

USER_AGENT = os.environ.get(
    "USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
)

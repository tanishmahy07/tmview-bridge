"""Proxy pool with rotation.

Every upstream call asks the pool for a proxy. We rotate round-robin from a
random starting point (so cold Lambda containers don't all hit proxy #0), and
a retry always moves to a *different* proxy. With a single rotating-gateway URL
the provider rotates the exit IP for us; the code path is the same.
"""
import http.cookiejar
import itertools
import json
import random
import threading
import urllib.request

from . import config


class NoProxyConfigured(RuntimeError):
    pass


class ProxyPool:
    def __init__(self, urls):
        if not urls:
            raise NoProxyConfigured("PROXY_URLS is empty - refusing to call TMview directly")
        self._urls = list(urls)
        start = random.randrange(len(self._urls))
        self._cycle = itertools.cycle(self._urls[start:] + self._urls[:start])
        self._lock = threading.Lock()

    def next(self):
        with self._lock:
            return next(self._cycle)

    def __len__(self):
        return len(self._urls)


def build_opener(proxy_url):
    """urllib opener that sends BOTH http and https through `proxy_url`
    (https is tunnelled with CONNECT) and keeps cookies for this session only."""
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}),
        urllib.request.HTTPCookieProcessor(jar),
    )


def egress_ip(opener):
    """Ask an IP-echo service which IP we exit from, via the same opener/proxy."""
    req = urllib.request.Request(config.IP_ECHO_URL, headers={"User-Agent": config.USER_AGENT})
    with opener.open(req, timeout=config.TIMEOUT_S) as r:
        return json.loads(r.read())["ip"]


def redact(proxy_url):
    """host:port only - never log credentials."""
    return proxy_url.rsplit("@", 1)[-1]

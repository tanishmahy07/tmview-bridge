"""Vercel entry point: a tiny WSGI app that turns each request into the same
event our Lambda handler takes, so the core code in src/app is identical on
AWS Lambda and Vercel."""
import os
import sys
from urllib.parse import parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from app.handler import lambda_handler  # noqa: E402

STATUS = {200: "200 OK", 400: "400 Bad Request", 404: "404 Not Found",
          405: "405 Method Not Allowed", 502: "502 Bad Gateway", 503: "503 Service Unavailable"}


def app(environ, start_response):
    qs = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
    event = {"rawPath": environ.get("PATH_INFO", "/"), "queryStringParameters": qs,
             "requestContext": {"http": {"method": environ.get("REQUEST_METHOD", "GET")}}}
    out = lambda_handler(event, None)
    body = out["body"].encode()
    headers = list(out["headers"].items()) + [("Content-Length", str(len(body)))]
    start_response(STATUS.get(out["statusCode"], f"{out['statusCode']} Error"), headers)
    return [body]

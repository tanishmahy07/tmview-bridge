"""Run the Lambda handler locally: python local_server.py  ->  http://localhost:8000/health"""
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

# Load .env (KEY=VALUE lines) if present - it is git-ignored.
if os.path.exists(".env"):
    for line in open(".env", encoding="utf-8"):
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k, v)

sys.path.insert(0, "src")
from app.handler import lambda_handler  # noqa: E402  (after env is loaded)


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        event = {"rawPath": u.path, "queryStringParameters": qs,
                 "requestContext": {"http": {"method": "GET"}}}
        out = lambda_handler(event, None)
        body = out["body"].encode()
        self.send_response(out["statusCode"])
        for k, v in out["headers"].items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("listening on http://localhost:8000")
    HTTPServer(("127.0.0.1", 8000), H).serve_forever()

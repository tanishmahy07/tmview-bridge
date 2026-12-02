# TMview Live Data Bridge

Two GET endpoints that serve live TMview trademark search results, fetched through a rotating proxy.

```
GET /search?q=nike&page=1
GET /health
```

## Layout
```
src/app/config.py    all settings from env vars
src/app/proxy.py     proxy pool (round-robin rotation), opener, egress-IP check
src/app/tmview.py    the TMview request + mapping to our JSON shape, polite delay
src/app/handler.py   Lambda entry point, routing, validation, retry-on-next-proxy
api/index.py         Vercel entry point: tiny WSGI app around the same handler
vercel.json          Vercel function settings
docs/                example live response
local_server.py      run the handler locally on :8000
template.yaml        AWS SAM: Lambda + HTTP API (throttled), secret from Secrets Manager
tests/               offline unit tests (no network)
```

## Run locally
```powershell
copy .env.example .env   # then put real proxy URLs in .env
python -m unittest
python local_server.py   # http://localhost:8000/health
```

## Deploy (Vercel - what the live URL runs on)
Live at https://tmview-bridge.vercel.app. `api/index.py` is a small WSGI app around the same `lambda_handler`.
```powershell
npx vercel login
npx vercel env add PROXY_URLS production    # paste the list; stored encrypted by Vercel
npx vercel --prod
```
`.vercelignore` keeps `.env` and other local files out of the upload.

## Deploy (AWS SAM - alternative)
```powershell
aws secretsmanager create-secret --name tmview/proxy-urls --secret-string "http://USER:PASS@HOST:PORT,..."
sam build
sam deploy --guided      # pass the secret's ARN as ProxySecretArn
```

No secrets are in the repo: locally they live in a git-ignored `.env`; in AWS the proxy list is in
Secrets Manager and only this function's role may read it. Proxy credentials are never logged
(`redact()` keeps host:port only).

## Being gentle with TMview
- At most one upstream call every `MIN_INTERVAL_S` (1.5 s) per Lambda container.
- API Gateway throttles to 2 req/s, burst 5.
- `page` is capped (`MAX_PAGE`), page size is fixed at 30 (the UI's own value).
- One retry only, and it always moves to a different proxy.
- No caching of results: every call is live, as the brief requires.

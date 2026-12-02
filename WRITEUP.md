# TMview Live Data Bridge — write-up

**Live URLs:** https://tmview-bridge.vercel.app/search?q=nike&page=1 · https://tmview-bridge.vercel.app/health
**Code:** https://github.com/tanishmahy07/tmview-bridge

## a. How I found the data endpoint
I opened `https://www.tmdn.org/tmview/`, searched `nike`, and watched the Network tab (Fetch/XHR).
The page HTML is only the SPA shell. After load it calls `api/general/globals`, `api/general/literals`
and `api/internal/search/version`, then the results come from one JSON call:

```
POST https://www.tmdn.org/tmview/api/search/results?translate=true
Accept: application/json
Content-Type: application/json; charset=utf-8
Body: {"page":"1","pageSize":"30","criteria":"C","basicSearch":"nike",
       "fields":["ST13","markImageURI","tmName","tmOffice","applicationNumber",
                 "applicationDate","tradeMarkStatus","niceClass","applicantName"]}
→ {"tradeMarks":[...30 items...],"page":1,"totalPages":533,"totalResults":15989}
```
Page 2 sends the same body with `"page":"2"`, so pagination is just that field. The other calls
(`filter/offices`, `filter/applicantNames`, ...) only feed the sidebar filters, so I don't call them.
Cookies the browser holds: `traefik_persistence`, `sticky-cookie` (load-balancer stickiness),
`session_id`, and several `TS0…` cookies (F5 BIG-IP web-firewall). There is no login and no token.
`/api/users/details` returns 401 for anonymous users, which is expected and not needed.

Field mapping: `tmName→name`, `tmOffice→office`, `tradeMarkStatus→status`,
`applicationNumber→application_number`, `niceClass→nice_classes`, `applicantName[]→applicant`
(joined with "; "), `applicationDate→application_date` (date part), `ST13→st13`,
`source_url = https://www.tmdn.org/tmdsview-cdc/trademark/data/<ST13>`.

## b. What broke first
Replaying that POST from a script (direct, no proxy) returned **HTTP 200 with `text/html`**, not JSON:
the F5 firewall page *"Request Rejected … Your support ID is …"*. Loading `/tmview/` first to pick up
the `traefik_persistence` and `TS01…` cookies did not change that on its own.
The code now treats any non-JSON answer as an upstream error (502 with the WAF support ID) and never
returns fake data.
What works now: through a proxy, **load `/tmview/` first (same cookie jar), then POST with the
headers a browser sends** (Accept, Content-Type, browser User-Agent, `Origin: https://www.tmdn.org`,
`Referer: https://www.tmdn.org/tmview/`). The first such call returned 200 JSON: 15,989 results and
30 rows. I didn't test each factor on its own (IP, headers, or loading the homepage first) to see
which one the firewall actually needs. That would have meant more requests to TMview, and the brief
asks for only a few.

## c. Proxy
Webshare free plan: 10 datacenter IPs with USER:PASS auth. Why: free, no card needed, and a fixed
list lets me control rotation in code and know which IP each request used.
Rotation: `PROXY_URLS` is a list. Each request takes the next proxy round-robin, starting from a random
index per instance, and a failed attempt retries once on the *next* proxy. The IP check, the session
priming and the TMview POST all use **one opener**, so `egress_ip` is the IP the TMview call left from.

**Evidence** (local run, 2 Dec): three `/health` calls → `38.154.185.97`, `191.96.254.138`, `198.46.161.42`.
Without the proxy my IP is a different one. Direct POST → F5 "Request Rejected" HTML.
Via proxy `/search?q=nike` → 200 JSON, `egress_ip: 45.38.107.97`.

**Deployed (Vercel):** `/health` twice → `198.46.161.42`, then `64.137.10.153`. `/search?q=nike` → 200 in 3.9 s, 15,989 results, `egress_ip: 104.164.49.38`. These are proxy IPs, not Vercel's.

## d. Deployment and secrets
Live on **Vercel serverless functions** (Python, stdlib only). I don't currently have a working AWS
account, so I deployed with Vercel, which is also serverless. The core code is a Lambda handler
(`src/app/handler.py`). `api/index.py` is a small WSGI app that only turns a Vercel request into a
Lambda event, and `template.yaml` (SAM + Secrets Manager) is included so the same code can go to
Lambda + API Gateway unchanged.
Secrets: the proxy list is a Vercel encrypted environment variable (`PROXY_URLS`). Locally it's in a
git-ignored `.env`, and `.vercelignore` keeps that file out of the upload. Logs show host:port only,
never credentials. The code waits at least 1.5 s between calls to TMview (per instance), caps `page`,
and retries once at most. Not done: there's no API-level rate limit on Vercel's free plan, which the
SAM version has through API Gateway throttling.

## e. Limitations / with more time
- I don't know exactly which signal the firewall checks, and it could change without notice.
  When it rejects a request, the API returns a 502 with the support ID and never returns stale or made-up data.
- These are datacenter proxies, not residential ones. If TMview starts blocking them, residential proxies would be the next step.
- The polite delay is per serverless instance, not global. A shared limiter (DynamoDB or Redis) would be needed for a hard cap.
- Each `/search` makes 3 outbound requests (IP echo, priming GET, POST). With more time I'd reuse a warm session per proxy.
- Only basic name search (`criteria=C`). No office, class or status filters yet.
- `MAX_PAGE=50` is my own cap, not TMview's.

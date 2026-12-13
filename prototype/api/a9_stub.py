"""PROTOTYPE throwaway (#28). A-9 stub on top of app.py: personal tokens, silent rotation, theft detection, device flow.
Run: cd prototype/api && A9_ROTATE_S=60 A9_GRACE_S=600 .venv/bin/uvicorn a9_stub:app --port 8799
No IdP: the /device page approves with one click. State in memory. Every request goes to a9_log.jsonl (git-ignored)."""
import json, os, secrets, time
from urllib.parse import parse_qs
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from app import app as bsl, HERE

app = FastAPI()  # own routes first; everything else goes to the BSL app (and its A-3 auth) via the mount at the end

ROTATE_S, GRACE_S = int(os.environ.get("A9_ROTATE_S", 60)), int(os.environ.get("A9_GRACE_S", 600))
LOG = HERE / "a9_log.jsonl"
TOKENS = {}   # token -> {id, user, born, successor, replaced_at, revoked}
CODES = {}    # device_code -> {user_code, born, token, approved}
tid = lambda t: t.split("_")[1] if t and t.count("_") >= 2 else None

def log(**kw):
    kw["t"] = time.strftime("%H:%M:%S")
    LOG.open("a").write(json.dumps(kw) + "\n")

def issue(user):
    t = f"bdsp_{secrets.token_hex(3)}_{secrets.token_urlsafe(32)}"
    TOKENS[t] = {"id": tid(t), "user": user, "born": time.time(), "successor": None, "replaced_at": None, "revoked": False}
    return t

@app.middleware("http")
async def a9(request: Request, call_next):
    if request.url.path not in ("/schema", "/data"):
        return await call_next(request)
    tok, fn = request.headers.get("x-a9-token"), request.headers.get("x-fn", "?")
    rec, now = TOKENS.get(tok), time.time()
    if not rec or rec["revoked"]:
        log(fn=fn, path=request.url.path, token=tid(tok), action="reject")
        return JSONResponse(status_code=401, content={"a9": "invalid_token"})
    new, action = None, "ok"
    if rec["successor"]:  # already rotated
        if now - rec["replaced_at"] > GRACE_S:  # RFC 9700 reuse detection: revoke the whole family
            t = tok
            while t:
                TOKENS[t]["revoked"] = True; t = TOKENS[t]["successor"]
            log(fn=fn, path=request.url.path, token=rec["id"], action="THEFT_revoke_family", late_s=round(now - rec["replaced_at"]))
            return JSONResponse(status_code=401, content={"a9": "token_reuse"})
        new, action = rec["successor"], "grace_same_successor"
    elif now - rec["born"] > ROTATE_S:
        new = issue(rec["user"]); rec["successor"], rec["replaced_at"] = new, now; action = "rotate"
    resp = await call_next(request)
    if new: resp.headers["X-A9-New-Token"] = new
    log(fn=fn, path=request.url.path, token=rec["id"], action=action, new=tid(new), status=resp.status_code)
    return resp

@app.post("/v1/device")
async def device_start(request: Request):
    dc, uc = secrets.token_urlsafe(16), secrets.token_hex(2).upper() + "-" + secrets.token_hex(2).upper()
    CODES[dc] = {"user_code": uc, "born": time.time(), "token": None, "approved": False}
    base = str(request.base_url).rstrip("/").replace("http://", "https://")
    log(fn="device_start", user_code=uc)
    return {"device_code": dc, "user_code": uc, "verification_uri": base + "/device",
            "verification_uri_complete": f"{base}/device?code={uc}", "expires_in": 600, "interval": 5}

@app.post("/v1/device/token")
async def device_token(request: Request):
    c = CODES.get((await request.json()).get("device_code"))
    if not c or time.time() - c["born"] > 600: return JSONResponse(status_code=400, content={"error": "expired_token"})
    if not c["approved"]: return JSONResponse(status_code=400, content={"error": "authorization_pending"})
    if not c["token"]: c["token"] = issue("viewer@example")
    log(fn="device_token", token=tid(c["token"]))
    return {"access_token": c["token"]}

@app.get("/device", response_class=HTMLResponse)
def device_page(code: str = ""):
    return f'<h1>Approve Data Studio access</h1><p>Only approve a code you started yourself.</p><form method="post" action="/device"><input name="code" value="{code}"><button>Approve</button></form>'

@app.post("/device", response_class=HTMLResponse)
async def device_approve(request: Request):
    uc = parse_qs((await request.body()).decode()).get("code", [""])[0].strip().upper()  # no python-multipart
    for c in CODES.values():
        if c["user_code"] == uc: c["approved"] = True; log(fn="device_approve", user_code=uc); return "<h1>Approved. Go back to Data Studio and reload the report.</h1>"
    return HTMLResponse("<h1>Unknown code</h1>", status_code=400)

@app.delete("/v1/token")
async def revoke(request: Request):
    tok = request.headers.get("x-a9-token")
    if tok in TOKENS: TOKENS[tok]["revoked"] = True
    log(fn="resetAuth_DELETE", token=tid(tok))
    return {"revoked": tok in TOKENS}

@app.get("/a9/state")
def state():
    return {"tokens": [{k: v for k, v in r.items()} for r in TOKENS.values()], "codes": [c["user_code"] for c in CODES.values()]}


app.mount("/", bsl)

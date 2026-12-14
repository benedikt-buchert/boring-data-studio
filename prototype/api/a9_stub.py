"""PROTOTYPE throwaway (#28). A-9 stub on top of app.py: personal tokens, silent rotation, theft detection, device flow.
Run: cd prototype/api && A9_ROTATE_S=60 A9_GRACE_S=600 .venv/bin/uvicorn a9_stub:app --port 8799
No IdP: the /device page approves with one click. State in memory. Every request goes to a9_log.jsonl (git-ignored)."""
import json, os, secrets, time
from urllib.parse import parse_qs
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from app import app as bsl, HERE, verify_id_token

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
    try: email = verify_id_token(request.headers.get("authorization", "")[7:]).get("email")
    except Exception: return JSONResponse(status_code=401, content={"error": "Google identity token required"})  # AD-206: check before any write
    CODES[dc] = {"user_code": uc, "born": time.time(), "token": None, "approved": False, "google": email}
    base = str(request.base_url).rstrip("/").replace("http://", "https://")
    log(fn="device_start", user_code=uc)
    return {"device_code": dc, "user_code": uc, "verification_uri": base + "/connect",
            "verification_uri_complete": f"{base}/connect?code={uc}", "expires_in": 600, "interval": 5}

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



# --- UX iteration (#28): sign-in pages a viewer reaches from the dialog's HELP link ---
CSS = "<meta name=viewport content='width=device-width'><style>body{font:16px system-ui;max-width:520px;margin:48px auto;padding:0 20px;color:#202124}h1{font-size:24px}.box{background:#f1f3f4;border-radius:8px;padding:12px 16px}.btn{display:inline-block;background:#1a73e8;color:#fff;padding:10px 20px;border-radius:6px;text-decoration:none;border:0;font:inherit;cursor:pointer}.sec{background:none;color:#1a73e8;border:1px solid #dadce0}.warn{border-left:4px solid #f9ab00;padding-left:12px}small{color:#5f6368}ol li{margin:6px 0}</style>"
ORG = "Example Corp"
page = lambda body: HTMLResponse(CSS + body)
find = lambda uc: next((c for c in CODES.values() if c["user_code"] == uc.upper()), None)

@app.get("/help")
def help_page():
    return page(f"""<h1>Connect Data Studio to {ORG} data</h1>
<p>The form asks for two things:</p>
<ol><li><b>Path</b>: the address of {ORG}'s data API:<div class=box><code id=u>{{URL}}</code> <button class="btn sec" onclick="navigator.clipboard.writeText(u.textContent)">Copy</button></div></li>
<li><b>Key</b>: type <code>-</code> (a dash). You get your real access by signing in, in the next step.</li></ol>
<p>Then click <b>SUBMIT</b>. The form opens again: click <b>HELP</b> there to sign in with your {ORG} account.</p>""".replace("{URL}", PUBLIC_URL()))

def PUBLIC_URL():
    return os.environ.get("A9_PUBLIC_URL", "https://<your API URL>")

@app.get("/connect")
def connect(code: str = ""):
    c = find(code)
    if not c or time.time() - c["born"] > 600:
        return page("<h1>This sign-in link has expired</h1><p>Go back to Data Studio and reload the page. Then click <b>HELP</b> again for a new link.</p>")
    return page(f"""<h1>Sign in to see {ORG} data in Data Studio</h1>
<p>A Data Studio report wants to show {ORG} data. To see it, sign in with your {ORG} account once.</p>
<div class=box>Requested by Google account<br><b>{c['google']}</b><br><small>{time.strftime('%H:%M', time.localtime(c['born']))} · link valid for 10 minutes</small></div>
<p class=warn>Only continue if this is your Google account and you just opened the report yourself.</p>
<a class=btn href="/connect/sso?code={code}">Sign in with {ORG} account</a>""")

@app.get("/connect/sso")
def sso(code: str = ""):  # stands in for the real IdP login (AD-203)
    return page(f"""<h1 style="font-size:18px">{ORG} single sign-on <small>(simulated IdP)</small></h1><p>Signed in as <b>viewer@example.com</b></p><a class=btn href="/connect/approve?code={code}">Continue</a>""")

@app.get("/connect/approve")
def approve_page(code: str = ""):
    c = find(code)
    if not c: return connect(code)
    return page(f"""<h1>Allow Data Studio to read {ORG} data for you?</h1>
<div class=box>{ORG} account: <b>viewer@example.com</b><br>Google account: <b>{c['google']}</b></div>
<p>Data Studio will see only the data you are allowed to see. Access stops after 90 days without use, when you leave {ORG}, or when you click <i>Revoke access</i> in Data Studio.</p>
<form method=post action=/connect/approve><input type=hidden name=code value="{code}"><button class=btn>Allow</button> <a class="btn sec" href="/connect/deny">Cancel</a></form>""")

@app.post("/connect/approve")
async def approve_post(request: Request):
    c = find(parse_qs((await request.body()).decode()).get("code", [""])[0])
    if not c: return page("<h1>This sign-in link has expired</h1>")
    c["approved"] = True; log(fn="device_approve", user_code=c["user_code"])
    return page("<h1>✓ Connected</h1><p>Go back to the Data Studio tab and <b>reload the page</b> (⌘R / F5). Your charts will load.</p><p><small>You can close this tab.</small></p>")

@app.get("/connect/deny")
def deny(): return page("<h1>Cancelled</h1><p>Nothing was connected. You can close this tab.</p>")


app.mount("/", bsl)

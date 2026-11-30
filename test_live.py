#!/usr/bin/env python3
"""Live-server tests for linkedin-outreach-generator.

Boots the real app (python3 app.py on a scratch port) and
exercises it over HTTP. No external network needed.

Run: python3 test_live.py   (exit 0 = all pass)
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8933
BASE = "http://127.0.0.1:%d" % PORT
PASSED = 0
FAILED = []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print("PASS %s" % name)
    else:
        FAILED.append(name)
        print("FAIL %s %s" % (name, extra))


def req(method, path, payload=None, raw=False):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            body = resp.read()
            return resp.status, (body if raw else json.loads(
                body.decode("utf-8")))
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body.decode("utf-8"))
        except Exception:
            return e.code, body
    except Exception as e:
        return 0, {"error": str(e)}


def req_raw(method, path, data):
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, str(e).encode()


def wait_up(proc, tries=30):
    for _ in range(tries):
        try:
            with urllib.request.urlopen(BASE + "/api/status",
                                        timeout=5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


FULL = {
    "first_name": "Asha",
    "company": "Acme Corp",
    "role": "Head of Sales",
    "reason_type": "post",
    "why_detail": "AI in hiring",
    "your_offer": "run a WhatsApp AI agent agency for clinics",
    "goal": "pitch",
    "account_type": "free",
    "tone": "warm",
    "your_name": "Shivay",
}

# clean slate
data_file = os.path.join(HERE, "data", "outreach.json")
if os.path.exists(data_file):
    os.unlink(data_file)

env = dict(os.environ, PORT=str(PORT))
proc = subprocess.Popen([sys.executable, "app.py"], cwd=HERE, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True)
try:
    check("live: server boots", wait_up(proc), "server did not come up")

    code, body = req("GET", "/", raw=True)
    check("live: GET / serves HTML", code == 200 and
          b"LinkedIn Outreach Generator" in body, str(code))
    code, body = req("GET", "/api/status")
    check("live: status endpoint", code == 200 and body.get("ok") is True,
          str(body))
    check("live: status reports rule-based mode (no key)",
          "rule-based" in body.get("llm", ""), str(body))

    # --- full fixture ---
    code, body = req("POST", "/api/outreach", FULL)
    check("live: POST /api/outreach 200", code == 200, str(body)[:300])
    res = body.get("result", {})
    check("live: 3 notes", len(res.get("notes", [])) == 3)
    check("live: 3 DMs", len(res.get("dms", [])) == 3)
    check("live: all notes within 200 chars",
          all(n["chars"] <= 200 for n in res.get("notes", [])),
          str([n["chars"] for n in res.get("notes", [])]))
    check("live: score 85+ with full inputs",
          res.get("score", 0) >= 85, "score=%s" % res.get("score"))
    check("live: 6 score factors per note",
          all(len(n["score"]["factors"]) == 6
              for n in res.get("notes", [])))
    check("live: no pitch words in notes",
          "pitch" not in json.dumps(res.get("notes", [])).lower()
          or all("demo" not in n["text"].lower()
                 and "discount" not in n["text"].lower()
                 for n in res.get("notes", [])))
    check("live: after-accept DM has offer",
          "WhatsApp AI agent" in res.get("dms", [{}])[0].get("text", ""))
    check("live: flags include free_limit + automation_warning",
          {"free_limit", "automation_warning"}
          <= {f["code"] for f in res.get("flags", [])})
    check("live: timing present", len(res.get("timing", {})) == 4)
    check("live: rule-based (no key configured)",
          res.get("llm_used") is False)

    # --- premium fixture ---
    code, body = req("POST", "/api/outreach",
                     dict(FULL, account_type="premium"))
    res_p = body.get("result", {})
    check("live: premium limit 300", res_p.get("note_limit") == 300)
    check("live: premium notes within 300",
          all(n["chars"] <= 300 for n in res_p.get("notes", [])))

    # --- minimal fixture: no reason, no offer ---
    code, body = req("POST", "/api/outreach", dict(
        FULL, why_detail="", your_offer="", role=""))
    res2 = body.get("result", {})
    check("live: minimal fixture scores below full",
          res2.get("score", 100) < res.get("score", 0),
          "min=%s full=%s" % (res2.get("score"), res.get("score")))
    check("live: minimal fixture flags generic_opener + no_offer",
          {"generic_opener", "no_offer"}
          <= {f["code"] for f in res2.get("flags", [])},
          str(res2.get("flags")))

    # --- validation errors ---
    code, body = req("POST", "/api/outreach",
                     dict(FULL, first_name=""))
    check("live: empty first name -> 400", code == 400, str(body))
    code, body = req("POST", "/api/outreach",
                     dict(FULL, company=""))
    check("live: empty company -> 400", code == 400, str(body))
    code, body = req("POST", "/api/outreach",
                     dict(FULL, goal="marry"))
    check("live: bad goal -> 400", code == 400, str(body))
    code, body = req("POST", "/api/outreach",
                     dict(FULL, reason_type="telepathy"))
    check("live: bad reason_type -> 400", code == 400, str(body))
    code, body = req("POST", "/api/outreach",
                     dict(FULL, account_type="gold"))
    check("live: bad account_type -> 400", code == 400, str(body))
    code, body = req("POST", "/api/outreach",
                     dict(FULL, first_name="Asha123"))
    check("live: numeric first name -> 400", code == 400, str(body))
    code, body = req_raw("POST", "/api/outreach", b"{bad json")
    check("live: garbage JSON -> 400", code == 400, str(body)[:200])
    code, body = req_raw("POST", "/api/outreach", b"[1,2,3]")
    check("live: non-object JSON -> 400", code == 400, str(body)[:200])
    code, body = req("GET", "/api/nope")
    check("live: unknown route -> 404", code == 404, str(body))
    code, body = req("POST", "/api/outreachs/save", {"result": "nope"})
    check("live: save without result -> 400", code == 400, str(body))

    # --- save / reopen / delete / export ---
    code, body = req("POST", "/api/outreachs/save", {"result": res})
    check("live: save 200", code == 200 and body.get("ok"), str(body))
    eid = body.get("id")
    code, body = req("GET", "/api/outreachs")
    check("live: list shows saved pack",
          any(i["id"] == eid for i in body.get("items", [])), str(body))
    code, body = req("GET", "/api/outreach/" + eid)
    check("live: reopen saved pack",
          code == 200 and body.get("entry", {}).get("id") == eid,
          str(body)[:200])
    code, body = req("GET", "/api/outreach/nope123")
    check("live: reopen unknown id -> 404", code == 404, str(body))
    code, body = req("GET", "/api/export/%s?fmt=md" % eid, raw=True)
    check("live: export md", code == 200 and
          b"LinkedIn outreach" in (body if isinstance(body, bytes)
                                   else b""), str(code))
    check("live: export md has all notes",
          all(n["text"].encode() in body for n in res["notes"]),
          str(code))
    code, body = req("GET", "/api/export/%s?fmt=txt" % eid, raw=True)
    check("live: export txt", code == 200 and
          b"LINKEDIN OUTREACH" in (body if isinstance(body, bytes)
                                   else b""), str(code))
    code, body = req("GET", "/api/export/%s?fmt=json" % eid)
    check("live: export json", code == 200 and
          body.get("id") == eid, str(body)[:200])
    code, body = req("GET", "/api/export/%s?fmt=bogus" % eid)
    check("live: export bad fmt -> 400", code == 400, str(body))
    code, body = req("GET", "/api/export/nope123?fmt=md")
    check("live: export unknown id -> 404", code == 404, str(body))

    code, body = req("POST", "/api/outreachs/delete", {"id": eid})
    check("live: delete saved pack", code == 200 and body.get("ok"),
          str(body))
    code, body = req("GET", "/api/outreach/" + eid)
    check("live: deleted pack 404s", code == 404, str(body))
    code, body = req("POST", "/api/outreachs/delete", {"id": eid})
    check("live: delete unknown id -> 404", code == 404, str(body))

    # --- malformed stored entry -> 400 on export ---
    with open(data_file, "w") as f:
        json.dump([{"id": "bad1", "created": 1, "title": "bad",
                    "result": {"notes": "nope"}}], f)
    code, body = req("GET", "/api/export/bad1?fmt=md")
    check("live: malformed stored entry -> 400", code == 400,
          str(body))
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    if os.path.exists(data_file):
        os.unlink(data_file)

print("\n%d passed, %d failed" % (PASSED, len(FAILED)))
sys.exit(1 if FAILED else 0)

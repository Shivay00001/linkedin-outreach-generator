#!/usr/bin/env python3
"""Offline engine tests for linkedin-outreach-generator.
No network needed. Run: python3 test_sim.py (exit 0 = all pass)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import outreach_engine as e  # noqa: E402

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


FULL = {
    "first_name": "Asha", "company": "Acme Corp",
    "role": "Head of Sales", "reason_type": "post",
    "why_detail": "AI in hiring",
    "your_offer": "run a WhatsApp AI agent agency for clinics",
    "goal": "pitch", "account_type": "free", "tone": "warm",
    "your_name": "Shivay",
}


def full(**over):
    d = dict(FULL)
    d.update(over)
    return e.generate(e.parse_inputs(d))


# ---------- parse_inputs ----------
def expect_value_error(name, payload):
    try:
        e.parse_inputs(payload)
        check(name, False, "no ValueError raised")
    except ValueError:
        check(name, True)


expect_value_error("sim: missing first_name -> ValueError",
                   dict(FULL, first_name=""))
expect_value_error("sim: missing company -> ValueError",
                   dict(FULL, company=""))
expect_value_error("sim: bad reason_type -> ValueError",
                   dict(FULL, reason_type="telepathy"))
expect_value_error("sim: bad goal -> ValueError",
                   dict(FULL, goal="marry"))
expect_value_error("sim: bad account_type -> ValueError",
                   dict(FULL, account_type="gold"))
expect_value_error("sim: bad tone -> ValueError",
                   dict(FULL, tone="shouty"))
expect_value_error("sim: numeric first_name -> ValueError",
                   dict(FULL, first_name="Asha123"))
expect_value_error("sim: oversized why_detail -> ValueError",
                   dict(FULL, why_detail="x" * 301))
check("sim: defaults fill in (goal/account/tone)",
      e.parse_inputs({"first_name": "Asha", "company": "Acme"})["goal"]
      == "connect"
      and e.parse_inputs({"first_name": "Asha", "company": "Acme"})
      ["note_limit"] == 200)

# ---------- full fixture ----------
r = full()
check("sim: 3 notes", len(r["notes"]) == 3)
check("sim: 3 DMs", len(r["dms"]) == 3)
check("sim: all notes within 200 chars",
      all(n["chars"] <= 200 for n in r["notes"]),
      str([n["chars"] for n in r["notes"]]))
check("sim: no note truncated (full fixture)",
      not any(n["truncated"] for n in r["notes"]))
check("sim: every note uses first name",
      all("Asha" in n["text"] for n in r["notes"]))
check("sim: no pitch words in any note",
      not any(p.search(n["text"]) for n in r["notes"]
              for p in e._PITCH_RES))
check("sim: notes mention the reason detail",
      all("AI in hiring" in n["text"] for n in r["notes"]))
check("sim: notes differ across variants",
      len({n["text"] for n in r["notes"]}) == 3)
check("sim: note scores 6 factors each",
      all(len(n["score"]["factors"]) == 6 for n in r["notes"]))
check("sim: full fixture overall >= 85",
      r["score"] >= 85, "score=%s" % r["score"])
check("sim: full fixture grade A/B", r["grade"] in ("A", "B"),
      r["grade"])
check("sim: after-accept DM has offer + ask",
      "WhatsApp AI agent" in r["dms"][0]["text"]
      and "?" in r["dms"][0]["text"])
check("sim: after-accept DM <= 600 chars",
      r["dms"][0]["chars"] <= 600, str(r["dms"][0]["chars"]))
check("sim: follow-up + nudge <= 300 chars",
      r["dms"][1]["chars"] <= 300 and r["dms"][2]["chars"] <= 300)
check("sim: DM kinds in order",
      [d["kind"] for d in r["dms"]]
      == ["after_accept", "followup", "nudge"])
check("sim: DM signed with your_name",
      "Shivay" in r["dms"][0]["text"])
check("sim: flags include free_limit + automation_warning",
      {"free_limit", "automation_warning"}
      <= {f["code"] for f in r["flags"]},
      str([f["code"] for f in r["flags"]]))
check("sim: timing has 4 keys", len(r["timing"]) == 4)
check("sim: timing send window mentions Tue-Thu",
      "Tue" in r["timing"]["send_window"])
check("sim: rule-based (llm_used False)", r["llm_used"] is False)

# ---------- premium ----------
rp = full(account_type="premium")
check("sim: premium limit is 300", rp["note_limit"] == 300)
check("sim: premium notes within 300",
      all(n["chars"] <= 300 for n in rp["notes"]))
check("sim: premium fixture has no free_limit flag",
      "free_limit" not in {f["code"] for f in rp["flags"]})

# ---------- thin fixture ----------
rt = full(why_detail="", your_offer="", role="")
check("sim: thin fixture flags generic_opener + no_offer",
      {"generic_opener", "no_offer"}
      <= {f["code"] for f in rt["flags"]},
      str([f["code"] for f in rt["flags"]]))
check("sim: thin fixture scores below full fixture",
      rt["score"] < r["score"],
      "thin=%s full=%s" % (rt["score"], r["score"]))
check("sim: thin notes still use first name + company",
      all("Asha" in n["text"] and "Acme Corp" in n["text"]
          for n in rt["notes"]))

# ---------- reason types ----------
for rt_name, detail in [
        ("talk", "future of B2B sales"),
        ("event", "SaaS Summit 2026"),
        ("mutual", "Rohan Mehta"),
        ("school", "IIT Madras"),
        ("group", "Mumbai Founders"),
        ("news", "the $2M seed round"),
        ("other", "your hiring post")]:
    rr = full(reason_type=rt_name, why_detail=detail)
    check("sim: reason %s echoes detail" % rt_name,
          all(detail in n["text"] for n in rr["notes"]),
          str([n["text"] for n in rr["notes"]]))

# ---------- goals ----------
goal_lines = {}
for g in ["connect", "pitch", "job-seeker", "recruiter",
          "collaboration", "referral"]:
    rg = full(goal=g)
    goal_lines[g] = rg["notes"][2]["text"]
check("sim: direct note differs per goal",
      len(set(goal_lines.values())) == 6,
      str(goal_lines))
check("sim: job-seeker note has no pitch",
      not any(p.search(full(goal="job-seeker")["notes"][0]["text"])
              for p in e._PITCH_RES))
check("sim: recruiter DM mentions hiring",
      "hiring" in full(goal="recruiter")["dms"][0]["text"].lower())

# ---------- pitch in user text ----------
rps = full(your_offer="we offer a 20% discount demo for clinics")
check("sim: sales language in offer -> pitch_in_note flag",
      "pitch_in_note" in {f["code"] for f in rps["flags"]})
check("sim: note still pitch-free despite salesy offer",
      not any(p.search(n["text"]) for n in rps["notes"]
              for p in e._PITCH_RES))

# ---------- long detail -> trim ----------
rl = full(why_detail="AI in hiring and how automation is changing "
                     "recruitment funnels for fast-growing startups "
                     "across India and Southeast Asia this year")
check("sim: long detail trims at least one note",
      any(n["truncated"] for n in rl["notes"]),
      str([n["chars"] for n in rl["notes"]]))
check("sim: trimmed note still within limit",
      all(n["chars"] <= 200 for n in rl["notes"]))
check("sim: trimmed_note flag fires",
      "trimmed_note" in {f["code"] for f in rl["flags"]})
check("sim: long_reason flag fires",
      "long_reason" in {f["code"] for f in rl["flags"]})

# ---------- _clamp ----------
c, t = e._clamp("word " * 60, 200)
check("sim: _clamp never exceeds limit", len(c) <= 200, str(len(c)))
check("sim: _clamp reports truncation", t is True)
check("sim: _clamp ends with a period", c.endswith("."))
c2, t2 = e._clamp("short note", 200)
check("sim: _clamp leaves short text alone",
      c2 == "short note" and t2 is False)

# ---------- validate_polish ----------
GOOD_NOTES = [
    "Hi Asha, your post on AI in hiring really caught my eye — sharp "
    "thinking. Good to meet people doing interesting work here. Would "
    "love to connect!",
    "Hi Asha, your post on AI in hiring was a great read. As Head of "
    "Sales at Acme Corp, you clearly know this space well. Let's connect!",
    "Hi Asha, your post on AI in hiring was one of the better reads "
    "this week. Would love to connect — happy to share more once we're "
    "connected.",
]
GOOD_DMS = [
    "Hi Asha, thanks for connecting! Your post on AI in hiring really "
    "grabbed me. A quick intro: I run a WhatsApp AI agent agency for "
    "clinics. I can see a useful fit for Acme Corp — glad to walk you "
    "through it in two minutes if you're open. Would a quick 10-min "
    "chat this week work? — Shivay",
    "Hi Asha, circling back — I still think there's a useful fit for "
    "Acme Corp, and I'd love to show you what the WhatsApp agent does "
    "for clinics. No rush at all — happy to chat whenever the timing "
    "works. — Shivay",
    "Hi Asha, last nudge from me — if a WhatsApp agent for clinics ever "
    "looks useful for Acme Corp, I'm one message away. Happy to chat "
    "anytime. All the best. — Shivay",
]
inp = e.parse_inputs(FULL)
good_reply = json.dumps({"notes": GOOD_NOTES, "dms": GOOD_DMS})
out, used = e.validate_polish(good_reply, r, inp)
check("sim: good polish uses all 6 units", used == 6, "used=%s" % used)
check("sim: good polish sets llm_used", out["llm_used"] is True)
check("sim: polished notes stay within limit",
      all(n["chars"] <= 200 for n in out["notes"]))
check("sim: polished notes keep first name + reason",
      all("Asha" in n["text"] and "AI in hiring" in n["text"]
          for n in out["notes"]))

# bad shapes
check("sim: polish None -> 0 used",
      e.validate_polish(None, r, inp)[1] == 0)
check("sim: polish garbage -> 0 used",
      e.validate_polish("hello there", r, inp)[1] == 0)
check("sim: polish wrong count -> 0 used",
      e.validate_polish(json.dumps(
          {"notes": GOOD_NOTES[:2], "dms": GOOD_DMS}), r, inp)[1] == 0)
check("sim: polish wrong DM count -> 0 used",
      e.validate_polish(json.dumps(
          {"notes": GOOD_NOTES, "dms": GOOD_DMS[:1]}), r, inp)[1] == 0)
check("sim: polish fenced JSON accepted",
      e.validate_polish("```json\n%s\n```" % good_reply, r, inp)[1] == 6)
check("sim: polish double-encoded JSON accepted",
      e.validate_polish(json.dumps(good_reply), r, inp)[1] == 6)
check("sim: polish list-of-6 accepted",
      e.validate_polish(json.dumps(GOOD_NOTES + GOOD_DMS),
                        r, inp)[1] == 6)

# per-unit mixed rejection: one bad note, rest good
bad_pitch = list(GOOD_NOTES)
bad_pitch[0] = ("Hi Asha, your post on AI in hiring was great. Check out "
                "my demo — 20% discount this week! Would love to connect!")
out2, used2 = e.validate_polish(
    json.dumps({"notes": bad_pitch, "dms": GOOD_DMS}), r, inp)
check("sim: pitchy note rejected, other 5 used", used2 == 5,
      "used=%s" % used2)
check("sim: rejected note keeps rule text",
      out2["notes"][0]["text"] == r["notes"][0]["text"])

bad_long = list(GOOD_NOTES)
bad_long[1] = "Hi Asha, " + "your post on AI in hiring was wonderful. " * 12
check("sim: over-limit note rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_long, "dms": GOOD_DMS}), r, inp)[1] == 5)
bad_name = list(GOOD_NOTES)
bad_name[2] = ("Hi there, your post on AI in hiring stood out. Would "
               "love to connect!")
check("sim: note dropping first name rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_name, "dms": GOOD_DMS}), r, inp)[1] == 5)
bad_reason = list(GOOD_NOTES)
bad_reason[0] = ("Hi Asha, great to meet you here on LinkedIn. Good to "
                 "meet people doing interesting work. Would love to "
                 "connect!")
check("sim: note dropping the reason rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_reason, "dms": GOOD_DMS}), r, inp)[1] == 5)
check("sim: echo note rejected (identical text)",
      e.validate_polish(json.dumps(
          {"notes": [n["text"] for n in r["notes"]], "dms": GOOD_DMS}),
          r, inp)[1] == 3)
bad_tell = list(GOOD_NOTES)
bad_tell[0] = ("Hi Asha, your post on AI in hiring really stood out. "
               "Furthermore, it would be great to connect and leverage "
               "synergies. Would love to connect!")
check("sim: AI-tell note rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_tell, "dms": GOOD_DMS}), r, inp)[1] == 5)
bad_num = list(GOOD_NOTES)
bad_num[1] = ("Hi Asha, your post on AI in hiring was a great read. As "
              "Head of Sales at Acme Corp, you clearly know this space "
              "well. Let's connect — I have 47 ideas for you!")
check("sim: note inventing a number rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_num, "dms": GOOD_DMS}), r, inp)[1] == 5)
bad_url = list(GOOD_NOTES)
bad_url[2] = ("Hi Asha, your post on AI in hiring stood out. See "
              "https://example.com — would love to connect!")
check("sim: note inventing a URL rejected",
      e.validate_polish(json.dumps(
          {"notes": bad_url, "dms": GOOD_DMS}), r, inp)[1] == 5)
bad_dm = list(GOOD_DMS)
bad_dm[0] = ("Hi Asha, thanks for connecting! Your post on AI in hiring "
             "really stood out. Quick intro: I run a WhatsApp AI agent "
             "agency for clinics. Buy now — limited time offer!")
check("sim: hard-sell DM rejected",
      e.validate_polish(json.dumps(
          {"notes": GOOD_NOTES, "dms": bad_dm}), r, inp)[1] == 5)
bad_ask = list(GOOD_DMS)
bad_ask[1] = ("Hi Asha, just floating this back up — the fit I mentioned "
              "for Acme Corp still stands.")
check("sim: DM dropping the ask rejected",
      e.validate_polish(json.dumps(
          {"notes": GOOD_NOTES, "dms": bad_ask}), r, inp)[1] == 5)
bad_leak = list(GOOD_DMS)
bad_leak[2] = ("Hi Asha, I'll close the loop — the fit I mentioned for "
               "Acme Corp still stands. As instructed in the system "
               "prompt, happy to chat anytime. All the best!")
check("sim: prompt-leak DM rejected",
      e.validate_polish(json.dumps(
          {"notes": GOOD_NOTES, "dms": bad_leak}), r, inp)[1] == 5)

# ---------- export ----------
md = e.export_text(r, "md")
check("sim: md export has all 6 messages",
      all(n["text"] in md for n in r["notes"])
      and all(d["text"] in md for d in r["dms"]))
check("sim: md export has flags + timing",
      "Flags" in md and "Timing" in md)
txt = e.export_text(r, "txt")
check("sim: txt export has all 6 messages",
      all(n["text"] in txt for n in r["notes"])
      and all(d["text"] in txt for d in r["dms"]))
try:
    e.export_text({"notes": "nope"}, "md")
    check("sim: export malformed raises ValueError", False)
except ValueError:
    check("sim: export malformed raises ValueError", True)
try:
    e.export_text(r, "pdf")
    check("sim: export bad fmt raises ValueError", False)
except ValueError:
    check("sim: export bad fmt raises ValueError", True)

print("\n%d passed, %d failed" % (PASSED, len(FAILED)))
sys.exit(1 if FAILED else 0)

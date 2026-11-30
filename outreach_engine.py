#!/usr/bin/env python3
"""linkedin-outreach-generator — core engine. Stdlib only.

Prospect (first name, role, company) + why-them detail
(post / talk / event / mutual connection / school / group /
company news) + your offer/profile + goal (connect / pitch /
job-seeker / recruiter / collaboration / referral ask) +
account type (free 200-char / Premium 300-char note limit)
+ tone -> 3 connection-note variants (each hard-clamped to
the note limit with a live char count) + after-accept DM +
follow-up DM + final nudge, each with a 0-100 message score
(6 visible factors) + flags with fixes + timing guidance.

LinkedIn discipline the tool enforces: a connection note
must NEVER carry a pitch (pitching in the note hurts
acceptance) — the pitch lives only in the after-accept DM.
Send manually — LinkedIn restricts automation and bulk
sending. Free accounts get ~5 personalised connection
notes a month.

Rule-based core works with zero keys. Optional LLM polish
rewrites the 6 messages only — strictly validated PER
MESSAGE (same count/order, notes stay inside the char
limit, first name kept, reason grounded in the user's own
words, no pitch in notes, no new numbers/URLs/emails, no
echo, no prompt leak, no AI tells). A bad message falls
back silently to its rule text. Scores, flags and timing
are NEVER polished.
"""
import difflib
import json
import re
from collections import Counter

REASON_TYPES = {
    "post": "their post",
    "talk": "their talk",
    "event": "an event",
    "mutual": "a mutual connection",
    "school": "the same school",
    "group": "a LinkedIn group",
    "news": "company news",
    "other": "something of theirs",
}

GOALS = {
    "connect": "connect",
    "pitch": "pitch (after they accept)",
    "job-seeker": "job-seeker",
    "recruiter": "recruiter",
    "collaboration": "collaboration",
    "referral": "referral ask",
}

TONES = ("warm", "professional", "direct")
NOTE_LIMITS = {"free": 200, "premium": 300}
DM_BUDGETS = {"after_accept": 600, "followup": 300, "nudge": 300}

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_MONTH_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\b", re.I)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
_EMAIL_FIND_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Words that make a connection note read like a sales pitch.
_PITCH_RES = [re.compile(p, re.I) for p in [
    r"\bbuy\b", r"\bpricing\b", r"\bprice\b", r"\bdiscount\b",
    r"\bdemo\b", r"\btrial\b", r"\bbook a call\b", r"\bsign ?up\b",
    r"\bcheck out my\b", r"\bfree trial\b", r"\blimited time\b",
    r"\bguaranteed\b", r"\bmy (product|service|tool|saas|app)\b",
    r"\bwe (help|offer|provide)\b", r"\bi (help|offer|sell)\b",
    r"\blet me show you\b",
]]
# Hard-sell words that must never appear in a DM either.
_HARD_SELL_RES = [re.compile(p, re.I) for p in [
    r"\bbuy now\b", r"\bact now\b", r"\blimited (time|offer)\b",
    r"\bdiscount\b", r"\bguaranteed\b", r"\bcheapest\b",
    r"\bonly \d+ (left|spots?)\b", r"\bclick here\b",
]]
_ABSOLUTE_RES = [re.compile(p, re.I) for p in [
    r"\balways\b", r"\bnever\b", r"\bbest (ever|in the world)\b",
    r"\bguaranteed\b", r"\b100% (sure|guaranteed)\b",
]]
_AI_TELLS = [
    r"\bas an ai\b", r"\bas a language model\b", r"\bfurthermore\b",
    r"\bmoreover\b", r"\bin conclusion\b", r"\bdelve\b",
    r"\btestament to\b", r"\bseamless\b", r"\bleverage\b",
    r"\bholistic\b", r"\bcutting.edge\b", r"\bgame.changer\b",
    r"\bunlock the potential\b", r"\bin today'?s (digital|fast)",
    r"\bit'?s important to note\b", r"\bnotably\b",
]
_AI_TELL_RES = [re.compile(p, re.I) for p in _AI_TELLS]
_PROMPT_LEAK_WORDS = {"system prompt", "json object", "rewrite the",
                       "as instructed", "following instructions",
                       "the prompt", "polish", "llm"}
_STOPWORDS = set(
    "the a an and or of to in on for with at by from about into "
    "your you my me we our us it is are was were be been this that "
    "these those as not no so but if then than when while".split())
_ASK_RES = [re.compile(p, re.I) for p in [
    r"\?", r"\bchat\b", r"\bcall\b", r"\breply\b", r"\bconnect\b",
    r"\bmeet\b", r"\btalk\b",
]]


# ---------------------------------------------------------------- inputs
def parse_inputs(payload):
    """Validate raw form payload -> clean input dict.
    Raises ValueError with a human message on bad input."""
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")

    def _text(field, default="", max_len=500, required=False):
        raw = payload.get(field)
        val = str(raw if raw is not None else default).strip()
        val = re.sub(r"\s+", " ", val)
        if not val and not required:
            val = default
        if required and not val:
            raise ValueError("%s is required" % field)
        if len(val) > max_len:
            raise ValueError("%s must be at most %d characters"
                             % (field, max_len))
        return val

    first_name = _text("first_name", max_len=40, required=True)
    if not re.fullmatch(r"[A-Za-z][A-Za-z .'\-]*", first_name):
        raise ValueError("first_name must look like a first name "
                         "(letters, spaces, hyphen, apostrophe)")
    company = _text("company", max_len=80, required=True)
    role = _text("role", max_len=80)
    reason_type = _text("reason_type", "post", max_len=20).lower()
    if reason_type not in REASON_TYPES:
        raise ValueError("reason_type must be one of: "
                         + ", ".join(sorted(REASON_TYPES)))
    why_detail = _text("why_detail", max_len=300)
    your_offer = _text("your_offer", max_len=500)
    goal = _text("goal", "connect", max_len=20).lower()
    if goal not in GOALS:
        raise ValueError("goal must be one of: "
                         + ", ".join(sorted(GOALS)))
    account_type = _text("account_type", "free", max_len=10).lower()
    if account_type not in NOTE_LIMITS:
        raise ValueError("account_type must be free or premium")
    tone = _text("tone", "warm", max_len=15).lower()
    if tone not in TONES:
        raise ValueError("tone must be one of: " + ", ".join(TONES))
    your_name = _text("your_name", max_len=60)
    return {
        "first_name": first_name, "role": role, "company": company,
        "reason_type": reason_type, "why_detail": why_detail,
        "your_offer": your_offer, "goal": goal,
        "account_type": account_type, "tone": tone,
        "your_name": your_name,
        "note_limit": NOTE_LIMITS[account_type],
    }


# ---------------------------------------------------------------- builders
def _reason_sentence(inp):
    """One sentence naming the specific reason — built ONLY from
    the user's own words. Generic fallback when no detail."""
    first, company = inp["first_name"], inp["company"]
    detail = inp["why_detail"]
    rt = inp["reason_type"]
    if not detail:
        return "Your work at %s caught my eye" % company
    if rt == "post":
        return "Your post on %s really stood out to me" % detail
    if rt == "talk":
        return "Your talk on %s stuck with me" % detail
    if rt == "event":
        return "I noticed you at %s" % detail
    if rt == "mutual":
        return "%s suggested I reach out" % detail
    if rt == "school":
        return "Fellow %s alum here" % detail
    if rt == "group":
        return "I saw your post in the %s group" % detail
    if rt == "news":
        return "I saw the news about %s" % detail
    return "I came across %s" % detail


def _goal_line(inp):
    goal = inp["goal"]
    company = inp["company"]
    if goal == "connect":
        return "Would love to have you in my network."
    if goal == "pitch":
        return ("Would love to connect — happy to share more once "
                "we're connected.")
    if goal == "job-seeker":
        return ("I'm exploring new opportunities and would value "
                "learning from your experience at %s." % company)
    if goal == "recruiter":
        return ("I'm hiring for a role and your background "
                "stood out.")
    if goal == "collaboration":
        return ("I think there's a real overlap in what we do — "
                "would love to compare notes.")
    return ("I'm hoping to learn more about %s — would really "
            "value connecting." % company)


def _warm_connector(inp):
    tone = inp["tone"]
    if tone == "direct":
        return "Short note — no pitch, just a connection."
    if tone == "professional":
        return "Your perspective would be genuinely valuable."
    return "Good to meet people doing interesting work."


def _credibility_line(inp):
    role, company = inp["role"], inp["company"]
    if role:
        return ("As %s at %s, you clearly know this space well."
                % (role, company))
    return "You clearly know this space well."


def _clamp(text, limit):
    """Hard-clamp to `limit` chars at a word boundary; returns
    (text, truncated_bool). Never exceeds the limit."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    cut = cut.rstrip(" ,;:-")
    if not cut.endswith((".", "!", "?")):
        cut += "."
    if len(cut) > limit:  # the added period pushed it over
        cut = cut[:-1]
    return cut, True


def _offer_sentence(inp):
    offer = inp["your_offer"]
    if not offer:
        return ""
    offer = offer.rstrip(".")
    return "Quick intro: %s." % offer


def _value_line(inp):
    goal, company, role = inp["goal"], inp["company"], inp["role"]
    if goal == "pitch":
        return ("I think there's a useful fit for %s — happy to share "
                "a quick overview if you're open." % company)
    if goal == "job-seeker":
        return ("I'm exploring new roles and would love any advice on "
                "breaking into %s." % company)
    if goal == "recruiter":
        if role:
            return ("I'm hiring for a %s role and would love to tell "
                    "you about it." % role)
        return "I'm hiring for a role and would love to tell you about it."
    if goal == "collaboration":
        return "I think our work overlaps — would love to compare notes."
    if goal == "referral":
        return ("I'm hoping to learn more about %s and whether there "
                "might be a fit." % company)
    return "Always happy to swap notes with people in the space."


def _value_short(inp):
    goal, company, role = inp["goal"], inp["company"], inp["role"]
    if goal == "pitch":
        return "the fit I mentioned for %s still stands" % company
    if goal == "job-seeker":
        return "I'd still love any advice on %s" % company
    if goal == "recruiter":
        if role:
            return "the %s role is still open" % role
        return "the role I mentioned is still open"
    if goal == "collaboration":
        return "the overlap I mentioned"
    if goal == "referral":
        return "learning more about %s" % company
    return "swapping notes"


def _signoff(inp):
    if inp["your_name"]:
        return " — %s" % inp["your_name"]
    return ""


def _build_notes(inp):
    first = inp["first_name"]
    reason = _reason_sentence(inp)
    limit = inp["note_limit"]
    variants = [
        ("Warm — personal",
         "Hi %s, %s. %s Would love to connect!"
         % (first, reason, _warm_connector(inp))),
        ("Professional — credibility",
         "Hi %s, %s. %s Would be great to connect!"
         % (first, reason, _credibility_line(inp))),
        ("Direct — goal-led",
         "Hi %s, %s. %s" % (first, reason, _goal_line(inp))),
    ]
    notes = []
    for label, text in variants:
        text, truncated = _clamp(text, limit)
        notes.append({"label": label, "text": text,
                      "chars": len(text), "limit": limit,
                      "truncated": truncated,
                      "score": _score_message(text, "note", inp,
                                              truncated)})
    return notes


def _build_dms(inp):
    first = inp["first_name"]
    reason = _reason_sentence(inp)
    signoff = _signoff(inp)
    offer = _offer_sentence(inp)
    value = _value_line(inp)
    short = _value_short(inp)
    ask = ("Open to a quick 10-min chat this week?"
           if inp["goal"] != "connect"
           else "Happy to swap notes anytime.")
    after = ("Hi %s, thanks for connecting! %s. %s %s %s%s"
             % (first, reason,
                (offer + " ") if offer else "",
                value, ask, signoff))
    follow = ("Hi %s, just floating this back up — %s. No rush at "
              "all — happy to chat whenever the timing works.%s"
              % (first, short, signoff))
    nudge = ("Hi %s, I'll close the loop on my side — %s. If it's "
             "ever useful, I'm one message away — happy to chat "
             "anytime. All the best at "
             "%s.%s" % (first, short, inp["company"], signoff))
    dms = []
    for label, kind, text in [
            ("After accept — first DM", "after_accept", after),
            ("Follow-up — 4–5 days later", "followup", follow),
            ("Final nudge — a week later", "nudge", nudge)]:
        text, truncated = _clamp(text, DM_BUDGETS[kind])
        dms.append({"label": label, "kind": kind, "text": text,
                    "chars": len(text), "limit": DM_BUDGETS[kind],
                    "truncated": truncated,
                    "score": _score_message(text, "dm", inp, truncated,
                                            dm_kind=kind)})
    return dms


# ---------------------------------------------------------------- scoring
def _score_message(text, kind, inp, truncated, dm_kind=None):
    """0-100 on 6 visible factors. kind: 'note' or 'dm'."""
    factors = []
    # 1. specific reason (20)
    detail = inp["why_detail"]
    if len(detail) >= 15:
        factors.append(("Specific reason", 20, 20,
                        "names %s" % REASON_TYPES[inp["reason_type"]]))
    elif detail:
        factors.append(("Specific reason", 10, 20,
                        "reason given but very short — one line helps"))
    else:
        factors.append(("Specific reason", 0, 20,
                        "no specific reason — note falls back to generic"))
    # 2. first name (10)
    if inp["first_name"].lower() in text.lower():
        factors.append(("First name used", 10, 10,
                        "opens with %s" % inp["first_name"]))
    else:
        factors.append(("First name used", 0, 10,
                        "first name missing from the message"))
    # 3. pitch discipline (15)
    if kind == "note":
        bad = any(r.search(text) for r in _PITCH_RES)
        factors.append(("No pitch in note", 0 if bad else 15, 15,
                        "pitch words found — hurts acceptance"
                        if bad else
                        "clean — pitch stays out of the note"))
    else:
        bad = any(r.search(text) for r in _HARD_SELL_RES)
        factors.append(("No hard pitch", 0 if bad else 15, 15,
                        "hard-sell language found" if bad else
                        "one soft ask only, no hard sell"))
    # 4. clear ask (15)
    if any(r.search(text) for r in _ASK_RES):
        factors.append(("Clear ask", 15, 15,
                        "one clear next step in the message"))
    else:
        factors.append(("Clear ask", 5, 15,
                        "no question or next step — add one"))
    # 5. length fit (20)
    if kind == "note":
        limit = inp["note_limit"]
    elif dm_kind:
        limit = DM_BUDGETS[dm_kind]
    else:
        limit = 600
    if truncated:
        factors.append(("Length fit", 10, 20,
                        "trimmed to fit the %d-char limit" % limit))
    elif len(text) <= limit:
        factors.append(("Length fit", 20, 20,
                        "%d/%d chars" % (len(text), limit)))
    else:
        factors.append(("Length fit", 0, 20,
                        "%d chars — over the %d limit" % (len(text), limit)))
    # 6. clean wording (20)
    pts, notes = 20, []
    if "  " in text:
        pts -= 5
        notes.append("double spaces")
    if "[FILL-IN" in text:
        pts -= 5
        notes.append("placeholder left in")
    if any(r.search(text) for r in _ABSOLUTE_RES):
        pts -= 5
        notes.append("absolute claim words")
    factors.append(("Clean wording", max(0, pts), 20,
                    "clean" if not notes else "; ".join(notes)))
    total = sum(p for _, p, _, _ in factors)
    return {"total": total, "grade": grade(total),
            "factors": [{"name": n, "points": p, "max": m, "detail": d}
                        for n, p, m, d in factors]}


def grade(score):
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


# ---------------------------------------------------------------- flags
def _flags(inp, notes, dms):
    flags = []
    detail = inp["why_detail"]
    if len(detail) < 10:
        flags.append({
            "code": "generic_opener",
            "message": "No specific 'why them' detail — the notes fall "
                       "back to a generic line about %s."
                       % inp["company"],
            "fix": "Add one line: their post, talk, event, mutual "
                   "connection or recent company news."})
    if any(r.search(detail) or r.search(inp["your_offer"])
           for r in _PITCH_RES):
        flags.append({
            "code": "pitch_in_note",
            "message": "Your inputs contain sales language — the "
                       "connection note deliberately leaves the pitch "
                       "out (pitching in the note hurts acceptance).",
            "fix": "Keep the pitch for the after-accept DM, where it "
                   "belongs."})
    if len(detail) > 120:
        flags.append({
            "code": "long_reason",
            "message": "The 'why them' detail is %d characters — notes "
                       "trim it to fit the limit." % len(detail),
            "fix": "Keep the detail to one short line (a post topic, "
                   "a name, an event)."})
    if any(n["truncated"] for n in notes):
        flags.append({
            "code": "trimmed_note",
            "message": "A connection note was trimmed to fit the "
                       "%d-character limit." % inp["note_limit"],
            "fix": "Shorten the 'why them' detail or switch to a "
                   "Premium (300-char) note."})
    if any(d["truncated"] for d in dms):
        flags.append({
            "code": "trimmed_dm",
            "message": "A DM was trimmed to its length budget.",
            "fix": "Shorten your offer line — one sentence is "
                   "enough."})
    if not inp["your_offer"]:
        flags.append({
            "code": "no_offer",
            "message": "No offer/profile given — the after-accept DM "
                       "has no intro line about what you do.",
            "fix": "Add one line: what you do + who it's for."})
    if inp["account_type"] == "free":
        flags.append({
            "code": "free_limit",
            "message": "Free accounts get ~5 personalised connection "
                       "notes a month — spend them on best-fit "
                       "prospects.",
            "fix": "Send the strongest note first; save the rest for "
                   "next month."})
    flags.append({
        "code": "automation_warning",
        "message": "Send manually — LinkedIn restricts automation and "
                   "bulk sending; personalised notes only, a few a day.",
        "fix": "Copy a note, paste it in LinkedIn yourself, and wait "
               "for the accept before sending the DM."})
    return flags


def _timing(inp):
    return {
        "send_window": "Tue–Thu, 9–11am in the prospect's timezone — "
                       "highest accept rates; avoid weekends.",
        "follow_up": "Send the follow-up DM 4–5 days after the "
                     "accept if there's no reply.",
        "nudge": "Send the final nudge about a week after the "
                 "follow-up, then stop — no more chasing.",
        "note_limit_note":
            "Free account: 200 characters per note, ~5 personalised "
            "notes/month. Premium: 300 characters per note."
            if inp["account_type"] == "free" else
            "Premium account: 300 characters per note.",
    }


# ---------------------------------------------------------------- generate
def generate(inp):
    notes = _build_notes(inp)
    dms = _build_dms(inp)
    scores = [m["score"]["total"] for m in notes + dms]
    overall = round(sum(scores) / len(scores)) if scores else 0
    return {
        "prospect": {"first_name": inp["first_name"],
                     "role": inp["role"], "company": inp["company"]},
        "goal": inp["goal"], "tone": inp["tone"],
        "account_type": inp["account_type"],
        "note_limit": inp["note_limit"],
        "notes": notes, "dms": dms,
        "score": overall, "grade": grade(overall),
        "flags": _flags(inp, notes, dms),
        "timing": _timing(inp),
        "llm_used": False,
    }


# ---------------------------------------------------------------- polish
def _content_words(text):
    words = re.findall(r"[A-Za-z][A-Za-z\-']{3,}", text.lower())
    return {w for w in words if w not in _STOPWORDS}


def _unit_ok(old, new, kind, inp):
    """Strict per-message validation for an LLM-polished message."""
    if not isinstance(new, str):
        return False
    new = new.strip()
    limit = inp["note_limit"] if kind == "note" else 700
    if len(new) < 10 or len(new) > limit:
        return False
    if kind == "note" and len(new) > inp["note_limit"]:
        return False
    # first name must survive
    if inp["first_name"].lower() not in new.lower():
        return False
    # numbers / months must not be invented (set difference)
    if set(_NUMBER_RE.findall(new)) - set(_NUMBER_RE.findall(old)):
        return False
    if {m.lower() for m in _MONTH_RE.findall(new)} - \
            {m.lower() for m in _MONTH_RE.findall(old)}:
        return False
    # no new URLs / emails
    if set(_URL_RE.findall(new)) - set(_URL_RE.findall(old)):
        return False
    if set(_EMAIL_FIND_RE.findall(new)) - \
            set(_EMAIL_FIND_RE.findall(old)):
        return False
    # pitch discipline
    if kind == "note" and any(r.search(new) for r in _PITCH_RES):
        return False
    if kind == "dm" and any(r.search(new) for r in _HARD_SELL_RES):
        return False
    # reason grounding: at least half the reason's content words
    if kind == "note" and inp["why_detail"]:
        want = _content_words(inp["why_detail"])
        if want:
            have = _content_words(new)
            need = max(1, (len(want) + 1) // 2)
            if len(want & have) < need:
                return False
    # a DM must keep a question / next step
    if kind == "dm" and not any(r.search(new) for r in _ASK_RES):
        return False
    # no echo of the original
    if difflib.SequenceMatcher(None, old.lower(),
                               new.lower()).ratio() >= 0.90:
        return False
    # no prompt leak
    low = new.lower()
    if any(w in low for w in _PROMPT_LEAK_WORDS):
        return False
    # no AI tells
    if any(r.search(new) for r in _AI_TELL_RES):
        return False
    return True


def validate_polish(reply, result, inp):
    """Strictly validate an LLM polish of the 6 messages.
    Returns (new_result, units_used). A bad message falls
    back silently to its rule text."""
    if not isinstance(result, dict) or "notes" not in result \
            or "dms" not in result:
        return result, 0
    if not isinstance(reply, str):
        return result, 0
    try:
        data = json.loads(reply)
        if isinstance(data, str):
            data = json.loads(data)  # double-encoded JSON
        if isinstance(data, dict) and "messages" in data:
            data = data["messages"]
        if isinstance(data, dict):
            new_notes = list(data.get("notes") or [])
            new_dms = list(data.get("dms") or [])
        elif isinstance(data, list):
            new_notes, new_dms = data[:3], data[3:6]
        else:
            return result, 0
    except (json.JSONDecodeError, TypeError, AttributeError):
        m = re.search(r"\{.*\}", reply, re.S)
        if not m:
            return result, 0
        try:
            data = json.loads(m.group(0))
            if not isinstance(data, dict):
                return result, 0
            new_notes = list(data.get("notes") or [])
            new_dms = list(data.get("dms") or [])
        except (json.JSONDecodeError, TypeError):
            return result, 0
    if len(new_notes) != 3 or len(new_dms) != 3:
        return result, 0
    used = 0
    out = json.loads(json.dumps(result))  # deep copy
    for i, (old, new) in enumerate(
            zip([n["text"] for n in result["notes"]], new_notes)):
        if not _unit_ok(old, new, "note", inp):
            continue
        new = new.strip()
        out["notes"][i]["text"] = new
        out["notes"][i]["chars"] = len(new)
        out["notes"][i]["truncated"] = False
        out["notes"][i]["score"] = _score_message(
            new, "note", inp, False)
        used += 1
    for i, (old, new) in enumerate(
            zip([d["text"] for d in result["dms"]], new_dms)):
        if not _unit_ok(old, new, "dm", inp):
            continue
        new = new.strip()
        out["dms"][i]["text"] = new
        out["dms"][i]["chars"] = len(new)
        out["dms"][i]["truncated"] = False
        out["dms"][i]["score"] = _score_message(
            new, "dm", inp, False,
            dm_kind=out["dms"][i].get("kind"))
        used += 1
    if used:
        scores = [m["score"]["total"]
                  for m in out["notes"] + out["dms"]]
        out["score"] = round(sum(scores) / len(scores))
        out["grade"] = grade(out["score"])
        out["llm_used"] = True
    return out, used


# ---------------------------------------------------------------- export
def _check_message(m):
    if not isinstance(m, dict) or not isinstance(m.get("text"), str) \
            or not isinstance(m.get("score"), dict):
        raise ValueError("malformed message")
    return m


def export_text(result, fmt):
    """md / txt full outreach pack for a stored result."""
    if not isinstance(result, dict) or "notes" not in result:
        raise ValueError("malformed result")
    notes = [_check_message(m) for m in result["notes"]]
    dms = [_check_message(m) for m in result["dms"]]
    p = result.get("prospect") or {}
    title = "LinkedIn outreach — %s @ %s" % (
        p.get("first_name", "?"), p.get("company", "?"))
    if fmt == "md":
        lines = ["# %s" % title, "",
                 "Overall score: **%s/100 (grade %s)**"
                 % (result.get("score", 0), result.get("grade", "?")),
                 "Goal: %s · Tone: %s · Account: %s (%d-char notes)"
                 % (result.get("goal", "?"), result.get("tone", "?"),
                    result.get("account_type", "?"),
                    result.get("note_limit", 0)),
                 "",
                 "## Connection notes (send manually — no automation)",
                 ""]
        for n in notes:
            lines += ["### %s — %d/%d chars — %d/100 (grade %s)"
                      % (n.get("label", "Note"), n.get("chars", 0),
                         n.get("limit", 0),
                         n["score"].get("total", 0),
                         n["score"].get("grade", "?")),
                      "", "> %s" % n["text"], ""]
        lines += ["## Direct messages", ""]
        for d in dms:
            lines += ["### %s — %d chars — %d/100 (grade %s)"
                      % (d.get("label", "DM"), d.get("chars", 0),
                         d["score"].get("total", 0),
                         d["score"].get("grade", "?")),
                      "", "%s" % d["text"], ""]
        lines += ["## Flags", ""]
        for f in result.get("flags", []):
            lines.append("- **%s**: %s (Fix: %s)"
                         % (f.get("code", ""), f.get("message", ""),
                            f.get("fix", "")))
        lines += ["", "## Timing", ""]
        for k, v in (result.get("timing") or {}).items():
            lines.append("- %s: %s" % (k.replace("_", " "), v))
        lines += ["",
                  "_Send manually — LinkedIn restricts automation. "
                  "Free accounts: ~5 personalised notes/month._"]
        return "\n".join(lines)
    if fmt == "txt":
        lines = [title.upper(), "=" * len(title), "",
                 "Overall score: %s/100 (grade %s)"
                 % (result.get("score", 0), result.get("grade", "?")),
                 "Goal: %s | Tone: %s | Account: %s (%d-char notes)"
                 % (result.get("goal", "?"), result.get("tone", "?"),
                    result.get("account_type", "?"),
                    result.get("note_limit", 0)),
                 "", "CONNECTION NOTES (send manually)", ""]
        for n in notes:
            lines += ["[%s] %d/%d chars, %d/100 (grade %s)"
                      % (n.get("label", "Note"), n.get("chars", 0),
                         n.get("limit", 0),
                         n["score"].get("total", 0),
                         n["score"].get("grade", "?")),
                      n["text"], ""]
        lines += ["DIRECT MESSAGES", ""]
        for d in dms:
            lines += ["[%s] %d chars, %d/100 (grade %s)"
                      % (d.get("label", "DM"), d.get("chars", 0),
                         d["score"].get("total", 0),
                         d["score"].get("grade", "?")),
                      d["text"], ""]
        lines += ["FLAGS", ""]
        for f in result.get("flags", []):
            lines.append("- %s: %s (Fix: %s)"
                         % (f.get("code", ""), f.get("message", ""),
                            f.get("fix", "")))
        lines += ["", "TIMING", ""]
        for k, v in (result.get("timing") or {}).items():
            lines.append("- %s: %s" % (k.replace("_", " "), v))
        lines += ["",
                  "Send manually — LinkedIn restricts automation. "
                  "Free accounts: ~5 personalised notes/month."]
        return "\n".join(lines)
    raise ValueError("unknown format")

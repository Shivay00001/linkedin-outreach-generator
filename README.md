# LinkedIn Outreach Generator

Prospect + one specific reason → 3 LinkedIn connection-note variants that
actually fit LinkedIn's character limit (200 free / 300 Premium), plus the
after-accept DM, a follow-up DM and a final nudge — each with a 0–100
message score (6 visible factors: specific reason, first name, no pitch in
note, clear ask, length fit, clean wording), flags with fixes, and timing
guidance (best send window, follow-up and nudge cadence).

**The discipline it enforces:** a connection note must NEVER carry a pitch —
pitching in the note hurts acceptance. The pitch lives only in the
after-accept DM. **Send manually** — LinkedIn restricts automation and bulk
sending. Free accounts get ~5 personalised connection notes a month.

## Run it

```bash
python3 app.py            # http://localhost:8000
PORT=9001 python3 app.py  # custom port
```

Stdlib only — no pip installs, no signup, no credit card. Packs you save live
in `data/outreach.json` on your machine only; nothing is uploaded anywhere.

## Free LLM polish (optional)

The rule-based generator works fully with zero keys. To also polish the 6
messages with a free LLM, set one of these (free tiers, no card):

| Provider | Env vars |
|---|---|
| Groq (free tier) | `LLM_PROVIDER=groq` `LLM_MODEL=llama-3.3-70b-versatile` `LLM_API_KEY=...` |
| Gemini (free tier) | `LLM_PROVIDER=gemini` `LLM_MODEL=gemini-2.5-flash` `LLM_API_KEY=...` |
| Mistral (free tier) | `LLM_PROVIDER=mistral` `LLM_MODEL=mistral-small-latest` `LLM_API_KEY=...` |
| Ollama (local) | `LLM_PROVIDER=ollama` `LLM_MODEL=qwen2.5:7b` (no key needed) |

The polish rewrites the 6 messages only, and is strictly validated per
message: same count/order, notes stay inside the character limit, first name
kept, reason grounded in your own words, no pitch in notes, no new
numbers/URLs/emails, no echo, no prompt leak, no AI tells. A bad message
falls back silently to the rule-based text. Scores, flags and timing are
never polished.

## What it generates

- **3 connection-note variants** (warm / professional / direct), each
  hard-clamped to the note limit with a live character count.
- **3 DMs**: after-accept (value + one soft ask), follow-up (4–5 days),
  final nudge (a week later, then stop).
- **Score 0–100 per message** across 6 factors: specific reason (20),
  first name (10), pitch discipline (15), clear ask (15), length fit (20),
  clean wording (20). Overall score = mean of the 6.
- **Flags** e.g. generic opener (no why-them detail), pitch language in
  your own inputs, note trimmed to fit, no offer/profile, free-account
  monthly limit, automation warning.
- **Exports**: Markdown, plain text, JSON.

## Tests

```bash
python3 test_sim.py   # offline engine tests (no network)
python3 test_live.py  # boots the real server, exercises it over HTTP
```

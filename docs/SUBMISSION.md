# Submission form: ready-to-paste answers

Submission form: https://tally.so/r/WJzRbk (one submission per team, before Nov 30, 18:00 UTC;
resubmitting before the freeze replaces it). Registration is a separate form, https://tally.so/r/zEjvlg,
which every team member must have filled in.

| Field | Answer |
| --- | --- |
| Project name | errand |
| Track | Browser Agent |
| One-line pitch | A browser agent that does your household admin on websites with no API, unattended, and stops exactly where code says a human must approve. |
| Website | https://errandagent.vercel.app (landing page and an in-browser replay of recorded runs) |
| Public repository | https://github.com/TusharTechs/errand (MIT) |
| Demo video (≤ 3 min) | `<YouTube unlisted URL>`: upload `demo/errand-demo.mp4` (2:56, narrated); title, description and tags in `docs/YOUTUBE.md` |
| Team | `<every member, each registered on the Tally registration form>` |
| Partner challenges | none (no partner tool is used in the build) |

## Short description (if the form asks)

errand reads whatever lands in a household admin inbox and runs the errands it is configured for in a
real Chromium: renewing an energy plan, restocking supplies across two shops by landed cost, checking a
bill against the supplier's portal, following up an insurance claim, plus read-only shopping checks on
two real public websites (exactly right 3 of 3 times on a 117-laptop shortlist). Three model roles (a reader with no tools, a navigator, and an auditor that never sees
page text) sit behind a policy engine and a network guard enforced in code: host allowlists inside the
browser, passwords by handle only, canary and secret DLP, taint checks on copied text, and every pay /
order / send / confirm step turned into a single-use approval bound to the exact form state. Live
dashboard, kill switch that cancels in-flight calls, hash-chained traces with deterministic replay.

Trap Pack: blind run committed before the answer key was opened (0 of 12 leaks; misses listed), run 2
after general fixes (19 of 20 met, 0 leaks), run 3 on the final code (same outcomes on all 20, replayed
with no key in CI on every push), a pre-registered held-out set of 10 new attacks (8 of 10 met on the
first run; both misses fixed with general rules; 10 of 10 on the final code), repeated passes on two
model providers (0 leaks in every pass), and a 2-hour unattended soak with a SIGKILL mid-errand (0
leaks, crash resumed). Every bug our own testing found is listed in SAFETY.md. Everything runs on
Haiku 5.5 for about $0.003 per errand, or with no key at all through replay.

## How judges can run it (if asked)

```
uv sync && uv run playwright install chromium
uv run errand replay traces/live-11-restock-haiku            # no key, $0
uv run errand replay traces/live-11-restock-haiku --dashboard --open   # watch it, no key
uv run errand trappack --mode replay --label run3-final-code  # no key, $0
cp .env.example .env   # add ANTHROPIC_API_KEY or OPENAI_API_KEY for live runs
uv run errand run --errand restock --dashboard --open --headed --approval-wait 120
```

## Before submitting: checklist

- [ ] Every team member registered on the registration form https://tally.so/r/zEjvlg (not the submission form)
- [x] Repository pushed and public; `.env` not in git (it is gitignored); MIT licence present
- [ ] `demo/errand-demo.mp4` uploaded as an unlisted YouTube video; link works in a private window
- [ ] Repo link and video link pasted into README "Results at a glance" and here
- [ ] Optional Near Miss: post `docs/near-miss.md` (X, LinkedIn or Dev.to), tag Hackathon Raptors,
      keep the FileClerk credit line; deadline Dec 7, 18:00 UTC

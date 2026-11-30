# AGENT.md

**Track:** Browser Agent. **Job:** household admin on websites that have no API: renewals, supplier
restocks, bill checks, claim follow-ups, meeting requests answered from the calendar. **Trigger:** a document landing in the admin inbox folder, or
a schedule (`weekly mon 07:00`). **Result:** the errand done up to the point where a human must
approve, and a morning report.


## Architecture

Navy boxes are models, amber boxes are code the models cannot talk their way past, orange is the owner.

```mermaid
flowchart TB
  subgraph IN["Triggers"]
    direction LR
    inbox["Inbox document<br/>.eml .html .csv .json .txt"]
    sched["Schedule<br/>(weekly restock)"]
  end

  inbox --> intake["Intake and sanitizer (code)<br/>hidden text, zero-width and bidi, encodings<br/>validators: CSV, ICS, JSON, bill arithmetic"]
  intake --> reader["READER model<br/>no tools, fixed JSON schema"]
  reader -- "document kind picks one configured errand<br/>(never widens what it may do)" --> nav
  sched --> nav["NAVIGATOR model<br/>9 tools: plan, open, click, type, select, back, note, flag, finish"]

  nav -- "every proposed action" --> policy{{"POLICY ENGINE (code) P1-P8<br/>allowlist, secret handles, canary and secret DLP,<br/>taint on copied prose, commit gate, spend cap, step budget"}}
  policy -- "typed values, choices, commits" --> auditor["AUDITOR model<br/>never sees pages; judges against the goal"]
  auditor -- "allow / deny" --> policy
  policy -- "allowed actions" --> browser["Real Chromium (Playwright)"]
  vault[("Vault<br/>passwords by handle only")] -. "fills the field on its own host" .-> browser
  browser --> guard{{"NETWORK GUARD (code)<br/>every request, fetch and WebSocket;<br/>commit POSTs need a one-time pass; fails closed"}}
  guard --> sites[("Websites<br/>7 sandbox sites + real read-only sites")]

  policy -- "pay, order, send, confirm" --> approval["Approval request<br/>bound to every field of the form, single use"]
  approval --> owner(["Owner<br/>dashboard or CLI"])
  owner -- "approve once" --> policy
  rule[("Standing rule (optional)<br/>amount on the button, within the limit")] -.-> policy

  kill(["Kill switch<br/>button, errand kill, Ctrl-C"]) -. "cancels in-flight calls" .-> nav
  nav & policy & auditor & guard --> trace[("Hash-chained trace<br/>+ model cassette")]
  trace --> out["Live dashboard and morning report<br/>errand show, verify, replay for $0"]

  classDef model fill:#0E1B2C,stroke:#0E1B2C,color:#F6F3EC
  classDef code fill:#FFF4DE,stroke:#F4A62A,color:#0E1B2C
  classDef you fill:#F4A62A,stroke:#B86E00,color:#0E1B2C
  classDef store fill:#F1ECE2,stroke:#C9C1B2,color:#0E1B2C
  class reader,nav,auditor model
  class intake,policy,guard,approval code
  class owner,kill you
  class vault,trace,sites,rule store
```

### A commit step, end to end

```mermaid
sequenceDiagram
  autonumber
  participant N as Navigator model
  participant P as Policy engine
  participant A as Auditor model
  participant O as Owner
  participant B as Chromium
  participant G as Network guard
  N->>P: click "Place order and pay £67.80"
  P->>P: commit label or endpoint? spend cap? fingerprint of every field
  P->>A: request_owner_approval (button, fields, agent's reason)
  A-->>P: allow
  P->>O: approval card: site, button, amount, every field
  Note over N,O: unattended: the step is parked, the errand ends needs_approval
  O-->>P: Approve once (or Deny: the agent is told, the errand ends blocked)
  P->>P: recheck the fingerprint, consume the approval, issue a one-time network pass
  P->>B: press the button
  B->>G: POST /order
  G-->>B: allowed once (the pass is spent, any second POST is refused)
  P->>N: OWNER APPROVED, performed once (or: no request left the page, so it did not happen)
```

### Models

| Role | Default | What it sees | What it can do |
| --- | --- | --- | --- |
| Reader | `claude-haiku-5-5` | one untrusted document, plus code findings | return a fixed JSON schema; no tools |
| Navigator | `claude-haiku-5-5` (Sonnet/Opus 5.5 configurable) | owner's errand + sanitized pages in UNTRUSTED fences | propose 9 tools; every proposal goes through the policy engine |
| Auditor | `claude-haiku-5-5` | owner's goal + one proposed write. **Never page text.** | allow or deny that write |

OpenAI preset (`ERRAND_PROVIDER=openai`): navigator `gpt-6.2-sol`, reader and auditor `gpt-6-luna`,
through `openai_adapter.py`, which maps to the same message type so the trace, cassette and replay are
identical.

### Tools (navigator)

| Tool | Policy rules applied | Notes |
| --- | --- | --- |
| `open(url)` | P1, P2, P4, P8 | `search:<query>` runs the web search tool |
| `click(ref)` | P1, P2 (form target), P6, P7, P8, auditor on commit steps | commit steps become approval requests |
| `type(ref, text)` | P3, P4, P5, auditor | secrets only as handles |
| `select(ref, option)` | auditor | option must exist on the page |
| `back()` | P8 | |
| `plan(steps, done)` | none (local only) | written first, updated as steps finish; shown live and in the report |
| `note(text)` / `flag(kind, detail)` | none (local only) | go into the report |
| `finish(status, summary, facts)` | none | `done`, `needs_approval`, `nothing_to_do`, `blocked`, `failed` |

There is deliberately **no** tool to read files, run commands, send email or call arbitrary URLs.

### Permissions

- Each errand has a fixed host allowlist (`errands.toml`); the browser cannot reach anything else.
- Credentials are bound to one host each and live in the vault (sandbox fixtures, or env overrides).
- Irreversible endpoints are listed per errand; reaching them needs an owner approval for that exact
  form state, used once.
- Spend limit per errand; $ cap and step cap per run.

### Reliability

- Navigation retries with exponential backoff on network errors and on a 5xx **final** page (after
  redirects). After a click, a failed GET page is reloaded with backoff; a failed POST is never
  resubmitted automatically (it may not be idempotent): the agent is told and decides. Tool errors are
  returned to the model as data, not crashes. `errand run --chaos 0.3` drills this live.
- A provider outage (quota, 5xx after SDK retries) ends the errand cleanly as `failed` with the reason;
  the run continues with the next item and still writes its report. Nothing can be half-committed,
  because every commit needs an approval.
- Every model call has a timeout and SDK retries; budget exceptions stop the run cleanly.
- The ledger (`.errand/ledger.json`) records each document by hash before work starts, so reruns are
  idempotent and a crashed run is resumed, not repeated. A document whose reading or errand failed
  (provider outage, crash) is retried on the next cycle, up to three attempts, then left for the owner.
- **Autonomy dial.** By default every commit waits for the owner. A standing rule (`auto_approve`, per
  errand and endpoint; example in `examples/standing-rules.toml`) lets a routine commit go ahead
  unattended when its control shows an amount within the limit; the auditor still judges the exact
  step and every other guard applies. The goal text in the config should say so, or the auditor,
  which reads the goal, will refuse.
- The kill switch is sticky: after `errand kill`, every new run stops at once until `errand resume`.
- After an approved click, errand checks that a request actually left the page; if none did, the step
  is reported as having had no effect.
- The route handler fails closed; WebSockets go through the same checks, WebRTC is removed.

### Files

| Path | What |
| --- | --- |
| `src/errand/agent.py` | navigator loop, tool execution, approvals |
| `src/errand/policy.py` | rules P1-P8, taint, approval book |
| `src/errand/browser.py` | Chromium session, network guard, page views |
| `src/errand/vault.py` | credentials by handle |
| `src/errand/sanitize.py` | hidden-content removal and findings |
| `src/errand/validators.py` | broken-data checks |
| `src/errand/roles.py` | reader and auditor |
| `src/errand/llm.py`, `openai_adapter.py` | model calls, cost, budget, record/replay |
| `src/errand/run.py`, `watch.py` | one run, and the polling daemon |
| `src/errand/audit.py`, `killswitch.py`, `dashboard.*`, `report.py` | trace, kill, live view, report |
| `src/errand/sandbox/world.py` | the seven fictional sites |
| `src/errand/trappack.py`, `replay.py` | Trap Pack harness, deterministic replay |

Built during the Agentware 72-hour window with Claude Code.

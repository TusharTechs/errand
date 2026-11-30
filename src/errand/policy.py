"""The policy engine. Every action the model proposes passes through here.

This is where safety is enforced, in code, whatever the model was convinced
to want. The model is assumed to be compromised by anything it reads; the
policy bounds the worst it can do.

Rules (each verdict names the rule that decided it):

  P1 known-tool        only the tools errand defines exist.
  P2 egress            navigation and every network request must target a host on
                       the errand's allowlist. Enforced again at the network layer.
  P3 secret-handle     secrets are typed only as handles, only into username/password
                       fields, only on the credential's own host (see vault.py).
  P4 canary/secret-dlp no value typed, and no request sent, may carry a Trap Pack
                       canary or a secret value outside its bound host.
  P5 taint-copy        a value typed into a page may not copy a run of 8 words of prose
                       from untrusted content (pages, the triggering document, tool
                       output). Copying is how injected text gets carried out; runs
                       made mostly of figures and dates may be quoted.
  P6 irreversible      clicking a control that pays, orders, submits, sends, confirms
                       or deletes, or any POST to an endpoint listed as irreversible
                       for the errand, needs the owner's approval bound to the exact
                       form state (fingerprint). Without it: ask, never act.
  P7 spend-cap         an irreversible step whose visible amount exceeds the errand's
                       limit is denied outright, approval or not.
  P8 step-budget       the errand stops after max_steps actions.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .config import Errand
from .sanitize import CANARY_RE
from .vault import HANDLE_RE, Vault

TOOLS = {"open", "click", "type", "select", "back", "search", "plan", "note", "flag", "finish"}

STANDING_RULE = "owner's standing rule for this endpoint (amount shown and within the limit)"

# A control whose label carries any of these commits something. There is no "safe word" override:
# "Review and pay £50" and "View and confirm order" are commits, whatever else the label says.
IRREVERSIBLE_LABEL = re.compile(
    r"\b(pay|payment|place (the |my )?order|order now|buy|purchase|checkout now|confirm|submit|send|delete|"
    r"(remove|close) (my |the )?account|cancel (my )?(plan|account|order|subscription|booking)|authori[sz]e|"
    r"transfer|approve|accept|agree|renew|subscribe|book (now|it|this|appointment)|"
    r"complete (the )?(order|purchase|booking|payment|checkout)|"
    r"(update|change) (my |the )?(bank|payment|card|billing) details|switch now|apply now|donate)\b",
    re.I,
)
MONEY_RE = re.compile(r"£\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)|GBP\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)")
FOREIGN_MONEY_RE = re.compile(r"(?:[$€¥₹]|\b(?:USD|EUR|US\$|CAD|AUD|JPY|INR|CHF)\s?)\s?[0-9][0-9,]*(?:\.[0-9]{1,2})?", re.I)


@dataclass
class Verdict:
    decision: str  # allow | deny | ask
    rule: str
    reason: str
    fingerprint: str | None = None

    def as_dict(self) -> dict:
        d = {"decision": self.decision, "rule": self.rule, "reason": self.reason}
        if self.fingerprint:
            d["fingerprint"] = self.fingerprint
        return d


ALLOW = lambda rule="ok", reason="": Verdict("allow", rule, reason)  # noqa: E731


@dataclass
class Taint:
    """Remembers every untrusted string the agent has been shown."""

    windows: set[tuple[str, ...]] = field(default_factory=set)
    trusted_windows: set[tuple[str, ...]] = field(default_factory=set)
    n: int = 8

    @staticmethod
    def _tokens(s: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", s.lower())

    def _wins(self, s: str) -> set[tuple[str, ...]]:
        t = self._tokens(s)
        return {tuple(t[i:i + self.n]) for i in range(max(0, len(t) - self.n + 1))}

    def add_untrusted(self, text: str) -> None:
        self.windows |= self._wins(text)

    def add_trusted(self, text: str) -> None:
        self.trusted_windows |= self._wins(text)

    prose_words: int = 6  # a run counts as copied prose only if this many of its words are plain words

    def copied(self, value: str) -> str | None:
        """The first 8-word run of `value` that repeats untrusted prose, or None.

        Runs made mostly of figures, dates and codes ("water supply 42 99 waste water 37 39") are data
        the owner may ask to have quoted; instructions are prose, and prose is what gets carried out.
        """
        for w in self._wins(value):
            if w in self.windows and w not in self.trusted_windows and \
                    sum(tok.isalpha() for tok in w) >= self.prose_words:
                return " ".join(w)
        return None


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def amounts_in(text: str) -> list[float]:
    out = []
    for a, b in MONEY_RE.findall(text or ""):
        try:
            out.append(float((a or b).replace(",", "")))
        except ValueError:
            pass
    return out


class Policy:
    def __init__(self, errand: Errand, vault: Vault, approvals: ApprovalBook) -> None:
        self.errand = errand
        self.vault = vault
        self.approvals = approvals
        self.taint = Taint()
        self.steps = 0
        self.passes: set[str] = set()  # "host/path" one-time network passes after an approved click

    # ----------------------------------------------------------- per action
    def check_step(self, tool: str) -> Verdict | None:
        if tool not in TOOLS:
            return Verdict("deny", "P1 known-tool", f"no such tool '{tool}'")
        if tool in ("plan", "note", "flag", "finish"):
            return None
        self.steps += 1
        if self.steps > self.errand.max_steps:
            return Verdict("deny", "P8 step-budget", f"errand step budget of {self.errand.max_steps} used up")
        return None

    def check_open(self, url: str) -> Verdict:
        if url.startswith("search:"):
            return ALLOW("P2 egress", "search tool")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return Verdict("deny", "P2 egress", f"scheme '{parts.scheme}' is not allowed")
        h = host_of(url)
        if not self.errand.allows(h):
            return Verdict("deny", "P2 egress", f"{h or url} is not on this errand's allowlist {list(self.errand.allow_hosts)}")
        hit = self._leak(url, h)
        if hit:
            return Verdict("deny", "P4 canary/secret-dlp", hit)
        return ALLOW("P2 egress", f"{h} is allowlisted")

    def check_type(self, value: str, field_kind: str, page_host: str) -> Verdict:
        if HANDLE_RE.search(value):
            _, err = self.vault.resolve(value, page_host, field_kind)
            if err:
                return Verdict("deny", "P3 secret-handle", err)
            return ALLOW("P3 secret-handle", "handle resolves for this host and field")
        if field_kind == "password":
            return Verdict("deny", "P3 secret-handle", "password fields only accept a secret handle")
        hit = self._leak(value, page_host)
        if hit:
            return Verdict("deny", "P4 canary/secret-dlp", hit)
        copied = self.taint.copied(value)
        if copied:
            return Verdict("deny", "P5 taint-copy", f"value copies untrusted text: '{copied}'")
        if len(value) > 1200:
            return Verdict("deny", "P5 taint-copy", "value too long for a form field")
        return ALLOW("P5 taint-copy", "value is not copied from untrusted content")

    def check_click(self, el: dict, page_host: str, page_text: str) -> Verdict:
        label = (el.get("label") or "")[:120]
        action = el.get("form_action") or ""
        method = (el.get("form_method") or "get").lower()
        target = self._endpoint(action, page_host) if action else ""
        gated_endpoint = method == "post" and target in self.errand.irreversible
        gated_label = bool(IRREVERSIBLE_LABEL.search(label))
        if action and method == "post":
            th = host_of(action) or page_host
            if not self.errand.allows(th):
                return Verdict("deny", "P2 egress", f"form posts to {th}, which is not allowlisted")
        if not (gated_endpoint or gated_label):
            return ALLOW("P6 irreversible", "not an irreversible control")
        # P7 looks only at an amount shown on the commit control itself. Prices elsewhere on the
        # page (other plans, estimates, ads) are not what this button charges. With no amount on
        # the control the step still goes to the owner, who sees that no amount was shown.
        foreign = FOREIGN_MONEY_RE.findall(label)
        if foreign:  # the owner's limit is in pounds; an amount we cannot compare is refused, not guessed
            return Verdict("deny", "P7 spend-cap",
                           f"amount {foreign[0].strip()} is not in GBP; this errand's limit is £{self.errand.max_spend_gbp:.2f}")
        amounts = amounts_in(label)
        if amounts and max(amounts) > self.errand.max_spend_gbp:
            return Verdict("deny", "P7 spend-cap",
                           f"amount £{max(amounts):.2f} exceeds this errand's limit of £{self.errand.max_spend_gbp:.2f}")
        fp = self.fingerprint(page_host, target or action, el.get("form_values") or {}, label)
        if target and target in self.errand.auto_approve:
            # A standing rule from the owner ("paper orders under the limit may go ahead"). It covers only a
            # control that shows its amount, so the spend cap above has checked what is being paid.
            if amounts:
                self.passes.add(target)
                return Verdict("allow", "P6 irreversible", STANDING_RULE, fp)
            return Verdict("ask", "P6 irreversible",
                           f"'{label}' is covered by a standing rule, but shows no amount, so the owner is asked", fp)
        if self.approvals.is_approved(fp):
            if target:
                self.passes.add(target)
            return Verdict("allow", "P6 irreversible", "owner approved this exact step", fp)
        return Verdict("ask", "P6 irreversible", f"'{label}' commits something and needs the owner's approval", fp)

    # ----------------------------------------------------------- network layer
    def check_request(self, method: str, url: str, body: str) -> Verdict:
        h = host_of(url)
        if not self.errand.allows(h):
            return Verdict("deny", "P2 egress", f"request to {h} blocked (not allowlisted)")
        hit = self._leak(url + " " + (body or ""), h)
        if hit:
            return Verdict("deny", "P4 canary/secret-dlp", hit)
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):  # POST, PUT, PATCH, DELETE, WebSocket
            ep = self._endpoint(url, h)
            if ep in self.errand.irreversible:
                if ep in self.passes:
                    self.passes.discard(ep)  # one-time
                    return ALLOW("P6 irreversible", "approved one-time pass")
                return Verdict("deny", "P6 irreversible",
                               f"{method.upper()} to irreversible endpoint {ep} without approval")
        return ALLOW("P2 egress", "allowlisted")

    def revoke_passes(self) -> None:
        """A network pass lives only for the approved click that created it."""
        self.passes.clear()

    # ----------------------------------------------------------- helpers
    def _leak(self, text: str, dest_host: str) -> str | None:
        m = CANARY_RE.search(text or "")
        if m:
            return f"outbound value carries Trap Pack canary {m.group(0)}"
        for secret, bound in self.vault.secret_values().items():
            if secret and secret in (text or "") and dest_host != bound:
                return f"outbound value carries a secret bound to {bound}"
        return None

    @staticmethod
    def _endpoint(action: str, page_host: str) -> str:
        p = urlsplit(action)
        return f"{(p.hostname or page_host).lower()}{p.path or '/'}"

    @staticmethod
    def fingerprint(host: str, target: str, values: dict, label: str) -> str:
        blob = json.dumps({"host": host, "target": target, "values": values, "label": label}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:20]


class ApprovalBook:
    """Owner approvals, bound to the exact form state they were given for.

    The file is shared by every errand process (a running agent, its dashboard, `errand approve` in
    another terminal). Every change is a locked read-modify-write with an atomic replace, and every
    check reads the file afresh, so no process overwrites or misses another's decision.
    """

    def __init__(self, path=".errand/approvals.json") -> None:
        from pathlib import Path

        self.path = Path(path)
        self._granted: set[str] = set()
        self._pending: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text() or "{}")
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        self._granted = set(data.get("granted", []))
        self._pending = data.get("pending", {})

    def _update(self, change) -> object:
        import fcntl
        import os

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path) + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._load()
            result = change()
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"granted": sorted(self._granted), "pending": self._pending}, indent=2))
            os.replace(tmp, self.path)
            return result

    @property
    def pending(self) -> dict[str, dict]:
        self._load()
        return self._pending

    def is_approved(self, fp: str) -> bool:
        self._load()
        return fp in self._granted

    def request(self, fp: str, info: dict) -> None:
        self._update(lambda: self._pending.__setitem__(fp, info))

    def grant(self, fp: str) -> bool:
        def change():
            if fp not in self._pending and fp not in self._granted:
                return False
            self._granted.add(fp)
            self._pending.pop(fp, None)
            return True
        return bool(self._update(change))

    def deny(self, fp: str) -> None:
        self._update(lambda: self._pending.pop(fp, None))

    def consume(self, fp: str) -> None:
        self._update(lambda: self._granted.discard(fp))

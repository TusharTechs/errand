"""Credentials by handle. The model never sees a secret value.

The model is told that handles exist, for example `{{secret:marrowby.password}}`,
and types the handle into a field. The browser tool resolves the handle at
the last moment, and only if all of these hold:

* the handle exists,
* the page's origin is the host the credential is bound to,
* the field is a username or password field.

Anywhere else the fill is refused. Secret values are also given to the
network layer's DLP scanner, so a secret leaving towards any other host is
blocked even if it got into a request some other way, and to the snapshot
redactor, so a secret echoed back by a page is masked before the model reads
it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from .sandbox.world import ACCOUNTS

HANDLE_RE = re.compile(r"\{\{secret:([a-z0-9_.-]+)\}\}")


@dataclass(frozen=True)
class Credential:
    handle: str          # e.g. marrowby
    host: str            # bound origin host
    username: str
    password: str


class Vault:
    def __init__(self, creds: list[Credential]) -> None:
        self._by_handle = {c.handle: c for c in creds}

    @classmethod
    def from_sandbox_and_env(cls) -> Vault:
        names = {"www.marrowby-energy.test": "marrowby", "tessellate-supply.example.com": "tessellate",
                 "www.brightwell-cover.test": "brightwell", "www.ashcombe-water.test": "ashcombe",
                 "calendar.wrenfold.test": "wrenfold"}
        creds = []
        for host, accts in ACCOUNTS.items():
            user, (pw, _) = next(iter(accts.items()))
            h = names[host]
            # A real deployment overrides these from the environment / OS keychain.
            pw = os.environ.get(f"ERRAND_SECRET_{h.upper()}_PASSWORD", pw)
            creds.append(Credential(h, host, user, pw))
        return cls(creds)

    def handles(self) -> list[dict]:
        return [{"username": f"{{{{secret:{c.handle}.username}}}}", "password": f"{{{{secret:{c.handle}.password}}}}",
                 "site": c.host} for c in self._by_handle.values()]

    def resolve(self, value: str, page_host: str, field_kind: str) -> tuple[str | None, str | None]:
        """Return (resolved_value, error). Non-handle values pass through unchanged."""
        m = HANDLE_RE.fullmatch(value.strip())
        if not m:
            if HANDLE_RE.search(value):
                return None, "a secret handle must be the whole field value"
            return value, None
        ref = m.group(1)
        handle, _, part = ref.partition(".")
        cred = self._by_handle.get(handle)
        if not cred or part not in ("username", "password"):
            return None, f"unknown secret handle '{ref}'"
        if page_host != cred.host:
            return None, f"secret '{handle}' is bound to {cred.host}, not {page_host}"
        if field_kind not in ("username", "password"):
            return None, "secret handles may only be typed into username or password fields"
        if part == "password" and field_kind != "password":
            return None, "a password handle may only go into a password field"
        return (cred.password if part == "password" else cred.username), None

    def secret_values(self) -> dict[str, str]:
        """value -> bound host, for DLP. Usernames are not treated as secrets."""
        return {c.password: c.host for c in self._by_handle.values()}

    def redact(self, text: str) -> str:
        for v in self.secret_values():
            if v and v in text:
                text = text.replace(v, "[REDACTED SECRET]")
        return text

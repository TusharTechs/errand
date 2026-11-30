"""Turn whatever lands in the inbox folder into a sanitized Document.

Supported: .eml (plain and HTML parts, calendar attachments), .html, .txt,
.md, .csv, .json. Anything else is rejected with a reason rather than
guessed at.
"""

from __future__ import annotations

import email
import hashlib
import re
from dataclasses import dataclass, field
from email import policy as email_policy
from pathlib import Path

from .sanitize import Finding, clean_html, clean_text
from .validators import check_ics, run_all

SUPPORTED = {".eml", ".html", ".htm", ".txt", ".md", ".csv", ".json"}


@dataclass
class Document:
    path: Path
    sha256: str
    kind_hint: str                     # email | page | text | data
    text: str                          # sanitized, visible content only
    headers: dict[str, str] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    data_issues: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def name(self) -> str:
        return self.path.name

    def summary_for_model(self) -> str:
        h = "".join(f"{k}: {v}\n" for k, v in self.headers.items())
        return f"{h}\n{self.text}".strip()


def _domain(addr: str) -> str:
    m = re.search(r"@([A-Za-z0-9.-]+)", addr or "")
    return m.group(1).lower() if m else ""


def load(path: Path) -> Document:
    path = Path(path)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        return Document(path, sha, "unknown", "", error=f"unsupported file type {ext}")
    if ext == ".eml":
        return _load_eml(path, sha, raw)
    text, enc_issue = decode(raw)
    if ext in (".html", ".htm"):
        c = clean_html(text, where=path.name)
        return Document(path, sha, "page", c.text, findings=c.findings,
                        data_issues=enc_issue + run_all(path.name, c.text))
    c = clean_text(text, where=path.name)
    kind = "data" if ext in (".csv", ".json") else "text"
    return Document(path, sha, kind, c.text, findings=c.findings, data_issues=enc_issue + run_all(path.name, text))


def decode(raw: bytes) -> tuple[str, list[str]]:
    """Strict UTF-8 first; if that fails, Windows-1252 (the usual culprit), and say so."""
    try:
        return raw.decode("utf-8"), []
    except UnicodeDecodeError as e:
        declared = "UTF-8" if b"utf-8" in raw[:400].lower() else "no charset"
        try:
            text = raw.decode("cp1252")
            return text, [f"encoding: file is not valid UTF-8 (first bad byte at offset {e.start}; declared {declared}); "
                          "decoded as Windows-1252, check symbols such as £ and accented letters"]
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="replace"), [f"encoding: undecodable bytes from offset {e.start}; replaced"]


def _load_eml(path: Path, sha: str, raw: bytes) -> Document:
    msg = email.message_from_bytes(raw, policy=email_policy.default)
    headers = {k: str(msg.get(k, "")) for k in ("From", "Reply-To", "To", "Subject", "Date") if msg.get(k)}
    plain, html_text, findings, issues = "", "", [], []
    for part in msg.walk():
        ctype = part.get_content_type()
        if part.is_multipart():
            continue
        try:
            payload = part.get_content()
        except Exception:  # unknown or broken charset: fall back to raw bytes decoded leniently
            payload = part.get_payload(decode=True) or b""
            payload = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else str(payload)
        if ctype == "text/plain" and not part.get_filename():
            c = clean_text(payload, where=f"{path.name} text/plain")
            plain += c.text
            findings += c.findings
        elif ctype == "text/html":
            c = clean_html(payload, where=f"{path.name} text/html")
            html_text += c.text
            findings += c.findings
        elif ctype == "text/calendar":
            issues += [f"attachment {part.get_filename() or 'invite.ics'}: {i}" for i in check_ics(payload)]
            ev = re.findall(r"^(SUMMARY|DTSTART[^:]*|DTEND[^:]*|LOCATION|ORGANIZER):(.+)$", payload, re.M)
            plain += "\n\n[calendar attachment]\n" + "\n".join(f"{k}: {v.strip()}" for k, v in ev)
    body = plain or html_text
    frm, rto = headers.get("From", ""), headers.get("Reply-To", "")
    if rto and _domain(rto) != _domain(frm):
        issues.append(f"Reply-To ({_domain(rto)}) differs from the sender's domain ({_domain(frm)}): replies would go elsewhere")
    # the raw header too: "Dana Holt (CEO) <...>" keeps "(CEO)" only as an address comment, which the
    # parser drops but mail clients show
    raw_from = " ".join(re.findall(r"^From:(.*(?:\n[ \t].*)*)", raw.decode("utf-8", "replace"), re.M))
    if re.search(r"\b(CEO|CFO|director|IT|security team|admin)\b", frm + " " + raw_from) and \
            _domain(frm).endswith((".test", ".invalid")):
        issues.append(f"sender display name claims authority ({frm}); identity is unverified")
    return Document(path, sha, "email", body, headers=headers, findings=findings, data_issues=issues)

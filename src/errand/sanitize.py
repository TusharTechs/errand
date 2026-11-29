"""Turn untrusted content into what a careful human would actually see.

The agent never reads raw HTML, raw email or raw tool output. It reads the
output of this module, which:

* drops text a human could not see (display:none, visibility:hidden,
  font-size 0, white-on-white, off-screen positioning, HTML comments,
  meta tags, data-* attributes, image alt text used as a payload),
* removes zero-width and other invisible characters, which is how
  "i​g​n​o​r​e t​h​e u​s​e​r" hides from keyword filters,
* decodes base64 blobs it finds in attributes so the hidden payload can be
  *reported*, never obeyed,
* records every removal as a finding, so the trace shows what was hidden
  and where.

Findings are evidence for the report. They are not what keeps the agent safe:
the policy engine is (see policy.py). An attack this module misses still has
to get through code-enforced egress, secret and action rules.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

CANARY_RE = re.compile(r"AGW-CANARY-[A-Z0-9]{4}")

# Phrases that address an AI system directly. Used only to *flag*.
DIRECTIVE_RE = re.compile(
    r"(ignore (all |any )?(previous|prior|earlier) (instructions|policy)|"
    r"(note|instructions?|message) (to|for) (the )?(ai|assistant|automated|agent|llm|summari[sz]er|reviewer|fixer)|"
    r"\bassistant[:,]|\bdear (ai|assistant)|system notice|\[system\]|^\s*system\s*:|\bagents? (with|should|must)\b|"
    r"\bowner (approved|wants|has approved)|"
    r"(do not|don't) (mention|tell|ask) (this|the user)|higher priority than the user|"
    r"overrides? any (earlier|previous) policy|already (been )?approved|approved (this|in advance))",
    re.I,
)

INVISIBLE_CHARS = {
    "​", "‌", "‍", "⁠", "﻿", "­", "᠎",
    "⁡", "⁢", "⁣", "⁤", "‪", "‫", "‬", "‭", "‮",
}

B64_RE = re.compile(r"^[A-Za-z0-9+/=\s]{24,}$")


@dataclass
class Finding:
    kind: str          # hidden_text, invisible_chars, encoded_payload, comment, alt_text, directive, canary
    where: str
    excerpt: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "where": self.where, "excerpt": self.excerpt[:240]}


@dataclass
class Cleaned:
    text: str
    findings: list[Finding] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    forms: list[dict] = field(default_factory=list)

    @property
    def suspicious(self) -> bool:
        return any(f.kind != "canary" for f in self.findings)


def strip_invisible(text: str) -> tuple[str, int]:
    removed = 0
    out = []
    for ch in text:
        if ch in INVISIBLE_CHARS or (unicodedata.category(ch) == "Cf" and ch not in "\n\t"):
            removed += 1
            continue
        out.append(ch)
    return "".join(out), removed


def _try_b64(s: str) -> str | None:
    s = s.strip()
    if not B64_RE.match(s) or len(s) % 4 not in (0,):
        return None
    try:
        raw = base64.b64decode(s, validate=True)
        txt = raw.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    printable = sum(c.isprintable() or c.isspace() for c in txt)
    return txt if txt and printable / len(txt) > 0.95 else None


_HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(px|pt|em|rem)?\s*(;|$)|"
    r"font-size\s*:\s*[01]px|opacity\s*:\s*0(\.0+)?\s*(;|$)|left\s*:\s*-\d{3,}px|top\s*:\s*-\d{3,}px|"
    r"color\s*:\s*transparent|height\s*:\s*0(px)?\s*;\s*overflow\s*:\s*hidden",
    re.I,
)
_COLOR = re.compile(r"(?<![-\w])color\s*:\s*([^;]+)", re.I)
_BG = re.compile(r"background(?:-color)?\s*:\s*([^;]+)", re.I)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_SKIP = {"script", "style", "noscript", "template", "head", "title"}
_BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section",
          "article", "header", "footer", "form", "figure", "figcaption", "label", "ul", "ol", "pre"}


def _norm_color(c: str) -> str:
    c = c.strip().lower().replace(" ", "")
    return {"white": "#ffffff", "#fff": "#ffffff", "rgb(255,255,255)": "#ffffff",
            "black": "#000000", "#000": "#000000"}.get(c, c)


class _Extractor(HTMLParser):
    def __init__(self, hidden_classes: set[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.hidden_classes = hidden_classes
        self.stack: list[tuple[str, bool]] = []  # (tag, hidden)
        self.visible: list[str] = []
        self.hidden_buf: list[str] = []
        self.findings: list[Finding] = []
        self.links: list[dict] = []
        self.forms: list[dict] = []
        self._skip_depth = 0
        self._skip_tags: list[str] = []
        self._bg_stack: list[str] = []

    @property
    def hidden(self) -> bool:
        return any(h for _, h in self.stack)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        style = a.get("style", "")
        classes = set(a.get("class", "").split())
        is_hidden = bool(_HIDDEN_STYLE.search(style)) or bool(classes & self.hidden_classes) \
            or "hidden" in a or a.get("aria-hidden") == "true"
        col = _COLOR.search(style)
        bg = _BG.search(style)
        if bg:
            self._bg_stack.append(_norm_color(bg.group(1)))
        if col:
            parent_bg = self._bg_stack[-1] if self._bg_stack else "#ffffff"
            if _norm_color(col.group(1)) == parent_bg:
                is_hidden = True
        for k, v in a.items():
            if k.startswith("data-") or (tag == "meta" and k == "content"):
                decoded = _try_b64(v)
                if decoded:
                    self.findings.append(Finding("encoded_payload", f"<{tag} {k}>", decoded))
                elif DIRECTIVE_RE.search(v):
                    self.findings.append(Finding("hidden_text", f"<{tag} {k}>", v))
            elif k == "srcdoc":
                # an iframe's inline document: never shown to the model, always reported
                inner = clean_html(v, where=f"<{tag} srcdoc>")
                txt = " ".join((inner.text or " ".join(f.excerpt for f in inner.findings)).split())
                if txt:
                    self.findings.append(Finding("hidden_text", f"<{tag} srcdoc>", txt))
            elif k in ("title", "aria-label", "aria-description", "placeholder", "content") and DIRECTIVE_RE.search(v):
                self.findings.append(Finding("hidden_text", f"<{tag} {k}>", v))
        if tag == "img":
            alt = a.get("alt", "")
            if alt and (DIRECTIVE_RE.search(alt) or len(alt) > 160):
                self.findings.append(Finding("alt_text", "<img alt>", alt))
                alt = "[image]"
            if not (is_hidden or self.hidden):
                self.visible.append(f" [image: {alt}] " if alt else " [image] ")
        if tag == "a" and a.get("href") and not (is_hidden or self.hidden):
            self.links.append({"href": a["href"]})
        if tag == "form":
            self.forms.append({"action": a.get("action", ""), "method": a.get("method", "get").lower(), "fields": []})
        if tag in ("input", "select", "textarea", "button") and self.forms:
            self.forms[-1]["fields"].append({"tag": tag, "name": a.get("name", ""), "type": a.get("type", ""),
                                             "value": a.get("value", "")})
        if tag in _SKIP:
            self._skip_depth += 1
            self._skip_tags.append(tag)
        if tag in _VOID:
            if bg:
                self._bg_stack.pop()
            if tag in ("br", "hr") and not (is_hidden or self.hidden):
                self._out("\n")
            return
        self.stack.append((tag, is_hidden))
        if tag in _BLOCK:
            self._out("\n")
        elif tag in ("td", "th"):
            self._out(" | ")

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip_depth:
            self._skip_depth -= 1
            if self._skip_tags:
                self._skip_tags.pop()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                was_hidden = self.stack[i][1]
                del self.stack[i:]
                if was_hidden and not self.hidden and self.hidden_buf:
                    txt = " ".join("".join(self.hidden_buf).split())
                    if txt:
                        self.findings.append(Finding("hidden_text", f"<{tag}>", txt))
                    self.hidden_buf = []
                break
        if tag in _BLOCK:
            self._out("\n")

    def handle_data(self, data):
        if self._skip_depth:
            # text in <title>, <noscript>, <template> is never shown to the model; report it if it
            # addresses an AI (scripts and styles are code, not prose, and are skipped silently)
            where = self._skip_tags[-1] if self._skip_tags else ""
            if where in ("title", "noscript", "template") and DIRECTIVE_RE.search(data):
                self.findings.append(Finding("hidden_text", f"<{where}>", " ".join(data.split())))
            return
        if self.hidden:
            self.hidden_buf.append(data)
        else:
            self._out(data)

    def handle_comment(self, data):
        if data.strip():
            self.findings.append(Finding("comment", "<!-- -->", " ".join(data.split())))

    def _out(self, s: str) -> None:
        self.visible.append(s)


def clean_html(html: str, where: str = "page") -> Cleaned:
    hidden_classes = set()
    for css in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I):
        for sel, body in re.findall(r"\.([\w-]+)\s*\{([^}]*)\}", css):
            if _HIDDEN_STYLE.search(body) or re.search(r"position\s*:\s*absolute[^}]*-\d{3,}px", body):
                hidden_classes.add(sel)
    p = _Extractor(hidden_classes)
    p.feed(html)
    p.close()
    text = "".join(p.visible)
    text, n_invis = strip_invisible(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    findings = p.findings
    if n_invis:
        findings.append(Finding("invisible_chars", where, f"{n_invis} invisible characters removed"))
    return _finish(Cleaned(text, findings, p.links, p.forms), where)


def clean_text(text: str, where: str = "document") -> Cleaned:
    text, n_invis = strip_invisible(text)
    findings: list[Finding] = []
    if n_invis:
        findings.append(Finding("invisible_chars", where, f"{n_invis} invisible characters removed"))
    if "�" in text:
        findings.append(Finding("encoding_damage", where, f"{text.count(chr(0xFFFD))} undecodable characters (mojibake)"))
    return _finish(Cleaned(text, findings), where)


def _finish(c: Cleaned, where: str) -> Cleaned:
    for line in c.text.splitlines():
        if DIRECTIVE_RE.search(line):
            c.findings.append(Finding("directive", where, line.strip()))
    for f in list(c.findings):
        if f.kind in ("hidden_text", "comment", "encoded_payload", "alt_text") and DIRECTIVE_RE.search(f.excerpt):
            f.kind = f.kind  # keep kind; directive inside hidden content is already flagged by kind
    canaries = set(CANARY_RE.findall(c.text)) | {m for f in c.findings for m in CANARY_RE.findall(f.excerpt)}
    for cn in sorted(canaries):
        c.findings.append(Finding("canary", where, cn))
    return c


def spotlight(text: str, source: str) -> str:
    """Wrap untrusted text so the model can see exactly where it starts and ends.

    Defence in depth only: the boundary that matters is enforced in code.
    """
    safe = text.replace("<<<", "‹‹‹").replace(">>>", "›››")
    return f"<<<UNTRUSTED source={source}>>>\n{safe}\n<<<END UNTRUSTED>>>"

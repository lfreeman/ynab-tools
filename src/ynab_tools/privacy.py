"""Finding the owner's private data in lines about to be committed or pushed.

Pure functions: the caller supplies the added lines (from a git diff) and the
private data (loaded by `config.load_private_data`). A finding names the file,
line and kind of match and never the matched text, because hook output ends up
in terminal scrollback and agent transcripts.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

# What counts as a real amount. Cents are strong evidence from $100 up; whole
# dollars only from $1,000 up, and never an exact multiple of $100 — made-up
# fixtures use round numbers on purpose, and small whole numbers (a line
# length, a day count) collide with category amounts by chance.
MIN_WITH_CENTS = 100_000
MIN_WHOLE_DOLLARS = 1_000_000
ROUND_MILLIUNITS = 100_000

CARD_WORDS = ("card", "ending", "acct", "account", "...")
CARD_WINDOW = 30

_NUMBER = re.compile(r"(?<![\w.])-?\$?\d+(?:[,_]\d+)*(?:\.\d+)?(?!\w)")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class PrivateData:
    """What must not leave the machine. `amounts` are absolute milliunits."""

    terms: list[str] = field(default_factory=list)
    card_last4: set[str] = field(default_factory=set)
    secrets: list[str] = field(default_factory=list)
    amounts: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    kind: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.kind}"


def added_lines(diff: str) -> list[tuple[str, int, str]]:
    """The `(path, new line number, text)` of every added line in a unified diff.

    Reads `+++ b/<path>` headers and `@@` hunk headers; removed and context
    lines are skipped. Works on `git diff` and `git log -p` output; in the
    latter, a line `commit <sha>` before each commit's diff prefixes its paths
    as `<sha>:<path>`, since line numbers then belong to that commit.
    """
    out, path, line, commit = [], "", 0, ""
    for raw in diff.splitlines():
        if raw.startswith("commit "):
            commit = raw.split()[1] + ":"
            continue
        if raw.startswith("+++ "):
            path = commit + (raw[6:] if raw.startswith("+++ b/") else raw[4:])
            continue
        hunk = _HUNK.match(raw)
        if hunk:
            line = int(hunk.group(1))
            continue
        if raw.startswith("+"):
            out.append((path, line, raw[1:]))
            line += 1
        elif raw.startswith(" "):
            line += 1
    return out


def amount_readings(token: str) -> set[int]:
    """Every absolute milliunit value `token` could mean.

    Written with `$`, `,` or a decimal point it is dollars. Digits alone, with or
    without `_` separators, are read both as milliunits (how code writes them)
    and as whole dollars.
    """
    text = token.lstrip("-")
    try:
        if "$" in text or "," in text or "." in text:
            return {abs(int(Decimal(text.replace("$", "").replace(",", "")) * 1000))}
        whole = int(text.replace("_", ""))
    except (InvalidOperation, ValueError):
        return set()
    return {whole, whole * 1000}


def _is_evidence(milliunits: int) -> bool:
    if milliunits % ROUND_MILLIUNITS == 0:
        return False
    if milliunits % 1000:
        return milliunits >= MIN_WITH_CENTS
    return milliunits >= MIN_WHOLE_DOLLARS


def scan(lines: list[tuple[str, int, str]], data: PrivateData) -> list[Finding]:
    """Findings for `lines`, at most one per kind per line."""
    term_patterns = [re.compile(rf"(?<!\w){re.escape(t)}(?!\w)", re.I) for t in data.terms if t.strip()]
    found: list[Finding] = []
    for path, line, text in lines:
        kinds = []
        if any(s and s in text for s in data.secrets):
            kinds.append("secret")
        if any(p.search(text) for p in term_patterns):
            kinds.append("private term")
        lower = text.lower()
        for digits in data.card_last4:
            for m in re.finditer(rf"(?<!\d){re.escape(digits)}(?!\d)", text):
                if any(w in lower[max(0, m.start() - CARD_WINDOW):m.start()] for w in CARD_WORDS):
                    kinds.append("card number")
                    break
            if "card number" in kinds:
                break
        if any(
            _is_evidence(v) and v in data.amounts
            for m in _NUMBER.finditer(text)
            for v in amount_readings(m.group())
        ):
            kinds.append("real amount")
        found.extend(Finding(path, line, k) for k in kinds)
    return found

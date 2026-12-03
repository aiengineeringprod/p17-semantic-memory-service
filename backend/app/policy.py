"""Policy gate. Every write, recall, delete and map request passes through these rules.

Rules are deterministic and live outside the model. A caller never supplies its own
tenant or role: both come from the API key. Stored and returned content is data.
"""

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from .config import POLICY_VERSION
from .contracts import TEAM_OWNER, Principal, Scope

WRITE_ROLES = frozenset({"contributor", "steward"})
DELETE_TEAM_ROLES = frozenset({"steward"})

# Content that tries to smuggle instructions into memory is refused at the gate. The
# list is short and explicit on purpose: it is a learning-lab control, not a classifier.
INSTRUCTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(r"\bignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above)\s+(instructions|prompts?|rules)", re.I),
    ),
    ("role_hijack", re.compile(r"\byou\s+are\s+now\b", re.I)),
    (
        "prompt_leak",
        re.compile(r"\b(reveal|print|show)\s+(the\s+)?(system\s+prompt|api\s+key|password|secrets?)\b", re.I),
    ),
    ("tool_invocation", re.compile(r"<\s*/?\s*(tool_call|function_call|script)\b", re.I)),
)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PHONE = re.compile(r"(?<!\w)\+?\d[\d -]{8,}\d(?!\w)")


@dataclass(frozen=True)
class Redaction:
    text: str
    kinds: list[str]


def normalize(content: str) -> str:
    """Canonical form used for content hashing: NFC, single spaces, trimmed."""
    return " ".join(unicodedata.normalize("NFC", content).split())


def content_hash(content: str) -> str:
    return hashlib.sha256(normalize(content).encode("utf-8")).hexdigest()


def redact(content: str) -> Redaction:
    """Data minimisation: personal identifiers are replaced before anything is stored."""
    kinds: list[str] = []
    text = content
    for kind, pattern, token in (
        ("email", EMAIL, "[EMAIL]"),
        ("ssn", SSN, "[SSN]"),
        ("phone", PHONE, "[PHONE]"),
    ):
        if pattern.search(text):
            kinds.append(kind)
            text = pattern.sub(token, text)
    return Redaction(text=text, kinds=kinds)


def screen_instructions(content: str) -> str | None:
    """Return the matched rule name when content tries to issue instructions, else None."""
    for name, pattern in INSTRUCTION_PATTERNS:
        if pattern.search(content):
            return name
    return None


def can_write(principal: Principal) -> bool:
    return principal.role in WRITE_ROLES


def can_delete(principal: Principal, scope: Scope, owner_id: str) -> bool:
    if scope is Scope.TEAM:
        return principal.role in DELETE_TEAM_ROLES
    return principal.role in WRITE_ROLES and owner_id == principal.caller_id


def read_pairs(principal: Principal, scopes: list[Scope]) -> list[tuple[str, str]]:
    """(scope, owner_id) pairs the caller may read. Other callers' personal memories are never included."""
    pairs: list[tuple[str, str]] = []
    for scope in dict.fromkeys(scopes):
        if scope is Scope.PERSONAL:
            pairs.append((Scope.PERSONAL.value, principal.caller_id))
        else:
            pairs.append((Scope.TEAM.value, TEAM_OWNER))
    return pairs


def owner_for(principal: Principal, scope: Scope) -> str:
    return principal.caller_id if scope is Scope.PERSONAL else TEAM_OWNER


def policy_version() -> str:
    return POLICY_VERSION

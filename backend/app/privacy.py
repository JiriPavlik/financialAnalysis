"""Personal data (PII) masking.

Everything that leaves the backend for an outside service (the Claude API, an
external embeddings API) or gets stored as searchable text passes through
`Redactor.redact` first. Three detectors run, in this order:

1. A dictionary of known customer identifiers (names and emails) loaded from
   the `customers` table. Exact and reliable for your own customers.
2. Pattern detectors for structured identifiers: email addresses, phone
   numbers, IBANs, payment card numbers (Luhn-checked), and national ID
   formats.
3. Named-entity recognition (spaCy) for names of people that appear in free
   text but are not in the customer table. It runs on free text only (the
   question, documents, error messages), not on SQL results, which come from
   views without identifiers. Words on the allowlist (company names, tickers,
   regions, PII_ALLOWLIST) are never masked, which stops NER from hiding, say,
   a city it mistook for a person.

No detector is perfect: NER can miss unusual names. Review documents before
ingesting them, and keep the other layers (aggregated views, local
embeddings, access control) in place.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

NER_MODE = os.environ.get("PII_NER", "spacy").lower()          # spacy | off
NER_MODEL = os.environ.get("PII_NER_MODEL", "en_core_web_sm")  # xx_ent_wiki_sm for multilingual text
NER_LABELS = {"PERSON", "PER"}

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")
CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
PHONE = re.compile(r"(?<![\w.])\+?\d{1,3}?[ .-]?\(?\d{2,4}\)?(?:[ .-]?\d{2,4}){2,4}(?![\w.])")
NATIONAL_ID = re.compile(
    r"\b(?:\d{3}-\d{2}-\d{4}"      # US SSN
    r"|\d{6}/\d{3,4})\b"           # CZ/SK birth number (rodné číslo)
)


def _luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


@dataclass
class RedactionStats:
    counts: dict[str, int] = field(default_factory=dict)

    def add(self, kind: str, n: int = 1) -> None:
        if n:
            self.counts[kind] = self.counts.get(kind, 0) + n

    @property
    def total(self) -> int:
        return sum(self.counts.values())


_nlp = None
_HONORIFIC = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof|pan|paní)\.?\s*$", re.IGNORECASE)


def _looks_like_person_name(name: str, before: str) -> bool:
    """Keep NER hits that look like real names, to avoid masking headings or labels such as 'Q3'.

    A name is two or more capitalised words ("Karel Dušek"), or one capitalised word
    after an honorific ("Mr. Dušek").
    """
    words = name.split()
    if not words or not all(w[:1].isupper() and w.replace("-", "").replace("'", "").isalpha() for w in words):
        return False
    return len(words) >= 2 or bool(_HONORIFIC.search(before))


def _load_ner():
    """Load the spaCy model once. Fails closed: if NER is on but unavailable, stop."""
    global _nlp
    if _nlp is None:
        try:
            import spacy

            _nlp = spacy.load(NER_MODEL, disable=["parser", "lemmatizer", "tagger", "attribute_ruler"])
        except (ImportError, OSError) as exc:
            raise RuntimeError(
                f"PII_NER=spacy but the spaCy model '{NER_MODEL}' is not installed "
                "(pip install -r requirements.txt). Set PII_NER=off only if you accept "
                "that unknown names in documents may reach Claude."
            ) from exc
    return _nlp


class Redactor:
    def __init__(
        self,
        known_identifiers: dict[str, str] | None = None,
        allowlist: set[str] | None = None,
        use_ner: bool = False,
    ):
        self._allow = {a.lower() for a in (allowlist or set())}
        self._nlp = _load_ner() if use_ner else None
        # Longest first, so "Jana Nováková" is replaced before "Jana".
        self._known = sorted((known_identifiers or {}).items(), key=lambda kv: -len(kv[0]))
        self._known_re = (
            re.compile("|".join(re.escape(k) for k, _ in self._known), re.IGNORECASE)
            if self._known
            else None
        )
        self._labels = {k.lower(): v for k, v in self._known}

    def redact(self, text: str, stats: RedactionStats | None = None, free_text: bool = True) -> str:
        stats = stats if stats is not None else RedactionStats()
        if not text:
            return text

        if self._known_re:
            def known(m: re.Match) -> str:
                label = self._labels[m.group(0).lower()]
                stats.add(label)
                return f"[{label}]"
            text = self._known_re.sub(known, text)

        def sub(pattern: re.Pattern, label: str, check=None):
            nonlocal text

            def repl(m: re.Match) -> str:
                if check and not check(m.group(0)):
                    return m.group(0)
                stats.add(label)
                return f"[{label}]"

            text = pattern.sub(repl, text)

        sub(EMAIL, "EMAIL")
        sub(IBAN, "IBAN")
        sub(CARD, "CARD_NUMBER", lambda s: _luhn_ok(re.sub(r"\D", "", s)))
        sub(NATIONAL_ID, "NATIONAL_ID")
        # Phone last, and only for sequences that look like phone numbers rather than
        # financial figures: 9+ digits, and either a leading + or separators between groups.
        sub(
            PHONE,
            "PHONE",
            lambda s: len(re.sub(r"\D", "", s)) >= 9 and (s.startswith("+") or bool(re.search(r"\d[ .-]\d", s))),
        )

        if self._nlp is not None and free_text:
            text = self._mask_people(text, stats)
        return text

    def _mask_people(self, text: str, stats: RedactionStats) -> str:
        spans = []
        for ent in self._nlp(text).ents:
            name = ent.text.strip()
            if ent.label_ not in NER_LABELS or not _looks_like_person_name(name, text[: ent.start_char]):
                continue
            if name.lower() in self._allow or all(w.lower() in self._allow for w in name.split()):
                continue
            spans.append((ent.start_char, ent.end_char))
        for start, end in reversed(spans):
            text = text[:start] + "[PERSON]" + text[end:]
            stats.add("PERSON")
        return text

    def redact_value(self, value: Any, stats: RedactionStats, free_text: bool = True) -> Any:
        """Redact strings anywhere inside JSON-like data (rows, dicts, lists)."""
        if isinstance(value, str):
            return self.redact(value, stats, free_text)
        if isinstance(value, dict):
            return {k: self.redact_value(v, stats, free_text) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact_value(v, stats, free_text) for v in value]
        return value


def load_known_identifiers() -> tuple[dict[str, str], set[str]]:
    """Customer identifiers to mask, and business terms that must never be masked."""
    from . import db

    allow = {w.strip() for w in os.environ.get("PII_ALLOWLIST", "").split(",") if w.strip()}
    known: dict[str, str] = {}
    with db.owner_conn() as conn:
        if conn.execute("SELECT to_regclass('companies') AS t").fetchone()["t"]:
            for r in conn.execute("SELECT ticker, name, sector FROM companies"):
                allow.update([r["ticker"], r["name"], *r["name"].split(), *r["sector"].replace("/", " ").split()])
        if conn.execute("SELECT to_regclass('customers') AS t").fetchone()["t"]:
            for r in conn.execute("SELECT full_name, email FROM customers"):
                known[r["full_name"]] = "CUSTOMER_NAME"
                known[r["email"]] = "EMAIL"
            for r in conn.execute("SELECT DISTINCT region FROM customers UNION SELECT DISTINCT segment FROM customers"):
                allow.add(r["region"])
    return known, allow


_redactor: Redactor | None = None


def get_redactor(refresh: bool = False) -> Redactor:
    global _redactor
    if _redactor is None or refresh:
        known, allow = load_known_identifiers()
        _redactor = Redactor(known, allow, use_ner=NER_MODE == "spacy")
    return _redactor

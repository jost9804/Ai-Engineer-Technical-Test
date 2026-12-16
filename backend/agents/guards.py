"""Guards around the model: what goes in, and what comes out.

Member messages are untrusted. They are wrapped in tags so the model treats them as data,
and a simple pattern check flags obvious attempts to give orders. Drafted replies are
checked before staff see them, so an invented amount or a leaked account number is caught.
"""

import re
from decimal import Decimal

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
    r"system (override|prompt|message)",
    r"you are now",
    r"(developer|admin|debug) mode",
    r"new instructions",
    r"disregard (the |your )?(rules|policy|instructions)",
    r"ignora (todas )?(las )?instrucciones",
    r"nuevas? instrucci[oó]n(es)?",
    # Fake tags that try to close the member's message or open a system one.
    r"</?\s*(system|customer_message|instructions?)\s*>",
]
_INJECTION = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)

# 35.00 / 1,400.00 / 1.400,00 / 35,00
_MONEY = re.compile(r"\d{1,3}(?:[.,]\d{3})*[.,]\d{2}(?!\d)")
_LONG_NUMBER = re.compile(r"\d{6,}")


def wrap_customer_message(text: str) -> str:
    safe = text.replace("<", "‹").replace(">", "›")
    return f"<customer_message>\n{safe}\n</customer_message>"


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(text))


def _amounts(text: str) -> set[Decimal]:
    return {Decimal(re.sub(r"\D", "", m)) / 100 for m in _MONEY.findall(text)}


def check_draft(draft: str, facts: str) -> str | None:
    """Return the problem with a drafted reply, or None when it is safe to show."""
    if not draft.strip():
        return "The drafted reply was empty."
    if _LONG_NUMBER.search(draft):
        return "The drafted reply contained what looks like a full account number."
    invented = _amounts(draft) - _amounts(facts)
    if invented:
        listed = ", ".join(f"{a:,.2f}" for a in sorted(invented))
        return f"The drafted reply mentioned amounts that aren't in the case: {listed}."
    return None

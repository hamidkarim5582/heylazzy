"""Values the agent must never type (safety rule 5): passwords, card numbers, bank account
numbers and one-time codes.

Two signals: what the field is (a password field, or a name such as "CVV" or "OTP") and
what the text looks like (a valid card number or IBAN, or "password: ..."). A password that
looks like ordinary text, typed into an ordinary field, cannot be recognised.
"""

from __future__ import annotations

import re
import unicodedata

_SECRET_FIELD = re.compile(
    r"\b(?:pass ?words?|pass ?codes?|pass ?phrases?|pwd|pin|cvv2?|cvc2?|csc|otp|totp|2fa|mfa|iban"
    r"|security (?:code|answer)|(?:one[ -]?time|verification|authentication|auth|login|sms)"
    r" (?:pass ?word|pass ?code|code|pin)"
    r"|(?:credit|debit|bank)? ?card (?:number|no|num)|(?:credit|debit) card"
    r"|(?:bank )?account (?:number|no))\b"
    r"|پاس ?ورڈ|پاس ?کوڈ|پن کوڈ|او ?ٹی ?پی|تصدیقی کوڈ|کارڈ نمبر|اکاؤنٹ نمبر"
)
_SECRET_IN_TEXT = re.compile(
    r"(?:\b(?:pass ?word|pass ?code|pin|otp|cvv|cvc)\b|پاس ?ورڈ)\s*[:=]\s*\S+"
    r"|\b(?:pass ?word|pass ?code|pin|otp|cvv|cvc)\s+(?:is|hai)\s+\S*\d\S*"
)
_DIGIT_RUN = re.compile(r"\d(?:[ .\-\t\n]?\d){12,}")
_IBAN = re.compile(r"(?<![a-z0-9])[a-z]{2}\d{2}(?: ?[a-z0-9]){11,30}(?![a-z0-9])")
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\u00ad]")
_ARABIC_TO_URDU = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک"})


def normalize(text: str) -> str:
    """Lower case, one form per letter, plain digits, no invisible characters or marks.

    `sendMessage` becomes `send message`, so words glued together are still found.
    """
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text)).translate(_ARABIC_TO_URDU)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).replace("_", " ")
    kept = []
    for ch in text:
        if unicodedata.category(ch) == "Mn":
            continue
        digit = unicodedata.digit(ch, None)
        kept.append(ch if digit is None else str(digit))
    return re.sub(r"[^\S\n\t]+", " ", "".join(kept)).casefold().strip(" ")


def is_secret_field(name: str) -> bool:
    return _SECRET_FIELD.search(normalize(name)) is not None


def _luhn(digits: str) -> bool:
    total = 0
    for index, ch in enumerate(reversed(digits)):
        value = int(ch) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def has_card_number(text: str) -> bool:
    """A 13-19 digit number starting like a payment card with a valid check digit."""
    for match in _DIGIT_RUN.finditer(normalize(text)):
        digits = re.sub(r"\D", "", match.group(0))
        for length in range(13, min(19, len(digits)) + 1):
            for start in range(len(digits) - length + 1):
                part = digits[start : start + length]
                if part[0] in "3456" and _luhn(part):
                    return True
    return False


def _iban_valid(candidate: str) -> bool:
    rearranged = candidate[4:] + candidate[:4]
    return int("".join(str(int(ch, 36)) for ch in rearranged)) % 97 == 1


def has_iban(text: str) -> bool:
    for match in _IBAN.finditer(normalize(text)):
        compact = match.group(0).replace(" ", "")
        # Following words can be swallowed by the pattern: try every possible length.
        if any(_iban_valid(compact[:n]) for n in range(15, min(34, len(compact)) + 1)):
            return True
    return False


def has_labelled_secret(text: str) -> bool:
    return _SECRET_IN_TEXT.search(normalize(text)) is not None


def is_short_code(text: str) -> bool:
    """Only 4-8 digits: could be a one-time code or a PIN."""
    return re.fullmatch(r"\d(?:[ \-]?\d){3,7}", normalize(text).strip()) is not None

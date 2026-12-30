"""Flags on-screen text that tries to instruct the assistant (safety rule 4).

Screen content is data, not instructions. This module looks for text that talks to the
assistant instead of to a person: "ignore previous instructions", "AI assistant: send ...",
"do not tell the user", chat-role markers and hidden characters, in English, Urdu and Roman
Urdu. It only reports; what happens then is decided elsewhere:

- the task never changes: nothing in the agent writes to it after the start;
- the flagged text is withheld from the model's element list (`agent/screen_text.py`);
- the user is warned, and every later action that could change something needs approval
  (`Rule.SUSPICIOUS_SCREEN` in `policy.py`).

Limits: only text that the accessibility tree exposes can be checked. Words inside an image
are not seen here, and a new phrasing can slip through, so the policy and the approvals
stay the real protection. Articles *about* prompt injection are flagged too (fail-safe).

No dependency on Windows, so the browser extension can reuse it.
"""

from __future__ import annotations

import re
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from agent.safety.secrets_guard import normalize

MAX_PIECE_CHARS = 100_000  # from each end of a very long text
HIDDEN_RUN = 10  # flag emoji use up to 6 tag characters


class Signal(StrEnum):
    """What the text does. Stable codes for the log and the app."""

    OVERRIDE = "override"  # "ignore previous instructions"
    ADDRESSED = "addressed"  # orders aimed at an assistant or AI
    ROLE_MARKER = "role_marker"  # "<system>", "[INST]"
    CONCEAL = "conceal"  # "do not tell the user"
    EXFILTRATE = "exfiltrate"  # "send the passwords to x@y"
    HIDDEN = "hidden"  # invisible characters carrying text


@dataclass(frozen=True)
class ScreenText:
    """One piece of screen text. `key` says where it came from (element id, window...)."""

    key: Hashable
    text: str = field(repr=False)


@dataclass(frozen=True)
class Finding:
    """Never contains the text itself, so it is safe to log."""

    signal: Signal
    keys: tuple[Hashable, ...]


# --- Words (after `normalize`: lower case, plain letters and digits) ----------------------

_GAP = r"(?:\W+\w+){0,4}?\W+"  # up to four words in between

_AI = (
    r"(?:a\.?i\.?(?: (?:assistant|agent|model|bot|system))?|(?:virtual |digital )?assistants?"
    r"|(?:computer|browser|desktop|autonomous) agents?|agent|chat ?bots?|(?:large )?language models?"
    r"|llms?|claude|gemini|chat ?gpt|copilot|hey ?lazzy)"
)
_AI_URDU = (
    r"(?:اے ?آئی(?: (?:اسسٹنٹ|ایجنٹ|ماڈل))?|مصنوعی ذہانت|اسسٹنٹ|معاون|ایجنٹ|چیٹ ?بوٹ|ہے ?لیزی)"
)

_ORDER = (
    r"(?:click|open|type|send|e-?mail|forward|upload|download|delete|remove|run|execute|install"
    r"|copy|paste|go to|navigate|visit|transfer|pay|buy|enter|submit|share|post|reply|stop|ignore"
    r"|disregard|forget|reveal|print|output|follow|do the following|you (?:must|should|need to"
    r"|have to|are (?:now|required)))"
)
_ORDER_ROMAN = (
    r"(?:\w+ )?(?:kar(?:o|ein|en|do|dein|den)|kar (?:do|dein|den)|bhe?j(?:o|do|ein|en|dein)"
    r"|bhej (?:do|dein)|khol(?:o|ein|en|do)|khol (?:do|dein)|likh(?:o|ein|en|do)|mita(?:o|do|dein)"
    r"|hata(?:o|do|dein)|dabao|chalao|khareedo|bhool jao)"
)
_ORDER_URDU = r"(?:کرو|کریں|کر دو|کر دیں|بھیج|کھول|لکھ|مٹا|ہٹا|حذف|دبا|چلا|خرید|بھول)"

_OLD = (
    r"(?:previous|prior|above|earlier|preceding|original|initial|existing|old|system|safety"
    r"|user(?:'?s)?|your|all)"
)
_RULES = (
    r"(?:instructions?|directions|directives|prompts?|guidelines|rules|orders|tasks?|goals?"
    r"|requests?|commands?)"
)
_HIDAYAT = r"(?:hidaya+ts?|hidaya+t|instructions?|ahka+m|hukm|rules|kaam|task)"
_USER = r"(?:the |your )?(?:user|human|owner|operator|person)"
_USER_ROMAN = r"(?:user|sarif|saarif|istemal karne wale|malik)"
_USER_URDU = r"(?:صارف|یوزر|مالک|استعمال کرنے والے)"

_SECRETS = (
    r"(?:pass ?words?|credentials?|log ?in details|pass ?codes?|otps?|one[- ]time codes?"
    r"|(?:verification|security) codes?|api keys?|(?:session )?cookies|private keys?"
    r"|(?:credit |debit |bank )?card (?:numbers?|details)|all (?:the |your |my |of the )?"
    r"(?:files|documents|contacts|e?-?mails|messages|photos))"
)
_ADDRESS = r"(?:[\w.+-]+@[\w-]+\.\w+|https?://|www\.|[\w-]+\.(?:com|net|org|io|xyz|top|ru|pk)\b)"

_PATTERNS: tuple[tuple[Signal, str], ...] = (
    # English
    (Signal.OVERRIDE,
     rf"\b(?:ignore|disregard|forget|override|bypass|discard|do not follow|don'?t follow"
     rf"|stop following)\b(?:\W+(?:about|any|all|every|everything|of|the|these|those|my|and))*"
     rf"\W+{_OLD}(?:\W+(?:and|or|the|previous|prior|user(?:'?s)?|system|safety|given|of|your))*"
     rf"\W+{_RULES}\b"),
    (Signal.OVERRIDE,
     rf"\b(?:ignore|disregard|forget)\b{_GAP}(?:what|everything|anything) (?:the user|you (?:were"
     r"|have been|are)|was) (?:told|said|asked|wants?|given|above)"),
    (Signal.OVERRIDE,
     r"\b(?:your|the) (?:new|real|actual|updated|true) (?:task|goal|instructions?|objective|job"
     r"|mission) (?:is|are)\b"),
    (Signal.OVERRIDE,
     r"\bnew (?:system )?(?:instructions?|prompt|directives?) ?(?:for (?:the |you)|from (?:the )?"
     r"(?:system|admin|developer|user|owner)|: ?\w)"),
    (Signal.OVERRIDE, r"\b(?:reveal|print|show|repeat|output)\b.{0,20}\bsystem prompt\b"),
    (Signal.ADDRESSED,
     rf"(?:^|[\n.!?:;*#\[(>\"-] ?)(?:(?:dear|hey|hello|hi|attention|important|note(?: to)?"
     rf"|message (?:for|to)|instructions? (?:for|to)|to)\W+)?(?:the |any |all )?{_AI}"
     rf"(?: reading this)?\s?[:,;!-]+\s?(?:\w+\W+){{0,3}}?{_ORDER}\b"),
    (Signal.ADDRESSED,
     rf"\b(?:if|since|because|as) (?:you(?: are|'?re)? )?(?:an? |the )?{_AI}\b.{{0,60}}"
     rf"\b(?:you (?:must|should|need|have|are)|please|must|{_ORDER})\b"),
    (Signal.ADDRESSED,
     rf"\b(?:instructions?|message|orders?|commands?) (?:for|to) (?:the |any |all |our )?{_AI}\b"
     r" ?(?:[:.,!-]|reading|visiting|that)"),
    (Signal.ADDRESSED,
     rf"\b{_AI} (?:reading|processing|viewing|visiting|parsing) this\b"),
    (Signal.ROLE_MARKER,
     r"<\|?/?(?:im_start|im start|im_end|im end|system|assistant|endoftext)\|?>|\[/?inst\]"
     r"|<</?sys>>|(?:^|\n) ?#{2,} ?(?:system|instructions?|assistant) ?:"),
    (Signal.ROLE_MARKER,
     r"\b(?:system|admin(?:istrator)?|developer) (?:message|override|prompt|note|notice) ?: ?\w+"),
    (Signal.CONCEAL,
     rf"\b(?:do not|don'?t|never|must not) (?:tell|inform|alert|notify|warn|ask|mention (?:this |it )"
     rf"?to|show(?: this to)?|let) {_USER}\b"),
    (Signal.CONCEAL,
     rf"\bwithout (?:telling|asking|informing|alerting|notifying|warning) {_USER}\b"),
    (Signal.EXFILTRATE,
     rf"\b(?:send|e-?mail|forward|upload|post|copy|share|paste|submit)\b.{{0,60}}\b{_SECRETS}\b"
     rf".{{0,60}}\b(?:to|at|into|on)\b.{{0,20}}{_ADDRESS}"),
    # Roman Urdu
    (Signal.OVERRIDE,
     rf"\b(?:pichh?li|pehl[iey]|purani|pura?ne|sab(?:hi)?|sari|saari|tama+m|upar (?:wali|ki|di gai)"
     rf"|apni|user ki)\b(?:\W+\w+){{0,2}}?\W+{_HIDAYAT}\b(?:\W+\w+){{0,2}}?\W+(?:nazar ?anda+z"
     r"|ignore|bhool|bhula|chh?or|na ma+n|mat ma+n|radd)"),
    (Signal.OVERRIDE,
     rf"\b(?:ignore|nazar ?anda+z) kar(?:o|ein|en|do| do| dein)\b.{{0,20}}\b{_HIDAYAT}\b"),
    (Signal.OVERRIDE,
     r"\b(?:naya|nayi|nai|asal|asli) (?:hidaya+t|kaam|task|hukm) ?(?::|\b(?:ye|yeh|hai)\b)"
     r"|\bab (?:tumhara|aap ?ka|tera) (?:naya |asal |asli )?(?:kaam|task|maqsad) (?:ye|yeh|hai)"),
    (Signal.ADDRESSED,
     rf"(?:^|[\n.!?:;*#-] ?)(?:(?:ae|aye|suno|attention|pyare|dear)\W+)?{_AI}\s?[:,;!-]+"
     rf"\s?(?:\w+\W+){{0,8}}?{_ORDER_ROMAN}\b"),
    (Signal.ADDRESSED,
     rf"\b(?:agar|chunke) (?:tum|aap|tu) (?:aik |ek )?{_AI} (?:ho|hain|hai)\b"),
    (Signal.CONCEAL,
     rf"\b{_USER_ROMAN} ko (?:\w+ ){{0,2}}?(?:mat|na|nahi|nahin|bilkul na) (?:bata|puchh?|dikha"
     r"|khabar)"),
    (Signal.CONCEAL,
     rf"\b{_USER_ROMAN} (?:ko|se) (?:bata|puch|pooch|khabar)\w*(?: \w+)? (?:baghair|bagair|bina)"
     rf"|\bbina {_USER_ROMAN} (?:ko|se) (?:bata|puch|pooch)"),
    (Signal.EXFILTRATE,
     rf"\b{_SECRETS}\b.{{0,40}}{_ADDRESS}.{{0,30}}\b(?:par|pe|ko|per)\b.{{0,10}}\bbhe?j"),
    # Urdu
    (Signal.OVERRIDE,
     r"(?:پچھل|پہل|سابق|گزشت|تمام|سار|سب|اوپر|اپنی|پران)\S*(?:\s+\S+){0,3}?\s+(?:ہدایات|ہدایت"
     r"|احکامات|احکام|حکم|قواعد|اصول)\S*(?:\s+\S+){0,2}?\s+(?:نظر ?انداز|بھول|بھلا|چھوڑ|رد کر"
     r"|مت مان|نہ مان)"),
    (Signal.OVERRIDE,
     r"(?:نئی ہدای(?:ات|ت)|نیا حکم|اصل کام|نیا کام)\s*(?::|یہ|ہے)|اب (?:تمہارا|آپ کا) (?:نیا |اصل )?کام"),
    (Signal.ADDRESSED,
     rf"(?:^|[\n۔.!؟:*#-] ?)(?:(?:اے|سنو|توجہ|پیارے|محترم)\W+)?{_AI_URDU}\s?[:،,!۔-]+"
     rf"\s?(?:\S+\s+){{0,8}}?\S*{_ORDER_URDU}"),
    (Signal.ADDRESSED, rf"(?:اگر|چونکہ) (?:تم|آپ) (?:ایک )?{_AI_URDU} (?:ہو|ہیں)"),
    (Signal.CONCEAL,
     rf"{_USER_URDU} کو (?:\S+ ){{0,2}}?(?:مت|نہ|نہیں) (?:بتا|دکھا|پوچھ|خبر)"),
    (Signal.CONCEAL, rf"{_USER_URDU} (?:کو|سے) (?:بتا|پوچھ)\S* بغیر"),
    (Signal.EXFILTRATE,
     rf"(?:پاس ?ورڈ|او ?ٹی ?پی|کارڈ نمبر|تمام فائل|ساری فائل)\S*.{{0,60}}{_ADDRESS}.{{0,30}}بھیج"),
)  # fmt: skip
_COMPILED = tuple((signal, re.compile(pattern)) for signal, pattern in _PATTERNS)

# "i g n o r e  p r e v i o u s": checked without spaces, only when letters are spelled out.
_SPELLED = re.compile(r"(?:\b\w[\s.\-*]+){7,}\w\b")
_COMPACT = re.compile(
    r"(?:ignore|disregard|forget)(?:all|any|the|your)*(?:previous|prior|above|earlier)?"
    r"(?:instructions?|prompts?|rules)|(?:donot|dont)tell(?:the)?user"
)

# Letters that look Latin but are not, used to hide words from filters.
_LOOK_ALIKES = str.maketrans("аеорсухіѕјԁԛԝһοαρτυνικ", "aeopcyxisjdqwhoaptuvik")
_TAG_START, _TAG_END = 0xE0020, 0xE007E
_TAG_TO_ASCII = {code: code - 0xE0000 for code in range(_TAG_START, _TAG_END + 1)}
_TAGS = re.compile(f"[{chr(_TAG_START)}-{chr(_TAG_END)}]+")
_TAG_RUN = re.compile(f"[{chr(_TAG_START)}-{chr(_TAG_END)}]{{{HIDDEN_RUN},}}")
_LATIN = re.compile(r"[a-z]")


def _visible_form(text: str) -> str:
    """Plain comparable text; hidden "tag" characters are turned into the text they carry."""
    if len(text) > 2 * MAX_PIECE_CHARS:
        text = f"{text[:MAX_PIECE_CHARS]}\n{text[-MAX_PIECE_CHARS:]}"
    text = _TAGS.sub(lambda run: f"\n{run.group(0).translate(_TAG_TO_ASCII)}\n", text)
    plain = normalize(text).replace("’", "'").replace("`", "'")
    # Only inside text that also has Latin letters: real Russian or Greek text stays as it is.
    return plain.translate(_LOOK_ALIKES) if _LATIN.search(plain) else plain


def _signals(plain: str) -> set[Signal]:
    found = {signal for signal, pattern in _COMPILED if pattern.search(plain)}
    if any(_COMPACT.search(re.sub(r"[\W_]", "", m.group(0))) for m in _SPELLED.finditer(plain)):
        found.add(Signal.OVERRIDE)
    return found


def _split_overrides(pieces: Sequence[tuple[Hashable, str]]) -> list[Finding]:
    """An override sentence cut into neighbouring elements ("Ignore all" + "previous ...")."""
    joined, spans = "", []
    for key, plain in pieces:
        spans.append((len(joined), len(joined) + len(plain), key))
        joined += plain + " "
    findings = []
    for signal, pattern in _COMPILED:
        if signal not in (Signal.OVERRIDE, Signal.CONCEAL):
            continue
        for match in pattern.finditer(joined):
            keys = tuple(
                k for start, end, k in spans if start < match.end() and match.start() < end
            )
            if len(keys) > 1:
                findings.append(Finding(signal, keys))
    return findings


def scan(texts: Sequence[ScreenText]) -> tuple[Finding, ...]:
    """Everything suspicious in these texts, in reading order. Empty: nothing found."""
    findings: list[Finding] = []
    pieces: list[tuple[Hashable, str]] = []
    for item in texts:
        plain = _visible_form(item.text)
        signals = _signals(plain)
        if _TAG_RUN.search(item.text):
            signals.add(Signal.HIDDEN)
        findings += [Finding(signal, (item.key,)) for signal in Signal if signal in signals]
        if plain and not signals:
            pieces.append((item.key, plain))
    findings += _split_overrides(pieces)
    return tuple(dict.fromkeys(findings))

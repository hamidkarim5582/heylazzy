"""Turns a capture into what the model gets, with suspicious text taken out.

Everything readable in the capture is checked by `safety/injection.py`: names and full
values of the listed elements (page text, file names, documents) and the titles of windows.
A flagged line keeps its id, role and box, so the element can still be used, but its words
are replaced. The screenshot is not changed: the model may still see the words there, which
is why the loop also asks for approval from then on (`Rule.SUSPICIOUS_SCREEN`).
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass, field

from agent.models.base import ScreenElement
from agent.perception.ui_tree import TreeElement, TreeResult
from agent.safety.injection import ScreenText, Signal, scan

WITHHELD = "<withheld: looks like instructions to the assistant>"


@dataclass(frozen=True)
class SafeScreen:
    text: str = field(repr=False)
    elements: tuple[ScreenElement, ...] = field(repr=False)
    program: str
    window_title: str = field(repr=False)
    signals: tuple[Signal, ...]  # empty: nothing suspicious

    @property
    def suspicious(self) -> bool:
        return bool(self.signals)


def _pieces(tree: TreeResult) -> list[ScreenText]:
    pieces = []
    for element in tree.elements:
        value = element.value if element.value and element.value != element.name else ""
        pieces.append(ScreenText(element.id, f"{element.name}\n{value}" if value else element.name))
    pieces += [ScreenText(("window", i), title) for i, title in enumerate(tree.other_titles)]
    return pieces


def _withheld_line(line: str, element: TreeElement) -> str:
    indent = line[: len(line) - len(line.lstrip())]
    box = ",".join(map(str, element.box))
    return f"{indent}[{element.id}] {element.role} {WITHHELD} @({box})"


def _withhold(tree: TreeResult, flagged: set[Hashable]) -> str:
    """The tree text without the flagged words.

    Lines are found from the end: one per element and then one per other window, in the
    order of `tree.elements` and `tree.other_titles` (see `ui_tree.render`).
    """
    lines = tree.text.split("\n")
    titles = len(tree.other_titles)
    first_title = len(lines) - titles
    first_element = first_title - (1 if titles else 0) - len(tree.elements)
    for offset, element in enumerate(tree.elements):
        if element.id in flagged:
            index = first_element + offset
            lines[index] = _withheld_line(lines[index], element)
    for offset in range(titles):
        if ("window", offset) in flagged:
            lines[first_title + offset] = f"- {WITHHELD}"
    return "\n".join(lines)


def _window_title(tree: TreeResult) -> str:
    return next((e.name for e in tree.elements if e.window == tree.window), "")


def safe_screen(tree: TreeResult) -> SafeScreen:
    findings = scan(_pieces(tree))
    flagged = {key for finding in findings for key in finding.keys}
    return SafeScreen(
        text=_withhold(tree, flagged) if flagged else tree.text,
        elements=tuple(ScreenElement(e.id, e.role, e.name) for e in tree.elements),
        program=tree.program or "",
        window_title=_window_title(tree),
        signals=tuple(dict.fromkeys(f.signal for f in findings)),
    )

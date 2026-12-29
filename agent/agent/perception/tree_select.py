"""Which of the visible elements make it into the UI tree text.

The walk (`ui_tree.build_tree`) collects every visible element first; this module then
decides what is listed, so noise does not use up the element budget:

- **Always listed:** the window itself, interactive elements (buttons, links, fields, tabs,
  menu items...) even without a name, and documents / web pages.
- **Listed when they carry text:** everything else (text, list items, groups...), if the
  name has at least one letter or digit, or the element has a value.
- **Noise left out:** text that is only symbols (`|`, `·`, `>`), unnamed containers, and
  text that only repeats the name of its direct parent (a link's or button's label
  repeated as its own child text). A heading that matches the page title is kept.
- **Browser UI (Chrome/Edge, outside the page):** one line per tab (nothing inside a tab,
  nothing else in the tab strip), the address bar and the toolbar buttons around it
  (back, forward, reload, main menu...), but not the icons inside the address bar and not
  other toolbars such as the bookmarks bar. Rules use roles and structure only, never
  names, so they work in every UI language.

`filter_noise=False` gives the earlier behaviour (for before/after measurements).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent.perception.geometry import Rect
    from agent.perception.ui_tree import ElementInfo

INTERACTIVE_ROLES = frozenset(
    {
        "Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "MenuItem", "RadioButton",
        "SplitButton", "Slider", "Spinner", "TabItem",
    }
)  # fmt: skip
# Listed before noise filtering even without a name (the earlier rule).
LEGACY_ACTIONABLE_ROLES = INTERACTIVE_ROLES | {
    "ListItem", "TreeItem", "DataItem", "Document", "MenuBar", "Menu",
}  # fmt: skip

DROP_SYMBOLS = "symbols-only text"
DROP_DUPLICATE = "duplicate text"
DROP_UNNAMED = "unnamed container"
DROP_BROWSER_UI = "browser UI trimmed"


@dataclass(frozen=True)
class Node:
    """A visible element found by the walk. Nodes are in breadth-first order."""

    path: tuple[int, ...]
    parent: int | None  # index of the parent node, None for a window
    info: ElementInfo
    box: Rect
    in_page: bool  # inside a document / web page


@dataclass(frozen=True)
class Selection:
    listed: list[int]  # node indexes, breadth-first order
    dropped: Counter[str]  # reason -> elements the earlier rule would have listed


def _has_text(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _legacy_listed(node: Node) -> bool:
    info = node.info
    return (
        node.parent is None
        or info.role in LEGACY_ACTIONABLE_ROLES
        or bool(info.name.strip())
        or bool(info.value)
    )


class _Tree:
    def __init__(self, nodes: Sequence[Node]) -> None:
        self.nodes = nodes
        self.toolbars_with_edit: set[int] = set()
        self.address_containers: set[int] = set()
        for index, node in enumerate(nodes):
            if node.info.role == "Edit" and not node.in_page:
                self._mark_address_bar(index)

    def ancestors(self, index: int) -> list[int]:
        chain: list[int] = []
        parent = self.nodes[index].parent
        while parent is not None:
            chain.append(parent)
            parent = self.nodes[parent].parent
        return chain

    def _mark_address_bar(self, edit: int) -> None:
        chain = self.ancestors(edit)
        toolbar = next((a for a in chain if self.nodes[a].info.role == "ToolBar"), None)
        if toolbar is None:
            return
        self.toolbars_with_edit.add(toolbar)
        container = self.nodes[edit].parent
        if container is not None and container != toolbar:
            self.address_containers.add(container)  # holds the address bar and its icons

    def role(self, index: int) -> str:
        return self.nodes[index].info.role


def _browser_ui_dropped(tree: _Tree, index: int) -> bool:
    node = tree.nodes[index]
    chain = tree.ancestors(index)
    roles = [tree.role(a) for a in chain]
    if "TabItem" in roles:
        return True  # close buttons, icons and text inside a tab
    if "Tab" in roles:
        return node.info.role != "TabItem"  # new-tab, scroll and search buttons
    toolbar = next((a for a in chain if tree.role(a) == "ToolBar"), None)
    if toolbar is None:
        return False
    if toolbar not in tree.toolbars_with_edit:
        return True  # bookmarks bar and other toolbars
    if node.info.role == "Edit":
        return False
    return any(a in tree.address_containers for a in chain)  # icons inside the address bar


def _noise_reason(tree: _Tree, index: int, listed: list[bool]) -> str | None:
    node = tree.nodes[index]
    info = node.info
    if info.role in INTERACTIVE_ROLES or info.role == "Document":
        return None
    if not _has_text(info.name) and not info.value:
        return DROP_SYMBOLS if info.name.strip() else DROP_UNNAMED
    owner = node.parent  # only the element's own label, e.g. a link's text child
    if (
        owner is not None
        and listed[owner]
        and tree.role(owner) not in ("Document", "Window")
        and _norm(tree.nodes[owner].info.name) == _norm(info.name)
    ):
        return DROP_DUPLICATE
    return None


def select(nodes: Sequence[Node], *, filter_noise: bool = True, browser: bool = False) -> Selection:
    """Decide which nodes are listed. Parents are decided before their children."""
    tree = _Tree(nodes)
    listed = [False] * len(nodes)
    dropped: Counter[str] = Counter()
    for index, node in enumerate(nodes):
        if node.parent is None:
            listed[index] = True
            continue
        if not filter_noise:
            listed[index] = _legacy_listed(node)
            continue
        reason = None
        if browser and not node.in_page and _browser_ui_dropped(tree, index):
            reason = DROP_BROWSER_UI
        else:
            reason = _noise_reason(tree, index, listed)
        listed[index] = reason is None
        if reason is not None and _legacy_listed(node):
            dropped[reason] += 1
    return Selection(listed=[i for i, keep in enumerate(listed) if keep], dropped=dropped)


def region(tree_nodes: Sequence[Node], index: int, *, browser: bool) -> str:
    """Where an element sits, for role counts: page, tab strip, toolbars, title bar, UI."""
    node = tree_nodes[index]
    if node.in_page:
        return "page"
    if not browser:
        return "window UI"
    roles = {node.info.role}
    parent = node.parent
    while parent is not None:
        roles.add(tree_nodes[parent].info.role)
        parent = tree_nodes[parent].parent
    if roles & {"Tab", "TabItem"}:
        return "tab strip"
    if "ToolBar" in roles:
        return "toolbars"
    if "TitleBar" in roles:
        return "title bar"
    return "other UI"

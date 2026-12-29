"""Noise filtering and browser UI trimming, on a saved Chrome-like fixture (no live app)."""

from collections import Counter

from fakes import load_roots

from agent.perception.geometry import Monitor, ScreenGeometry
from agent.perception.tree_select import (
    DROP_BROWSER_UI,
    DROP_DUPLICATE,
    DROP_SYMBOLS,
    DROP_UNNAMED,
)
from agent.perception.ui_tree import TreeResult, build_tree

PRIMARY = ScreenGeometry.for_monitor(Monitor(0, 0, 1920, 1080), 1280)


def chrome(*, filter_noise: bool = True, browser: bool = True) -> TreeResult:
    return build_tree(
        load_roots("chrome_like.json"), PRIMARY, browser=browser, filter_noise=filter_noise
    )


def names(result: TreeResult, role: str) -> list[str]:
    found = []
    for line in result.text.splitlines():
        if f"] {role} " in line and '"' in line:
            found.append(line.split('"')[1])
    return found


def test_one_line_per_tab_and_nothing_else_from_the_tab_strip() -> None:
    result = chrome()
    assert names(result, "TabItem") == ["Example Domain", "Second test tab"]
    assert "Close tab" not in result.text
    assert "New tab" not in result.text


def test_address_bar_and_navigation_buttons_are_kept() -> None:
    result = chrome()
    buttons = names(result, "Button")
    for kept in ("Back", "Forward", "Reload", "Main menu", "Extensions"):
        assert kept in buttons
    assert 'Edit "Address and search bar" value="example.com"' in result.text


def test_address_bar_icons_and_bookmarks_bar_are_trimmed() -> None:
    result = chrome()
    for gone in ("View site information", "Bookmark this tab", "Bookmark one", "Bookmark three"):
        assert gone not in result.text


def test_page_noise_is_left_out_but_content_stays() -> None:
    result = chrome()
    page_lines = result.text.split('] Document "Example Domain"')[1]
    assert page_lines.count('"More information..."') == 1  # link kept, its text child not
    assert '"First link"' in page_lines  # inside an unnamed list item, still listed
    assert result.text.count("] ListItem") == 1  # only the named one, not the unnamed one
    assert page_lines.count('"Second item"') == 1  # its repeated label is left out
    assert '"Example Domain"' in page_lines  # heading kept even though it matches the title
    assert '" | "' not in result.text
    assert result.page_elements == 5


def test_dropped_counts_by_reason() -> None:
    dropped = dict(chrome().dropped)
    # new-tab button, 2 address-bar icons, 3 bookmarks; inside tabs is never even visited
    assert dropped[DROP_BROWSER_UI] == 6
    assert dropped[DROP_DUPLICATE] == 1
    assert dropped[DROP_SYMBOLS] == 1
    assert dropped[DROP_UNNAMED] == 1  # the unnamed list item
    assert dict(chrome(filter_noise=False).dropped) == {}


def test_without_filtering_everything_is_listed_as_before() -> None:
    before, after = chrome(filter_noise=False), chrome()
    assert "New tab" in before.text and "Bookmark one" in before.text
    assert before.element_count - after.element_count == sum(dict(after.dropped).values())


def test_other_programs_keep_their_toolbars() -> None:
    result = chrome(browser=False)
    assert "Bookmark one" in result.text and "New tab" in result.text
    assert '" | "' not in result.text  # noise rules still apply


def test_role_counts_by_region_for_measuring() -> None:
    counts = Counter(chrome().listed_roles)
    assert counts[("tab strip", "TabItem")] == 2
    assert counts[("toolbars", "Button")] == 5
    assert counts[("toolbars", "Edit")] == 1
    assert counts[("title bar", "Button")] == 2
    assert counts[("page", "Hyperlink")] == 2
    assert counts[("other UI", "Document")] == 1

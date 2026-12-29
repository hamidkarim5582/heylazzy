"""Measure perception speed and size on the real screen. Prints numbers only.

    python -m agent.perception.measure --label notepad --delay 5 --runs 5

During the delay, click the window you want to measure. The script captures the screenshot
and UI tree `runs` times and prints medians: screenshot time, tree time, element count,
elements visited (read from the app, listed or not), elements inside a web page or
document (first run and median), tree characters and estimated tokens, plus the measured
program's file name (never the window title) so you can check the right window was in
front. It never prints, saves or sends the screenshot or the tree text (safety rule 8), and
it never reads other windows, not even their titles (safety rule 10).

With `--show-domain` (test runs only, off by default) it also prints the browser page's
domain, e.g. "example.com", so you can check the right page was measured; never the title,
path or full address.

With `--roles` it also captures once without noise filtering and prints, for that capture
and the first filtered one, the listed elements counted by region (page, tab strip,
toolbars, title bar, other UI) and role, and how many elements each filter left out.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
from collections import Counter, defaultdict

from agent.config import load_settings
from agent.perception.browser import PageAccessibility
from agent.perception.capture import Capture, Perceiver
from agent.perception.dpi import enable_per_monitor_dpi_awareness
from agent.perception.ui_tree import TreeReader, desktop_windows
from agent.perception.windows import foreground_program_name


async def _measure(runs: int, *, use_cache: bool, filter_noise: bool = True) -> list[Capture]:
    settings = load_settings()
    perceiver = Perceiver(
        max_side=settings.screenshot_max_side,
        tree_reader=TreeReader(
            settings.ui_tree_timeout_ms / 1000,
            include_other_windows=settings.ui_tree_include_other_windows,
            filter_noise=filter_noise,
            # never read other windows, not even their titles (safety rule 10)
            windows=lambda: desktop_windows(use_cache=use_cache, include_summaries=False),
        ),
        page_accessibility=PageAccessibility(enabled=settings.browser_page_accessibility),
    )
    return [await perceiver.capture() for _ in range(runs)]


def _summary(label: str, program: str | None, captures: list[Capture]) -> str:
    def median(values: list[float]) -> float:
        return statistics.median(values)

    first = captures[0]
    g = first.geometry
    statuses = sorted({c.tree.status for c in captures})
    return (
        f"{label} [{program or 'unknown program'}]: "
        f"screenshot {median([c.screenshot_ms for c in captures]):.0f} ms | "
        f"tree {median([c.tree_ms for c in captures]):.0f} ms | "
        f"elements {median([c.tree.element_count for c in captures]):.0f} | "
        f"visited {median([c.tree.visited for c in captures]):.0f} | "
        f"page elements {first.tree.page_elements} first run, "
        f"{median([c.tree.page_elements for c in captures]):.0f} median | "
        f"page retries {first.page_retries} first run, "
        f"{max(c.page_retries for c in captures)} max | "
        f"chars {median([len(c.tree.text) for c in captures]):.0f} | "
        f"~tokens {median([c.tree_tokens_estimate for c in captures]):.0f} | "
        f"tree status {','.join(statuses)} | "
        f"monitor {g.monitor.width}x{g.monitor.height} -> {g.image_width}x{g.image_height} "
        f"(runs: {len(captures)})"
    )


def _roles(title: str, capture: Capture) -> str:
    """Listed elements counted by region and role, plus noise left out. Counts only."""
    by_region: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for region, role in capture.tree.listed_roles:
        by_region[region][role] += 1
    lines = [f"{title}: {capture.tree.element_count} listed, status {capture.tree.status}"]
    for region, roles in sorted(by_region.items()):
        parts = ", ".join(f"{role} {n}" for role, n in roles.most_common())
        lines.append(f"  {region} ({sum(roles.values())}): {parts}")
    if capture.tree.dropped:
        dropped = ", ".join(f"{reason} {n}" for reason, n in capture.tree.dropped)
        lines.append(f"  left out: {dropped}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--label", default="window")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--delay", type=float, default=5.0, help="seconds to switch windows")
    parser.add_argument(
        "--no-cache", action="store_true", help="plain reader (one call per property), to compare"
    )
    parser.add_argument(
        "--show-domain",
        action="store_true",
        help="test runs only: print the browser page's domain (never its title or full URL)",
    )
    parser.add_argument(
        "--roles",
        action="store_true",
        help="also print role counts by region, without and with noise filtering (counts only)",
    )
    args = parser.parse_args()
    enable_per_monitor_dpi_awareness()
    print(f"Click the window to measure ({args.label}); capturing in {args.delay:.0f} s...")
    asyncio.run(asyncio.sleep(args.delay))
    program = foreground_program_name()
    use_cache = not args.no_cache
    before = asyncio.run(_measure(1, use_cache=use_cache, filter_noise=False)) if args.roles else []
    captures = asyncio.run(_measure(max(1, args.runs), use_cache=use_cache))
    label = f"{args.label} (plain reader)" if args.no_cache else args.label
    print(_summary(label, program, captures))
    if args.show_domain:
        domains = sorted({c.tree.page_domain or "none" for c in captures})
        print(f"page domain: {', '.join(domains)}")
    if before:
        print(_roles("before noise filtering", before[0]))
        print(_roles("after noise filtering", captures[0]))


if __name__ == "__main__":
    main()

from __future__ import annotations

import re

from jarvis.contracts import Locator, RefInfo, Snapshot


def resolve_locator(loc: Locator, snap: Snapshot) -> list[RefInfo]:
    """Resolve a semantic Locator against a Snapshot without leaking refs outside."""
    matches: list[RefInfo] = []
    for ref_info in snap.refs.values():
        if loc.role is not None and ref_info.role != loc.role:
            continue
        if loc.name is not None and ref_info.name != loc.name:
            continue
        if loc.name_regex is not None and not re.search(loc.name_regex, ref_info.name or ""):
            continue
        if loc.within_text is not None and loc.within_text not in (ref_info.name or ""):
            continue
        matches.append(ref_info)

    if loc.nth is not None:
        if 0 <= loc.nth < len(matches):
            return [matches[loc.nth]]
        return []
    return matches

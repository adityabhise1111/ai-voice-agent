from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

_HONORIFICS = frozenset({"dr", "mr", "mrs", "ms", "shri", "prof"})


@dataclass(frozen=True)
class ContactCandidate:
    id: str
    display: str
    detail: str = ""
    is_group: bool = False
    score: float = 0.0


def normalize_name(name: str) -> str:
    """NFKD-strip diacritics, case-fold, remove punctuation/honorifics, collapse spaces."""
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_ish = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^\w\s]", " ", ascii_ish.lower())
    tokens = [t for t in cleaned.split() if t and t not in _HONORIFICS]
    return " ".join(tokens)


def score_name(query: str, candidate_display: str) -> float:
    nq = normalize_name(query)
    nc = normalize_name(candidate_display)
    if not nq or not nc:
        return 0.0
    if nq == nc:
        return 1.0
    if nc.startswith(nq):
        return 0.94
    return float(fuzz.token_set_ratio(nq, nc)) / 100.0


def rank_candidates(
    query: str,
    raw_candidates: list[ContactCandidate],
    *,
    min_match_score: float = 0.86,
    ambiguity_margin: float = 0.08,
    allow_group_chats: bool = False,
) -> tuple[Literal["FOUND", "AMBIGUOUS", "NOT_FOUND"], list[ContactCandidate]]:
    filtered: list[ContactCandidate] = []
    for cand in raw_candidates:
        if cand.is_group and not allow_group_chats:
            continue
        sc = score_name(query, cand.display)
        if sc >= min_match_score:
            filtered.append(
                ContactCandidate(
                    id=cand.id,
                    display=cand.display,
                    detail=cand.detail,
                    is_group=cand.is_group,
                    score=round(sc, 4),
                )
            )

    if not filtered:
        return "NOT_FOUND", []

    filtered.sort(key=lambda c: c.score, reverse=True)
    if len(filtered) == 1:
        return "FOUND", filtered

    # R-22: identical display titles with no distinguishing detail -> ambiguous
    if (
        normalize_name(filtered[0].display) == normalize_name(filtered[1].display)
        and filtered[0].detail == filtered[1].detail
    ):
        return "AMBIGUOUS", filtered

    if (filtered[0].score - filtered[1].score) < ambiguity_margin:
        return "AMBIGUOUS", filtered

    return "FOUND", [filtered[0]]

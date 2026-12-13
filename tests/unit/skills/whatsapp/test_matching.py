from __future__ import annotations

import pytest

from jarvis.skills.whatsapp import ContactCandidate, normalize_name, rank_candidates, score_name


@pytest.mark.unit
def test_name_normalization_and_scoring() -> None:
    assert normalize_name("Dr. Aditya Bhisé") == "aditya bhise"
    assert score_name("Aditya Bhise", "Aditya Bhise") == 1.0
    assert score_name("Aditya", "Aditya Bhise") == 0.94


@pytest.mark.unit
def test_rank_candidates_found_ambiguous_not_found_and_groups() -> None:
    c1 = ContactCandidate(id="c1", display="Aditya Bhise", detail="last: ok")
    c2 = ContactCandidate(id="c2", display="Aditya Bhise Office", detail="last: Mon")
    grp = ContactCandidate(id="c3", display="Aditya Group", detail="group", is_group=True)

    status, res = rank_candidates("Aditya Bhise", [c1])
    assert status == "FOUND" and res[0].id == "c1"

    # Group excluded by default
    status_g, _ = rank_candidates("Aditya Group", [grp], allow_group_chats=False)
    assert status_g == "NOT_FOUND"
    status_g2, _ = rank_candidates("Aditya Group", [grp], allow_group_chats=True)
    assert status_g2 == "FOUND"

    # Ambiguous within margin
    status_a, res_a = rank_candidates("Aditya", [c1, c2], min_match_score=0.80, ambiguity_margin=0.10)
    assert status_a == "AMBIGUOUS" and len(res_a) == 2

    # Identical display titles with no distinguishing detail -> AMBIGUOUS (R-22)
    dup1 = ContactCandidate(id="d1", display="Aditya", detail="")
    dup2 = ContactCandidate(id="d2", display="Aditya", detail="")
    status_d, _ = rank_candidates("Aditya", [dup1, dup2])
    assert status_d == "AMBIGUOUS"

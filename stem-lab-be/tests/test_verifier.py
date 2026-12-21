"""Answer-key checks: what counts as the result, and what must not be guessed."""

from __future__ import annotations

import pytest

from app.services.problem_bank import get_problem
from app.services.verifier import extract_number, normalize_for_vote, parse_equation, verify_answer


@pytest.mark.parametrize(
    ("problem_id", "answer"),
    [
        ("math-sequence-002", "210"),
        ("math-sequence-002", "S10 = 210"),
        ("math-sequence-002", "S₁₀ = 10/2 × (2×3 + 9×4) = 210"),
        ("math-sequence-002", "Đáp án: 210"),
        ("math-sequence-002", "Tổng là 210."),
        ("physics-force-001", "a = 12/6 = 2 m/s²"),
        ("physics-force-001", "a = 2 m/s2"),
        ("physics-force-001", "2,0 m/s²"),
        ("physics-energy-002", "Wđ = 1/2·m·v² = 100 J"),
        ("physics-energy-002", "1,0 × 10^2 J"),
        ("physics-energy-002", "1e2 J"),
        ("chemistry-mole-001", "0,5 mol"),
        ("chemistry-mole-001", "1/2 mol"),
        ("chemistry-mole-001", "n = 9/18 = 0.5 mol"),
        ("math-cube-001", "27 = 3³ = 8 + 9 + 10"),
    ],
)
def test_numeric_accepts_correct_answers(problem_id: str, answer: str) -> None:
    assert verify_answer(answer, get_problem(problem_id)).passed is True


@pytest.mark.parametrize(
    ("problem_id", "answer"),
    [
        ("math-cube-001", "27 không đúng; đáp án là 64"),
        ("math-cube-001", "64"),
        ("physics-force-001", "2 hoặc 3"),
        ("physics-force-001", "x = 3 hoặc x = 2"),
        ("physics-force-001", "12"),
        ("physics-force-001", "Em chưa biết làm"),
        ("physics-force-001", ""),
        ("chemistry-mole-001", "5 mol"),
        ("math-sequence-002", "8, 9, 10"),
    ],
)
def test_numeric_rejects_wrong_or_ambiguous_answers(problem_id: str, answer: str) -> None:
    assert verify_answer(answer, get_problem(problem_id)).passed is False


def test_extract_number_details() -> None:
    assert extract_number("x = -1") == -1
    assert extract_number("−3,5") == -3.5
    assert extract_number("v = 3 × 10^8 m/s") == pytest.approx(3e8)
    assert extract_number("10/0") is None
    assert extract_number("không có số") is None


@pytest.mark.parametrize(
    "answer",
    [
        "2H2 + O2 -> 2H2O",
        "2H₂ + O₂ → 2H₂O",
        "O2 + 2H2 → 2H2O",
        "Đáp án: 2H2 + O2 → 2H2O",
        "2H2(k) + O2(k) → 2H2O(l)",
        "2H2 + 1O2 ⟶ 2H2O",
        r"2H_2 + O_2 \rightarrow 2H_2O".replace("_", ""),
        "2H2 + O2 = 2H2O (tỏa nhiệt)",
        "2 H2 + O2 => 2 H2O.",
    ],
)
def test_equation_accepts_equivalent_forms(answer: str) -> None:
    assert verify_answer(answer, get_problem("chemistry-balance-002")).passed is True


@pytest.mark.parametrize(
    "answer",
    [
        "H2 + O2 → H2O",
        "2H2 + 2O2 → 2H2O",
        "4H2 + 2O2 → 4H2O",
        "2H2O → 2H2 + O2",
        "2h2 + o2 → 2h2o",
        "nước",
    ],
)
def test_equation_rejects_wrong_forms(answer: str) -> None:
    assert verify_answer(answer, get_problem("chemistry-balance-002")).passed is False


def test_equation_keeps_case_and_multi_digit_subscripts() -> None:
    methane = parse_equation("CH₄ + 2O₂ → CO₂ + 2H₂O")
    assert methane is not None
    assert methane[0]["CH4"] == 1
    assert parse_equation("Co + O2 -> CoO2") != parse_equation("CO + O2 -> CO3")
    calcium = parse_equation("Ca(OH)2 + CO2 → CaCO3↓ + H2O")
    assert calcium is not None and calcium[0]["Ca(OH)2"] == 1


def test_votes_group_only_equivalent_answers() -> None:
    eq = "chemical_equation"
    assert normalize_for_vote("2H2 + O2 -> 2H2O", eq) == normalize_for_vote("O2 + 2H₂ → 2H₂O", eq)
    assert normalize_for_vote("2H2 + O2 -> 2H2O", eq) != normalize_for_vote("H2 + O2 -> H2O", eq)
    assert normalize_for_vote("x = 3 hoặc x = -1") != normalize_for_vote("x = 3")
    assert normalize_for_vote("S = 210") == normalize_for_vote("210")

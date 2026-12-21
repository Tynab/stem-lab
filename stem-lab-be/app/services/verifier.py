"""Check answers against a curated problem's answer key.

Answers arrive as free text from the model or the student ("S₁₀ = 210", "0,5 mol",
"2H₂ + O₂ → 2H₂O"), so each checker first finds the actual result in the text and
refuses to guess when the text offers more than one.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from app.services.problem_bank import ProblemRecord

VerificationStatus = Literal["verified", "rejected", "consensus_only", "unavailable"]


@dataclass(frozen=True, slots=True)
class VerificationResult:
    status: VerificationStatus
    passed: bool | None
    method: str
    message: str


def verify_answer(answer: str, problem: ProblemRecord | None) -> VerificationResult:
    if problem is None:
        return VerificationResult(
            status="consensus_only",
            passed=None,
            method="self-consistency",
            message="Bài tự nhập chưa có đáp án chuẩn; kết quả chỉ được kiểm tra bằng độ đồng thuận giữa các mẫu.",
        )

    if problem.verification_method == "numeric":
        expected = extract_number(problem.expected_answer)
        actual = extract_number(answer)
        passed = expected is not None and actual is not None and _close(actual, expected)
    elif problem.verification_method == "chemical_equation":
        expected_eq = parse_equation(problem.expected_answer)
        passed = expected_eq is not None and parse_equation(answer) == expected_eq
    else:
        passed = _normalize_text(answer) == _normalize_text(problem.expected_answer)

    return VerificationResult(
        status="verified" if passed else "rejected",
        passed=passed,
        method=problem.verification_method,
        message=(
            f"Đáp án đã vượt qua bộ kiểm chứng. {problem.explanation_anchor}"
            if passed
            else "Đáp án này chưa khớp với đáp án chuẩn của bài. Hãy đối chiếu lại từng bước giải."
        ),
    )


def normalize_for_vote(answer: str, method: str | None = None) -> str:
    """Key used to group equivalent answers across self-consistency samples."""
    if method in (None, "numeric"):
        number = extract_number(answer)
        if number is not None:
            return f"num:{number:.10g}"
    if method in (None, "chemical_equation"):
        equation = parse_equation(answer)
        if equation is not None:
            reactants, products = equation
            return "eq:" + _equation_key(reactants) + "->" + _equation_key(products)
    return "text:" + _normalize_text(answer)


# --- Numbers -------------------------------------------------------------------------

# "3³" is 3 to the power 3, not 33: superscripts become "^n" so they are not read as digits.
_SUPERSCRIPTS = {ord(ch): "^" + str(i) for i, ch in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")} | {ord("⁻"): "^-"}
# After every number is replaced by "N": an operator touching a number marks an
# expression ("N^3", "N·m·v"), while a unit such as "kg·m/s^2" does not.
_OPERATORS = re.compile(r"N\s*[×·*^x/]|[×·*x]\s*N")
# Words or punctuation that join several alternative results ("2 hoặc 3", "x = 3; x = -1").
_ALTERNATIVES = re.compile(r"\b(?:hoặc|hay|or|và|and)\b|;|\|", re.IGNORECASE)
# A number not glued to a preceding letter (so "S10", "H2O", "m/s2" are not values).
_NUMBER = re.compile(
    r"(?<![A-Za-zÀ-ỹ\d.,^])"
    r"(?P<sign>[-+−])?\s*"
    r"(?P<int>\d+(?:[.,]\d+)?)"
    r"(?:\s*/\s*(?P<den>\d+(?:[.,]\d+)?))?"
    r"(?:\s*(?:[eE](?P<exp1>[-+]?\d+)|\s*[x×·*]\s*10\s*\^?\s*(?P<exp2>[-+−]?\d+)))?"
)


def extract_number(text: str) -> float | None:
    """Return the single numeric result in ``text`` or None when it is missing or ambiguous.

    The result is what follows the last "=" (or "là"/":" when there is no "="), e.g.
    "S10 = 10/2 × (2×3 + 9×4) = 210" -> 210. Text that lists different values as
    alternatives ("2 hoặc 3", "27 không đúng; đáp án là 64") is ambiguous.
    """
    if not text or not text.strip():
        return None
    normalized = text.replace("−", "-").replace("\u00a0", " ")
    whole_values = _distinct(_numbers_in(normalized))
    if len(whole_values) > 1 and _ALTERNATIVES.search(normalized):
        return None

    # The result is the last "="-separated part that holds a single plain value:
    # "S10 = 10/2 × (2×3 + 9×4) = 210" -> "210", "27 = 3³ = 8 + 9 + 10" -> "27".
    segments = normalized.split("=")
    if len(segments) == 1:
        lead_ins = list(re.finditer(r":|\blà\b", normalized, re.IGNORECASE))
        if lead_ins:
            segments = [normalized[lead_ins[-1].end() :]]
    for segment in reversed(segments):
        values = _distinct(_numbers_in(segment))
        if len(values) == 1 and (len(segments) == 1 or not _is_expression(segment)):
            return values[0]
    return None


def _is_expression(segment: str) -> bool:
    # Keep scientific notation ("3 × 10^8") and fractions ("1/2") as single values.
    stripped = _NUMBER.sub("N", segment.translate(_SUPERSCRIPTS))
    return bool(_OPERATORS.search(stripped))


def _numbers_in(text: str) -> list[float]:
    text = text.translate(_SUPERSCRIPTS)
    values: list[float] = []
    for match in _NUMBER.finditer(text):
        value = _to_float(match.group("int"))
        if value is None:
            continue
        if match.group("den"):
            denominator = _to_float(match.group("den"))
            if not denominator:
                continue
            value = float(Fraction(str(value)) / Fraction(str(denominator)))
        exponent = match.group("exp1") or match.group("exp2")
        if exponent:
            value *= 10 ** int(exponent.replace("−", "-"))
        if match.group("sign") in ("-", "−"):
            value = -value
        values.append(value)
    return values


def _to_float(token: str) -> float | None:
    # Vietnamese uses "," as the decimal separator; "1,5" and "1.5" both mean 1.5.
    try:
        return float(token.replace(",", "."))
    except ValueError:
        return None


def _distinct(values: list[float]) -> list[float]:
    result: list[float] = []
    for value in values:
        if not any(_close(value, seen) for seen in result):
            result.append(value)
    return result


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


# --- Chemical equations --------------------------------------------------------------

_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_ARROWS = re.compile(r"\\(?:long)?rightarrow|\\to|⟶|→|⇒|⟹|➝|➔|⇌|<=>|<->|=>|-->|->|=")
# State symbols, conditions and notes: "(k)", "(l)", "(dd)", "(aq)", "(tỏa nhiệt)", "↑".
_NOTES = re.compile(r"\((?=[^)]*[a-zà-ỹ\s])[^)]*\)|[↑↓]")
_TERM = re.compile(r"^(?P<coef>\d+)?(?P<formula>(?:[A-Z][a-z]?\d*|\((?:[A-Z][a-z]?\d*)+\)\d*|·\d*)+)$")

Side = Counter[str]


def parse_equation(text: str) -> tuple[Side, Side] | None:
    """Parse "2H₂ + O₂ → 2H₂O" into ({"H2": 2, "O2": 1}, {"H2O": 2}); None if not an equation.

    Species are compared as written (case kept: Co is not CO), each side as an
    unordered multiset, so "O2 + 2H2 -> 2H2O" equals "2H2 + O2 -> 2H2O".
    """
    if not text:
        return None
    normalized = text.translate(_SUBSCRIPTS).replace("\u00a0", " ")
    normalized = _NOTES.sub(" ", normalized)
    parts = _ARROWS.split(normalized)
    if len(parts) != 2:
        return None
    left, right = parts
    # Drop a lead-in such as "Đáp án:" or "Phương trình cân bằng:".
    left = left.rsplit(":", 1)[-1]
    right = re.split(r"[.;,]\s|\s{2,}|\n", right.strip(), maxsplit=1)[0]
    reactants = _parse_side(left)
    products = _parse_side(right)
    if reactants is None or products is None:
        return None
    return reactants, products


def _parse_side(side: str) -> Side | None:
    counts: Side = Counter()
    for raw in side.split("+"):
        term = raw.strip().rstrip(".").replace(" ", "")
        if not term:
            return None
        match = _TERM.match(term)
        if not match:
            return None
        counts[match.group("formula")] += int(match.group("coef") or 1)
    return counts or None


def _equation_key(side: Side) -> str:
    return "+".join(f"{count}{formula}" for formula, count in sorted(side.items()))


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", "", value.strip().lower())

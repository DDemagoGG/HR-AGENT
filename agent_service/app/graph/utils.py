from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from typing import Any


AGENT_NAMES = {"meta_extractor", "skill_matcher", "responsibility_detector", "doubt_agent"}

_FUZZY_THRESHOLD = 0.8


def normalize_for_quote_check(value: str) -> str:
    collapsed = re.sub(r"\s+", " ", value.strip().lower())
    return collapsed


def quote_exists_in_resume(quote: str, resume_text: str) -> bool:
    normalized_quote = normalize_for_quote_check(quote)
    if not normalized_quote:
        return False
    normalized_resume = normalize_for_quote_check(resume_text)

    # Быстрый путь: точное вхождение
    if normalized_quote in normalized_resume:
        return True

    # Fuzzy-matching: скользящее окно по словам резюме
    quote_words = normalized_quote.split()
    resume_words = normalized_resume.split()
    window_size = len(quote_words)

    if window_size == 0 or window_size > len(resume_words):
        return False

    for start in range(len(resume_words) - window_size + 1):
        window = " ".join(resume_words[start : start + window_size])
        ratio = SequenceMatcher(None, normalized_quote, window).ratio()
        if ratio >= _FUZZY_THRESHOLD:
            return True
    return False


def context_is_valid(context: str, resume_text: str) -> bool:
    if "..." in context:
        parts = [p.strip() for p in context.split("...") if p.strip()]
        return all(quote_exists_in_resume(p, resume_text) for p in parts)
    return quote_exists_in_resume(context, resume_text)


def calculate_rating(
    *,
    responsibility_score: int,
    responsibility_total: int,
    must_have_found: int,
    must_have_total: int,
    important_found: int,
    important_total: int,
    nice_to_have_found: int,
    nice_to_have_total: int,
    w_responsibilities: float,
    w_must_have: float,
    w_important: float,
    w_nice_to_have: float,
) -> int:
    wr = Decimal(str(w_responsibilities))

    if responsibility_total > 0:
        cr = max(0, min(responsibility_score, 2 * responsibility_total))
        resp_term = wr * Decimal(cr) / Decimal(2 * responsibility_total)
    else:
        resp_term = Decimal(0)

    skill_term = Decimal(0)
    for found, total, weight in (
        (must_have_found, must_have_total, w_must_have),
        (important_found, important_total, w_important),
        (nice_to_have_found, nice_to_have_total, w_nice_to_have),
    ):
        if total <= 0:
            continue
        skill_term += Decimal(str(weight)) * Decimal(min(found, total)) / Decimal(total)

    raw = Decimal(100) * (resp_term + (Decimal(1) - wr) * skill_term)
    clamped = max(Decimal(0), min(Decimal(100), raw))
    return int(clamped.to_integral_value(rounding=ROUND_HALF_UP))


def _parse_exp_date(s: str) -> date:
    month, year = s.split("-")
    return date(int(year), int(month), 1)


def calculate_total_exp_years(experience: list[dict[str, Any]]) -> int:
    total_months = 0
    for item in experience:
        try:
            start = _parse_exp_date(item["start_date"])
            end = _parse_exp_date(item["end_date"])
            months = (end.year - start.year) * 12 + (end.month - start.month)
            total_months += max(0, months)
        except (KeyError, ValueError):
            continue
    return total_months // 12




def check_insufficient_experience(min_exp: int, actual_exp: int) -> bool:
    return min_exp > 0 and actual_exp < min_exp


def check_employment_gap(experience: list[dict[str, Any]]) -> bool:
    periods = []
    for item in experience:
        try:
            periods.append((_parse_exp_date(item["start_date"]), _parse_exp_date(item["end_date"])))
        except (KeyError, ValueError):
            continue
    periods.sort(key=lambda p: p[0])
    for i in range(1, len(periods)):
        prev_end = periods[i - 1][1]
        curr_start = periods[i][0]
        gap_months = (curr_start.year - prev_end.year) * 12 + (curr_start.month - prev_end.month)
        if gap_months > 6:
            return True
    return False


def check_frequent_job_changes(experience: list[dict[str, Any]]) -> bool:
    end_dates = []
    for item in experience:
        try:
            end_dates.append(_parse_exp_date(item["end_date"]))
        except (KeyError, ValueError):
            continue
    if not end_dates:
        return False
    latest = max(end_dates)
    recent_count = 0
    for item in experience:
        try:
            start = _parse_exp_date(item["start_date"])
        except (KeyError, ValueError):
            continue
        months_from_start = (latest.year - start.year) * 12 + (latest.month - start.month)
        if months_from_start <= 12:
            recent_count += 1
    return recent_count > 3


def check_short_tenure(experience: list[dict[str, Any]]) -> bool:
    for item in experience:
        try:
            start = _parse_exp_date(item["start_date"])
            end = _parse_exp_date(item["end_date"])
        except (KeyError, ValueError):
            continue
        months = (end.year - start.year) * 12 + (end.month - start.month)
        if months < 3:
            return True
    return False


def check_date_conflict(experience: list[dict[str, Any]]) -> bool:
    periods = []
    for item in experience:
        try:
            periods.append((_parse_exp_date(item["start_date"]), _parse_exp_date(item["end_date"])))
        except (KeyError, ValueError):
            continue
    for i in range(len(periods)):
        for j in range(i + 1, len(periods)):
            a_start, a_end = periods[i]
            b_start, b_end = periods[j]
            if a_start < b_end and b_start < a_end:
                return True
    return False


AUTO_FLAGS_CATALOG = [
    {
        "code": "INSUFFICIENT_EXPERIENCE",
        "description": "Опыт кандидата меньше минимального требуемого.",
    },
    {
        "code": "EMPLOYMENT_GAP",
        "description": "Перерыв между местами работы более 6 месяцев без объяснения в тексте резюме.",
    },
    {
        "code": "FREQUENT_JOB_CHANGES",
        "description": "Частая смена работодателей: более 3 мест за последний год.",
    },
    {
        "code": "SHORT_TENURE",
        "description": "Один или несколько периодов работы продолжительностью менее 3 месяцев.",
    },
    {
        "code": "DATE_CONFLICT",
        "description": "Пересечение дат работы в разных организациях: два места работы на полную занятость в одно и то же время.",
    },
]


def build_failed_payload(application_id: Any) -> dict[str, Any]:
    return {
        "application_id": application_id,
        "status": "failed",
        "result": None,
    }


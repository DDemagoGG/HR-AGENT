from __future__ import annotations

import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from opentelemetry.trace import StatusCode

from agent_service.app.observability.phoenix import set_span_attributes

from agent_service.app.graph.prompts import (
    RED_FLAGS_CATALOG,
    arbitr_prompt,
    doubt_agent_logic_revision_prompt,
    doubt_agent_prompt,
    doubt_agent_structure_revision_prompt,
    meta_extractor_logic_revision_prompt,
    meta_extractor_prompt,
    meta_extractor_structure_revision_prompt,
    responsibility_detector_logic_revision_prompt,
    responsibility_detector_prompt,
    responsibility_detector_structure_revision_prompt,
    short_description_prompt,
    skill_matcher_logic_revision_prompt,
    skill_matcher_prompt,
    skill_matcher_structure_revision_prompt,
)
from agent_service.app.graph.validation import (
    ArbitrAgentLLMOutput,
    DoubtAgentLLMOutput,
    MetaExtractorLLMOutput,
    MetaExtractorRevisionLLMOutput,
    ResponsibilityDetectorLLMOutput,
    ShortDescriptionLLMOutput,
    SkillMatcherLLMOutput,
    normalize_responsibility_output,
    normalize_skill_output,
)
from agent_service.app.schemas import (
    AnalysisResultData,
    AnalysisSuccessPayload,
    CandidateMetadata,
    ExperienceItem,
    RedFlagItem,
    ResultCandidateMetadata,
    ScoringPayload,
    SkillMatchItem,
)
from agent_service.app.graph.utils import (
    AUTO_FLAGS_CATALOG,
    AGENT_NAMES,
    calculate_rating,
    calculate_total_exp_years,
    check_insufficient_experience,
    check_employment_gap,
    check_frequent_job_changes,
    check_short_tenure,
    check_date_conflict,
)


_DATE_RE = re.compile(r"^(0[1-9]|1[0-2])-\d{4}$")

def _revision_notes(state: dict[str, Any], agent_name: str) -> tuple[str, list[dict[str, str]]] | None:
    structure = (state.get("structure_revision_requests") or {}).get(agent_name)
    if structure:
        return ("structure", structure)
    logic = (state.get("logic_revision_requests") or {}).get(agent_name)
    if logic:
        return ("logic", logic)
    return None


_SKILL_GROUPS = ("required_skills", "important_skills", "nice_to_have_skills")


def _prev_items_skill(state: dict[str, Any], revision_notes: list[dict]) -> dict[str, list[tuple[int, dict]]]:
    """Возвращает {group: [(skill_id, item), ...]} только для навыков, упомянутых в revision_notes."""
    affected: dict[str, dict[int, dict]] = {}
    skill_match = state.get("skill_match_result") or {}
    for note in revision_notes:
        target_id = note.get("target_id", "")
        if ":" not in target_id:
            continue
        group, raw_idx = target_id.split(":", 1)
        if group not in _SKILL_GROUPS:
            continue
        try:
            idx = int(raw_idx)
        except ValueError:
            continue
        group_items = skill_match.get(group, [])
        if 0 <= idx < len(group_items):
            affected.setdefault(group, {})[idx] = group_items[idx]
    return {
        group: sorted(idx_items.items())
        for group, idx_items in affected.items()
    }


def _prev_items_responsibility(state: dict[str, Any], revision_notes: list[dict]) -> list[tuple[int, dict]]:
    """Возвращает [(req_idx, item), ...] только для затронутых обязанностей."""
    responsibilities = state.get("responsibility_result") or []
    affected_indices: dict[int, dict] = {}
    for note in revision_notes:
        try:
            idx = int(note.get("target_id", ""))
        except ValueError:
            continue
        if 0 <= idx < len(responsibilities):
            affected_indices[idx] = responsibilities[idx]
    return sorted(affected_indices.items())


def _prev_items_doubt(state: dict[str, Any], revision_notes: list[dict]) -> list[dict]:
    """Возвращает только затронутые флаги по flag_code из revision_notes."""
    doubt = state.get("doubt_result") or []
    affected_codes = {note.get("target_id", "") for note in revision_notes if note.get("target_id")}
    return [f for f in doubt if f.get("flag_code") in affected_codes]


def _filter_arbitr_items(
    state: dict[str, Any],
    revision_requests: dict[str, list[dict]],
) -> tuple[dict[str, list[tuple[int, dict]]], list[tuple[int, dict]], list[dict], list[tuple[int, dict]]]:
    """Возвращает отфильтрованные пронумерованные данные для re-check итерации арбитра."""
    # skill_matcher: target_id = "required_skills:2"
    skill_match = state.get("skill_match_result") or {}
    skill_by_group: dict[str, dict[int, dict]] = {}
    for note in revision_requests.get("skill_matcher", []):
        tid = note.get("target_id", "")
        if ":" not in tid:
            continue
        group, raw_idx = tid.split(":", 1)
        if group not in _SKILL_GROUPS:
            continue
        try:
            idx = int(raw_idx)
        except ValueError:
            continue
        group_items = skill_match.get(group, [])
        if 0 <= idx < len(group_items):
            skill_by_group.setdefault(group, {})[idx] = group_items[idx]
    skill_items = {g: sorted(items.items()) for g, items in skill_by_group.items()}

    # responsibility_detector: target_id = "0", "3"
    resp = state.get("responsibility_result") or []
    resp_indices: set[int] = set()
    for note in revision_requests.get("responsibility_detector", []):
        try:
            resp_indices.add(int(note.get("target_id", "")))
        except ValueError:
            continue
    resp_items = [(i, resp[i]) for i in sorted(resp_indices) if i < len(resp)]

    # doubt_agent: target_id = flag_code
    doubt = state.get("doubt_result") or []
    doubt_codes = {note.get("target_id", "") for note in revision_requests.get("doubt_agent", []) if note.get("target_id")}
    doubt_items = [f for f in doubt if f.get("flag_code") in doubt_codes]

    # meta_extractor: target_id = "experience:0"
    exp = (state.get("metadata_result") or {}).get("experience", [])
    exp_indices: set[int] = set()
    for note in revision_requests.get("meta_extractor", []):
        tid = note.get("target_id", "")
        if not tid.startswith("experience:"):
            continue
        try:
            exp_indices.add(int(tid.split(":", 1)[1]))
        except ValueError:
            continue
    exp_items = [(i, exp[i]) for i in sorted(exp_indices) if i < len(exp)]

    return skill_items, resp_items, doubt_items, exp_items


def _merge_skill_match(
    existing: dict,
    partial_raw: Any,
    vacancy: dict,
) -> dict:
    result = {}
    for group in _SKILL_GROUPS:
        raw_group = getattr(partial_raw, group, [])
        if raw_group:
            vacancy_skills = vacancy.get(group, [])
            new_by_skill = {}
            for item in raw_group:
                if 0 <= item.skill_id < len(vacancy_skills):
                    skill_name = vacancy_skills[item.skill_id]
                    new_by_skill[skill_name] = SkillMatchItem(
                        skill=skill_name,
                        found=item.found,
                        evidence=item.evidence,
                    ).model_dump()
            result[group] = [
                new_by_skill[item["skill"]] if item["skill"] in new_by_skill else item
                for item in existing.get(group, [])
            ]
        else:
            result[group] = existing.get(group, [])
    return result


def _merge_responsibility(
    existing: list,
    partial_raw: Any,
    vacancy: dict,
) -> list:
    """
    Нормализует requirement_id → responsibility_text через список вакансии.
    Обновляет только те элементы, requirement_id которых явно присутствовал в partial_raw.
    """
    explicit_req_ids = {item.requirement_id for item in partial_raw.responsibilities}
    if not explicit_req_ids:
        return existing
    partial_normalized = normalize_responsibility_output(vacancy, partial_raw)
    responsibilities_list = vacancy.get("responsibilities", [])
    new_by_text = {
        text: partial_normalized[req_id]
        for req_id, text in enumerate(responsibilities_list)
        if req_id in explicit_req_ids
    }
    return [
        new_by_text[item["responsibility_text"]].model_dump() if item["responsibility_text"] in new_by_text else item
        for item in existing
    ]


_CATALOG_DESCRIPTIONS = {entry["code"]: entry["description"] for entry in RED_FLAGS_CATALOG}


def _doubt_flag_to_dict(flag: Any) -> dict:
    return RedFlagItem(
        flag_code=flag.flag_code,
        description=_CATALOG_DESCRIPTIONS.get(flag.flag_code, ""),
        evidence=flag.evidence,
    ).model_dump()

def _merge_doubt(existing: list, partial_raw: Any, affected_codes: set[str]) -> list:
    new_flags = {flag.flag_code: _doubt_flag_to_dict(flag) for flag in partial_raw.red_flags}
    merged = []
    for item in existing:
        code = item["flag_code"]
        if code in affected_codes:
            if code in new_flags:
                merged.append(new_flags[code])
            # иначе — флаг удалён, не включаем
        else:
            merged.append(item)
    return merged


@dataclass(slots=True)
class AnalysisNodes:
    llm_client: Any
    tracer: Any
    max_arbitr_iterations: int
    w_responsibilities: float
    w_must_have: float
    w_important: float
    w_nice_to_have: float

    async def prepare_input(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("prepare_input", state):
            vacancy = state.get("vacancy", {})
            resume_text = str(state.get("resume_text", "")).strip()
            return {
                "vacancy": vacancy,
                "resume_text": resume_text,
                "structure_iteration": 0,
                "arbitr_iteration": 0,
                "structure_revision_requests": {},
                "logic_revision_requests": {},
            }

    async def meta_extractor(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("meta_extractor", state):
            revision = _revision_notes(state, "meta_extractor")
            if revision is None:
                prompt = meta_extractor_prompt(state["resume_text"])
            elif revision[0] == "structure":
                prompt = meta_extractor_structure_revision_prompt(state["resume_text"], revision[1])
            else:
                prev_exp = (state.get("metadata_result") or {}).get("experience", [])
                exp_indices: set[int] = set()
                for note in revision[1]:
                    tid = note.get("target_id", "")
                    if tid.startswith("experience:"):
                        try:
                            exp_indices.add(int(tid.split(":", 1)[1]))
                        except ValueError:
                            pass
                filtered_exp = [(i, prev_exp[i]) for i in sorted(exp_indices) if i < len(prev_exp)]
                prompt = meta_extractor_logic_revision_prompt(
                    state["resume_text"],
                    revision[1],
                    filtered_exp,
                )
                raw = await self.llm_client.invoke_structured_async(prompt, MetaExtractorRevisionLLMOutput)
                revised_by_index = {item.index: item for item in raw.experience}
                prev_meta = state.get("metadata_result") or {}
                new_exp_dicts: list[dict] = []
                for i, exp_item in enumerate(prev_exp):
                    if i in exp_indices:
                        if i in revised_by_index:
                            rev = revised_by_index[i]
                            new_exp_dicts.append({
                                "place": rev.place,
                                "position": rev.position,
                                "start_date": rev.start_date,
                                "end_date": rev.end_date,
                            })
                    else:
                        new_exp_dicts.append(exp_item)
                experience_items = [ExperienceItem(**e) for e in new_exp_dicts]
                metadata = CandidateMetadata(
                    full_name=prev_meta.get("full_name", "Unknown"),
                    total_exp_years=calculate_total_exp_years(new_exp_dicts),
                    contacts=prev_meta.get("contacts", ""),
                    education=prev_meta.get("education", ""),
                    experience=experience_items,
                )
                return {"metadata_result": metadata.model_dump()}
            raw = await self.llm_client.invoke_structured_async(prompt, MetaExtractorLLMOutput)
            experience_dicts = [item.model_dump() for item in raw.experience]
            metadata = CandidateMetadata(
                full_name=raw.full_name,
                total_exp_years=calculate_total_exp_years(experience_dicts),
                contacts=raw.contacts,
                education=raw.education,
                experience=raw.experience,
            )
            return {"metadata_result": metadata.model_dump()}

    async def skill_matcher(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("skill_matcher", state):
            vacancy = state["vacancy"]
            must_have = vacancy.get("required_skills", [])
            important = vacancy.get("important_skills", [])
            nice_to_have = vacancy.get("nice_to_have_skills", [])
            revision = _revision_notes(state, "skill_matcher")
            if revision is None:
                prompt = skill_matcher_prompt(state["resume_text"], must_have, important, nice_to_have)
                raw = await self.llm_client.invoke_structured_async(prompt, SkillMatcherLLMOutput)
                normalized = normalize_skill_output(vacancy, raw)
                return {"skill_match_result": {k: [item.model_dump() for item in v] for k, v in normalized.items()}}
            prev = _prev_items_skill(state, revision[1])
            if revision[0] == "structure":
                prompt = skill_matcher_structure_revision_prompt(state["resume_text"], must_have, important, nice_to_have, revision[1], prev)
            else:
                prompt = skill_matcher_logic_revision_prompt(state["resume_text"],revision[1], prev)
            raw = await self.llm_client.invoke_structured_async(prompt, SkillMatcherLLMOutput)
            return {"skill_match_result": _merge_skill_match(state.get("skill_match_result", {}), raw, vacancy)}

    async def responsibility_detector(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("responsibility_detector", state):
            vacancy = state["vacancy"]
            responsibilities = vacancy.get("responsibilities", [])
            revision = _revision_notes(state, "responsibility_detector")
            if revision is None:
                prompt = responsibility_detector_prompt(state["resume_text"], responsibilities)
                raw = await self.llm_client.invoke_structured_async(prompt, ResponsibilityDetectorLLMOutput)
                normalized = normalize_responsibility_output(vacancy, raw)
                return {"responsibility_result": [item.model_dump() for item in normalized]}
            prev = _prev_items_responsibility(state, revision[1])
            if revision[0] == "structure":
                prompt = responsibility_detector_structure_revision_prompt(state["resume_text"], responsibilities, revision[1], prev)
            else:
                prompt = responsibility_detector_logic_revision_prompt(state["resume_text"], revision[1], prev)
            raw = await self.llm_client.invoke_structured_async(prompt, ResponsibilityDetectorLLMOutput)
            return {"responsibility_result": _merge_responsibility(state.get("responsibility_result", []), raw, vacancy)}

    async def doubt_agent(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("doubt_agent", state):
            revision = _revision_notes(state, "doubt_agent")
            if revision is None:
                prompt = doubt_agent_prompt(state["resume_text"])
                raw = await self.llm_client.invoke_structured_async(prompt, DoubtAgentLLMOutput)
                return {"doubt_result": [_doubt_flag_to_dict(flag) for flag in raw.red_flags]}
            prev = _prev_items_doubt(state, revision[1])
            if revision[0] == "structure":
                prompt = doubt_agent_structure_revision_prompt(state["resume_text"], revision[1], prev)
            else:
                prompt = doubt_agent_logic_revision_prompt(state["resume_text"], revision[1], prev)
            raw = await self.llm_client.invoke_structured_async(prompt, DoubtAgentLLMOutput)
            affected_codes = {note.get("target_id", "") for note in revision[1] if note.get("target_id")}
            return {"doubt_result": _merge_doubt(state.get("doubt_result", []), raw, affected_codes)}

    async def validate_structure(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("validate_structure", state) as span:
            issues: dict[str, list[dict[str, str]]] = {}
            allowed_flag_codes = {f["code"] for f in RED_FLAGS_CATALOG}
            vacancy = state.get("vacancy") or {}

            # meta_extractor
            meta = state.get("metadata_result") or {}
            if not meta.get("full_name", "").strip():
                issues.setdefault("meta_extractor", []).append({
                    "reason": "full_name пустой",
                    "required_fix": "Укажи full_name — имя кандидата из резюме, или 'Unknown', если оно отсутствует.",
                })
            if not isinstance(meta.get("education"), str):
                issues.setdefault("meta_extractor", []).append({
                    "reason": "education не является строкой",
                    "required_fix": "Верни education как строку (пустую строку, если образование не указано).",
                })
            
            for item in meta.get("experience", []):
                if not item.get("place", "").strip() or not item.get("position", "").strip():
                    issues.setdefault("meta_extractor", []).append({
                        "reason": f"элемент experience содержит пустое поле place или position: {item}",
                        "required_fix": "Заполни place и position значениями точно так, как написано в резюме.",
                    })
                for date_field in ("start_date", "end_date"):
                    if not _DATE_RE.match(item.get(date_field, "")):
                        issues.setdefault("meta_extractor", []).append({
                            "reason": f"{date_field} имеет неверный формат: {item}",
                            "required_fix": f"Укажи {date_field} в формате MM-YYYY (например 03-2022).",
                        })

            # skill_matcher
            skill_match = state.get("skill_match_result") or {}
            for group in ("required_skills", "important_skills", "nice_to_have_skills"):
                result_items = skill_match.get(group, [])
                expected_count = len(vacancy.get(group, []))
                if expected_count > 0 and len(result_items) != expected_count:
                    issues.setdefault("skill_matcher", []).append({
                        "reason": f"в группе '{group}' вернулось {len(result_items)} записей, ожидается {expected_count}",
                        "required_fix": f"Верни ровно {expected_count} записей для группы '{group}' — по одной на каждый навык, включая те, которые не найдены (found=false).",
                    })
                for skill_idx, item in enumerate(result_items):
                    target_id = f"{group}:{skill_idx}"
                    if not item.get("evidence", "").strip():
                        issues.setdefault("skill_matcher", []).append({
                            "target_id": target_id,
                            "reason": f"evidence пустой для навыка '{item.get('skill', '')}'",
                            "required_fix": "Укажи evidence — объясни своими словами, почему навык найден или не найден.",
                        })

            # responsibility_detector
            resp_result = state.get("responsibility_result") or []
            expected_resp_count = len(vacancy.get("responsibilities", []))
            if expected_resp_count > 0 and len(resp_result) != expected_resp_count:
                issues.setdefault("responsibility_detector", []).append({
                    "reason": f"вернулось {len(resp_result)} записей, ожидается {expected_resp_count}",
                    "required_fix": f"Верни ровно {expected_resp_count} записей — по одной на каждую обязанность из вакансии.",
                })
            for req_idx, item in enumerate(resp_result):
                exp = int(item.get("candidate_expirience", 0))
                resp_text = item.get("responsibility_text", "")
                target_id = str(req_idx)
                if exp not in (0, 1, 2):
                    issues.setdefault("responsibility_detector", []).append({
                        "target_id": target_id,
                        "reason": f"candidate_expirience={exp} не входит в [0, 1, 2] для обязанности '{resp_text}'",
                        "required_fix": "Укажи candidate_expirience равным 0, 1 или 2.",
                    })
                if not item.get("evidence", "").strip():
                    issues.setdefault("responsibility_detector", []).append({
                        "target_id": target_id,
                        "reason": f"evidence пустой для обязанности '{resp_text}'",
                        "required_fix": "Укажи evidence — объясни своими словами, почему выставлена именно эта оценка.",
                    })

            # doubt_agent
            for flag in state.get("doubt_result") or []:
                flag_code = flag.get("flag_code", "")
                if flag_code not in allowed_flag_codes:
                    issues.setdefault("doubt_agent", []).append({
                        "target_id": flag_code,
                        "reason": f"flag_code '{flag_code}' не входит в список допустимых",
                        "required_fix": f"Используй один из: {', '.join(sorted(allowed_flag_codes))}.",
                    })
                if not flag.get("evidence", "").strip():
                    issues.setdefault("doubt_agent", []).append({
                        "target_id": flag_code,
                        "reason": f"evidence пустой для флага '{flag_code}'",
                        "required_fix": "Укажи evidence, объясняющий, почему это красный флаг.",
                    })

            set_span_attributes(span, {
                "verdict": "fail" if issues else "pass",
                "agents_with_issues": ",".join(sorted(issues.keys())),
                "total_issues": sum(len(v) for v in issues.values()),
                "restarted_agents": ",".join(sorted(issues.keys())),
            })

            if issues:
                return {
                    "structure_revision_requests": issues,
                    "logic_revision_requests": {},
                    "structure_iteration": state.get("structure_iteration", 0) + 1,
                }
            return {
                "structure_revision_requests": {},
            }

    async def arbitr_agent(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("arbitr_agent", state) as span:
            logic_revisions = state.get("logic_revision_requests") or {}
            if logic_revisions:
                skill_items, resp_items, doubt_items, exp_items = _filter_arbitr_items(state, logic_revisions)
            else:
                skill_match = state.get("skill_match_result") or {}
                skill_items = {g: list(enumerate(skill_match.get(g, []))) for g in _SKILL_GROUPS}
                resp_items = list(enumerate(state.get("responsibility_result") or []))
                doubt_items = state.get("doubt_result") or []
                exp_items = list(enumerate((state.get("metadata_result") or {}).get("experience", [])))
            prompt = arbitr_prompt(
                resume_text=state.get("resume_text", ""),
                skill_items=skill_items,
                resp_items=resp_items,
                doubt_items=doubt_items,
                exp_items=exp_items,
                iteration=state.get("arbitr_iteration", 0)
            )
            raw = await self.llm_client.invoke_structured_async(prompt, ArbitrAgentLLMOutput)
            revision_map = {
                agent: [item.model_dump() for item in items if item.explanation.strip()]
                for agent, items in raw.revision_requests.items()
                if agent in AGENT_NAMES and items
            }
            approved = bool(not revision_map)
            decision = "approve" if approved else "revise"

            set_span_attributes(span, {
                "decision": decision,
                "revision_requests_count": len(raw.revision_requests),
                "target_agents": ",".join(sorted(revision_map.keys())),
                "restarted_agents": ",".join(sorted(revision_map.keys())),
            })

            if revision_map:
                return {
                    "structure_revision_requests": {},
                    "logic_revision_requests": revision_map,
                    "arbitr_iteration": state.get("arbitr_iteration", 0) + 1,
                    "structure_iteration": 0,
                }
            return {
                "structure_revision_requests": {},
                "logic_revision_requests": {},
            }

    async def fail_analysis(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("fail_analysis", state):
            raise RuntimeError("Structure validation did not converge within the allowed number of iterations.")

    async def calculate_auto_flags(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("calculate_auto_flags", state):
            meta = state.get("metadata_result") or {}
            experience = meta.get("experience", [])
            min_exp = (state.get("vacancy") or {}).get("min_experience_years") or 0
            actual_exp = meta.get("total_exp_years", 0)

            catalog_by_code = {entry["code"]: entry for entry in AUTO_FLAGS_CATALOG}

            def make_flag(code: str) -> dict:
                entry = catalog_by_code[code]
                return RedFlagItem(flag_code=entry["code"], description=entry["description"]).model_dump()

            new_flags = []

            if check_insufficient_experience(min_exp, actual_exp):
                new_flags.append(make_flag("INSUFFICIENT_EXPERIENCE"))

            if experience:
                if check_employment_gap(experience):
                    new_flags.append(make_flag("EMPLOYMENT_GAP"))
                if check_frequent_job_changes(experience):
                    new_flags.append(make_flag("FREQUENT_JOB_CHANGES"))
                if check_short_tenure(experience):
                    new_flags.append(make_flag("SHORT_TENURE"))
                if check_date_conflict(experience):
                    new_flags.append(make_flag("DATE_CONFLICT"))

            if not new_flags:
                return {}
            return {"doubt_result": list(state.get("doubt_result", [])) + new_flags}

    async def calculate_scoring(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("calculate_scoring", state):
            skill_result = state.get("skill_match_result", {})
            responsibility_result = state.get("responsibility_result", [])
            doubt_result = state.get("doubt_result", [])

            must_have_items = skill_result.get("required_skills", [])
            important_items = skill_result.get("important_skills", [])
            nice_to_have_items = skill_result.get("nice_to_have_skills", [])

            must_have_found = sum(1 for item in must_have_items if item.get("found"))
            important_found = sum(1 for item in important_items if item.get("found"))
            nice_to_have_found = sum(1 for item in nice_to_have_items if item.get("found"))

            responsibility_score = sum(int(item.get("candidate_expirience", 0)) for item in responsibility_result)
            responsibilities_count = sum(
                1 for item in responsibility_result if int(item.get("candidate_expirience", 0)) > 0
            )
            red_flags_count = len(doubt_result)

            rating = calculate_rating(
                responsibility_score=responsibility_score,
                responsibility_total=len(responsibility_result),
                must_have_found=must_have_found,
                must_have_total=len(must_have_items),
                important_found=important_found,
                important_total=len(important_items),
                nice_to_have_found=nice_to_have_found,
                nice_to_have_total=len(nice_to_have_items),
                w_responsibilities=self.w_responsibilities,
                w_must_have=self.w_must_have,
                w_important=self.w_important,
                w_nice_to_have=self.w_nice_to_have,
            )
            scoring = ScoringPayload(
                rating=rating,
                must_have_count=must_have_found,
                important_count=important_found,
                nice_to_have_count=nice_to_have_found,
                responsibilities_count=responsibilities_count,
                red_flags_count=red_flags_count,
            )
            return {"scoring_result": scoring.model_dump()}

    async def short_description_builder(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("short_description_builder", state):
            prompt = short_description_prompt(
                metadata_result=state.get("metadata_result", {}),
                skill_match_result=state.get("skill_match_result", {}),
                responsibility_result=state.get("responsibility_result", []),
                doubt_result=state.get("doubt_result", []),
                scoring_result=state.get("scoring_result", {}),
            )
            try:
                short_output = await self.llm_client.invoke_structured_async(prompt, ShortDescriptionLLMOutput)
                short_description = short_output.short_description.strip()
            except Exception:
                short_description = ""

            if not short_description:
                red_flags_count = state.get("scoring_result", {}).get("red_flags_count", 0)
                short_description = (
                    "Candidate analysis completed. "
                    f"Detected {red_flags_count} red flags. "
                    "Review detailed sections for evidence."
                )

            return {"short_description": short_description}

    async def finalize_result(self, state: dict[str, Any]) -> dict[str, Any]:
        async with self._span("finalize_result", state):
            meta = state.get("metadata_result", {})
            skill_result = state.get("skill_match_result", {})
            responsibility_result = state.get("responsibility_result", [])
            doubt_result = state.get("doubt_result", [])
            scoring = state.get("scoring_result", {})

            # Найденные навыки — имена строками из всех групп
            skills: list[str] = []
            for group in ("required_skills", "important_skills", "nice_to_have_skills"):
                for item in skill_result.get(group, []):
                    if item.get("found"):
                        skills.append(item["skill"])

            # Опыт по ответственностям — текст хранится прямо в элементе
            similar_experience: list[str] = []
            same_experience: list[str] = []
            for item in responsibility_result:
                exp = int(item.get("candidate_expirience", 0))
                text = item.get("responsibility_text", "")
                if text:
                    if exp == 1:
                        similar_experience.append(text)
                    elif exp == 2:
                        same_experience.append(text)

            # Red flags — описания строками
            red_flags: list[str] = [
                flag.get("description", "") for flag in doubt_result if flag.get("description")
            ]

            payload = AnalysisSuccessPayload(
                application_id=state["application_id"],
                result=AnalysisResultData(
                    candidate_metadata=ResultCandidateMetadata(
                        candidate_full_name=meta.get("full_name", "Unknown"),
                        candidate_total_experience_years=meta.get("total_exp_years", 0),
                        candidate_contacts=meta.get("contacts", ""),
                        candidate_education=meta.get("education", ""),
                    ),
                    short_description=state.get("short_description", ""),
                    rating=scoring.get("rating", 0),
                    skills=skills,
                    similar_experience=similar_experience,
                    same_experience=same_experience,
                    red_flags=red_flags,
                ),
            )
            return {"final_result": payload.model_dump()}

    @asynccontextmanager
    async def _span(self, span_name: str, state: dict[str, Any]) -> Any:
        t0 = time.monotonic()
        with self.tracer.start_as_current_span(span_name) as span:
            span.set_attribute("openinference.span.kind", "AGENT")
            span.set_attribute("session.id", str(state.get("application_id", "")))
            span.set_attribute("application_id", str(state.get("application_id", "")))
            span.set_attribute("agent_name", span_name)
            span.set_attribute("structure_iteration", state.get("structure_iteration", 0))
            span.set_attribute("arbitr_iteration", state.get("arbitr_iteration", 0))
            try:
                yield span
            except Exception as exc:
                span.set_status(StatusCode.ERROR, str(exc))
                raise
            finally:
                span.set_attribute("duration_ms", int((time.monotonic() - t0) * 1000))

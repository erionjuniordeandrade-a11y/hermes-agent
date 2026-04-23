from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agent.skill_utils import get_all_skills_dirs, iter_skill_index_files, parse_frontmatter
from hermes_constants import get_skills_dir

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "by", "for", "from", "how",
    "i", "if", "in", "into", "is", "it", "make", "my", "now", "of", "on", "or", "our",
    "please", "run", "says", "skill", "so", "that", "the", "this", "to", "use", "when",
    "with", "you", "your",
}
_SECTION_HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")
_BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*\S)\s*$")
_TRIGGER_LINE_RE = re.compile(r"^\s*(?:[-*+]\s*)?(?:trigger on|triggers?)\s*:\s*(.+)$", re.IGNORECASE)
_DIRECT_USE_WHEN_RE = re.compile(r"^\s*use when\s+(.+)$", re.IGNORECASE)


@dataclass
class SkillRecord:
    name: str
    path: Path
    category: str
    description: str
    triggers: list[str]
    script_refs: list[str]
    routing_examples: list[dict[str, str]]
    source: str
    is_bundled: bool
    managed: bool


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]



def _normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())



def _tokenize(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", (value or "").lower())
        if token not in _STOPWORDS and len(token) > 1
    }



def _extract_description(frontmatter: dict[str, Any], body: str) -> str:
    description = str(frontmatter.get("description") or "").strip()
    if description:
        return description
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            return line
    return ""



def _extract_frontmatter_triggers(frontmatter: dict[str, Any]) -> list[str]:
    results: list[str] = []
    for item in _as_list(frontmatter.get("triggers")):
        text = _normalized_text(str(item))
        if text:
            results.append(text)
    metadata = frontmatter.get("metadata") or {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    if isinstance(hermes, dict):
        for item in _as_list(hermes.get("triggers")):
            text = _normalized_text(str(item))
            if text:
                results.append(text)
    return results



def _extract_body_triggers(body: str) -> list[str]:
    results: list[str] = []
    in_trigger_section = False
    for raw_line in body.splitlines():
        line = raw_line.rstrip()
        heading = _SECTION_HEADING_RE.match(line.strip())
        if heading:
            heading_text = heading.group(1).strip().lower()
            in_trigger_section = heading_text in {"when to use", "use when", "triggers", "trigger phrases"}
            continue

        direct_match = _TRIGGER_LINE_RE.match(line)
        if direct_match:
            results.extend(_split_trigger_text(direct_match.group(1)))
            continue

        use_when_match = _DIRECT_USE_WHEN_RE.match(line.strip())
        if use_when_match:
            results.append(_normalized_text(use_when_match.group(1)))
            continue

        if in_trigger_section:
            bullet = _BULLET_RE.match(line)
            if bullet:
                text = _normalized_text(bullet.group(1))
                if text:
                    results.append(text)
            elif line.strip() == "":
                continue
            elif not line.startswith(" "):
                in_trigger_section = False
    return results



def _split_trigger_text(text: str) -> list[str]:
    raw = _normalized_text(text)
    if not raw:
        return []
    if "," not in raw:
        return [raw]
    return [part.strip() for part in raw.split(",") if part.strip()]



def _extract_script_refs(frontmatter: dict[str, Any], body: str) -> list[str]:
    refs: list[str] = []
    for item in _as_list(frontmatter.get("scripts")):
        text = _normalized_text(str(item))
        if text.startswith(("scripts/", "references/", "templates/", "assets/")):
            refs.append(text)
    metadata = frontmatter.get("metadata") or {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    if isinstance(hermes, dict):
        for item in _as_list(hermes.get("scripts")):
            text = _normalized_text(str(item))
            if text.startswith(("scripts/", "references/", "templates/", "assets/")):
                refs.append(text)
    return sorted(dict.fromkeys(refs))



def _extract_routing_examples(frontmatter: dict[str, Any], skill_name: str) -> list[dict[str, str]]:
    examples: list[dict[str, str]] = []
    candidates = _as_list(frontmatter.get("routing_examples"))
    metadata = frontmatter.get("metadata") or {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    if isinstance(hermes, dict):
        candidates.extend(_as_list(hermes.get("routing_examples")))

    for item in candidates:
        if isinstance(item, str):
            intent = _normalized_text(item)
            if intent:
                examples.append({"intent": intent, "expected_skill": skill_name})
            continue
        if not isinstance(item, dict):
            continue
        intent = _normalized_text(str(item.get("intent") or ""))
        expected = _normalized_text(str(item.get("expected_skill") or skill_name))
        if intent and expected:
            examples.append({"intent": intent, "expected_skill": expected})
    return examples



def _is_managed_skill(frontmatter: dict[str, Any], triggers: list[str], routing_examples: list[dict[str, str]]) -> bool:
    metadata = frontmatter.get("metadata") or {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    if isinstance(hermes, dict) and hermes.get("enforce_routing"):
        return True
    return bool(triggers or routing_examples)



def _skill_source(path: Path, local_skills_dir: Path) -> str:
    try:
        path.relative_to(local_skills_dir)
        return "local"
    except ValueError:
        return "external"



def discover_skill_records(
    *,
    skills_dirs: list[Path] | None = None,
    bundled_skill_names: set[str] | None = None,
    include_bundled: bool = False,
) -> list[SkillRecord]:
    local_skills_dir = get_skills_dir()
    bundled_skill_names = bundled_skill_names or set()
    dirs = skills_dirs or get_all_skills_dirs()
    seen: set[str] = set()
    records: list[SkillRecord] = []

    for base_dir in dirs:
        if not base_dir.exists():
            continue
        for skill_md in iter_skill_index_files(base_dir, "SKILL.md"):
            raw = skill_md.read_text(encoding="utf-8")
            frontmatter, body = parse_frontmatter(raw)
            name = str(frontmatter.get("name") or skill_md.parent.name).strip() or skill_md.parent.name
            if name in seen:
                continue
            is_bundled = name in bundled_skill_names
            if is_bundled and not include_bundled:
                continue
            seen.add(name)
            rel_parts = skill_md.parent.relative_to(base_dir).parts
            category = rel_parts[0] if len(rel_parts) > 1 else "general"
            description = _extract_description(frontmatter, body)
            triggers = sorted(dict.fromkeys(_extract_frontmatter_triggers(frontmatter) + _extract_body_triggers(body)))
            routing_examples = _extract_routing_examples(frontmatter, name)
            records.append(
                SkillRecord(
                    name=name,
                    path=skill_md.parent,
                    category=category,
                    description=description,
                    triggers=triggers,
                    script_refs=_extract_script_refs(frontmatter, body),
                    routing_examples=routing_examples,
                    source=_skill_source(skill_md.parent, local_skills_dir),
                    is_bundled=is_bundled,
                    managed=_is_managed_skill(frontmatter, triggers, routing_examples),
                )
            )
    return records



def resolve_skill(intent: str, records: Iterable[SkillRecord]) -> dict[str, Any]:
    intent_tokens = _tokenize(intent)
    scored: list[tuple[float, SkillRecord]] = []
    for record in records:
        phrases = list(record.triggers) or ([record.description] if record.description else [])
        best = 0.0
        for phrase in phrases:
            phrase_tokens = _tokenize(phrase)
            if not phrase_tokens:
                continue
            overlap = len(intent_tokens & phrase_tokens)
            if overlap == 0:
                continue
            score = overlap / max(1, len(phrase_tokens))
            if phrase.lower() in intent.lower() or intent.lower() in phrase.lower():
                score += 0.5
            best = max(best, score)
        if best > 0:
            scored.append((best, record))
    scored.sort(key=lambda item: (-item[0], item[1].name))
    if not scored:
        return {"skill": None, "score": 0.0, "runner_up": None}
    top_score, top_record = scored[0]
    runner_up = scored[1][1].name if len(scored) > 1 and abs(scored[1][0] - top_score) < 0.15 else None
    return {"skill": top_record.name, "score": top_score, "runner_up": runner_up}



def run_skills_doctor(
    *,
    skills_dirs: list[Path] | None = None,
    bundled_skill_names: set[str] | None = None,
    include_bundled: bool = False,
    managed_only: bool = False,
) -> dict[str, Any]:
    records = discover_skill_records(
        skills_dirs=skills_dirs,
        bundled_skill_names=bundled_skill_names,
        include_bundled=include_bundled,
    )
    if managed_only:
        records = [record for record in records if record.managed]

    issues: list[dict[str, Any]] = []
    explicit_trigger_map: dict[str, list[str]] = {}
    routing_examples_total = 0
    routing_examples_failed = 0
    missing_script_refs = 0

    for record in records:
        if not record.triggers and not record.is_bundled:
            issues.append(
                {
                    "code": "missing_trigger",
                    "severity": "warning",
                    "skill": record.name,
                    "path": str(record.path),
                    "message": "Custom skill has no explicit routing triggers.",
                }
            )
        for trigger in record.triggers:
            explicit_trigger_map.setdefault(trigger.lower(), []).append(record.name)
        for script_ref in record.script_refs:
            if not (record.path / script_ref).exists():
                missing_script_refs += 1
                issues.append(
                    {
                        "code": "missing_script",
                        "severity": "error",
                        "skill": record.name,
                        "path": str(record.path / script_ref),
                        "message": f"Referenced local script/file missing: {script_ref}",
                    }
                )
        for example in record.routing_examples:
            routing_examples_total += 1
            resolved = resolve_skill(example["intent"], records)
            if resolved["skill"] != example["expected_skill"] or resolved.get("runner_up"):
                routing_examples_failed += 1
                issues.append(
                    {
                        "code": "resolver_eval_failed",
                        "severity": "error",
                        "skill": record.name,
                        "path": str(record.path),
                        "message": (
                            f"Intent '{example['intent']}' resolved to {resolved['skill']!r} "
                            f"instead of {example['expected_skill']!r}"
                        ),
                    }
                )

    for trigger, skills in explicit_trigger_map.items():
        if len(skills) > 1:
            issues.append(
                {
                    "code": "trigger_overlap",
                    "severity": "error",
                    "skill": ", ".join(sorted(skills)),
                    "path": "",
                    "message": f"Exact trigger overlap: '{trigger}'",
                }
            )

    report = {
        "summary": {
            "skills_scanned": len(records),
            "custom_skills_scanned": sum(1 for record in records if not record.is_bundled),
            "issues": len(issues),
            "routing_examples_total": routing_examples_total,
            "routing_examples_failed": routing_examples_failed,
            "missing_script_refs": missing_script_refs,
        },
        "issues": issues,
        "skills": [
            {
                "name": record.name,
                "path": str(record.path),
                "category": record.category,
                "triggers": record.triggers,
                "source": record.source,
                "is_bundled": record.is_bundled,
                "managed": record.managed,
            }
            for record in records
        ],
    }
    return report



def format_skills_doctor_report(report: dict[str, Any]) -> str:
    lines = [
        "Skill routing audit",
        f"- skills scanned: {report['summary']['skills_scanned']}",
        f"- routing examples: {report['summary']['routing_examples_total']} total / {report['summary']['routing_examples_failed']} failed",
        f"- missing script refs: {report['summary']['missing_script_refs']}",
    ]
    if not report["issues"]:
        lines.append("- issues: none")
        return "\n".join(lines)
    lines.append(f"- issues: {len(report['issues'])}")
    for issue in report["issues"][:20]:
        lines.append(f"  • [{issue['code']}] {issue['skill']} — {issue['message']}")
    if len(report["issues"]) > 20:
        lines.append(f"  • ... {len(report['issues']) - 20} more")
    return "\n".join(lines)



def report_as_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True)

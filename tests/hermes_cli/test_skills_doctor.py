from pathlib import Path

import pytest



def _write_skill(root: Path, relative_dir: str, skill_md: str, extra_files: dict[str, str] | None = None) -> Path:
    skill_dir = root / relative_dir
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(skill_md, encoding="utf-8")
    for rel_path, content in (extra_files or {}).items():
        target = skill_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return skill_dir



def test_skills_doctor_flags_custom_skill_without_explicit_triggers(tmp_path):
    from hermes_cli.skills_doctor import run_skills_doctor

    _write_skill(
        tmp_path,
        "productivity/custom-skill",
        """---
name: custom-skill
description: A custom skill with no explicit routing metadata.
---

# Custom Skill

This one is too vague.
""",
    )

    report = run_skills_doctor(skills_dirs=[tmp_path], bundled_skill_names=set(), include_bundled=True)

    assert any(
        issue["code"] == "missing_trigger" and issue["skill"] == "custom-skill"
        for issue in report["issues"]
    )



def test_skills_doctor_accepts_when_to_use_bullets_as_explicit_triggers(tmp_path):
    from hermes_cli.skills_doctor import run_skills_doctor

    _write_skill(
        tmp_path,
        "productivity/routed-skill",
        """---
name: routed-skill
description: Harden a tricky workflow.
---

# Routed Skill

## When to Use
- user says skillify it
- user says make this permanent
- after a tricky fix worked and should not be lost
""",
    )

    report = run_skills_doctor(skills_dirs=[tmp_path], bundled_skill_names=set(), include_bundled=True)

    assert not any(
        issue["code"] == "missing_trigger" and issue["skill"] == "routed-skill"
        for issue in report["issues"]
    )



def test_skills_doctor_flags_missing_referenced_scripts(tmp_path):
    from hermes_cli.skills_doctor import run_skills_doctor

    _write_skill(
        tmp_path,
        "productivity/script-skill",
        """---
name: script-skill
description: Skill with a broken local script reference.
triggers:
  - repair the script skill
metadata:
  hermes:
    scripts:
      - scripts/missing.sh
---

Run the bundled helper before anything else.
""",
    )

    report = run_skills_doctor(skills_dirs=[tmp_path], bundled_skill_names=set(), include_bundled=True)

    assert any(
        issue["code"] == "missing_script" and issue["skill"] == "script-skill"
        for issue in report["issues"]
    )



def test_skills_doctor_flags_trigger_overlap(tmp_path):
    from hermes_cli.skills_doctor import run_skills_doctor

    _write_skill(
        tmp_path,
        "productivity/first-skill",
        """---
name: first-skill
description: First skill.
triggers:
  - webhook oauth callback
---
""",
    )
    _write_skill(
        tmp_path,
        "productivity/second-skill",
        """---
name: second-skill
description: Second skill.
triggers:
  - webhook oauth callback
---
""",
    )

    report = run_skills_doctor(skills_dirs=[tmp_path], bundled_skill_names=set(), include_bundled=True)

    assert any(issue["code"] == "trigger_overlap" for issue in report["issues"])



def test_skills_doctor_runs_routing_examples(tmp_path):
    from hermes_cli.skills_doctor import run_skills_doctor

    _write_skill(
        tmp_path,
        "productivity/calendar-recall",
        """---
name: calendar-recall
description: Search historical calendar data first.
triggers:
  - old trip lookup
  - historical calendar event
routing_examples:
  - intent: find my old Singapore trip
    expected_skill: calendar-recall
---

# Calendar Recall
""",
        extra_files={"scripts/search.sh": "#!/bin/bash\nexit 0\n"},
    )

    report = run_skills_doctor(skills_dirs=[tmp_path], bundled_skill_names=set(), include_bundled=True)

    assert report["summary"]["routing_examples_total"] == 1
    assert report["summary"]["routing_examples_failed"] == 0
    assert not any(issue["code"] == "resolver_eval_failed" for issue in report["issues"])

# Hermes Agent Governance Layer Design

Date: 2026-04-10
Status: approved for planning

## Summary

Add a lightweight governance layer to Hermes Agent that improves operational judgment without breaking the current architecture.

This layer introduces three connected capabilities:

1. approval policies
2. post-task reflection
3. memory confidence and decay metadata

These features share the same underlying purpose: making Hermes more reliable, more self-aware, and less likely to become confidently wrong or recklessly mutative.

## Goals

- Add explicit approval policies beyond the current dangerous-vs-safe split
- Record structured post-task reflections that help Hermes compound from real work
- Improve memory quality by tracking confidence, source, verification, and decay
- Expose these capabilities through CLI and gateway surfaces
- Keep the initial rollout compatible with the current memory, skill, and tool architecture

## Non-goals

- Full runtime rewrite
- Mandatory migration of all external memory plugins
- Automatic skill creation without user review
- Automatic memory deletion in v1
- A new heavyweight UI system

## Problem

Hermes already has powerful primitives, but three weaknesses remain:

1. approvals are too binary
   - current logic is centered on dangerous command detection
   - this is useful, but not enough for real operational policy
   - many actions should be gated because of context, not just shell syntax

2. completed work does not compound in a structured enough way
   - task outcomes are visible in transcripts, but not captured as reusable structured reflections
   - this makes self-improvement less reliable than it should be

3. memory quality is under-modeled
   - not all memories are equal
   - user-stated facts, inferred facts, stale assumptions, and system-discovered facts should not all rank the same

## Chosen approach

Implement a shared governance layer rather than three isolated feature patches.

This adds small core modules for:

- policy decisioning
- reflection event capture
- memory quality metadata and ranking

This approach avoids feature spaghetti and gives Hermes a coherent operational judgment system.

## Alternatives considered

### 1. Bolt-on features

Add each feature independently in the nearest existing file.

Pros:
- fastest initial coding path

Cons:
- duplicates logic
- poor long-term maintainability
- weak conceptual model
- harder to test consistently

Rejected because it would rot quickly.

### 2. Shared governance layer

Add a small internal subsystem that owns cross-cutting judgment and quality logic.

Pros:
- coherent architecture
- reusable across CLI, gateway, and tools
- easier to test
- safer foundation for later skill scoring and autonomy features

Cons:
- slightly more up-front design work

Chosen approach.

### 3. Full agent-OS refactor

Reframe the whole runtime around policy, state, and lifecycle orchestration.

Pros:
- theoretically cleanest future state

Cons:
- too large for v1
- high regression risk
- would slow delivery for no good reason

Rejected as overkill.

## Architecture

Add three new internal modules:

- `agent/governance.py`
- `agent/reflection.py`
- `agent/memory_quality.py`

### agent/governance.py

Responsibilities:
- load approval policy config
- classify action context
- return a policy decision
- provide human-readable reasoning for CLI/gateway prompts

Decision output should be richer than a boolean. Initial result model:

- `allow`
- `ask`
- `deny`
- `require_preview`

This module should not replace `tools/approval.py`. It should feed it.

### agent/reflection.py

Responsibilities:
- capture structured outcome events after meaningful work
- classify outcome as success, partial, or failure
- record tools used, blockers, and improvement candidates
- emit candidate memory and candidate skill signals

Initial implementation should be append-only and conservative.

### agent/memory_quality.py

Responsibilities:
- define memory metadata fields
- score memory relevance using quality metadata
- support staleness and verification handling
- degrade gracefully when metadata is unavailable

This should support builtin memory first and offer optional compatibility hooks for plugin providers.

## Feature design

## 1. Approval policy system

### Why

Dangerous shell pattern matching is necessary but insufficient.

Hermes needs policy-aware judgment for actions such as:
- sending messages externally
- mutating production state
- applying changes without preview
- performing local reversible edits

### Policy model

Initial policy flags:

- `preview_first`
- `external_requires_approval`
- `prod_mutation_requires_approval`
- `local_file_edits_autoapprove`
- `never_send_without_approval`

These should be part of a named profile system so users can choose a policy posture instead of tuning isolated booleans forever.

Possible built-in profiles:
- `conservative`
- `balanced`
- `trusted-local`

### Behavior

Examples:

- local file edit in workspace
  - likely `allow` if reversible and local edits are auto-approved
- external message send
  - `ask` or `deny` depending on policy
- publish workflow without preview
  - `require_preview`
- production mutation in a sensitive environment
  - `ask` or `deny`

### Integration

Use `tools/approval.py` as the enforcement surface.

The new flow should be:
1. existing dangerous-command detection still runs
2. governance layer evaluates contextual policy
3. final decision and reason are returned to approval UX

Gateway and CLI prompts should say why approval is required.

Example:
- `Approval required: blocked by external_requires_approval`
- `Preview required before publish: blocked by preview_first`

## 2. Post-task reflection

### Why

Hermes should not rely on transcripts alone for learning.

Meaningful work should produce a compact structured reflection that can later support:
- better memory capture
- skill creation suggestions
- skill patch suggestions
- failure analysis
- future scoring systems

### Reflection event model

Initial fields:

- timestamp
- session_id
- task_summary
- outcome: `success | partial | failure`
- tools_used
- blockers
- errors
- what_worked
- candidate_memory
- candidate_skill
- candidate_skill_patch

### Storage

Append-only JSONL file under Hermes home, for example:

- `~/.hermes/memories/reflections.jsonl`

This keeps v1 simple, inspectable, and easy to test.

### Triggering

Reflections should be emitted after meaningful task completion, especially when:
- multiple tools were used
- an error or recovery occurred
- a skill was used or should have been used
- the task ended with a clear outcome

Do not reflect every tiny turn. That would create sludge.

### Behavior in v1

- no automatic skill creation
- no silent edits to memory or skills
- reflections generate signals and suggestions only

## 3. Memory confidence and decay

### Why

A durable memory system is only useful if retrieval quality stays sane.

Hermes should distinguish between:
- user-stated facts
- tool-grounded facts
- inferred assumptions
- stale memories

### Metadata model

Initial metadata fields:

- `confidence`: `low | medium | high`
- `source`: `user | tool | inferred | system`
- `last_verified_at`
- `decay`: `none | slow | medium | fast`

### Retrieval behavior

Ranking should prefer:
- high-confidence items
- recently verified items
- directly user-stated facts over inferred ones

Low-confidence stale inferred items should decay in ranking rather than disappearing immediately.

### Compatibility strategy

Builtin memory gets full support first.

External memory plugins must not break if they cannot store or return these fields. They should continue to work with a reduced-quality path.

This means:
- metadata support should be capability-based
- fallback ranking must still function when metadata is missing

## Skill scoring follow-on

Skill scoring should not be a first-class standalone subsystem in the first pass.

Instead, reflection events should generate score signals such as:
- skill use followed by success
- skill use followed by failure
- stale instructions discovered during execution
- missing steps that required improvisation

These signals can later power a lightweight skill health score.

This avoids premature complexity.

## UX and interfaces

## CLI

Add explicit command surfaces:

- `hermes policy`
  - show active policy profile
  - inspect rule decisions

- `hermes reflections`
  - list recent reflections
  - filter failures
  - show candidate memory and skill actions

- extend `hermes memory status`
  - confidence distribution
  - stale memories
  - unverified inferred memories

Likely slash-command surfaces:
- `/policy`
- `/reflections`
- `/reflect`

## Gateway

Keep gateway surfaces compact.

Expose:
- approval reasons
- small policy summaries
- recent reflection summaries where appropriate

Do not dump large reflection logs into chat surfaces.

## Config

Add top-level config sections:

```yaml
approval_policies:
  enabled: true
  profile: balanced
  profiles:
    conservative:
      preview_first: true
      external_requires_approval: true
      prod_mutation_requires_approval: true
      local_file_edits_autoapprove: false
      never_send_without_approval: true
    balanced:
      preview_first: true
      external_requires_approval: true
      prod_mutation_requires_approval: true
      local_file_edits_autoapprove: true
      never_send_without_approval: true
    trusted-local:
      preview_first: false
      external_requires_approval: true
      prod_mutation_requires_approval: true
      local_file_edits_autoapprove: true
      never_send_without_approval: true

reflection:
  enabled: true
  min_tool_calls: 3
  store_path: memories/reflections.jsonl

memory_quality:
  enabled: true
  prefer_verified: true
  decay_enabled: true
```

Defaults should be conservative enough to prevent reckless behavior.

## Touch points in the existing codebase

Expected primary integration points:

- `run_agent.py`
- `tools/approval.py`
- `tools/memory_tool.py`
- builtin memory provider path
- `tools/skill_manager_tool.py`
- `hermes_cli/config.py`
- `hermes_cli/commands.py`
- `cli.py`
- `gateway/run.py`

## Data and compatibility constraints

### Memory plugins

Do not require every memory plugin to adopt quality metadata immediately.

Rules:
- builtin memory supports full metadata first
- plugin support is optional and capability-driven
- fallback behavior must preserve existing plugin compatibility

### Existing approval flow

Do not remove the current dangerous command system.

Rules:
- keep pattern-based detection intact
- enrich it with contextual governance decisions
- preserve current behavior when policy engine is disabled

### Existing skills

Do not require skill format changes in v1.

Reflection and future skill scoring should work from events and usage signals, not from mandatory new fields in every `SKILL.md`.

## Testing strategy

### Unit tests

Add tests for:
- policy decision matrix
- preview/ask/deny/allow outcomes
- reflection event generation
- memory ranking with confidence and decay
- compatibility fallback when metadata is absent

### Integration tests

Add tests for:
- terminal dangerous command gating with policy reasons
- reflection emission after tool-heavy success and failure cases
- CLI command output for policy and reflections
- gateway approval prompts that include policy reasons

### Regression tests

Add tests for:
- old config still loads cleanly
- policy-disabled mode preserves current behavior
- existing memory providers still register and work

## Rollout plan

### Phase 1

Core engine and config:
- governance engine
- reflection event pipeline
- memory quality ranking and metadata model
- tests

### Phase 2

User-facing surfaces:
- CLI commands
- slash commands
- gateway summaries and approval reasons

### Phase 3

Polish and compounding behavior:
- reflection-driven skill scoring
- proactive candidate suggestions cleanup
- better operator-facing status views

## Default behavior recommendation

- approval policies: enabled by default
- reflections: enabled by default, lightweight
- memory confidence and decay: enabled by default for builtin memory
- automatic skill creation: disabled by default
- automatic memory deletion: disabled by default

## Risks

- over-reflecting and generating noisy junk
- introducing policy friction in workflows that should stay fast
- degrading plugin memory behavior if capability boundaries are not respected
- confusing users with too many config knobs too early

## Mitigations

- only reflect meaningful tasks
- keep named policy profiles, not endless booleans
- use capability checks for metadata-aware memory behavior
- preserve current behavior when new systems are disabled

## Recommendation

Proceed with the shared governance layer.

It gives Hermes a clean path toward stronger judgment, safer autonomy, and real compounding without forcing a destabilizing rewrite.
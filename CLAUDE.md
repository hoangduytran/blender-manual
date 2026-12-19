# CLAUDE.md

The project's development standards live in `.cursor/` (local, git-ignored). They apply to Claude Code exactly as
they apply to Cursor: there is one set of standards, not two. Claude Code does not load `.cursor/` on its own,
so read the files named below yourself.

## Before any development work

1. Read the always-applied rules:
   - `.cursor/rules/architecture.mdc`
   - `.cursor/rules/development-discipline.mdc`
2. Read `.cursor/skills/development-guidelines/SKILL.md` and, for the build tooling under `tools/` and
   `build_files/`, `.cursor/skills/development-guidelines/architecture-technique-guidelines.md`.
3. Follow the quality-gate skills at each stage:

| Stage | Skill |
|---|---|
| Before implementing | `.cursor/skills/architecture-review/SKILL.md` |
| While implementing | `.cursor/skills/implementation-review/SKILL.md` |
| Before every commit | `.cursor/skills/pre-commit-review/SKILL.md` |
| Significant architecture, persistence, concurrency or recovery change | `.cursor/skills/independent-review/SKILL.md` |
| Replacing or removing code | `.cursor/skills/code-retirement/SKILL.md` |

Passing functional tests is not evidence of architectural compliance. Report any conflicting instruction or
architectural blocker before proceeding.

## Other skills, by task

| Task | Read |
|---|---|
| Which tests to run, and how | `.cursor/skills/development-guidelines/development_and_testing_policy.md`, `test_execution_policy.md` |
| Agent teams, review lanes, commit ownership | `.cursor/skills/development-guidelines/team_work_collaboration.md` |
| Threads, locks, exception safety, performance | `.cursor/skills/robustness-guidelines/SKILL.md` |
| Boolean style, efficiency | `.cursor/skills/development-guidelines/coding_boolean_readability.md`, `coding_efficiency.md` |
| Vietnamese translation of PO entries | `.cursor/skills/TRAN_MSGID/SKILL.md`, `.cursor/skills/translation-workflow/SKILL.md` |
| CI / GitHub Actions | `.cursor/skills/git-action/SKILL.md` |
| Plans, RFCs, release notes | `.cursor/skills/project_management/SKILL.md` |

## Delegating to subagents

Every brief to a subagent includes:

> Before starting any implementation, read and follow `.cursor/rules/*.mdc` and the applicable skills in
> `.cursor/skills/` (see `CLAUDE.md`). Before committing, complete the `pre-commit-review` gate. Passing
> functional tests is not sufficient evidence of architectural compliance. Report any conflicting instruction
> or architectural blocker before proceeding.

Delegating work does not delegate responsibility for its quality.

## Standing restrictions

- Work on `feature/new_make_for_foreign_languages`. No merge into `main`, no rebase, no new branches.
- Never commit `.cursor/`. Stage explicit paths only.
- Preserve original RST and PO files, the owner's uncommitted changes, production caches and historical evidence.
- Full Manual runs need the owner's explicit approval; routine work uses the Reduced Manual.

## Shell hazards on this machine

- `sleep` and `kill` are aliased to `sudo` commands in the user's zsh: use `/bin/sleep` and `/bin/kill`.
- Use `/bin/ps` rather than `ps`.

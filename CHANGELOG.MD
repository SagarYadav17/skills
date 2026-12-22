# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Skill `pms-ticket-sync`: makes a PMS import file with new and updated tickets from a PMS export, git history and the changelog. The script checks the PMS import rules before it writes the file. The author map stays in `~/.config/pms-ticket-sync/config.json`.
- The skills have their own repository. Install them with `npx skills add SagarYadav17/skills`. The Git history of the skills came from `SagarYadav17/dotfiles`.
- `LICENSE`: MIT.
- `curate-project-memory`: `references/git-sync.md` and `scripts/vault_pre_commit.py`. A Git pre-commit hook blocks vault commits that look like they hold secrets. The hook skips `.obsidian/`.
- `dispatch-agents`: optional Discord notices (`scripts/notify.py`). A notice is posted only when a webhook URL is in `~/.config/dispatch-agents/discord-webhook` or `DISPATCH_DISCORD_WEBHOOK`. Notices hold ids, codes, counts and flag names, never code or logs.
- `run_worker.sh --review`: Codex reviews the worktree changes with `codex exec review`. The review uses Codex usage, not Claude tokens.
- Skill `dispatch-agents`: Claude plans and reviews. Codex does the coding in separate Git worktrees. The script `run_worker.sh` runs one Codex task and returns code 75 when Codex reaches its usage limit.
- `run_worker.sh` options `--check` and `--allow`. The script runs the checks in the worktree after the worker, compares the diff with the allow-list, and prints a short report.
- Workers reply in JSON (`assets/result-schema.json`). The report shows the token usage of each run.

### Changed

- `curate-project-memory` keeps all project knowledge in the vault. The Notion option is removed.
- `curate-project-memory`: the secret check finds more credential names, for example `DB_PASSWORD` and `AWS_SECRET_ACCESS_KEY`.
- `run_worker.sh` returns code 3 when a task needs review. Code 0 now means: the worker is done, all checks passed, and no flag is set.
- `run_worker.sh` looks for usage-limit words only in the agent's own error messages.
- `dispatch-agents` merges task branches into a local integration branch `dispatch/<goal-id>`. The base branch gets one squashed commit for the whole goal.
- `dispatch-agents` uses only Codex as a worker.

### Removed

- Kimi Code CLI support. A task checkpoint accepts only the agents `claude` and `codex`.
- Plugin manifests for Claude Code, Codex, Kimi and Antigravity. Use the `skills` CLI.
- The copy of the `find-skills` skill. Install it from `vercel-labs/skills`.

## [1.0.0] - 2026-10-08

First tagged release, in `SagarYadav17/dotfiles`.

### Added

- Skill `ste-output`: writes and rewrites text in ASD-STE100 Simplified Technical English.
- Skill `curate-project-memory`: `project_context.py` for shared project context, with tests.

### Changed

- Skill `changelog-manager` uses `ste-output` for the writing style.

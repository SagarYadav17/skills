# Skills

Agent skills for Claude Code and Codex. Each skill is a folder in `skills/` with a `SKILL.md` file.

## Install

Install all skills for your user:

```bash
npx skills add SagarYadav17/skills -g -a claude-code codex -y
```

Install one skill:

```bash
npx skills add SagarYadav17/skills --skill ste-output -g -y
```

Update the installed skills:

```bash
npx skills update -g -y
```

The `skills` CLI puts each skill in `~/.agents/skills`. It links the skill into the folder of each agent.

## Skills

| Skill | What it does |
| --- | --- |
| `bruno-api-docs` | Makes and updates Bruno OpenCollection YAML API collections from backend routes and schemas. |
| `changelog-manager` | Keeps a project-root `CHANGELOG.MD` in the Keep a Changelog format. |
| `curate-project-memory` | Shares project context between coding agents through a local Obsidian vault. |
| `dispatch-agents` | Sends coding tasks to Codex workers in separate Git worktrees, then reviews and merges the results. |
| `frontend-seo` | Audits and fixes technical and on-page SEO in a frontend project. |
| `oci-release-deploy` | Builds, verifies and deploys Linux amd64 Docker release bundles with an installer and Ansible. |
| `ste-output` | Writes and rewrites text in ASD-STE100 Simplified Technical English. |

## Requirements

- Node.js, for the `npx skills` command.
- Python 3.10 or later, for the scripts in `curate-project-memory` and `dispatch-agents`.
- Git.

## Tests

Run the tests of `curate-project-memory` from the repository root:

```bash
python3 -m unittest discover -s skills/curate-project-memory/tests
```

## License

MIT. See `LICENSE`.

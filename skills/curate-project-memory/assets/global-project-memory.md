<!-- project-memory:start -->
## Shared Project Memory

Before substantive work in a Git checkout, use the `curate-project-memory` skill. Its default location is `~/.agents/skills/curate-project-memory`; if it is not there, locate it in the active agent environment. Run its `scripts/project_context.py resolve --repo <working-directory>` with Python 3. If the project is registered and startup loading is enabled, run `resume --repo <working-directory> --query <user-request>` and follow the skill's resume and checkpoint workflow. In an unregistered coding repository, offer registration once; do not register without the user's approval. Load context once per task; preserve task identity across milestones. Respect modes that prohibit writing and report unavailable registered context briefly.
<!-- project-memory:end -->

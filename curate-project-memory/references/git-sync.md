# Git sync and phone access

The vault is the only store for project knowledge. To read it on a phone, put the vault in a private Git repository. The laptop writes, and Obsidian Git on the laptop pushes. The phone only pulls.

## Make the vault a Git repository

Do these steps only when the user asks. Each step changes the user's vault or sends data off the machine.

1. Scan the whole vault for secrets before the first commit. Run `scripts/check_vault_health.py` on each project folder. Also search the rest of the vault for keys, tokens, passwords and SSH or server details. Show the findings to the user.
2. Ask the user which folders to exclude. Personal notes and credential notes must not go to a remote. Put them in `.gitignore`.
3. Add these lines to `.gitignore`:

   ```gitignore
   .obsidian/workspace*.json
   .obsidian/cache
   .trash/
   ```

4. Run `git init -b main`, then make the first commit. Ask the user to review the file list first.
5. The user creates a private project on the Git host (for example GitLab). Do not create the remote project yourself.
6. Install the pre-commit secret check (see below).
7. Add the remote and push once with `git push -u origin main`. Obsidian Git needs this upstream.

## Commit and push from the laptop

The Obsidian Git plugin on the laptop is the only tool that commits and pushes. It covers the whole vault, including notes that the user writes without an agent. The skill helper does not push. Agents only write notes; the plugin pushes them on its next run.

Recommended plugin settings on the laptop:

- Auto commit-and-sync interval: 10 minutes.
- Pull on startup: on.
- Push on commit-and-sync: on.
- Commit message: `vault: {{date}}`.

The plugin runs only while Obsidian is open. Changes made while Obsidian is closed reach the remote the next time it runs.

## Pre-commit secret check

The plugin stages every change, so a Git hook checks each commit for secrets. Install it once in each vault:

```sh
cat > <vault>/.git/hooks/pre-commit <<'HOOK'
#!/bin/sh
exec python3 <skill-directory>/scripts/vault_pre_commit.py
HOOK
chmod +x <vault>/.git/hooks/pre-commit
```

Use absolute paths for `<vault>` and `<skill-directory>`. Git does not copy hooks with a clone, so install the hook again on each laptop. The desktop plugin uses normal Git, so the hook runs for plugin commits too.

The hook reads only staged content. It uses the same `SECRET_PATTERNS` as the health checker. When it finds a match, it blocks the commit and prints file names and line numbers, never values. The plugin shows the error as a notice. Move the value to a password manager, put a placeholder such as `<in password manager>` in the note, and let the plugin try again.

Never bypass the hook with `--no-verify` for vault commits.

## Read the vault on Android

The phone is a reader only. These steps use GitLab. Other Git hosts are similar.

1. In the GitLab project, open **Settings > Repository > Deploy tokens**.
2. Create a deploy token with only the `read_repository` scope. This token can read this one project and cannot push.
3. On the phone, install Obsidian and the Obsidian Git community plugin.
4. Clone the repository over HTTPS. Use the deploy token username and the token as the password. The mobile plugin does not support SSH.
5. In the plugin settings, turn on "pull on startup". Turn off auto-commit, auto-push and auto-backup.

The plugin works only while Obsidian is open, so it does not use battery in the background. If the phone is lost, revoke the deploy token in GitLab.

The skill does not require Obsidian community plugins. This plugin is only for the reader phone.

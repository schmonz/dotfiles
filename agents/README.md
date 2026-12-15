# Agent dotfiles

Claude Code, Antigravity (`agy`), Codex, and Pi share the collaboration, evidence,
review, and commit-attribution rules in [`policy.md`](policy.md). The adapters keep
native delegation: Claude Code, Codex, and Antigravity use their own subagents;
Pi loads `pi-subagents`. Swarm is explicitly off; there are no Gatherd doubt
hooks in these dotfiles. ADHD-friendly output comes from the shared rules on all
four clients, with the i-have-adhd package also enabled on Claude, Codex, and Pi.

## New machine

1. Install and sign in to the clients you want. Install Python 3.7+, Git, and npm
   (npm is used for Pi's shared `pi-subagents` package). On a machine with only
   some clients, select them with `AGENT_HARNESSES='claude pi'`, for example.
2. Run `make agents-bootstrap` from this checkout. This installs preferences,
   fetches the allowlisted sources, and registers adapters for the configured
   clients whose CLIs are on `PATH`. Example: `make agents-bootstrap
   AGENT_HARNESSES=agy`. You do not need Pi to install the other clients first.
   For settings only, use `make dotfiles-agents` (or `dotfiles-agents-claude`,
   `dotfiles-agents-agy`, `dotfiles-agents-codex`, `dotfiles-agents-pi`). Ordinary
   `make dotfiles` installs settings, but does not fetch or register plugins.
3. Run `make agents-doctor`, then open new sessions. Optionally sign in and ask
   each for one bounded read-only review on a disposable repo before using
   delegation on real work. Doctor checks local declarations and registrations,
   not model access or authenticated delegation.
4. For unattended updates, run `make agents-schedule` **once** and ensure the
   user cron service is running. It adds or replaces only the marked
   `dotfiles-agents-daily` entry, at 04:17 local time. Use `make agents-update`
   anytime, or have a different user scheduler run `python3 /absolute/path/to/dotfiles/scripts/agents update`.
   The generated cron wrapper captures your current `PATH`: rerun scheduling
   after relocating this checkout or the tools. Remove the marked line with
   `crontab -e` to turn it off. It does not update the harness CLIs themselves.

The installer manages the default client locations under your home directory.
Custom `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, and `PI_CODING_AGENT_DIR` profiles are
not managed. Use the default profiles for the bootstrap and scheduled updater.

## Updates and trust

[`sources.json`](sources.json) records the upstream, channel, and integration
for each shared package. Superpowers follows stable version tags; i-have-adhd,
agent-skills, and Shipyard follow their default branches. `pi-subagents` uses the
npm `latest` dist-tag (stable versions only). Git snapshots and npm packages go
in `~/.local/share/dotfiles-agents/packages/`, not into this checkout. This is an
allowlist of **code** you trust to update and run, not just text. Adding a source
or a permission remains a separate decision. Npm lifecycle scripts are disabled
for this fetch; loading the extension still runs third-party code.

Pi loads the local packages directly. Claude and Codex register local marketplaces
under `dotfiles-*`. Antigravity copies the Superpowers plugin via `agy plugin
install`. The standalone skills are linked for Claude, Codex, and Pi, and copied
into the `dotfiles-workflow` plugin for Antigravity, which does not list symlinked
skill directories. The updater rejects incompatible manifests, refuses to take
ownership of existing unrelated plugins, and verifies each native registration's
reported version after refresh. It keeps the previous checkout and attempts to
restore previously verified registrations on failure. If the native refresh or
rollback is incomplete, doctor reports the discrepancy; an active session is
never proof that a new snapshot loaded. A changed source with an unchanged
native plugin version is held back because caches may be keyed by version.
Independent packages can still update. The updater serializes scheduled and
manual runs.

Create `~/.local/share/dotfiles-agents/packages/<name>/hold` to skip one package
on subsequent updates; remove it to resume. Verified snapshots, current links,
registration records, and `update.log` stay on the machine. Old snapshots are
not automatically pruned; only remove a snapshot once no client or running
session depends on it. On a sleeping machine, ordinary cron may miss a run;
use `make agents-update` when convenient.

## Existing installations

Agent preferences are **copies**, not live repo symlinks. The installer can
replace known old dotfiles links (including Pi's two former repo-root links)
and refresh unchanged managed preferences. It will not replace existing
unmanaged config files or overwrite local edits with a new baseline. Back up
pre-existing files before opting into the managed copies and reconcile needed
local settings afterward. User settings rewritten by a native plugin CLI stay
outside Git. Do not move authentication files, workspace trust, onboarding
state, or sessions into the checkout. In active `~/.gemini/GEMINI.md` files,
remove the old Antigravity-only trailer rule after adopting the shared policy.
If a client uses a regular settings file from an earlier setup, installing the
new baseline is what removes the old global hooks/trust settings or turns Swarm
off; changing the checkout alone does not change that live file.

For an existing marketplace installation of Superpowers or i-have-adhd, review
that client's plugin list and remove the old user-scope registration before
bootstrapping the shared one (leave unrelated plugins alone). The updater will
not silently overwrite it. Project-scoped plugins or overrides may still mask
the shared installation; check the project's settings if a session differs.
Use `make test` for isolated installer and updater tests (no downloads).

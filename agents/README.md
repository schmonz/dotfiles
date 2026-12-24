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
   `dotfiles-agents-agy`, `dotfiles-agents-codex`, `dotfiles-agents-pi`,
   `dotfiles-agents-paseo`). Ordinary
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
Custom `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `PI_CODING_AGENT_DIR`, and `PASEO_HOME`
profiles are not managed. Use the default profiles for the bootstrap and scheduled updater.

## Paseo

[`paseo/config.json`](paseo/config.json) holds only the Paseo daemon settings
shared by every machine: plugins enabled, the fleet's hostnames (below), the
`flat-sessions` sidebar plugin
(`@TREES@` becomes the main checkout's parent directory, even when installing
from a worktree), and resuming agents on startup. `make dotfiles-agents-paseo`
(also part of `make dotfiles` and `agents-bootstrap`, even where Paseo is not yet
installed) writes those keys into `~/.paseo/config.json`, creating it on a new
machine and merging into an existing one. It leaves an already-merged file
untouched. Everything else in that file stays per machine: the listen
address (e.g. a Tailscale IP), the daemon password hash, provider API keys, and
other UI changes. Rerunning the install resets shared keys changed in the UI, so to
keep a change on every machine, edit the baseline instead; `make agents-doctor`
reports drift. Restart Paseo afterwards: the daemon does not reload plugin entries.

### Fleet

Paseo Desktop's host list is separate from the hosts each daemon can coordinate
with. [`paseo/fleet.json`](paseo/fleet.json) lists the fleet's Tailscale
MagicDNS names and daemon port. Installing on each machine:

1. Adds the fleet names to `daemon.hostnames`, keeping any other names listed
   there (or in the legacy `allowedHosts`). It leaves `hostnames: true` (any host)
   alone. A daemon answers 403 to a Host header that is not localhost, an IP, or
   listed here.
2. Runs `paseo daemon reload` when the config changed. If the reload fails while
   the daemon is running, the next install retries it. Measured on 0.21.5: a
   MagicDNS Host header went from 403 to 101 after reload, without a restart.
3. Registers every other fleet host with this machine's daemon (`paseo host add
   <name>:<port> --label <name> --meta managed-by=dotfiles`). It skips hosts
   already registered under that target, removes `managed-by=dotfiles`
   registrations for hosts no longer in the fleet, and leaves other
   registrations alone.
4. Registers this machine with every reachable peer's daemon, the same way,
   addressing each peer by its resolved Tailscale IP (any daemon accepts an IP
   Host header). A peer that is asleep (about 15 s timeout each) is skipped with
   a warning and learns about this machine when it next installs. Only
   Tailscale addresses (100.64.0.0/10) are contacted, and only when this
   machine's name comes from `tailscale status`. Peers need a current
   `fleet.json`: an out-of-date peer that reinstalls removes the new machine's
   registration again, until it pulls.

"This machine" is its Tailscale MagicDNS name (from
   `tailscale status --json`, using `tailscale` on PATH or else
`/Applications/Tailscale.app/Contents/MacOS/Tailscale`), or the short `hostname`
without either.

This needs the `paseo` CLI and a running daemon. Otherwise the installer warns
and you can rerun it later. A peer that has not been installed yet rejects the
name, and the registration retries on its own until that peer is installed.
`make agents-doctor` lists each peer's status. Offline is normal for a sleeping
machine; a missing registration is an error. Each daemon must also listen on
its Tailscale address (per-machine `daemon.listen`). These daemons have no
password, so anything on the tailnet that can reach the port can drive them;
restrict that with Tailscale ACLs. To add a machine, add it to `fleet.json`, push,
and install on the new machine: step 4 tells the others, and each Desktop then
shows the new host through its local daemon. Install on the others as well when
convenient, so their `daemon.hostnames` and doctor know about it. Removing a machine unregisters it, but its name stays
in each `daemon.hostnames` (harmless); delete it there by hand if you like.
Registrations match by exact target, so a peer you registered by IP or FQDN
yourself gets a second, managed registration by name.

Clone `paseo-flat-sessions` next to this checkout. Without it, the installer
warns, and Paseo 0.21.5 logs `Plugin failed to load: Plugin manifest is missing`
and keeps running. Paseo data (`paseo.db`, projects, keys, credentials) is never
managed here, nor is a custom `PASEO_HOME`. The desktop app's own settings are not
managed.

### Skill patch

[`paseo/skill-agent-replies.patch`](paseo/skill-agent-replies.patch) tells an
agent that its final response to another agent's prompt goes back to that agent,
so asks meant for its own human stay out of it, and that it should not relay
parts of a peer's response meant for someone else. Paseo rewrites its skill on
update, so reapply by hand on each host after one:

```sh
for f in ~/.agents/skills/paseo/SKILL.md ~/.claude/skills/paseo/SKILL.md; do
  patch -N "$f" agents/paseo/skill-agent-replies.patch
done
```

Drop it once Paseo ships the same guidance.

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

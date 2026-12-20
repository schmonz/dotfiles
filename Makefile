default: none

none:

# Run make from this checkout; path discovery stays in the shell, not make.
LINK = sh ./scripts/link-dotfile

.PHONY: default none dotfiles dotfiles-shell-common dotfiles-typical dotfiles-ssh dotfiles-synonyms \
	dotfiles-agents dotfiles-agents-claude \
	dotfiles-agents-codex dotfiles-agents-pi dotfiles-agents-agy dotfiles-agents-paseo \
	agents-bootstrap agents-update agents-doctor agents-schedule test

dotfiles: dotfiles-typical dotfiles-ssh dotfiles-synonyms dotfiles-agents

dotfiles-shell-common:
	$(LINK) "$$(pwd)/shell-common" "$${HOME}/.shell-common"

dotfiles-typical: dotfiles-shell-common
	set -e; for i in ackrc bashrc colordiffrc cvsignore cvsrc gitconfig gitignore_global inputrc profile tmux.conf vimrc wezterm.lua; do \
		$(LINK) "$$(pwd)/$${i}" "$${HOME}/.$${i}"; \
	done

# ssh and sshd reject files owned by another user, as NFS checkouts can be.
dotfiles-ssh:
	mkdir -p "$${HOME}/.ssh"
	$(LINK) --private "$$(pwd)/ssh-config" "$${HOME}/.ssh/config"
	$(LINK) --private "$$(pwd)/ssh-authorized-keys" "$${HOME}/.ssh/authorized_keys"

dotfiles-synonyms: dotfiles-typical
	$(LINK) "$${HOME}/.profile" "$${HOME}/.zprofile"
	$(LINK) "$${HOME}/.profile" "$${HOME}/.bash_profile"
	$(LINK) "$${HOME}/.bashrc" "$${HOME}/.zshrc"
	$(LINK) "$${HOME}/.bashrc" "$${HOME}/.kshrc"

# Only bootstrap/update fetch code. Select clients with e.g. AGENT_HARNESSES=pi.
AGENTS = python3 scripts/agents
AGENT_HARNESSES =

dotfiles-agents:
	$(AGENTS) install $(AGENT_HARNESSES)

dotfiles-agents-claude:
	$(AGENTS) install claude

dotfiles-agents-codex:
	$(AGENTS) install codex

dotfiles-agents-pi:
	$(AGENTS) install pi

dotfiles-agents-agy:
	$(AGENTS) install agy

dotfiles-agents-paseo:
	$(AGENTS) install paseo

agents-bootstrap:
	$(AGENTS) bootstrap $(AGENT_HARNESSES)

agents-update:
	$(AGENTS) update

agents-doctor:
	$(AGENTS) doctor

agents-schedule:
	$(AGENTS) schedule

test:
	PYTHONDONTWRITEBYTECODE=1 TEST_MAKE="$(MAKE)" python3 -m unittest discover -s tests

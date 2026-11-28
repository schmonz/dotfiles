# System-wide .profile for sh(1)

# eval `$HOME/shctl/etc/rc`

# An older installation may not have the shared helper yet. Keep basic setup usable.
_dotfiles_command() { return 1; }
_dotfiles_support_file() { return 1; }
if [ -f "$HOME/.shell-common" ] && [ -r "$HOME/.shell-common" ]; then
	. "$HOME/.shell-common"
fi

_PKGSRC_PREFIX=/opt/pkg
if [ -d "$HOME/pkg" ]; then
	_PKGSRC_PREFIX=$HOME/pkg
fi

_set_cvs() {
	CVS_RSH=ssh
	export CVS_RSH
}

_set_less() {
	LESS="-FRX"
	export LESS
	if _highlight=$(_dotfiles_command highlight); then
		LESSOPEN="| $(_dotfiles_quote "$_highlight") %s --out-format xterm256 -l --force -s solarized-dark --no-trailing-nl"
		export LESSOPEN
	fi
}

_set_locale() {
	LC_CTYPE=en_US.UTF-8
	export LC_CTYPE
	LC_ALL=en_US.UTF-8
	export LC_ALL
}

_set_termcolors() {
	CLICOLOR=1
	export CLICOLOR
	LSCOLORS=gxfxbEaEBxxEhEhBaDaCaD
	export LSCOLORS
	COLORTERM=1
	export COLORTERM
}

_set_pkgsrc_path() {
	# in reverse order of how I want them
	for i in /bin /sbin /usr/bin /usr/sbin /usr/X11R6/bin /usr/X11R7/bin /usr/local/bin /usr/local/sbin /opt/local/bin /opt/local/sbin /usr/pkg/bin /usr/pkg/sbin "${_PKGSRC_PREFIX}/bin" "${_PKGSRC_PREFIX}/sbin" /usr/local/mavergreen/bin /usr/local/mavergreen/sbin; do
		[ -d "$i" ] && PATH="$i:$PATH"
	done
}

_set_local_path() {
	# ~/bin (placed by hand) beats ~/.local/bin (placed by installers); both
	# beat the system. Debian's skel orders these two the other way round.
	[ -d "$HOME/.local/bin" ] && PATH="$HOME/.local/bin:$PATH"
	PATH="$HOME/bin:$PATH"
}

_set_cdpath() {
	CDPATH=".:$HOME"
	for i in "$HOME/trees" "$HOME/Documents/trees" "$HOME/trees/pkgsrc-cvs" "$HOME/trees/pkgsrc" "$HOME/Documents/trees/pkgsrc-cvs" "$HOME/Documents/trees/pkgsrc" "$HOME/Documents"; do
		[ -d "$i" ] && CDPATH="$CDPATH:$i"
	done
}

_set_git() {
	if _delta=$(_dotfiles_command delta); then
		GIT_PAGER=$(_dotfiles_quote "$_delta")
	else
		GIT_PAGER='less -x9,17,25'
	fi
	export GIT_PAGER
}

_set_man() {
	if _bat=$(_dotfiles_command bat); then
		MANPAGER="sh -c $(_dotfiles_quote "col -bx | $(_dotfiles_quote "$_bat") -l man -p")"
		export MANPAGER
	fi
}

# <URL:https://unix.stackexchange.com/a/76256>
_set_predictable_ssh_auth_sock_location() {
	SOCK="/tmp/ssh-agent-${USER}-tmux"
	if [ -n "${SSH_AUTH_SOCK-}" ] && [ "${SSH_AUTH_SOCK}" != "${SOCK}" ]; then
		rm -f "${SOCK}"
		ln -sf "${SSH_AUTH_SOCK}" "${SOCK}"
		SSH_AUTH_SOCK=${SOCK}
		export SSH_AUTH_SOCK
	fi
}

_exec_tmux_singleton_session() {
	if _tmux=$(_dotfiles_command tmux) \
		&& [ -n "$PS1" ] \
		&& [ -z "$TMUX" ]; then
		{
			"$_tmux" attach || exec "$_tmux" new-session && exit
		}
	fi
}

_set_tmux() {
	if [ "pet-power-plant" = "$(hostname | cut -d. -f1)" -a -z "$INTELLIJ_ENVIRONMENT_READER" ]; then
		_set_predictable_ssh_auth_sock_location
		_exec_tmux_singleton_session
	fi
}

# 1Password's agent socket has the same path on Linux and on Mavericks (via Mavergreen's op).
# Starting the agent is theirs: Linux 1Password's setting, or `op ssh-agent install-launchd`.
# Don't check liveness: shells opened before the agent is up should use it once it is.
_set_1password_ssh_agent() {
	_onepassword_sock="$HOME/.1password/agent.sock"
	[ -S "$_onepassword_sock" ] || return 0
	# An agent forwarded by `ssh -A` takes precedence.
	if [ -n "${SSH_CONNECTION-}" ] && [ -n "${SSH_AUTH_SOCK-}" ]; then
		return 0
	fi
	_system_sock=${SSH_AUTH_SOCK-}
	SSH_AUTH_SOCK=$_onepassword_sock
	export SSH_AUTH_SOCK
	_ssh_agent_is_1password=yes
	_hold_1password_keys_in_system_agent
}

# The keys an agent offers, as "type key" lines (comments differ between agents).
_dotfiles_agent_keys() (
	SSH_AUTH_SOCK=$1
	export SSH_AUTH_SOCK
	ssh-add -L 2>/dev/null | awk 'NF >= 2 && $1 !~ /^The$/ { print $1, $2 }'
)

# Does agent $1 hold every key agent $2 offers? An agent offering none says no.
_dotfiles_agent_holds_keys_of() (
	wanted=$(_dotfiles_agent_keys "$2")
	[ -n "$wanted" ] || return 1
	held=$(_dotfiles_agent_keys "$1")
	printf '%s\n' "$wanted" | while read -r type key; do
		printf '%s\n' "$held" | grep -qxF "$type $key" || exit 1
	done
)

# Copy into agent $1 the private keys, stored in 1Password, of the keys 1Password's agent $2
# offers. Each key goes from op to ssh-add through a pipe: never a variable, never a file.
_dotfiles_copy_1password_keys() (
	op=$(_dotfiles_command op) || return 1
	wanted=$(_dotfiles_agent_keys "$2")
	[ -n "$wanted" ] || return 1
	# op item list's JSON, one item per "id" with its vault's "id" after it.
	"$op" item list --categories "SSH Key" --format json </dev/null 2>/dev/null \
		| awk -F'"' '/"vault": *[{]/ { invault = 1; next }
			/"id": *"/ { if (invault) { print item, $4; invault = 0 } else item = $4 }' \
		| while read -r item vault; do
			public=$("$op" item get "$item" --vault "$vault" --fields "public key" </dev/null 2>/dev/null) \
				|| continue
			public=$(printf '%s\n' "$public" | awk '{ print $1, $2; exit }')
			printf '%s\n' "$wanted" | grep -qxF "$public" || continue
			"$op" read "op://$vault/$item/private key?ssh-format=openssh" </dev/null 2>/dev/null \
				| SSH_AUTH_SOCK=$1 ssh-add - >/dev/null 2>&1
		done
)

# The system agent keeps keys until it stops; 1Password's agent asks again. Hold 1Password's
# keys in the system agent too and use it, once every key is there. Private keys stay stored
# only in 1Password. Asking op may prompt to unlock, so only an interactive shell asks; any
# shell uses a system agent that already holds them. Otherwise 1Password's agent stays.
_hold_1password_keys_in_system_agent() {
	if [ ! -S "$_system_sock" ]; then
		_system_sock=""
		if _keychain=$(_dotfiles_command keychain); then
			_system_sock=$(unset SSH_AUTH_SOCK SSH_AGENT_PID
				eval "$(_dotfiles_hook "$_keychain" --quiet --eval --agents ssh --inherit any)"
				printf '%s' "${SSH_AUTH_SOCK-}")
		fi
	fi
	[ -S "$_system_sock" ] || return 0
	# A tmux host's predictable link may already lead to 1Password's own socket.
	[ "$_system_sock" -ef "$_onepassword_sock" ] && return 0
	if ! _dotfiles_agent_holds_keys_of "$_system_sock" "$_onepassword_sock"; then
		[ -n "${PS1-}" ] && [ -z "${INTELLIJ_ENVIRONMENT_READER-}" ] || return 0
		_dotfiles_copy_1password_keys "$_system_sock" "$_onepassword_sock"
		_dotfiles_agent_holds_keys_of "$_system_sock" "$_onepassword_sock" || return 0
	fi
	SSH_AUTH_SOCK=$_system_sock
	export SSH_AUTH_SOCK
	_ssh_agent_is_1password=no
}

_set_ssh() {
	# 1Password's agent refuses added keys; loading the keychain into it is a wasted call.
	[ "${_ssh_agent_is_1password-}" = yes ] && return 0
	ssh-add -l >/dev/null 2>&1 || ssh-add --apple-load-keychain >/dev/null 2>&1
	# Start or reuse an agent; ssh-config's AddKeysToAgent loads whichever key ssh uses.
	if [ -z "${SSH_AUTH_SOCK-}" ]; then
		if _keychain=$(_dotfiles_command keychain); then
			eval "$(_dotfiles_hook "$_keychain" --quiet --eval --agents ssh --inherit any)"
		fi
	fi
}

_set_interactive_shell_goodies() {
	_sourceme=""
	[ "${BASH_VERSION}" ] && _sourceme="$HOME/.bashrc"
	[ "${KSH_VERSION}" ]  && _sourceme="$HOME/.kshrc"
	# Zsh loads .zshrc itself after .zprofile; sourcing it here would run it twice.
	# The rc file loads iterm2_shell_integration; iTerm2's Bash installer targets this file.
	[ -e "${_sourceme}" ] && . "${_sourceme}"
}

_set_client_specific() {
	:
}

_set_cvs
_set_pkgsrc_path
_set_local_path
_set_less
_set_locale
_set_termcolors
_set_cdpath
_set_git
_set_man
_set_1password_ssh_agent
_set_tmux
_set_ssh
_set_interactive_shell_goodies
_set_client_specific

export PATH

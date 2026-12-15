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
_onepassword_sock="$HOME/.1password/agent.sock"

# By default ssh uses the system agent, holding the keys 1Password's agent offers: it keeps
# them until it stops, where 1Password's agent asks again. DOTFILES_SSH_AGENT=1password (say,
# in ~/.profile.local) uses 1Password's agent itself.
_set_ssh_agent() {
	[ -S "$_onepassword_sock" ] || return 0
	# An agent forwarded by `ssh -A` takes precedence.
	if [ -n "${SSH_CONNECTION-}" ] && [ -n "${SSH_AUTH_SOCK-}" ]; then
		return 0
	fi
	if [ "${DOTFILES_SSH_AGENT-}" = 1password ]; then
		SSH_AUTH_SOCK=$_onepassword_sock
		export SSH_AUTH_SOCK
		_ssh_agent_is_1password=yes
		return 0
	fi
	_set_system_ssh_agent
	_hold_1password_keys_in_system_agent
}

# The inherited agent, unless it is 1Password's: a shell set up before, or one that asked for
# 1Password's agent, passes it on, as can a tmux host's predictable link. Then launchd's, on
# macOS; then one keychain starts or reuses, without inheriting 1Password's.
_set_system_ssh_agent() {
	if [ -S "${SSH_AUTH_SOCK-}" ] && ! [ "$SSH_AUTH_SOCK" -ef "$_onepassword_sock" ]; then
		return 0
	fi
	unset SSH_AUTH_SOCK SSH_AGENT_PID
	# Mavericks: /tmp/launch-*/Listeners; later: /tmp/com.apple.launchd.*/Listeners.
	_sock=$(find -H "${_DOTFILES_LAUNCHD_TMP-/tmp}" -maxdepth 2 -type s -name Listeners \
		-user "$(id -u)" 2>/dev/null | head -n 1)
	if [ -n "$_sock" ]; then
		SSH_AUTH_SOCK=$_sock
		export SSH_AUTH_SOCK
	elif _keychain=$(_dotfiles_command keychain); then
		eval "$(_dotfiles_hook "$_keychain" --quiet --eval --agents ssh --inherit any)"
	fi
}

# The keys an agent offers, as "type key" lines (comments differ between agents).
_dotfiles_agent_keys() (
	keys=$(SSH_AUTH_SOCK=$1 ssh-add -L 2>/dev/null) || return 1
	printf '%s\n' "$keys" | awk 'NF >= 2 && $1 !~ /^The$/ { print $1, $2 }'
)

# Does agent $1 hold every public key in $2? Check whole lines without a grep per key.
_dotfiles_agent_holds_keys() (
	[ -n "$2" ] || return 1
	held=$(_dotfiles_agent_keys "$1") || return 1
	nl='
'
	printf '%s\n' "$2" | while IFS= read -r key; do
		case "$nl$held$nl" in
			*"$nl$key$nl"*) ;;
			*) exit 1 ;;
		esac
	done
)

_dotfiles_cached_1password_keys_held() (
	[ -f "$_onepassword_keys_cache" ] || return 1
	wanted=$(cat "$_onepassword_keys_cache" 2>/dev/null) || return 1
	_dotfiles_agent_holds_keys "$1" "$wanted"
)

# Copy into agent $1 the private keys for the public keys in $2. Each op call may ask
# to unlock 1Password: list the SSH Key items, then inject every key at once.
# The private keys go from op through awk to ssh-add in pipes, never on disk.
_dotfiles_copy_1password_keys() (
	op=$(_dotfiles_command op) || return 1
	# op item list's JSON, one item per "id" with its vault's "id" after it.
	template=$("$op" item list --categories "SSH Key" --format json </dev/null 2>/dev/null \
		| awk -F'"' '/"vault": *[{]/ { invault = 1; next }
			/"id": *"/ { if (invault) { ref = "{{ op://" $4 "/" item; invault = 0
				print ref "/public key }}"; print ref "/private key?ssh-format=openssh }}" }
				else item = $4 }')
	[ -n "$template" ] || return 1
	printf '%s\n' "$template" | "$op" inject 2>/dev/null \
		| WANTED=$2 SSH_AUTH_SOCK=$1 awk '
			BEGIN { n = split(ENVIRON["WANTED"], w, "\n"); for (i = 1; i <= n; i++) want[w[i]] = 1
				add = "ssh-add - >/dev/null 2>&1" }
			/^-----BEGIN / { inkey = 1 }
			inkey { if (take) print | add
				if (/^-----END /) { inkey = 0; if (take) close(add); take = 0 }
				next }
			NF >= 2 { take = (($1 " " $2) in want) }'
)

# One shell syncs at a time. Reuse the same 1Password listing for the copy and the
# final check. Publish only the public keys, and only after the system agent has them.
_dotfiles_sync_1password_keys() (
	lock="${TMPDIR:-/tmp}/dotfiles-ssh-keys-$(id -u).lock"
	if ! mkdir "$lock" 2>/dev/null; then
		holder=$(cat "$lock/pid" 2>/dev/null)
		[ -n "$holder" ] && kill -0 "$holder" 2>/dev/null && return 1
		rm -rf "$lock"
		mkdir "$lock" 2>/dev/null || return 1
	fi
	temporary=
	trap 'rm -rf "$lock"; if [ -n "$temporary" ]; then rm -f "$temporary"; fi' EXIT
	trap 'exit 1' HUP INT TERM
	# This subshell's own process: $$ names the login shell, which outlives an interrupted copy.
	sh -c 'echo "$PPID"' > "$lock/pid"
	# A concurrent shell may have just populated the cache before we took the lock.
	if [ "${2-}" != force ] && _dotfiles_cached_1password_keys_held "$1"; then
		return 0
	fi
	wanted=$(_dotfiles_agent_keys "$_onepassword_sock") || return 1
	[ -n "$wanted" ] || return 1
	if ! _dotfiles_agent_holds_keys "$1" "$wanted"; then
		_dotfiles_copy_1password_keys "$1" "$wanted" || return 1
		_dotfiles_agent_holds_keys "$1" "$wanted" || return 1
	fi
	umask 077
	directory=${_onepassword_keys_cache%/*}
	mkdir -p "$directory" || return 1
	temporary=$(mktemp "$directory/.1password-ssh-keys.XXXXXX") || return 1
	printf '%s\n' "$wanted" > "$temporary" && mv -f "$temporary" "$_onepassword_keys_cache"
)

# No refresh timer. New tabs check only the system agent while it still has the
# cached keys. Run sync_ssh_keys after adding a key to 1Password.
_hold_1password_keys_in_system_agent() {
	[ -n "${PS1-}" ] && [ -z "${INTELLIJ_ENVIRONMENT_READER-}" ] || return 0
	[ -S "${SSH_AUTH_SOCK-}" ] || return 0
	_dotfiles_cached_1password_keys_held "$SSH_AUTH_SOCK" && return 0
	_dotfiles_sync_1password_keys "$SSH_AUTH_SOCK" || :
}

sync_ssh_keys() {
	if [ -n "${SSH_CONNECTION-}" ] || ! [ -S "${SSH_AUTH_SOCK-}" ] \
		|| ! [ -S "$_onepassword_sock" ] || [ "$SSH_AUTH_SOCK" -ef "$_onepassword_sock" ]; then
		printf '%s\n' 'sync_ssh_keys: needs a local system agent and a 1Password agent socket' >&2
		return 1
	fi
	_dotfiles_sync_1password_keys "$SSH_AUTH_SOCK" force || {
		printf '%s\n' 'sync_ssh_keys: could not verify the sync; check 1Password and try again' >&2
		return 1
	}
}

_dotfiles_load_apple_ssh_keychain() (
	[ "$(uname -s)" = Darwin ] || return 0
	ssh_add=$(_dotfiles_command ssh-add) || return 0
	# Exit 1 alone isn't enough: only a reachable, empty agent should get keys.
	if identities=$(LC_ALL=C "$ssh_add" -l 2>/dev/null); then
		return 0
	else
		[ "$?" -eq 1 ] && [ "$identities" = 'The agent has no identities.' ] || return 0
	fi
	# Ask the selected executable for usage without handing it an agent socket.
	# Darwin alone doesn't tell us which OpenSSH build PATH selected.
	if SSH_AUTH_SOCK= LC_ALL=C "$ssh_add" '-?' </dev/null 2>&1 \
		| LC_ALL=C grep -Eq '(^|[[:space:]])--apple-load-keychain([[:space:]]|$)'; then
		LC_ALL=C "$ssh_add" --apple-load-keychain >/dev/null 2>&1 || :
	fi
)

_set_ssh() {
	# 1Password's agent refuses added keys; leave it alone.
	[ "${_ssh_agent_is_1password-}" = yes ] && return 0
	if [ -z "${SSH_AUTH_SOCK-}" ]; then
		# Start or reuse an agent; AddKeysToAgent loads whichever key ssh uses.
		if _keychain=$(_dotfiles_command keychain); then
			eval "$(_dotfiles_hook "$_keychain" --quiet --eval --agents ssh --inherit any)"
		fi
	# Don't put local keys into a forwarded agent.
	elif [ -z "${SSH_CONNECTION-}" ]; then
		_dotfiles_load_apple_ssh_keychain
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

# Settings for this machine only, such as DOTFILES_SSH_AGENT.
[ -f "$HOME/.profile.local" ] && [ -r "$HOME/.profile.local" ] && . "$HOME/.profile.local"
_onepassword_keys_cache=${XDG_CACHE_HOME:-$HOME/.cache}/dotfiles/1password-ssh-keys

_set_cvs
_set_pkgsrc_path
_set_local_path
_set_less
_set_locale
_set_termcolors
_set_cdpath
_set_git
_set_man
_set_ssh_agent
_set_tmux
_set_ssh
_set_interactive_shell_goodies
_set_client_specific

export PATH

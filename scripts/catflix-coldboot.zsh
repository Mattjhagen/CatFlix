# MattFlix cold-boot recovery zsh integration.
#
# Sourced from ~/.zshrc only after owner approval. It runs MattFlix once on
# the physical tty4 login shell after boot. The normal launcher starts the
# controlled local app first, which restores the last watched channel. Quit
# MattFlix with q to return to the shell and the QuickLaunch listener.
#
# It never runs as root and never starts in SSH, tmux, XRDP, X11 or Wayland.

if [[ -n ${_CATFLIX_COLDBOOT_LOADED-} ]]; then
    return 0 2>/dev/null || true
fi
typeset -g _CATFLIX_COLDBOOT_LOADED=1

_catflix_coldboot_state_file() {
    print -r -- ${CATFLIX_COLDBOOT_STATE_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/catflix/coldboot.enabled}
}

_catflix_coldboot_target_tty() {
    print -r -- ${CATFLIX_COLDBOOT_TTY:-/dev/tty4}
}

_catflix_coldboot_bin() {
    print -r -- ${CATFLIX_COLDBOOT_BIN:-$HOME/.local/bin/mattflix}
}

_catflix_coldboot_running() {
    command -v pgrep >/dev/null 2>&1 || return 1
    pgrep -u "$EUID" -f '(^|/)(catflix\.py|vulnwatch-catflix)( |$)' >/dev/null 2>&1
}

_catflix_coldboot_allowed() {
    [[ -o login ]] || return 1
    (( EUID != 0 )) || return 1
    [[ -z ${CATFLIX_COLDBOOT_DISABLE-} ]] || return 1
    local state=$(_catflix_coldboot_state_file)
    [[ -f $state ]] || return 1
    [[ -z ${TMUX-} && -z ${SSH_CONNECTION-} && -z ${SSH_TTY-} && -z ${SSH_CLIENT-} && -z ${FREEBUFF-} && -z ${CODEBUFF-} && -z ${STY-} ]] || return 1
    [[ -z ${XRDP_SESSION-} && -z ${DISPLAY-} && -z ${WAYLAND_DISPLAY-} ]] || return 1
    local target=$(_catflix_coldboot_target_tty)
    local current=${TTY-}
    if [[ -z $current && -t 0 ]]; then
        current=$(tty 2>/dev/null) || return 1
    fi
    [[ -n $current && ${current:A} == ${target:A} ]] || return 1
    return 0
}

_catflix_coldboot_resume() {
    _catflix_coldboot_allowed || return 0
    [[ -z ${_CATFLIX_COLDBOOT_DONE-} ]] || return 0
    typeset -g _CATFLIX_COLDBOOT_DONE=1
    _catflix_coldboot_running && return 0
    local bin=$(_catflix_coldboot_bin)
    [[ -x $bin ]] || return 0
    print -r -- ""
    "$bin"
}

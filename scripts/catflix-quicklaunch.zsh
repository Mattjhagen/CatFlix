# MattFlix QuickLaunch zsh integration.
# Source this file from ~/.zshrc only after approval; it never edits shell
# startup files itself. It listens only on the configured physical TTY
# (default /dev/tty4), only while zsh is idle at the prompt and QuickLaunch is
# enabled with `scripts/catflix-quicklaunch enable`.
#
# The listener releases the Spotlight device before notifying this shell.
# MattFlix then runs directly in the foreground; no terminal input is injected.

if [[ -n ${_CATFLIX_QUICKLAUNCH_LOADED-} ]]; then
    return 0 2>/dev/null || true
fi
typeset -g _CATFLIX_QUICKLAUNCH_LOADED=1
typeset -g _CATFLIX_QUICKLAUNCH_DIR=${${(%):-%x}:A:h}
typeset -g _CATFLIX_QUICKLAUNCH_ROOT=${_CATFLIX_QUICKLAUNCH_DIR:h}
typeset -g _CATFLIX_QUICKLAUNCH_FD=""
typeset -g _CATFLIX_QUICKLAUNCH_PID=""
typeset -g _CATFLIX_QUICKLAUNCH_PIDFILE=""
typeset -g _CATFLIX_QUICKLAUNCH_CAPTURED=""

_catflix_quicklaunch_state_file() {
    print -r -- ${CATFLIX_QUICKLAUNCH_STATE_FILE:-$HOME/.config/catflix/quicklaunch.enabled}
}

_catflix_quicklaunch_target_tty() {
    print -r -- ${CATFLIX_QUICKLAUNCH_TTY:-/dev/tty4}
}

_catflix_quicklaunch_allowed() {
    local state=${CATFLIX_QUICKLAUNCH_STATE_FILE:-$HOME/.config/catflix/quicklaunch.enabled}
    [[ -f $state ]] || return 1
    [[ -n ${TMUX-} || -n ${SSH_CONNECTION-} || -n ${SSH_TTY-} || -n ${FREEBUFF-} || -n ${CODEBUFF-} || -n ${STY-} ]] && return 1
    [[ -n ${XRDP_SESSION-} || -n ${DISPLAY-} || -n ${WAYLAND_DISPLAY-} ]] && return 1
    local target=${CATFLIX_QUICKLAUNCH_TTY:-/dev/tty4}
    local current=${TTY-}
    if [[ -z $current && -t 0 ]]; then
        current=$(tty 2>/dev/null) || return 1
    fi
    [[ -n $current && ${current:A} == ${target:A} ]] || return 1
    return 0
}

_catflix_quicklaunch_stop() {
    local fd=${_CATFLIX_QUICKLAUNCH_FD-}
    local pid=${_CATFLIX_QUICKLAUNCH_PID-}
    local pidfile=${_CATFLIX_QUICKLAUNCH_PIDFILE-}
    local filepid=""
    if [[ -n $pidfile && -r $pidfile ]]; then
        filepid=$(<"$pidfile") 2>/dev/null
    fi
    if [[ -n $fd ]]; then
        zle -F $fd 2>/dev/null
        { exec {fd}<&- } 2>/dev/null
    fi
    if [[ -n $pid && $pid == <-> ]]; then
        kill -TERM $pid 2>/dev/null
    fi
    if [[ -n $filepid && $filepid != $pid && $filepid == <-> ]]; then
        kill -TERM $filepid 2>/dev/null
    fi
    if [[ -n $pidfile ]]; then
        rm -f -- $pidfile 2>/dev/null
    fi
    _CATFLIX_QUICKLAUNCH_FD=""
    _CATFLIX_QUICKLAUNCH_PID=""
    _CATFLIX_QUICKLAUNCH_PIDFILE=""
}

_catflix_quicklaunch_start() {
    _catflix_quicklaunch_stop
    _catflix_quicklaunch_allowed || return 0
    local cli=${CATFLIX_QUICKLAUNCH_CLI:-$_CATFLIX_QUICKLAUNCH_ROOT/scripts/catflix-quicklaunch}
    [[ -x $cli ]] || return 0
    local current=${TTY-}
    if [[ -z $current && -t 0 ]]; then
        current=$(tty 2>/dev/null) || return 0
    fi
    local pidfile="${TMPDIR:-/tmp}/catflix-quicklaunch-${UID}-$$.pid"
    local extra_args=()
    [[ -n ${CATFLIX_QUICKLAUNCH_DEBUG-} ]] && extra_args+=(--debug)
    exec {_CATFLIX_QUICKLAUNCH_FD}< <("$cli" listen --tty "$current" --owner-pid $$ --pid-file "$pidfile" "${extra_args[@]}" 2>/dev/null)
    _CATFLIX_QUICKLAUNCH_PID=$!
    _CATFLIX_QUICKLAUNCH_PIDFILE=$pidfile
    if ! zle -F $_CATFLIX_QUICKLAUNCH_FD _catflix_quicklaunch_handle_fd 2>/dev/null; then
        _catflix_quicklaunch_stop
    fi
}

_catflix_quicklaunch_capture_buffer() {
    # ZLE special parameters are not set in zle -F handlers, but they are
    # available inside a widget invoked from the handler.
    typeset -g _CATFLIX_QUICKLAUNCH_CAPTURED=${BUFFER-}
}

_catflix_quicklaunch_handle_fd() {
    local fd=$1
    local line=""
    IFS= read -r line <&$fd 2>/dev/null
    zle -F $fd 2>/dev/null
    { exec {fd}<&- } 2>/dev/null
    _CATFLIX_QUICKLAUNCH_FD=""
    _CATFLIX_QUICKLAUNCH_PID=""
    _CATFLIX_QUICKLAUNCH_PIDFILE=""
    if [[ $line != "LAUNCH" ]]; then
        _catflix_quicklaunch_start
        return 0
    fi
    zle -I
    _CATFLIX_QUICKLAUNCH_CAPTURED=""
    if ! zle _catflix_quicklaunch_capture_buffer 2>/dev/null; then
        # Fail safe: if the buffer cannot be verified empty, never risk
        # replacing or interrupting partial user input.
        _catflix_quicklaunch_start
        zle reset-prompt 2>/dev/null
        return 0
    fi
    if [[ -n ${_CATFLIX_QUICKLAUNCH_CAPTURED-} ]]; then
        # Do not replace partially typed input or interrupt the user's line.
        _catflix_quicklaunch_start
        zle reset-prompt 2>/dev/null
        return 0
    fi
    print -r -- ""
    local bin=${CATFLIX_QUICKLAUNCH_BIN:-$_CATFLIX_QUICKLAUNCH_ROOT/run.sh}
    local rc=0
    "$bin" --eco || rc=$?
    _catflix_quicklaunch_start
    zle reset-prompt 2>/dev/null
    return $rc
}

_catflix_quicklaunch_precmd() {
    _catflix_quicklaunch_start
}

_catflix_quicklaunch_preexec() {
    # Stop and release the Spotlight device before any foreground command,
    # including MattFlix, VulnWatch, SSH, tmux or Freebuff.
    _catflix_quicklaunch_stop
}

_catflix_quicklaunch_zshexit() {
    _catflix_quicklaunch_stop
}

catflix-quicklaunch-unload() {
    _catflix_quicklaunch_stop
    (( $+functions[add-zsh-hook] )) && add-zsh-hook -d precmd _catflix_quicklaunch_precmd 2>/dev/null
    (( $+functions[add-zsh-hook] )) && add-zsh-hook -d preexec _catflix_quicklaunch_preexec 2>/dev/null
    (( $+functions[add-zsh-hook] )) && add-zsh-hook -d zshexit _catflix_quicklaunch_zshexit 2>/dev/null
    unset _CATFLIX_QUICKLAUNCH_LOADED
}

zle -N _catflix_quicklaunch_capture_buffer 2>/dev/null

if (( $+functions[add-zsh-hook] )); then
    add-zsh-hook precmd _catflix_quicklaunch_precmd
    add-zsh-hook preexec _catflix_quicklaunch_preexec
    add-zsh-hook zshexit _catflix_quicklaunch_zshexit
else
    autoload -Uz add-zsh-hook 2>/dev/null && {
        add-zsh-hook precmd _catflix_quicklaunch_precmd
        add-zsh-hook preexec _catflix_quicklaunch_preexec
        add-zsh-hook zshexit _catflix_quicklaunch_zshexit
    }
fi

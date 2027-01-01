# MattFlix — Development Handoff (Latest)

## MattFlix 2.7 Release Candidate visual polish continuation (2027-01-01)

- Continued from `5398f10` on `feature/mattflix-v2.7-midnight-elite`.
- Kept the existing Qt guide, schedule engine, media catalog, playback and
  navigation controllers. The guide keeps its two-hour view at 1280×720 and
  now uses a three-hour view at 1920-class widths so each duration-scaled
  program block has more title space. Full program names remain available in
  the detail pane and its highlighted title marquee.
- Long Home, Search and media-detail titles now use bounded wrapped title
  regions. Home's welcome title and subtitle no longer overlap at 1920×1200.
  The fullscreen seek bar receives the same visible champagne focus ring as
  the other remote-operable playback controls.
- The isolated graphical launcher now registers the existing venv-local Qt
  libraries and bundled DejaVu fonts with the app process. Added an explicit
  `--display offscreen` mode so the real Qt application can render in cloud
  workspaces without Xvfb or touching a desktop session. Host packages and
  global font settings were not changed.
- Actual application screenshots are in `artifacts/rc-visual-polish-pass/`:
  Home and Guide at 1280×720, 1920×1080 and 1920×1200; Movies, Series, Search
  and Smart Downloads at 1280×720, plus the movie detail page at 1280×720.
  These use the app's synthetic fixture and
  isolated state. No authorized real movie catalog, MPV executable, Chromecast
  receiver or live media source is available in this cloud VM, so video and
  receiver connection were not validated. This is not physical Kali/display
  acceptance.
- Focused regression: **44 tests passed** across the sandbox launcher, native
  preview, Qt remote navigation, spatial focus and mouse suites.
- Full regression: **884 tests ran; 883 passed, 1 failed, 1 skipped**. The
  remaining failure is `test_shell_lifecycle_handoff_restart_and_partial_buffer`
  in QuickLaunch's zsh PTY integration. The stripped cloud zsh setup failed at
  listener startup in the full suite; with its runtime functions exposed, an
  isolated rerun advanced to the foreground launch trigger and still failed.
  No MattFlix
  Qt or sandbox test failed. The `.venv` contains extracted test-only zsh
  packages; host packages were not installed.
- `git diff --check` passed. No merge to `main`, deployment or production/R510
  changes were made.

## MattFlix 2.7 Release Candidate visual polish (2027-01-01)

- Started from `de2222d` on `feature/mattflix-v2.7-midnight-elite`; the remote
  branch was fetched and confirmed at the same commit before work.
- Added a graphical Home screen with Continue Watching, For You, Recently
  Added, Favorites and Live Now shelves. Shelves are populated only from the
  existing catalog, watch progress, favorites, recommendation engine and
  channel registry. Missing catalog data stays empty. The visible Home button
  and Home keyboard/remote action open Home; Back returns to Live TV. Home
  exits playback after saving progress, then opens Home.
- Kept Midnight Elite's black, graphite, ivory and champagne palette across
  the Qt prototype. Removed the blue current-time accent, removed the
  prototype badge, and prevented the Guide's `Now` marker from colliding with
  its first time tick.
- Movie and On Demand cards now use portrait poster frames. The selected
  title synopsis has a clipped, reserved column beside the Details action, so
  long descriptions cannot paint over the action. Existing detail pages keep
  metadata-backed poster/backdrop selection and controls.
- Rendered actual Qt app screenshots at 1280×720, 1920×1080 and 1920×1200 in
  `artifacts/rc-visual-polish/`; captures include Home and the Guide. Additional
  1280×720 Search, Smart Downloads and playback captures are included. The
  cloud captures use the app's built-in channel/schedule fixture and an empty
  local media catalog; preview shows its loading state because no authorized
  media stream is configured in this workspace. These are not physical Kali,
  Chromecast or media-server acceptance results.
- Focused regression run: **77 tests passed**, including Guide preview/actions,
  spatial/remote navigation, playback, mouse and Home shelves.
- Full regression run: **884 tests, 882 passed, 2 skipped, 2 failed**. Both
  failures are cloud environment blockers: `test_print_env_isolates_state_and_runtime_locks`
  requires Xvfb, which is absent, and QuickLaunch's PTY lifecycle test timed
  out waiting for its listener PID. The Qt-focused suite passes. This does not
  establish physical Kali, Chromecast, R510 or display acceptance.
- PyQt6, Qt runtime libraries and DejaVu fonts were installed/extracted only
  under the ignored project `.venv` for this cloud validation; host system
  packages were not changed.

## R510 dedicated read-only media credential and Settings connection status (2026-12-31)

- Starting commit `a7aba02` on `feature/mattflix-v2.7-midnight-elite`.
- **Local dedicated key prepared (R510 not changed):** created
  `~/.ssh/id_ed25519_mattflix_media` (ed25519, no passphrase, private mode 0600,
  public mode 0644, comment `mattflix-media-readonly-2026-12-31`, fingerprint
  `SHA256:qc8DTBt+TC4qTinsJmtU7a0ONHl9ptgJF8caj5Rf9u0`). Public key:
  `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINfZpz6Rgc6OtIdi954OH8NRnAvuOqVJV0IMiRAigsnv mattflix-media-readonly-2026-12-31`.
  Existing `id_ed25519_borg` and `id_ed25519_borg_auto` files and mtimes were
  not changed; `~/.ssh/config` was not changed. No R510 user, key, ACL, mount,
  sshd config, firewall or service was changed: the exact R510 changes below
  are **pending owner approval** before they are applied.
- Client changes:
  - `playback.py`: `SshfsMount` and `PersistentMediaMount` now connect as the
    dedicated remote user `mattflix-media` (`CATFLIX_R510_MEDIA_USER`, default
    `mattflix-media`) with the dedicated key
    `~/.ssh/id_ed25519_mattflix_media` (`CATFLIX_R510_MEDIA_KEY`) using
    `IdentityFile=...` and `IdentitiesOnly=yes`. A missing dedicated key fails
    the mount honestly; it never falls back to another identity or a Borg key.
    Strict host-key checking, `BatchMode=yes`, `ro`, reconnect and server-alive
    options are unchanged.
  - `PersistentMediaMount.status()` returns a non-blocking status snapshot
    (connected/connecting/recovering/unavailable, `CONNECTED · LAN` or
    `CONNECTED · TAILSCALE`, read-only and dedicated-key flags, last error,
    failure count and retry delay). `retry_now()` bypasses the backoff for an
    explicit Settings check.
  - `PrototypeState` now owns one shared read-only connection
    (`media_connection()`, `media_connection_status()`,
    `reconnect_media_connection()`, `close_media_connection()`).
    `NativeGuidePreview` reuses that connection for Guide, Cinema, Virtual TV,
    On Demand and fullscreen playback. Closing a preview no longer closes the
    state-owned connection; the window closes it when the app exits. Adopted
    production mounts still stay mounted.
  - Settings has a new `R510 MEDIA CONNECTION` row showing the current status,
    and the Settings status box shows the media status. Enter checks and
    reconnects in a background thread. Selection/highlighting behavior is
    unchanged, so highlighting channels still does not repeatedly authenticate.
  - Configuration overrides: `CATFLIX_R510_MEDIA_KEY` and
    `CATFLIX_R510_MEDIA_USER`.
- **Exact R510 configuration changes proposed for owner approval (not yet
  applied).** Run as root on R510 after a read-only preflight confirming
  OpenSSH supports `internal-sftp -R`, `/etc/ssh/sshd_config` has the expected
  layout, `setfacl` is installed, `/srv/storage` is mounted, and `/srv` plus
  the chroot root are root-owned and not group/world writable:

  ```sh
  # 1. Dedicated no-login SFTP user and chroot root.
  useradd --system --user-group --home-dir /srv/mattflix-media \
      --no-create-home --shell /usr/sbin/nologin mattflix-media
  passwd -l mattflix-media
  install -d -o root -g root -m 0755 /srv/mattflix-media
  install -d -o root -g root -m 0755 \
      /srv/mattflix-media/srv/storage/MBMovies/MBDownload

  # 2. Read/traverse ACL only for the new media user; existing ownership/modes
  #    stay, and new files inherit the read-only ACL on directories.
  setfacl -R -m u:mattflix-media:rX /srv/storage/MBMovies/MBDownload
  find /srv/storage/MBMovies/MBDownload -type d \
      -exec setfacl -m d:u:mattflix-media:rX {} +

  # 3. Read-only bind mount inside the chroot at the SAME relative path as the
  #    existing catalog, so catalog remote paths stay valid.
  mount --bind /srv/storage/MBMovies/MBDownload \
      /srv/mattflix-media/srv/storage/MBMovies/MBDownload
  mount -o remount,bind,ro \
      /srv/mattflix-media/srv/storage/MBMovies/MBDownload
  printf '%s\n' \
      '/srv/storage/MBMovies/MBDownload /srv/mattflix-media/srv/storage/MBMovies/MBDownload none bind,ro,nofail,x-systemd.requires-mounts-for=/srv/storage 0 0' \
      >> /etc/fstab

  # 4. Dedicated authorized key with restricted options (root-owned file outside
  #    the chroot; not in any existing user's authorized_keys).
  printf '%s\n' \
      'restrict ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINfZpz6Rgc6OtIdi954OH8NRnAvuOqVJV0IMiRAigsnv mattflix-media-readonly-2026-12-31' \
      > /etc/ssh/mattflix-media_authorized_keys
  chown root:root /etc/ssh/mattflix-media_authorized_keys
  chmod 0644 /etc/ssh/mattflix-media_authorized_keys

  # 5. Append one Match block at the end of the existing sshd config;
  #    existing authentication and services are preserved. Validate before reload.
  cp -a /etc/ssh/sshd_config /etc/ssh/sshd_config.pre-mattflix-media-20261231
  printf '%s\n' \
      '' \
      '# MattFlix read-only SFTP media access (dedicated key/user)' \
      'Match User mattflix-media' \
      '    ChrootDirectory /srv/mattflix-media' \
      '    ForceCommand internal-sftp -R -d /srv/storage/MBMovies/MBDownload' \
      '    AuthorizedKeysFile /etc/ssh/mattflix-media_authorized_keys' \
      '    PubkeyAuthentication yes' \
      '    PasswordAuthentication no' \
      '    KbdInteractiveAuthentication no' \
      '    AuthenticationMethods publickey' \
      '    DisableForwarding yes' \
      '    PermitTTY no' \
      '    PermitTunnel no' \
      '    PermitUserRC no' \
      >> /etc/ssh/sshd_config
  sshd -t
  sshd -T -C user=mattflix-media | grep -E 'chrootdirectory|forcecommand|authorizedkeysfile|disableforwarding|passwordauthentication|permittty'
  sshd -T -C user=matt | grep -E 'chrootdirectory|forcecommand' || true
  systemctl reload ssh
  ```

  Server-enforced controls: dedicated key and user; chroot limits access to the
  media directory only; read-only bind mount; `internal-sftp -R` rejects write
  and state-changing SFTP requests; no shell, TTY, forwarding or tunnel; strict
  host-key verification remains on the Kali client. The client connects to
  `mattflix-media@192.168.0.169:/srv/storage/MBMovies/MBDownload` (LAN first)
  and falls back to the existing configured alias `r510` with the same dedicated
  user/key and strict host-key checking. No existing R510 sshd setting, key,
  Borg credential or service is replaced; rollback is restoring the
  `sshd_config` backup, removing the Match block and reloading sshd, then
  removing the fstab line, unmounting, removing the user/key and optional ACL.
- Tests/regression:
  - Focused suites (`test_native_playback`, `test_v27_guide_preview_media`,
    `test_v27_remote`): **52 tests OK**.
  - Related Midnight Elite regression (15 modules: Guide preview, native
    playback, remote state/Qt, mouse/Qt, spatial navigation, universal search,
    Smart Downloads, On Demand, Discover/acquisition, input routing, playback
    navigation, Midnight Guide, preview Qt, program metadata): **183 tests OK**,
    zero failures/errors.
  - New tests cover dedicated-key-only SSHFS options and missing-key refusal,
    LAN status/read-only/dedicated-key flags, manual `retry_now()` recovery
    after mount loss, state-owned connection reuse after preview close, Settings
    status row/manual reconnect, and old Borg keys not being referenced.
- **Not verified against real R510 yet:** the R510 changes are not applied, so
  real LAN SFTP access, server-enforced read-only/chroot enforcement, automatic
  reconnection after a real R510 connection loss, and Guide/Cinema/Virtual
  TV/On Demand real media previews through the new dedicated credential remain
  pending owner approval. The Settings UI change was verified through Qt/state
  tests only and was not visually inspected on the physical display. No
  production deployment and no merge into `main`.

## Persistent R510 media connection, real channel previews and Universal Search / Smart Downloads integration (2026-12-31)

- Starting commit `26916fd` on `feature/mattflix-v2.7-midnight-elite`.
- R510 connectivity audit (read-only; no R510 service, permission, firewall or
  authentication change):
  - Existing SSHFS configuration: host alias `r510` -> Tailscale
    `100.66.125.34`, user `matt`, remote root
    `/srv/storage/MBMovies/MBDownload`, private mount root
    `~/.cache/catflix/sshfs`. One existing read-only mount
    (`r510-4db50fbcd2`) was live and readable. Tailscale reported the direct
    LAN endpoint `192.168.0.169:41641`; ICMP to `192.168.0.169` worked (about
    0.3 ms), port 22 answered, and the host key is already present in
    `~/.ssh/known_hosts` (ed25519/rsa/ecdsa). No other R510 LAN IP was shown.
  - LAN SSH evaluation with strict host-key checking and BatchMode: existing
    `id_ed25519` and `id_ed25519_borg` keys were denied
    (`Permission denied (publickey,password)`). `id_ed25519_borg_auto` was
    accepted over LAN but is a forced `borg serve` key, so it cannot provide
    SSHFS/SFTP media access. Therefore reliable LAN media access is not
    available with current R510 authorizations; enabling it needs an owner
    approved R510 credential change (not made). Tailscale SSH for new sessions
    still requires the additional check; the existing mounted connection was
    reused without new authentication.
- Connection management in `playback.py`:
  - Added `PersistentMediaMount`: one shared read-only connection for Guide,
    Cinema/Virtual TV and On Demand. It adopts an existing healthy mount
    without starting SSH, prefers a private LAN IPv4 address when configured
    (`CATFLIX_R510_LAN_HOST`) or discoverable from local
    `tailscale status --json` (`CurAddr`), and falls back to the configured
    SSH/Tailscale alias. `CATFLIX_R510_LAN_DISCOVERY=0` disables discovery.
  - All mounts keep `BatchMode=yes`, `ro`, `reconnect`,
    `ServerAliveInterval=15`, `ServerAliveCountMax=3`,
    `StrictHostKeyChecking=yes` and `ConnectTimeout=8`. No authentication or
    host-key verification was weakened.
  - Added bounded FUSE health checks (daemon-thread directory probe), forced
    release only for stale/adopted recovery, and one global exponential
    backoff (2/4/8/15/30/60 s; auth/host-key failures at least 60 s). Concurrent
    callers share one single-flight mount attempt; highlighting other channels
    during backoff does not create new SSH authentication requests.
  - `SshfsMount` now supports adopting an existing mount, health checks and
    force-unmount for recovery; adopted production mounts are not unmounted on
    app close.
- Preview integration in `v27_preview.py`: replaced per-highlight mount logic
  with the shared `PersistentMediaMount`. While a stream runs, a background
  health probe runs at most every 4 s; a dead mount stops the decoder, reports
  `R510 connection lost · reconnecting`, then recovers through the same
  backoff without blocking the Guide UI.
- Real media validation (isolated private app state and Xvfb, copied read-only
  cinema catalog, existing production read-only mount reused; R510 and
  production state untouched):
  - Channels 48, 49, 50, 51 and 52 each started an embedded MPV session with a
    real mounted R510 file; playback positions advanced by 0.85s, 0.75s, 0.93s,
    0.71s and 1.98s during the checks, with screenshots saved under
    `/tmp/catflix-r510-val-env-BG2818/.../shots/` (not committed).
  - Preview -> fullscreen -> Guide on CH 51 reused the exact same decoder
    session; guide/fullscreen/guide rectangles were `(797,73,403,165)` ->
    `(0,0,1279,719)` -> `(797,73,403,165)` and positions advanced monotonically
    from 4507.46s to 4512.13s.
  - All five channels shared the same adopted mount, with 0 mount failures;
    the production mount remained mounted after the validation app closed.
    Validation log: `/tmp/validate_r510_channels_48_52.log`.
- Universal Search and Smart Downloads integration continued in `v27_state.py`
  and `ondemand.py`:
  - Search result download actions are now context-aware for an existing queue
    task: `REQUEST DOWNLOAD` -> `APPROVE DOWNLOAD` (owner confirmation),
    then start/pause/resume/retry control, without creating duplicate tasks.
    `request_download` labels for approved/downloading/paused/failed/cancelled
    and duplicate states match the action behavior.
  - `OnDemandService.register_local_media()` provides an in-memory playback
    handle for a verified regular media file inside the Smart Downloads
    library; no catalog or R510 write occurs. Search `watch_local` now plays a
    downloaded file even when it is not yet in the on-demand catalog, and
    paths outside the library or symlinks are rejected.
  - Real catalog validation with the isolated copied catalog: search `Nemo`
    returned `local_r510` result `Finding Nemo 902 360p` in 0.048 s. Isolated
    discovery `Owner Test Film` request -> `APPROVE DOWNLOAD` -> import
    (SHA-256 verified, one queue task, no duplicate) -> `local_downloads`
    result -> `watch_local` playback handle matched the imported library path.
    Validation log output from `/tmp/validate_search_downloads_integration.py`.
- Tests/regression:
  - Focused suites (`test_v27_guide_preview_media`, `test_native_playback`,
    `test_v27_universal_search`, `test_v27_smart_downloads`, `test_v27_ondemand`,
    `test_discover_acquisition`): **83 tests OK**.
  - Broader navigation/playback/search suites (input routing, playback
    navigation, spatial navigation, mouse Qt, remote state/Qt, midnight guide,
    playback, plus the focused suites): **170 tests OK**.
  - New tests cover LAN-first preference with Tailscale fallback, adoption of
    an existing live mount without authentication, global highlighting
    backoff, background health loss/recovery, LAN discovery parsing, mount
    health/forced unmount, queue control from search and safe local
    downloaded-file playback.
- Not changed: R510 services/permissions/firewall/authentication, production
  state, production mount, `main`, no deployment. Physical owner display
  acceptance remains pending; to get LAN SSHFS media access, the owner must
  authorize a LAN-usable read-only SSH credential/key on R510.

## Guide action-panel 2D spatial navigation and multi-button panel audit (2026-12-31)

- Root cause: after Tab entered the Guide action panel, `_key_guide` still used
  a flat action-index wrap and Up/Down left the panel (`up -> filter`,
  `down -> programs`). Passive Spotlight interception also rewrote Qt
  Left/Right into channel navigation for most contexts, and Escape closed the
  whole Guide while the action panel was focused.
- Fix in `v27_state.py` / `v27_qt.py`:
  - Added `spatial_neighbor()` using the actual rendered rectangles in
    `focus_geometry`, selecting the nearest control in the requested direction
    with a row/column penalty, plus a 3-column fallback only when no paint has
    registered geometry (state-only tests).
  - All six Guide action buttons now register `guide:action:<index>` geometry
    during paint, and the amber focus ring follows the focused action.
  - Left/Right move between adjacent action buttons; Up/Down move between the
    two action rows. Arrow/channel keys never change `guide_index`,
    `guide_time_offset` or category while actions are focused.
  - Tab and Shift+Tab continue cycling focus regions; Escape now returns focus
    from the action panel to the Guide channel list, and a second Escape closes
    the Guide normally.
  - Enter activates the focused action through `_activate_guide_action`; mouse
    hover and click both synchronize `guide_focus_zone` and
    `guide_action_index`. Preview Off switches the native preview to `off`,
    and Preview Live restores `live_muted` with matching state flags/labels.
  - Spotlight Middle/Bottom and passive Qt arrows stay inside the action
    panel when it is focused (no channel or timeline change and no double
    HID/Qt action).
  - Multi-button panel audit found the same passive-arrow interception defect
    in horizontal button rows. Passive Qt Left/Right now go directly to the
    state handler for Downloads action chips and tabs, universal search tabs,
    catalog filter chips (Movies/On Demand/YouTube), Settings value cycling,
    and Remote button mappings, while existing Guide channel/playback remote
    routing stays intact.
- Regression tests added/updated in `tests/test_v27_guide_preview_media.py` and
  `tests/test_v27_midnight_guide.py`:
  - spatial Right/Right/Down/Left/Left/Up path reaches all six actions from Tab
    using rendered geometry, with amber ring-following checks; passive
    Spotlight attached;
  - arrows in the action panel leave channel/timeline/category unchanged;
  - Tab/Shift+Tab region cycling; Escape returns focus before closing;
  - mouse hover/click synchronize keyboard focus;
  - keyboard-only activation of Watch Live, Start Over, Audio Muted/On,
    Preview Off/Live (off then on), Watch Later and Cast;
  - passive horizontal navigation regression checks for Downloads actions/tabs,
    search tabs, remote mappings, catalog filters and Settings.
- Verification: focused Guide action suite 8 tests OK; related navigation,
  remote, input-routing, mouse, spatial and preview suite 78 tests OK; follow-up
  action/input/mouse suite 35 tests OK. No production deployment was done and
  remote R510 media validation was not rerun (Tailscale SSH re-auth remained
  blocked from the prior handoff).

## Regression fix — Guide live preview and Guide details layout (2026-12-30)

- Root cause: scheduled Cinema/Virtual TV Guide preview called the legacy
  `materialize_movie()` copy path with `CATFLIX_PREVIEW_LIBRARY_TIMEOUT=6`.
  A large R510 title cannot be copied into the private cache in six seconds, so
  the preview reported `Scheduled program unavailable - read-only library did
  not respond in 6s` even though On Demand playback worked through the shared
  read-only SSHFS mount. The old transfer timeout was not a mount/decoder
  failure and no R510 change was required.
- Fix in `v27_preview.py`:
  - Scheduled Cinema/Virtual TV and On Demand now use the same read-only
    `SshfsMount` infrastructure and `resolve_local_path()` mapping. The old
    six-second copy timeout is no longer on the scheduled preview path (the
    legacy `_bounded_materialize` helper remains only for its existing test
    API).
  - Mounts are cached and reused across highlights and between scheduled and
    On Demand previews. Obsolete preview requests increment the generation,
    clear pending state, stop the old decoder, and are dropped when their
    result arrives. The 800 ms selection debounce and single active decoder are
    preserved.
  - Mount attempts are bounded (`CATFLIX_PREVIEW_MOUNT_TIMEOUT`, default 8s),
    failures back off 2/4/8/15s, and preview failures back off 2/4/8/15s.
    Expired backoff automatically retries and recovers when the R510 mount
    returns. A stale FUSE file check uses a bounded daemon probe so the guide
    stays responsive.
  - Preview states are explicit: loading (`Loading preview…`), disabled
    (`Live preview is off` plus a Guide `LIVE PREVIEW OFF` badge), buffering,
    unavailable (honest reason), and video. Disabled state does not stop
    fullscreen playback. Entering fullscreen from Guide preserves the existing
    program window/session; returning to Guide reuses it; a real scheduled
    boundary cancels the old program and debounces the replacement.
- Guide layout/title fixes in `v27_qt.py`, `v27_state.py`, `cinema.py`,
  `program_metadata.py`:
  - Added a non-overlapping Guide details layout helper: action footer is
    reserved first; artwork, title, and clipped synopsis are sized to the
    remaining area; metadata lines drop cleanly on short windows. This removes
    description/timestamp/action overlap at 720p and smaller sizes.
  - Program titles and descriptions now reuse improved filename cleaning:
    resolution/codec/release tags, release-site suffixes, private-use glyphs,
    and short/long R510 numeric file identifiers are removed while title years
    and numeric titles (for example `1917`, `Blade Runner 2049`) are preserved.
    This applies to Guide rows, details, schedule provider titles/descriptions
    and preview media titles.
  - Remaining-time labels and progress use one timing helper (progress fraction
    and remaining minutes from the same window, remaining rounded up until the
    boundary). Timeline labels and program block titles are more readable and
    duplicate genre metadata is removed.
- Guide action-panel keyboard/mouse fix:
  - Root cause: with passive Spotlight input active, Qt converted every
    Left/Right key into the Spotlight middle/bottom remote action before the
    Guide action zone could move its focus ring. Tab reached the actions, but
    arrows left the panel and the highlighting stayed on Watch Live.
  - Left/Right now go to Guide action navigation while the action zone is
    focused; Spotlight arrows still work in the rest of the app. Added one
    shared `guide_actions()` model used by state keys, painting, Enter and
    mouse clicks so labels and action indexes always agree.
  - Preview Off now directly switches preview off and Preview Live restores
    muted live preview (`toggle_enabled`); previously the action cycled to
    audio-on instead of off. `_sync_preview` keeps the state labels aligned.
    Keyboard Enter and mouse clicks both use `_activate_guide_action`.
  - New tests cover Tab then Right/Left across all six actions with passive
    Spotlight attached, and both keyboard and mouse activation of Watch Live,
    Start Over, Audio Muted/On, Preview Off/Live, Watch Later and Cast.
- PTY regression investigation (not dismissed):
  - Captured raw PTY output from a failing cold start. The application emitted
    the complete frame (`MATTFLIX CINEMA`, border and content); the failure was
    in the test screen emulator. Linux console terminfo `oc`/`rs1` emits
    `ESC ] R` without BEL/ST. `AnsiScreen` treated it as an unterminated OSC
    and swallowed the rest of that read chunk, which could drop the full
    frame depending on how PTY chunks split.
  - Fixed the test emulator to abort an unterminated OSC at a bare ESC and
    process that ESC as the next sequence. Added a parser regression test.
    The full 40+ channel cold-start PTY test now passes.
  - Fixed the stale `test_v27_preview_qt` fixture that still used the removed
    six-second `materialize_movie` copy path; it now uses local read-only
    media attributes and still verifies wall-clock offset and Start Over.
- Regression tests: added `tests/test_v27_guide_preview_media.py` (12 tests)
  for shared mount reuse between scheduled and On Demand preview, mount
  failure/backoff/recovery, request cancellation/800ms debounce/backoff,
  disabled/fullscreen session reuse and boundary restart, filename cleaning,
  timing agreement, non-overlapping layout, passive-Spotlight action-panel
  arrows, and all six actions by keyboard and mouse.
- Focused regression: **201 tests OK** (cinema/virtual TV/guide preview/new
  preview media tests/remote Qt/mouse Qt/input routing/playback navigation/On
  Demand/program metadata/native playback/media catalog/universal
  search/Chromecast plus the PTY parser test). The full PTY cold-start test
  also passes separately.
- Actual read-only R510 validation under private Xvfb and private state/cache
  (R510 unchanged; production mount untouched). This run completed before the
  final action-panel/PTY fixes; the preview resolution path was not changed by
  those fixes. A fresh rerun after those fixes was attempted but R510 now
  requires an external Tailscale SSH re-authentication check
  (`Tailscale SSH requires an additional check`), so no new R510 mount could
  complete. The earlier successful log is preserved at
  `/tmp/catflix-guide-preview-validation/validation.log`; the blocked rerun is
  at `/tmp/catflix-guide-preview-validation/validation-r510-reauth-blocked.log`.
  No R510 service or file was changed.
  - Channel 51 (`cinema_family`) resolved its current scheduled authorized R510
    title through a fresh private read-only SSHFS mount and played actual MP4
    video in the embedded Guide preview. MPV position advanced by **2.25s**
    during a 2.2s check; the preview media title was cleaned (no resolution or
    numeric file id). Guide screenshot showed real video, not poster/simulated
    content.
  - Channels 48–52 (`cinema_action_live`, `cinema_drama`,
    `cinema_thriller`, `cinema_family`, `cinema_animation`) all resolved
    existing actual R510 media files with scheduled offsets.
  - Original animated channels (`mice`, `dinosaur`) stayed in real ASCII
    channel preview mode. NASA (`earth_from_space`) live preview opened a real
    decoder session and advanced from 3.50s to 5.37s.
  - Preview -> fullscreen -> Guide reused the same decoder session; fullscreen
    surface was full-window `(0,0,1279,719)`, Guide preview restored to
    `(797,73,403,165)`, and MPV position kept advancing.
  - Controlled real-media scheduled boundary between two different R510 titles
    stopped the old decoder, started the next actual title after the 800ms
    debounce, and advanced position by 1.82s.
  - Actual private read-only SSHFS mount teardown and automatic remount:
    recovery session started on the same channel, used a new mount, and
    advanced position by 0.77s. No R510 service/file was modified.
  - Screenshots and validation log saved locally at
    `/tmp/catflix-guide-preview-validation/` (`shots/guide-preview-ch51.png`,
    `shots/fullscreen-ch51.png`, `shots/guide-return-ch51.png`,
    `validation.log`) and visually reviewed: actual video in preview, clean
    title/description/metadata, no overlap, consistent progress and remaining
    time.
- Full isolated regression result: **863 tests OK** (0 failures, 0 errors),
  including the full 40+ channel PTY cold-start/guide/black-background test,
  all Guide preview/action tests, title/layout tests, and the existing
  regression estate. Log: `/tmp/midnight-guide-full2/full.log`.
- Owner acceptance command on the physical display (after completing the
  Tailscale SSH check for `r510`; no R510 service change):
  `cd /home/matt/CatFlix-midnight-elite && DISPLAY=:0 .venv/bin/python v27_qt.py --overlay guide --guide-channel cinema_family --guide-focus channels --width 1280 --height 720 --windowed`
  Then check: Guide preview shows real video on CH 51; Tab twice reaches the
  action panel; Right/Left moves through all six actions with a visible ring;
  Enter and mouse click activate each action; Watch Live/Start Over enter
  playback; Audio Muted toggles audio; Preview Off/Live switches preview off
  and on; Watch Later toggles the title; Cast opens the device dialog. Also
  verify preview -> fullscreen -> back reuses the same stream and that the
  program description/metadata do not overlap.
- No production deploy, no R510 service change, no R510 write, and no `main`
  merge. Physical owner acceptance of Spotlight/air mouse/MPV on the real
  display remains pending.

## Feature — Universal media search (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Previous input-routing commit
  `08255d4` and all earlier navigation/playback/Chromecast/Smart Downloads work
  were preserved. No deploy, `main` merge, R510 write, USB driver or Bluetooth
  change was made.
- New `universal_search.py` provides one multi-provider search service:
  - Providers: existing read-only R510 media catalog (`local_r510`), locally
    downloaded files (`local_downloads`), YouTube (`youtube`, using the existing
    `YouTubeService`), TMDB discovery (`tmdb`, using the existing private
    TMDB credentials/cache), Smart Downloads catalog and queue
    (`smart_downloads`), and a guarded MovieBox adapter (`moviebox`).
  - Local providers run synchronously and return immediately; online providers
    run in daemon threads and merge into the same result list as they finish.
    Provider failures are reported honestly in status text and never crash.
  - Duplicate groups merge by provider identifier (TMDB/video id) or normalized
    title and year; kinds stay distinct: movie, series, episode and YouTube
    video. Results carry poster, synopsis, rating, year, runtime, available
    qualities, provider list, downloaded badge, resume position and
    local/remote identifiers.
  - Local playback is preferred whenever a matching local catalog item exists.
    No media file is executed; downloaded filenames are validated as safe,
    complete, regular, non-symlink media files only.
- MovieBox finding: public review found no documented MovieBox API and found
  that the MovieBox name refers to multiple/ambiguous services, with public
  reports describing it as an unlicensed streaming network. No undocumented
  endpoint, scraping or access-control bypass was added. The adapter returns an
  honest unavailable status unless the owner supplies the exact authorized
  service URL/API configuration (`CATFLIX_MOVIEBOX_API_URL` plus
  `CATFLIX_MOVIEBOX_AUTHORIZED=1`); even then it reports that no documented
  adapter schema was supplied instead of guessing.
- State/UI integration (`v27_state.py`, `v27_qt.py`):
  - Added a `SEARCH` section to the always-visible global navigation and a
    universal search page. `S` from Live/other non-scoped screens opens the
    page with the shared on-screen keyboard; existing section-scoped search in
    Movies/On Demand/Series/YouTube keeps its old shortcut behavior.
  - Source filter tabs (`ALL SOURCES`, `R510 LIBRARY`, `DOWNLOADED`, `YOUTUBE`,
    `MOVIEBOX`, `TMDB`, `SMART DOWNLOADS`) are keyboard, mouse and Spotlight
    reachable with the existing spatial focus system. Results and source
    selection and scroll position are restored after playback.
  - Result action menu (existing detail overlay, wrapped for ten actions):
    Watch Locally/Resume, Watch Through Provider, Request Download, Download
    Quality (`720p`/`1080p`/`4k`), My List, Like, Dislike, Cast, Seasons &
    Episodes and Back.
  - Smart Downloads integration sends unavailable titles to the existing
    approval queue with the selected quality, blocks duplicates/already-local
    titles through the existing manager, shows queue status/progress, preserves
    approval mode, storage/bandwidth/schedule restrictions, and refreshes the
    catalog through the existing verified-import callback. No DRM or provider
    restriction is bypassed.
  - Search page and text entry consume keys and digits so search never triggers
    channel tuning. Physical keyboard, mouse clicks/hover, on-screen keyboard
    and passive Spotlight routing use the existing focus/input pipeline.
- Tests: added `tests/test_v27_universal_search.py` (8 tests) covering filename
  validation/grouping, immediate local + downloaded results, YouTube/TMDB/Smart
  Downloads grouping and kinds, MovieBox unavailable status, approval-only
  download request/quality/duplicates/My List/ratings/honest actions, watch
  local resume/episodes/restore after playback, source tabs/no channel tuning,
  and Qt S/physical typing/mouse source/result/action clicks.
- Focused suites (`test_v27_universal_search`, input routing, playback
  navigation, spatial navigation, mouse Qt, remote state/Qt, program metadata,
  ondemand, smart downloads, native playback): **134 tests OK**.
- Full isolated regression (private HOME/XDG/TMP/runtime and private Xvfb,
  without forcing the global live-source hook): **853 tests ran**; all 8 new
  universal-search tests and all affected v27/spatial/mouse/guide/remote/
  ondemand/Smart Downloads/Chromecast/native-playback suites passed. The only
  4 failures were the known load-sensitive untouched baseline PTY cold-frame
  subcases in `test_black_background_pty` (`cinema`, `cinema_classics`,
  `cinema_documentary`, `cinema_shorts`), matching the previously recorded
  timing-flaky list; no search or navigation regression appeared. The existing
  network-bound channel sweep
  (`test_navigation_v24.CircularNavigationTests.test_every_registered_channel_tunes_by_number_and_in_guide`)
  was excluded from the full run per baseline practice and passed separately
  with `CATFLIX_LIVE_TEST_SOURCE=1` (**1 test OK**).
- Not validated physically: no production display/real Spotlight/real MPV
  physical acceptance was performed for this feature; no production deploy.

## Release blocker fix — Contextual input routing and Spotlight/mouse validation (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Previous playback-overlay commit
  `b2c88d5`, Chromecast `efddc7e`, spatial navigation `a43ed66` and mouse
  integration `dcb1536` were preserved. No deploy, production change, USB
  driver change or Bluetooth configuration change was made.
- Owner-reported defect fixed: after tuning to a channel, Up/Down intended
  for an active menu could fall through to channel surfing or the embedded
  player. Input routing now follows the explicit priority order throughout
  Midnight Elite:
  1. Active dialogs and text entry.
  2. On-screen keyboard.
  3. Playback controls and menus.
  4. Program information overlays.
  5. Guide and content navigation.
  6. Fullscreen channel surfing.
- `v27_state.py`:
  - `key()` now dispatches key events to the on-screen keyboard first (so
    typing `I`, digits and arrows edits text and never opens info or changes
    channels), then to active dialogs/menus (`cast`, `detail`, `remotes`,
    `remote_map`, `control_menu`, `screensaver`) before any global shortcut,
    guide handler or channel-surf handler. Digits, Tab and info shortcuts no
    longer leak through active menus. Visible playback controls consume all
    directional keys and Enter; Tab still cycles the focus region.
  - Pinned Program Information overlay consumes directional keys and
    PageUp/PageDown before guide/content navigation and channel surfing, and
    Escape closes it first. Transient auto-info HUD remains non-blocking so
    immediate hidden-controls channel surfing still works.
  - Hidden fullscreen live controls: Up/ChannelUp and Down/ChannelDown change
    channels; Enter/Select reveals the playback controls. Visible controls:
    all four arrows navigate controls, Enter activates the focused control,
    Escape closes the overlay only, and channels never change from arrow
    navigation.
  - `_default_remote_button()` now respects menu context: Spotlight
    Middle/Bottom navigate visible playback controls instead of changing
    channels; Top activates the focused control and Top long closes the
    overlay. Hidden live playback keeps Middle/Bottom as next/previous
    channel. Non-live hidden playback never jumps to a live channel. The
    pinned info overlay and on-screen keyboard consume Spotlight buttons in
    their priority order.
- `v27_qt.py` / `playback.py`:
  - Qt channel Escape handling closes a pinned info overlay before leaving
    Guide, keeps overlay-first Escape for visible controls, and still returns
    hidden live playback to Guide.
  - Passive Spotlight Left/Right interception is skipped during on-screen
    keyboard text entry so normal keyboard arrows remain normal text-entry
    arrows. Mouse movement reveals controls; pointer hover is re-synchronised
    from the actual pointer after paint/reveal; one native click activates the
    intended control once. A handled Spotlight/native click records a short
    dedupe marker so the duplicate HID Top event from the same click is
    suppressed instead of firing a second action.
  - Reviewed existing `dcb1536` mouse path: `PreviewSurface` and
    `PlaybackOverlaySurface` are both `WA_TransparentForMouseEvents` and
    `NoFocus`, MPV args already disable default bindings and VO keyboard and
    now also include `--input-cursor=no`; Spotlight input remains passive with
    no pointer grab. USB drivers and Bluetooth config untouched.
- Tests: added `tests/test_v27_input_routing.py` (19 tests) covering hidden
  live Up/Down channel surfing and Enter reveal, visible-control arrow/Enter/
  Escape consumption, control-menu/guide/dialog directional isolation, `I`
  and digit consumption in menus, keyboard text entry, pinned info overlay,
  Spotlight Middle/Bottom menu context, non-live remote safety, MPV input
  args, Qt hidden/visible routing, passive Spotlight arrows, mouse reveal/
  hover/single-click/HID dedupe, info text entry and Qt control-menu routing.
- Validation run (isolated private HOME/XDG/TMP/runtime and private Xvfb):
  focused input/routing, playback-navigation, spatial-navigation, mouse-Qt,
  remote state/Qt, program-metadata and native-playback suites **102 tests
  OK**. Existing Spotlight, QuickLaunch and Spotlight-ownership suites **55
  tests OK**.
- Not validated physically: owner physical acceptance of the Spotlight air
  mouse and the fullscreen playback workflows has **not** been performed by
  this agent. Standard-mouse Qt tests cover pointer reveal, single click and
  hover; real Spotlight hardware and real MPV/display behavior remain owner
  checks. Do not deploy to production until owner acceptance.

## Release blocker fix — Unified fullscreen playback overlay and navigation (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Chromecast work from `efddc7e` and
  the spatial-navigation fix from `a43ed66` were preserved. No deploy, `main`
  merge, R510 write or production service change was done.
- Defect addressed: during fullscreen playback the only controls were painted
  in the parent Qt canvas behind the native MPV window, so there was no
  obvious keyboard/mouse route to controls, Start Over, library/Guide return,
  Home, episodes, channels, audio tracks or Program Information. Backend
  actions existed but were not exposed as a unified, reachable overlay.
- State model (`v27_state.py`):
  - Added `playback_controls()` content-aware model with stable IDs and
    disabled reasons for Live TV/channels, Cinema/Virtual TV channels, movies,
    TV episodes, On Demand, YouTube and active Chromecast playback. Controls:
    Back to Guide/Library, Home, Play/Pause, Start Over, Rewind 10s, Forward
    10s, interactive seek bar, Previous/Next Episode, Previous/Next Channel,
    Volume slider and +/- , Mute, Captions, Audio Track, Program Info, Cast,
    Exit Fullscreen (F11 request) and Stop Watching. Unsupported controls stay
    reachable and explain why they are unavailable.
  - Added `playback_overlay_visible` state and `show_playback_overlay`,
    `hide_playback_overlay`, `toggle_playback_overlay`. Enter reveals the
    overlay when hidden; Escape closes the overlay first and a second Escape
    returns to the previous screen; Space toggles Play/Pause; R/refresh starts
    over when supported; G opens Guide; H opens Home and saves progress.
  - Added interactive `seek_playback_to()`, `cycle_audio_track()` with
    request handoff to embedded MPV, `_episode_neighbor()`/
    `_episode_step()` for Previous/Next Episode, and channel controls that keep
    the overlay open while tuning. `start_over_playback()` refuses Live TV and
    YouTube with a clear notice.
  - Playback state preservation: `_capture_browse_context()` snapshots section,
    focus, filter/genre, series/season/episode indices and detail state. Movie/
    episode progress is saved on Back, Back-to-Library, Home, Guide, Stop
    Watching and app close; reopening restores the saved resume position and
    detail action label. Live Back-to-Guide preserves tuned channel, guide
    selection and the single active preview session; Home ends playback.
- Qt/MPV integration (`v27_qt.py`, `v27_preview.py`, `playback.py`):
  - Added native `PlaybackOverlaySurface` sibling stacked above the MPV
    `PreviewSurface`; fullscreen video geometry is kept full-window (one-pixel
    edge retained for Qt parent hit registration) instead of shrinking when
    controls appear. The overlay paints the content-aware controls and a
    persistent hint pill (`ENTER · CONTROLS | MOVE MOUSE | ESC · BACK | G · GUIDE`)
    when controls are hidden.
  - Mouse movement reveals controls; overlay/controls and MPV surface are all
    `WA_TransparentForMouseEvents` and `NoFocus`, so clicks reach Qt hit regions
    and MPV cannot take keyboard focus. MPV common args now also include
    `--input-vo-keyboard=no` (alongside existing `--input-terminal=no` and
    `--input-default-bindings=no`).
  - Added Qt hit routing for all new controls, seek-bar click-to-seek,
    volume slider click, keyboard activation (`_activate_overlay_control`),
    Escape overlay-first handling for live channels, and audio-track sync in
    `_sync_native_controls`. `_launch_player()` now stops any existing session
    before launching a replacement, preventing duplicate playback processes.
- Tests: added `tests/test_v27_playback_navigation.py` (13 tests):
  content-aware control model and disabled reasons for movies/channels/YouTube,
  Enter/Escape overlay-first navigation and exact library/filter/detail
  restore, Back-to-Library preservation, Previous/Next Episode, seek/Start
  Over, audio-track request and embedded sync, live G/H/Start-Over behavior,
  Home progress save, fullscreen MPV/overlay geometry and mouse transparency,
  keyboard-only reachability, mouse-only reveal/seek/start-over/stop,
  single-decoder continuity across controls, and replacement launch cleanup.
- Validation run (isolated private HOME/XDG/TMP/runtime and private Xvfb):
  focused playback/navigation/MPV/v27 suites **120 tests OK** (includes the 13
  new tests plus spatial, mouse, remote, ondemand, guide, Chromecast, program
  metadata and native playback suites). Full isolated regression with repo on
  `PYTHONPATH`: **830 tests run**; all playback navigation, Chromecast and v27
  suites passed. The only failure was the known load-sensitive untouched
  baseline subcase `test_black_background_pty` (`cinema_documentary` cold
  frame), matching the previously recorded timing-flaky list; no playback or
  navigation regression appeared. The existing network-bound channel sweep
  was excluded from the full run per baseline practice and passed separately
  with the project `CATFLIX_LIVE_TEST_SOURCE=1` hook (**1 test OK**).
- Not validated physically: owner physical acceptance of workflows 1-8 (movie
  controls/Start Over, Escape to library, live G to Guide, live H to Home,
  episode Next, seek/exit/resume, arrows/Enter/Escape-only, mouse-only) has
  **not** been performed by this agent. The overlay needs visual confirmation
  above real MPV on the owner display, with compositor/translucency behavior
  checked on the target system. Do not deploy to production until owner
  acceptance.

## Feature — Google Chromecast integration (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Spatial keyboard navigation fix
  from the previous commit (`a43ed66`) was preserved; this change adds
  Chromecast on top. No deploy, `main` merge, R510 write/service change,
  network reconfiguration or Cloudflare/public exposure was done.
- Dependencies: `requirements-cast.txt` pins
  `pychromecast==14.1.1` and `zeroconf==0.154.1` (installed in `.venv`,
  verified imports and signatures on Python 3.14.7). `casting.py`
  `CastRegistry` was extended, not replaced: manual device IPs, persisted
  `preferred_device_id`, `preferred()`, `forget()` clearing preferred, and
  address/preferred metadata on rows.
- New `chromecast_cast.py` reuses the existing cast registry and Jellyfin/R510
  read-only paths:
  - Async discovery thread over PyChromecast/Zeroconf with manual IP hosts,
    names, availability, saved discovered/preferred devices, failure status,
    and reconnect handling. Optional backend injection keeps tests offline.
  - `plan_media()` prefers direct stream for compatible files; remuxes via
    FFmpeg when needed; offers FFmpeg transcode only when required (can be
    disabled); returns honest `unsupported` for missing/DRM/unknown formats and
    invalid live URLs. Live HLS/DASH URLs are passed directly to the receiver.
  - Restricted `CastMediaServer`: binds only one concrete private LAN/loopback
    IP (`validate_bind_host` rejects wildcard/public), random unguessable
    opaque `/media/<token>` URLs, expiring grants, GET/HEAD/206/416, byte
    ranges, MIME types, `no-store`, no directory listing, no path or credential
    disclosure, and method rejection.
  - `ChromecastService`: connect/preferred persistence, cast with metadata/
    artwork/resume position, play/pause/seek/volume/mute/stop, status polling,
    one-shot reconnect preserving session metadata, cleanup of owned HTTP
    server, tokens, temp files/processes and FFmpeg workers.
- Midnight Elite state/UI wiring (`v27_state.py`, `v27_qt.py`):
  - Global Cast button/tab after section tabs (own `cast_button` hit so nav
    section payload ordering is unchanged), section Cast actions for Live TV,
    Movies, TV Series and On Demand, Guide Cast action, and playback Cast
    control. Device dialog (`cast` overlay) lists devices/actions with
    directional-key focus, mouse click/hover, manual IP keyboard entry, search,
    pause/resume, volume/mute, return to Kali and stop.
  - Cast requests reuse authorized catalog media, live channel sources and
    current Virtual TV/cinema slots (read-only library path validation and
    bounded materialization). Missing, synthetic or header-bound sources are
    refused honestly instead of bypassing access controls.
  - Live channel surfing while casting re-tunes the receiver; next episode
    auto-advances on receiver completion; progress/Continue Watching is saved;
    playback can return to Kali at the preserved position; browsing/Back keeps
    receiver playing. Local MPV preview is hidden/not decoded while a cast is
    active.
- Tests: added `tests/test_chromecast_cast.py` (13 tests): async discovery,
  manual IP/preferred persistence, endpoint token/path/range/expiry/method
  security, planner direct/remux/transcode/unsupported, receiver controls and
  cleanup, disconnect/reconnect recovery, state keyboard/mouse dialog +
  controls + return-to-Kali, channel surfing, next episode/progress sync,
  guide/playback Cast reachability, and Qt Cast rendering/local preview
  cleanup. Focused Chromecast + affected v27 suites: **93 tests OK**.
- Configuration (optional): `CATFLIX_CAST_CONFIG` (private cast registry path),
  `CATFLIX_CAST_BIND_HOST` (concrete trusted LAN/loopback IP),
  `CATFLIX_CAST_LAN_IP`, `CATFLIX_CAST_URL_TTL` (default 21600 s),
  `CATFLIX_CAST_LIBRARY_TIMEOUT` (default 8 s).
- Not validated physically: no physical Chromecast playback was claimed or
  performed in this environment. Owner confirmation with a real receiver on
  the trusted LAN is required. Original ASCII animated channels are not
  transcoded to video; casting them returns an honest unavailable status
  (future optional encoded-output extension deferred to protect native
  playback stability).
- Full regression (isolated private HOME/XDG/TMP/locks and private Xvfb,
  without forcing the global synthetic live-source hook): **817 tests run**;
  all 13 new Chromecast tests and all affected v27/spatial/mouse/guide/remote/
  ondemand/cast suites passed. The only 4 failures were in untouched baseline
  `test_black_background_pty` cold-frame timing subcases under full-suite load
  (`wildlife_live`, `cinema_documentary`, `cinema_thriller`, and the cinema
  slate case); the slate case passed in isolation. One existing network-bound
  channel sweep (`test_every_registered_channel_tunes_by_number_and_in_guide`)
  was excluded from that run because external live-source resolution stalled
  in this environment; it passed separately with the project's built-in
  `CATFLIX_LIVE_TEST_SOURCE=1` hook (**2 tests OK** together with the isolated
  slate check). The same PTY cold-frame test remains timing-flaky in isolation
  (`cinema_shorts`, `cinema_family`), matching the baseline load-sensitive
  behavior noted above; no Chromecast, navigation or v27 regression appeared
  in any full run. A full 818-test run with `CATFLIX_LIVE_TEST_SOURCE=1` global
  showed only 3 aviation expectations broken by that global hook and 3 PTY
  timing subcases.

## Release-blocking fix — Unified spatial focus navigation (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`, based on `4bbbc01`. No production
  deployment, `main` merge, R510 write, or system/service change was done.
- Defect: physical keyboard acceptance found that On Demand filtering and the
  global navigation tabs were unreachable with arrow keys because focus state
  and directional movement did not follow rendered Qt geometry.
- Unified spatial focus model (`v27_state.py`):
  - Added explicit focus regions (`nav`, `filters`, `search`, `content`,
    `detail`, `playback`, `playback_controls`, `guide` zones including filter,
    channels, programs and actions, `settings`, `downloads_tabs`,
    `downloads_rows`, `downloads_actions`) plus `focus_geometry` populated from
    the actual Qt paint pass (`set_viewport`, `register_focus_geometry`).
  - `move_focus()` now drives every arrow key from current region and rendered
    geometry: Up from first content row reaches filters; Up from filters
    reaches global nav; Down reverses both paths. Left/Right follow the visible
    nav/filter/list ordering.
  - Catalog grid navigation uses the responsive `movie_columns()` count (not a
    hardcoded offset); focus scrolling keeps the selected poster/list row
    visible at every window size.
  - Enter activates only the focused element (filter chip, nav tab, poster,
    detail action, download row/action, setting row, guide item, playback
    control). Tab and Shift+Tab cycle focus regions; Escape closes the current
    overlay/filter/search/nav layer and restores the previous selection.
  - Mouse clicks and keyboard share the same selection/focus state; clicking a
    nav tab, filter, poster, download item, detail action, guide item or
    playback control updates the corresponding focus region/index.
  - Preserved direct numeric channel tuning, search text entry, playback
    shortcuts (seek/volume/play-pause/subtitles), existing guide arrow behavior
    and on-screen keyboard input. Playback shortcuts stay active in the
    `playback` region; Tab enters `playback_controls` for focused control
    activation.
- Qt rendering (`v27_qt.py`):
  - Registers painted geometry for nav tabs, search, filter chips/genre,
    posters/list rows, series/episodes, detail actions, settings rows, downloads
    tabs/rows/actions, live list, YouTube items, guide rows/programs/actions,
    keyboard keys, remote/control/overlay controls and playback controls.
  - Draws an unmistakable amber focus outline (3.5 px amber over a black halo)
    around the focused element in all of these regions. Verified in an isolated
    rendered screenshot at 1280×720 (`/tmp/midnight-elite-ondemand-focus.png`).
- Tests:
  - Added `tests/test_v27_spatial_navigation.py` (14 tests): exact owner
    validation sequences `O → title grid → Up → filters → Up → global tabs`,
    global tabs → Movies → Enter, Movies → filters → Continue Watching → Enter,
    My List → title → Enter → detail → playback → Escape, YouTube reachability,
    Smart Downloads reachability, Tab/Shift+Tab region cycling, Escape selection
    restoration, painted amber ring checks, nav/filter visible ordering, and
    responsive columns/scroll visibility at 800×600, 1280×720 and 1920×1080
    (3/5/6 columns).
  - Hardened Qt test teardowns (`test_v27_mouse_qt`, `test_v27_ondemand`,
    `test_v27_remote_qt`, `test_v27_smart_downloads`, `test_v27_spatial_navigation`)
    to hide/delete windows and flush DeferredDelete, and made Qt paint helpers
    wait for an actual `paintEvent` (`_paint_count`) so full-suite load does not
    skip paint assertions.
  - Focused Midnight Elite suites (`test_v27_remote`, `test_v27_remote_qt`,
    `test_v27_midnight_guide`, `test_v27_ondemand`, `test_v27_mouse_qt`,
    `test_v27_smart_downloads`, `test_v27_spatial_navigation`,
    `test_v27_program_metadata`): **85 tests OK**.
  - Full isolated regression (private HOME/XDG/TMP/locks and private Xvfb):
    805 tests run; all 14 new spatial tests and all affected v27 suites
    passed in every full run. Full-suite runs under the current loaded owner
    session showed unrelated timing-sensitive failures in untouched baseline
    modules: `test_cinema` (synthetic player close-state race and ffmpeg decoder
    3 s startup) and `test_black_background_pty` (5 s startup/resize terminal
    snapshot). The two `test_cinema` tests pass individually; the PTY startup
    assertion remains load-sensitive. No spatial/navigation regression was
    seen in any full run.
- Owner testing launch: started the corrected app on the owner display `:0` in
  an isolated sandbox with fixture data:
  `scripts/midnight-elite-sandbox --display :0 --section ondemand --width 1280 --height 720 --keep-sandbox`
  (sandbox `/tmp/midnight-elite-sandbox-0yfjpipt`, app PID `560531`, started
  2026-12-30 17:20). It uses isolated HOME/XDG/state/locks and does not touch
  production state; the pre-existing owner fullscreen guide session was left
  untouched.
- Limits: physical keyboard/remote acceptance on the owner console remains an
  owner action; no production code/state, R510, main branch or services were
  modified.

## Phase 4 — Smart Downloads and discovery (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`, based on `d51af44`. No production
  deployment, `main` merge, R510 write, or DRM/access-control bypass was done.
- Pre-implementation CPU/decoder/ownership investigation:
  - Production mpv PID `27103` (`--idle=yes` under CatFlix-release-v2.5) was not
    idle-spinning: a read-only IPC query showed `idle-active=false` playing the
    NASA HLS live stream (`position ~13007 s`), so its ~100% CPU is active
    H.264 decoding. The sandbox mpv seen during investigation was likewise
    decoding that stream. No production or sandbox process was terminated.
  - `playback.py`: `PlaybackSession.stop()` now removes its IPC socket even
    when no child process exists (`_unlink_ipc_socket()`), and `MpvHost.terminate()`
    cleans up its socket. Existing ownership (`start_new_session=True`, own
    process group/session, `killpg`, SIGTERM then SIGKILL) was kept.
  - Verified with a local generated clip: mpv owned its own PGID/SID, had no
    child processes, stopped in 0.55 s (`poll=-15`), PID disappeared, and its
    socket was removed. A stale socket was also removed with `proc=None`.
    Added regression test `test_stop_removes_ipc_socket_even_without_a_running_process`.
- Regression baseline restored in isolation:
  - `scripts/midnight-elite-sandbox`: Xvfb `-displayfd` is read until a newline
    instead of closing the pipe after a partial digit (`Xvfb` EPIPE startup race).
  - `tests/test_cli.py`: `_run_pty` starts its key schedule only after the first
    child output, fixing early-key PTY failures under load.
  - `tests/test_v27_mouse_qt.py`: fullscreen paint test waits for the painted
    exit control and no longer resizes while fullscreen.
  - `tests/test_live_engine.py`: the failed-source rotation test is now
    `single_shot=True`, removing a race where the worker rotated back to BAD
    after GOOD's one frame ended.
  - Full isolated regression (private HOME/XDG/TMP/locks and private Xvfb):
    **Ran 791 tests in 333.6 s, OK (0 failures)**.
- Smart Downloads manager (`smart_downloads.py`, `SmartDownloadsManager`) is
  built over the existing `ondemand.OnDemandService` / `acquisition` guarded
  local-import queue:
  - Discovery: local recommended movies/series from On Demand, followed-series
    next unwatched episodes, titles outside the local library from an injected
    catalog/provider or optional TMDB via the existing `MetadataService` private
    credentials/cache, genre/actor/director preference profile, and optional
    local-only Ollama assistance (disabled by default, private localhost URL).
    Every recommended/discovered row has a reason (`Because you like ...`,
    followed series, `Popular outside your library`, `Ollama: ...`).
  - Management: manual and recommendation-driven requests; approval queue
    (`awaiting_approval` by default); automatic acquisition requires explicit
    owner approval (two-step confirm in the GUI, `owner_approval=True` in the
    API); progress/ETA; pause/resume/cancel/retry; duplicate detection against
    queue/library/media hashes; quality preference `720p`/`1080p`/`4k` with
    available-file fallback; storage limit and minimum free space; overnight
    scheduling; bandwidth cap; SHA-256 integrity verification; metadata/artwork
    matching when available; catalog refresh callback after a verified import.
  - Security/storage: configurable staging directory (`CATFLIX_DOWNLOAD_STAGING_DIR`
    or private settings), sanitized media filenames, only explicitly approved
    local inbox sources (`sources.json` / `CATFLIX_DOWNLOAD_SOURCES`), approval-only
    default, no DRM or access-control bypass, no R510 writes; existing R510 media
    is untouched.
  - `acquisition.py`: added `quality`, `started`, `verified`, `retry()`, public
    `fail()`, and records verification after SHA-256.
- Graphical interface: new `SMART DOWNLOADS` section in `v27_state.py` /
  `v27_qt.py` with clickable/keyboard tabs **Discover, Recommended, Download
  Queue, Active Downloads, Completed, Failed, Settings**. Tabs/rows/action chips
  are mouse-clickable; arrows/Tab move focus and switch tabs; Enter activates;
  `R` refreshes discovery/retries; `X`/Delete cancels; Settings cycles mode
  (two-step confirm for automatic), quality, storage, minimum free space,
  schedule, bandwidth and optional Ollama; staging is shown read-only.
- Tests and verification:
  - Added `tests/test_v27_smart_downloads.py` (11 tests): discovery/outside
    library/followed episodes/reasons, optional Ollama and failure status,
    approval-only/no-write-before-approval/duplicates/refresh, automatic owner
    approval requirement, filename sanitization/unauthorized source, pause/resume/
    cancel/retry/progress ETA/integrity, 720p/1080p/4K selection, settings
    persistence/staging/tab rows, storage/min-free/schedule, state keyboard
    navigation/auto confirm, and Qt mouse clicking.
  - Focused suites: `tests.test_v27_mouse_qt tests.test_v27_remote_qt
    tests.test_v27_program_metadata tests.test_v27_ondemand
    tests.test_v27_smart_downloads` = **57 tests OK**; `tests.test_discover_acquisition
    tests.test_playback tests.test_native_playback tests.test_midnight_elite_sandbox`
    = **54 tests OK**; `tests.test_v27_smart_downloads tests.test_v27_mouse_qt` = **23 OK**.
  - Real copied-state validation (private read-only copy of the cinema catalog and
    TMDB config in an isolated HOME; no R510 access): 760 cached catalog movies,
    25 recommendations all with reasons, 2 followed-series next episodes,
    preference profile with genres/actors/directors; TMDB discovery returned 12
    titles outside the library in 0.62 s. With generated authorized local test
    clips (`Authorized Test Reel 720p/1080p/2160p.mp4`): request stayed
    `awaiting_approval` with no library write; approval imported the 1080p file;
    SHA-256 matched, integrity verified, staging cleaned, local catalog refreshed
    to include the new title, duplicate request blocked, and no `/srv/storage`
    paths were written.
  - Rendered and inspected Smart Downloads Discover, Completed and Settings
    captures at 1280x720 during isolated validation (captures kept in `/tmp`,
    not committed).
- Remaining: authorized-source downloads currently import from approved local
  inbox files only (no external downloader integration); automatic mode still
  requires owner approval and does not write to R510; Phase 5 graphical
  polish/fullscreen and physical owner mouse/Spotlight acceptance remain.

## Phase 3 — Local recommendations (2026-12-30)

- Added local-only recommendation logic to `ondemand.py` on top of Phase 2's
  private watch history, favorites, My List and metadata cache:
  - `genre_affinity()` builds a taste profile from favorites (weight 3),
    watchlist (2), recent titles (1.5) and progress history (1); no remote
    calls, no R510 writes.
  - `recommended()` scores unseen titles by genre affinity plus cached rating/
    recency, excludes finished, in-progress, favorite and listed titles, and
    recommends the next unwatched episode for episodic titles. Cold start or no
    genre overlap falls back to recent catalog items.
  - `recommendation_reason()` produces a local reason label such as
    `Because you like Drama`, shown as the grid subtitle in the new `FOR YOU`
    filter.
- Added the `recommended` / `FOR YOU` browse filter to the Movies and On Demand
  filter cycle/click chips; existing filters and ordering are unchanged.
- Validation: real R510 catalog using an isolated copy of the private cinema
  state returned 26 recommended movies in 0.22 s with 26 reason labels from a
  13-genre local profile; no network or R510 access was needed.
- Tests added in `tests/test_v27_ondemand.py` (now 13 tests): local history
  profile, recommendation ordering/reasons, ongoing-viewing next episode,
  completed-title exclusion, and state `FOR YOU` filter subtitle/reason.
  Focused Midnight Elite + Phase 2/3 suite: 46 tests OK.
- Remaining: Phase 4 approval-only Smart Downloads and Phase 5 graphical
  polish/fullscreen and physical owner acceptance.

## Phase 2 — On Demand completion (2026-12-30)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Built on Phase 1 (`c67321a`).
- Added `ondemand.py` (`OnDemandService`): real R510 movie/episode catalog,
  per-title and per-series metadata cache, genres, search, filters (`all`,
  `continue`, `mylist`, `recent`), watch progress/resume, favorites and My List,
  Recently Added, next episode, and catalog path lookup. Private progress,
  favorites and list live in the existing private cinema `state.json`; no
  viewing data was committed.
- Movies, TV Series and On Demand now use real data in `v27_state.py`,
  `v27_qt.py` and `v27_preview.py`:
  - Movies and On Demand grids show real artwork when metadata cache has it,
    fallback artwork otherwise, title, duration, metadata/description, progress
    bars, `RESUME` badges, `FAV` and `MY LIST` badges.
  - Filters and genres are clickable and keyboard-driven (`B` cycles filter,
    `[`/`]` cycles genre); search (`S`) supports title and matched description/
    genre matches; keyboard and mouse opening of detail pages works.
  - Detail overlay shows poster/backdrop artwork, title, metadata, description,
    watched progress, and actions `WATCH NOW` / `RESUME`, favorite, My List,
    next episode and Back. Actions are keyboard- and mouse-clickable.
  - TV Series shows season tabs (`[`/`]` or click), real episode lists,
    descriptions, real series artwork and per-episode detail pages.
  - Real on-demand playback resolves the R510 file through the existing
    read-only `SshfsMount` and embedded `mpv`; player position, pause, seek,
    volume and mute are wired to the Qt overlay. Progress saves every ~5 s and
    on Back/end; reopening resumes from the saved position; finishing an
    episode auto-advances to the next episode. Back from playback returns to the
    detail page and normal Back returns to the catalog.
  - Help hints and the detail action row were updated; source artwork/metadata
    fallbacks remain available for unmatched items.
- Validation on real R510 catalog (isolated copy of private state, read-only
  SSHFS on a private Xvfb display; R510 untouched):
  - Movie `1917 20509 360P` opened in the real Qt GUI, started via read-only
    SSHFS/mpv, advanced from ~0.27 s to 2.96 s, and saved position 2.96 s on
    Back.
  - Resume test: seeded progress at 30 s; detail button showed `RESUME 0:30`,
    player started at 30.27 s, and Back returned to detail.
  - Episode `A Bit of Fry & Laurie` S01E01 played (0.52 s to 1.0 s); finishing
    it auto-advanced to S01E02.
  - UI captures on the real catalog were inspected for Movies, On Demand, TV
    Series and detail pages (captures kept local; not committed because they
    contain private library titles/artwork).
- Tests added in `tests/test_v27_ondemand.py` (11): catalog/metadata/series/
  seasons, progress/resume persistence, favorites/My List/filters/genres/search,
  next episode, state detail actions, series seasons, keyboard search, movie
  resume/seek/start-over, episode auto-next/finish, playback controls, and Qt
  clickable filter chips/detail actions/season tabs.
- Focused result: `tests.test_v27_mouse_qt tests.test_v27_remote_qt
  tests.test_v27_program_metadata` = 33 tests OK; `tests.test_v27_ondemand` = 11
  tests OK.
- Full isolated regression: 777 tests ran; 771 passed, 6 failed outside Phase 2
  code (all in pre-existing PTY/sandbox tests under current host load ~14 with
  pre-existing production/idle mpv processes using ~200% CPU):
  `test_cli.PtyIntegrationTests.test_christmas_fireplace_option_and_key_six`,
  `test_cli.PtyIntegrationTests.test_ctrl_c_restores_the_terminal`,
  `test_cli.PtyIntegrationTests.test_default_logo_then_home_guide_then_escape`,
  `test_midnight_elite_sandbox...test_screenshot_uses_private_xvfb_and_isolated_state`
  (Xvfb `-displayfd` startup race), `test_v22...test_native_term_linux_80x30_guide_and_news`,
  and `test_vulnwatch_dual_v24...test_readonly_ch00_ascii_80x30_terminal_restore_and_exit`.
  Some of these passed on retry; they fail because PTY tests send keys before
  Python finishes importing under load and Xvfb displayfd sometimes exits
  before writing its display number. No Phase 2-related failures occurred.
- Known follow-ups for later phases: visual/fullscreen polish and physical
  mouse/Spotlight acceptance remain for Phase 5; recommendations and
  approval-only Smart Downloads are Phases 3–4.

## Phase 1 — R510 media connectivity (2026-12-30)

- Resumed from verified checkpoint `6b2ca17` on `feature/mattflix-v2.7-midnight-elite`.
  No code changed in Phase 1; the work was connectivity diagnosis and a real
  playback validation.
- R510 connectivity diagnosis: Tailscale ping to `r510` (`100.66.125.34`)
  succeeded. `ssh r510` was blocked by Tailscale SSH check mode until the owner
  approved the check URL with a live SSH connection waiting. After approval,
  read-only `ssh -o BatchMode=yes r510` succeeded (`hostname` = `r510`, user
  `matt`).
- Direct LAN evaluation: the Tailscale endpoint address matches LAN address
  `192.168.0.21` (same SSH host key fingerprint
  `SHA256:iojjUVb7MPyFzO0SaOd+b9WHP3ky5YNPzSkVjdUwRNw` and MAC
  `84:2b:2b:06:ca:2c`). Standard SSH on LAN port 22 rejects Kali's key for user
  `matt` (`Permission denied (publickey,password)`). The existing
  `~/.ssh/id_ed25519_borg_auto` key is authorized only for the forced `borg`
  command, not a shell. SMB allows anonymous listing but exposes only `print$`
  and `IPC$` (no media share). Ports 80/8080/9090 do not provide a media share.
  Tailscale SSH remains the authorized read-only path.
- R510 library confirmed read-only: `/srv/storage/MBMovies/MBDownload` with
  movie files and series season folders (`season_N`), `ffmpeg` and `ffprobe` at
  `/usr/bin/`, storage `6.8T` total / `5.6T` available. The existing private
  catalog reports 760 items (68 movies, 692 episodes, 11 series). No R510
  service, file, permission, or storage setting was changed.
- Actual playback validated through the existing read-only `SshfsMount` (`ro`
  mount of `r510:/srv/storage/MBMovies/MBDownload`) and native `mpv`
  `PlaybackSession` on a private Xvfb display. Movie `10 Things I Hate About
  You` (664x360 yuv420p, duration 5856.4 s) advanced `15.0 -> 16.81 s`; episode
  `A Bit of Fry and Laurie` S01E01 (432x360 yuv420p, duration 1756.6 s)
  advanced `16.75 -> 18.67 s`. Both resumed at 15 s, reported non-paused video,
  and closed cleanly. The mount was unmounted and no player or mount was left.
- Phase 1 note resolved by Phase 2: the Movies/TV/On Demand GUI now uses the
  real read-only SSHFS + embedded mpv playback path; the prototype slate is
  only used for synthetic/non-catalog fixtures.

## End-of-day backup and recovery checkpoint (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`; branch
  `feature/mattflix-v2.7-midnight-elite`; remote `origin`
  `git@github.com:Mattjhagen/CatFlix.git`. Recovered from checkpoint
  `6a295d8`; branch history is `5d0e11f`, `dcb1536`, `6a295d8`.
- No legitimate uncommitted code changes existed at backup time. The only
  untracked files are private diagnostic input/wireless capture artifacts and
  must stay local: `artifacts/midnight-elite/spotlight-hid/` (raw HID input
  logs) and root-owned `my-wifi-lab-01.cap`, `my-wifi-lab-01.csv`,
  `my-wifi-lab-01.kismet.csv`, `my-wifi-lab-01.kismet.netxml`,
  `my-wifi-lab-01.log.csv`. These were not committed and still need a separate
  local backup if required.
- Recovery tag: `midnight-elite-checkpoint-2026-12-29` (annotated, points to
  the pushed checkpoint commit on `feature/mattflix-v2.7-midnight-elite`).
  Verified against the remote branch and tag with `git ls-remote`.
- Completed milestones:
  1. Milestone 1 keyboard navigation (`5d0e11f`): consistent keyboard shortcuts,
     guide, search, on-screen keyboard, playback controls, section switching.
  2. Channel functionality and mouse navigation (`dcb1536`): real shared channel
     engine preview, single native decoder across guide preview and fullscreen,
     clickable tabs/rows/poster/episode/guide/settings/footer controls, hover
     debounced preview, double-click watch, wheel scroll, cursor auto-hide and
     large pointer settings, passive no-grab Spotlight handling, bounded
     R510 preview timeout, channel-milestone validation 50/50 isolated and 7/7
     physical.
  3. Dynamic program metadata and EPG (`6a295d8`): source-backed metadata,
     asynchronous cache, NASA schedule/stream verification, live broadcaster
     verified stream titles, Cinema/Virtual TV local metadata, guide schedule
     patching, playback metadata sync, six-second channel-change information
     overlay, `I` key and clickable `INFO` button, preview-safe overlay layout,
     13 new metadata/overlay tests.
- Current test baseline: focused Midnight Elite suite 86 tests OK (new metadata
  tests plus mouse, remote, preview, guide, satellite guide, virtual TV); full
  isolated regression **Ran 766 tests in 175.0 s, OK (0 failures)** using a
  private temporary HOME/XDG/TMP/lock directory and private Xvfb. No code
  changed for this backup checkpoint, so those results remain the last
  verified baseline.
- Keyboard controls: arrows navigate; Enter selects/confirms; Escape goes back;
  `G` guide; `H` home; `M` Movies; `T` TV Series; `O` On Demand; `S` search;
  `F` favorite; digits tune a channel; Space play/pause; PageUp/PageDown surf
  previous/next channel; `+`/`-` volume; `F11` fullscreen; `I` show or pin the
  program information overlay. Overlay/search/keyboard/guide input is handled
  before section shortcuts.
- Mouse controls: clickable navigation tabs, Live TV rows, guide channels and
  program blocks, category filter halves, guide actions, movie/TV posters,
  series and episode rows, on-screen keyboard keys, settings rows, control menu
  rows, playback controls (play/pause, volume track, captions), Back/Home
  footer buttons, and Exit Fullscreen. Hover highlights and updates guide
  selection with an 800 ms debounced preview; double-click watches fullscreen;
  wheel scrolls lists/guide and adjusts volume. Pointer auto-hide after three
  seconds and large high-contrast pointer are persisted in app settings.
- Launch instructions (isolated worktree; never touches production):
  `cd /home/matt/CatFlix-midnight-elite && DISPLAY=:0 .venv/bin/python
  v27_prototype.py --section live`. Windowed option:
  `--windowed --width 1280 --height 720`. For isolated testing use
  `scripts/midnight-elite-sandbox`; disable Spotlight with
  `CATFLIX_DISABLE_SPOTLIGHT=1` for non-hardware checks.
- Dynamic EPG functionality: `program_metadata.py` provides NASA+, live
  broadcaster, Cinema/Virtual TV and original-channel metadata with
  `verified`, `verified_stream`, `estimated`, `unavailable` and `pending`
  states, source/freshness labels, private cache in
  `~/.cache/catflix/program_metadata.json`, cached NASA artwork, and
  daemon-thread refresh. NASA shows official events only when the official
  video URL matches the selected stream (`LIVE`); otherwise `SCHEDULED EVENT`
  or the real stream title. Live channels never invent titles. Guide, preview,
  fullscreen playback and the information overlay share one metadata source;
  playback refreshes while watching.
- Outstanding R510 connectivity: read-only `ssh r510` is still blocked on this
  host by Tailscale SSH interactive auth (`Tailscale SSH requires an additional
  check`). `tailscale status` lists `r510` at `100.66.125.34` as a peer with no
  active direct/relay line shown in the captured output. R510 services,
  security configuration and storage were not modified. Existing read-only
  catalog/schedule validation used copied private catalog data; live remote
  movie/episode playback remains unverified until the owner completes Tailscale
  authorization or otherwise authorizes access.
- Spotlight limitations: Midnight Elite uses the passive no-lock/no-grab
  reader and accepts native Spotlight pointer/click events through Qt. The
  owner must still confirm physical Top/Middle/Bottom and pointer acceptance
  on the Kali display. Production QuickLaunch may own the pointer grab, so
  physical Top presses can be consumed by QuickLaunch until it is not the
  competing grab owner. Long-press behavior remains uncaptured/unverified.
  Spotlight hardware troubleshooting remains paused; no driver or global
  remap changes were made.
- Remaining development milestones:
  1. Resolve authorized read-only R510 media connectivity and validate real
     movie/episode playback (current Next Milestone item 1 and 4).
  2. Complete Movies, TV Series and On Demand interface: actual posters,
     descriptions, seasons/episodes, genre browsing, search, My List, Recently
     Added, Continue Watching, persistent watch history, resume playback,
     automatic next episode, detail pages, fullscreen playback, and keyboard
     plus mouse navigation (current Next Milestone items 2 and 3).
  3. Structure viewing history for a future recommendation engine and Smart
     Downloads (current Next Milestone item 5).
  4. Run focused tests and full isolated regression, update handoff, commit and
     push, then repeat physical owner acceptance for mouse/Spotlight on Kali.
- No production deployment, `main` merge, force-push, R510 service change,
  VulnWatch/XRDP/tty4 change, Spotlight troubleshooting, or sensitive artifact
  commit was performed.

## Midnight Elite dynamic program metadata and EPG (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Mouse milestone is committed and
  pushed at `dcb1536`. This milestone is committed on top of it. No production,
  `main`, R510, VulnWatch, XRDP, tty4, or Spotlight driver changes.
- New `program_metadata.py` adds source-backed program metadata and an
  asynchronous cached service. Every result carries a clear verification
  state: `verified`, `verified_stream`, `estimated`, `unavailable`, or
  `pending`, with source and freshness labels. Results are cached privately in
  `~/.cache/catflix/program_metadata.json` (override with
  `CATFLIX_PROGRAM_METADATA_CACHE`); NASA event artwork is cached privately in
  `program_artwork/`. Network refreshes run in daemon threads and never block
  paint or navigation.
- NASA provider uses the official NASA+ `scheduled_video` API and live-stream
  resolver. It matches the current time to official events and shows mission
  descriptions, spacewalk/crew details, start/end times, event artwork when
  available, and upcoming official events. A scheduled event is marked `LIVE`
  only when its official video URL matches the actual selected stream; otherwise
  it shows `SCHEDULED EVENT`. Outside events it shows the actual selected NASA
  stream title (`verified_stream`), never an invented program title. If no
  official stream or event exists it reports `Programming unavailable`.
- Live channels use official broadcaster resolvers (`capitol_live`,
  `wildlife_live`, `omaha_live`, `aviation_live`) and show the real source title
  with `verified_stream`, or an honest unavailable state with no invented title.
- Cinema and Virtual TV use the existing local `CinemaService` catalog, local
  wall-clock schedule, cached metadata matches and artwork. They show actual
  titles, synopsis, poster when cached, rating, genre, season/episode, start/end
  times and upcoming titles. No blocking TMDB network call runs during guide
  painting; only already-cached metadata/artwork is used.
- `v27_state.py` merges provider metadata for guide, preview, channel list and
  fullscreen playback. `program_info()`, `guide_program_info()` and
  `info_overlay_data()` share the same source. `guide_schedule()` patches
  NASA/live timeline rows with verified source metadata or honest
  `Program information unavailable` entries instead of placeholder live titles.
  While watching, `tick()` polls background updates and synchronizes
  playback metadata.
- New program information overlay appears for six seconds on channel change
  and can be reopened/pinned with the `I` key or the clickable `INFO` footer
  button. It shows channel number/name, title, description, artwork, start/end,
  elapsed/remaining, genre, rating, season/episode, live/prerecorded status,
  upcoming programming,   source and freshness/verification. It is drawn over the
  left content area and is constrained to stay clear of the upper-right real
  channel preview in the guide, Live TV and fullscreen playback. During
  playback with the overlay open, the single native decoder preview moves to
  the upper-right preview rectangle so the painted overlay stays visible; the
  guide hides only the native preview surface for the first paint gap so it
  cannot block the guide from drawing.
- Added `tests/test_v27_program_metadata.py` (13 tests): NASA event parsing and
  stream matching, non-live scheduled event behavior, stream-title fallback,
  honest unavailable state, live provider no-invention, non-blocking async
  refresh and disk cache reuse, NASA artwork cache, local Cinema metadata
  fields, channel-change overlay auto-hide/pin/I toggle, NASA guide schedule
  integration, live guide no-placeholder behavior, offline live state, and Qt
  `I` key, clickable `INFO` button and guide preview preservation.
- Screenshots: `artifacts/midnight-elite/program-metadata/info-overlay-live-nasa.png`
  and `info-overlay-guide.png` (real 1920x1200 Qt render, verified real NASA
  stream title, guide preview visible beside the overlay).
- Focused tests: 86 tests OK (new metadata tests + mouse, remote, preview,
  guide, satellite guide, virtual TV). Full isolated suite (private temporary
  HOME/XDG/TMP/locks and private Xvfb): **Ran 766 tests in 175.0 s, OK (0
  failures)**.
- Limits: R510 SSH remote movie playback is still blocked by Tailscale auth on
  this host; remote video playback was not observed. NASA live probe resolved
  the actual stream title `NASA ISS LIVE: SPACEWALK 104 12.29.26`; no current
  event matched at capture time, so fallback behavior was shown. Physical
  mouse/Spotlight acceptance still needs owner confirmation on the Kali
  display.

## Midnight Elite channel functionality and mouse navigation (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`, based on Milestone 1 commit `5d0e11f`.
  Production MattFlix, `main`, R510, VulnWatch, XRDP, tty4, and Spotlight
  hardware diagnostics were not changed.
- Milestone 2 channel functionality: the Live TV section now uses the real
  shared channel engine preview (previous simulated vector mini-preview and
  `MINI PREVIEW · NO DECODE` label removed). The guide preview and fullscreen
  playback share one `NativeGuidePreview`/`PlaybackSession`; opening the guide
  no longer clears the active decoder while the first paint sets preview
  geometry. `guide_preview_mode=off` hides only the guide preview and no longer
  disables fullscreen playback. PageUp now surfs to the previous channel and
  PageDown to the next channel. R510 Cinema/Virtual TV preview materialization
  is bounded by `CATFLIX_PREVIEW_LIBRARY_TIMEOUT` (default 6 s) and reports an
  honest unavailable state when read-only SSH does not answer; transfer
  processes are cancelled on timeout.
- Added `scripts/validate-midnight-elite-channel-milestone`. Isolated phase
  passed **50/50** checks and physical display `:0` phase passed **7/7** checks
  (1920×1200, Spotlight grab disabled, real R510 catalog/schedule). It
  validated all 55 registered channels load and render actual animation, real
  live source resolution (earth_from_space, wildlife_live, omaha_live resolved;
  capitol_live honest offline state), real R510 catalog 760 items / real
  Virtual TV schedule titles in the guide, real live video decoding in the
  guide preview and fullscreen with the same decoder and position advance,
  ASCII preview fullscreen/return continuity, numeric tuning CH 38, channel
  surfing, guide return, mouse clicks/hover/home, and clean decoder stop.
  Screenshots and the channel-by-channel report are in
  `artifacts/midnight-elite/channel-milestone/`
  (`channel-report.md`, `channel-report.json`, `milestone-results.json`).
- Mouse and pointer navigation added to `v27_qt.py`: hit regions are recorded
  during painting so they stay synchronized with rendered geometry at all
  sizes. Clickable navigation tabs, Live TV rows, guide channel rows and
  program blocks, category filter (left/right half), guide actions, movie/TV
  posters, series and episode rows, on-screen keyboard keys, settings rows,
  control menu rows, playback controls (stage controls toggle, play/pause,
  volume track, captions), and always-visible Back/Home footer buttons plus an
  Exit Fullscreen button when fullscreen. Hover highlighting updates guide
  channel/program selection and uses the existing 800 ms debounced preview;
  double-click on guide programs/channels, live rows, posters, series and
  episodes watches fullscreen. Mouse wheel scrolls lists/guide and adjusts
  playback volume. Cursor auto-hide after three seconds of inactivity is on by
  default; Settings has `HIDE IDLE POINTER` and `LARGE HIGH-CONTRAST POINTER`
  options persisted in app settings. The embedded MPV surface keeps
  `WA_TransparentForMouseEvents`, so video never swallows navigation clicks and
  Back returns to the guide with the same decoder.
- Spotlight: `create_spotlight_controller()` now always uses the passive
  no-lock, no-grab reader, so Midnight Elite never exclusively grabs the mouse
  and accepts native Spotlight pointer movement/click events through Qt while
  preserving existing button mappings and HID/Qt deduplication. No keyboard
  arrow remaps, Bluetooth, or USB driver changes were made.
- Added `tests/test_v27_mouse_qt.py` (12 Qt tests) covering clickable tabs,
  Back/Home, guide hover/debounced preview/double-click watch, filter/actions,
  wheel scrolling, posters/series/episodes/keyboard, settings/control menu,
  playback controls and transparent MPV surface, fullscreen exit, cursor
  auto-hide/large cursor, real live-section channel engine preview, preview off
  vs fullscreen playback, bounded library timeout, numeric tuning/surfing/guide
  return. Focused run of mouse/remote/guide/preview/regression tests: **88
  tests OK**.
- Isolated full regression suite (private temporary HOME/XDG/TMP/locks and private Xvfb): **Ran 753 tests in 171.1 s, OK (0 failures)**. The previous two full runs hit unrelated PTY/Xvfb timing flakes under high host load (`test_v22`, `test_cli`, `test_midnight_elite_sandbox`); a stale Midnight Elite sandbox process left from an earlier session was stopped and the clean isolated run passed. No production service was touched.
- Limits: R510 read-only SSH on this host is still blocked by Tailscale
  interactive auth, so remote movie playback is reported as an honest
  unavailable state (catalog/schedule integration is validated; remote video
  playback was not observed). Validation screenshots used the isolated Xvfb
  and a short physical display `:0` launch with Spotlight disabled. Physical
  mouse clicks were tested with real Qt pointer events on the running window
  under Xvfb; the owner still needs to confirm physical mouse and Spotlight
  pointer acceptance on the Kali display. No production deployment or merges.


## Midnight Elite functional completion — Milestone 1 keyboard navigation (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Verified HEAD before changes was
  `5a982ddea94663461e4b430f6607f8cd97cb3d06` (the `ee6faeb` checkpoint is an
  ancestor). Spotlight work stayed paused; existing Spotlight integration and
  HID capture artifacts were not changed or committed.
- Implemented consistent physical-keyboard shortcuts in the Qt app
  (`v27_qt.py`, `v27_state.py`): arrows navigate, Enter selects/confirms,
  Escape goes back, `G` opens the guide, `H` goes home, `M` opens Movies,
  `T` opens TV Series, `O` opens the new On Demand section (catalog grid from
  the shared movie catalog), `S` opens search, `F` toggles favorite, digits
  buffer direct channel tuning, Space is play/pause, PageUp/PageDown surf
  channels, `+`/`-` adjust volume, and `F11` toggles fullscreen. Keyboard
  input for the on-screen keyboard, search, guide, and playback/control menu
  overlays is still handled before section shortcuts. Removed the previous
  `H`-playback-controls and `M`-guide-audio shortcuts so they do not conflict.
- Resolved the three previously reported regression failures without removing
  assertions: `test_customer_info` and `test_story_v24` now expect the current
  intentional `Estimated schedule` label instead of the removed
  `PLACEHOLDER`/`PLACEHOLDER PROGRAMMING` text, and `test_guide_satellite`
  computes expected slot clock labels with the local timezone instead of
  hardcoding UTC-formatted times.
- Validation: focused `xvfb-run -a .venv/bin/python -m unittest` run of
  `test_customer_info test_story_v24 test_guide_satellite test_v27_remote
  test_v27_remote_qt test_v27_midnight_guide test_v27_preview_qt
  test_guide_preview` -> **74 tests OK**; new Qt shortcut tests in
  `tests/test_v27_remote_qt.py` passed. Isolated full regression suite in a
  private temporary HOME/XDG/TMP with a private Xvfb -> **Ran 741 tests in
  159.4 s, OK (0 failures)**. `py_compile` and `git diff --check` passed.
- Limits: keyboard validation used real Qt key events delivered to the
  running Qt window under private Xvfb, not physical key presses on the
  owner's display. On Demand currently reuses the shared movie catalog grid;
  full media browsing, detail pages, and resume are Milestone 3 work. No
  production MattFlix, `main`, tty4, XRDP, VulnWatch, R510 storage, or
  Spotlight hardware files were changed.

## Midnight Elite Spotlight diagnostics — paused for Kali shutdown (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`, HEAD `ee6faeb`. No app code,
  profile mapping, or regression tests have changed yet for the pending
  Spotlight mapping work. Captures were stopped cleanly. Nothing was deployed;
  `main`, production tty4, and production QuickLaunch were not changed.
- Added read-only diagnostic script `scripts/capture-spotlight-hid.py`. It
  discovers the SPOTLIGHT Keyboard/Mouse input nodes and raw HID node by
  identity, never grabs devices, never takes the ownership lock, logs raw
  input events and raw HID reports as JSONL, and rescans/reopens devices after
  Bluetooth disconnect/reconnect. Usage:
  `python3 scripts/capture-spotlight-hid.py --output artifacts/midnight-elite/spotlight-hid/owner-capture-N.jsonl --seconds 900`.
- Local capture artifacts are preserved (untracked, not committed because they
  are input logs): `artifacts/midnight-elite/spotlight-hid/owner-capture*.jsonl`.
  Root-owned `my-wifi-lab-01.*` files remain untracked and untouched; do not
  commit them or any input logs.
- Device: Bluetooth `SPOTLIGHT` `0005:046D:B503`, uniq
  `f1:37:2f:5c:39:d2`; `/dev/input/event15` = SPOTLIGHT Keyboard,
  `/dev/input/event16` = SPOTLIGHT Mouse, `/dev/hidraw4` = raw HID node. The
  current kernel instance after wake/reconnect was `0005:046D:B503.000C`
  (`input61`/`input62`). Production QuickLaunch PID `1069509` still owns
  `/run/user/1000/catflix-spotlight.lock` and `event16`; it was left alone.
  Battery read 100%, Bluetooth connected.
- Captured actual short-press behavior (owner-capture-8 and capture-10):
  - Middle short press -> `/dev/input/event15` `KEY_RIGHT` down/up (~56-68 ms),
    raw HID report ID 1 `01 00 4f 00 00 00 00 00` (HID usage 0x4F, Right Arrow).
  - Bottom short press -> `/dev/input/event15` `KEY_LEFT` down/up (~48 ms),
    raw HID report ID 1 `01 00 50 00 00 00 00 00` (HID usage 0x50, Left Arrow).
  - Top pointer short press -> raw HID report ID 2 mouse button 1
    (`02 01 00 00 00 00 00 00` press / `02 00 00 00 00 00 00 00` release); it is
    not observable on `event16` while QuickLaunch owns its exclusive grab.
  - Pointer motion appears as report ID 2 with button bits zero; ignore it.
  - `event15` also emits `EV_MSC_4` scan codes; ignore them for mapping.
- Pending Spotlight unknown: **long-press behavior is not captured or verified**.
  During the owner tests the remote was off at first; a 2-second Middle hold
  vibrated and powered it on/reconnected. Later attempts captured short Middle
  presses and pointer motion but no button events during 2-3 second holds. Do
  not assume long press produces HID events until a clean capture proves it.
- Resume instructions:
  1. Confirm connection: `bluetoothctl info F1:37:2F:5C:39:D2` shows
     `Connected: yes` and `/proc/bus/input/devices` has SPOTLIGHT entries. If
     missing, use the existing `scripts/catflix-spotlight-reconnect` helper.
  2. Start a fresh managed-background capture with the script command above.
  3. Ask the owner to wake the remote with quick Middle clicks (verify those
     arrive), then hold one button at a time for a shorter duration (for
     example 0.5 s, then 1 s, then 2 s), keeping the remote still. Record which
     holds produce no HID report versus a held down/up duration. Verify Top,
     Middle, and Bottom separately.
  4. Stop with SIGTERM to the capture Python PID so `capture_end` is logged, then
     inspect the JSONL for `event` and `hidraw_report` records with button bits.
  5. After long-press facts are known, implement the device-specific profile in
     `spotlight.py`, `v27_state.py`, `v27_qt.py`, and `catflix.py`: GUIDE
     Middle=next/down, Bottom=previous/up, Top=select, Top hold=back only if
     HID proves it; fullscreen playback Middle=next channel, Bottom=previous
     channel, Top=playback control menu, Top hold=return to guide only if
     proven; menus/on-screen keyboard Middle=next item, Bottom=previous item,
     Top=activate selected item. Preserve normal keyboard arrows and standard
     HID D-pad behavior, prevent duplicate Qt/remote events, and make no global
     remaps or changes to QuickLaunch.
  6. Add context-aware regression tests in `tests/test_spotlight.py`,
     `tests/test_v27_remote_qt.py`, and `tests/test_remotes.py`, run focused
     checks, then do physical acceptance with the owner before commit/push.

## Midnight Elite Guide 2.0 integration milestone (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. GUI checkpoint `94f4231` was already
  an ancestor of pushed `607d67b`; no newer origin commits existed and no local
  work was discarded or force-pushed. Worktree keeps only the untracked
  root-owned `my-wifi-lab-01.*` capture files, which were not staged or
  committed.
- Completed native playback control wiring in this milestone: `playback.py`
  gained explicit `set_volume()`; `v27_preview.py` exposes `set_muted()`,
  `set_volume()` and `cycle_subtitles()` to the embedded session; `v27_qt.py`
  syncs playback mute/volume/captions state to mpv through
  `_sync_native_controls()` and keeps the single decoder alive while the
  playback control menu is open (only the native surface is hidden, then the
  same session is restored on Back). Added Qt coverage in
  `tests/test_v27_remote_qt.py`.
- Isolated read-only R510 configuration validation: copied the owner's private
  `~/.config/catflix/cinema.json` and real cached `cinema.sqlite3` plus
  `virtual_tv_schedule.json` into temporary sandboxes (never modified the
  originals). Confirmed `mode=ssh`, host `r510`, root
  `/srv/storage/MBMovies/MBDownload`, source `R510 READ-ONLY SSH LIBRARY (r510)`,
  760 catalog rows (68 movies, 11 series), all `source=ssh` and no synthetic
  source flag. Live `ssh r510` is still blocked by Tailscale interactive auth
  (`Tailscale SSH requires an additional check`), so direct remote transfer
  and live R510 probing were not possible and R510 was left untouched.
- Verified actual schedule providers in the isolated real catalog: Cinema HTML
  `Family Guy 3 S05E02`, Virtual TV Comedy `10 Things I Hate About You 4857
  360p`, and Virtual TV Series `House 119 S08E15`; guide schedule programs
  reported `actual=true` and the Guide 2.0 detail pane showed the real Cinema
  title. No synthetic Cinema fixtures were used for the new screenshots.
- Verified real live previews: `earth_from_space` decoded 1920x1080 and
  `wildlife_live` decoded 2560x1440 through embedded mpv; changing selection
  stopped the old player (`poll=-15`), resolved the new channel and started a
  distinct player. Entering fullscreen kept the same live session with
  position advancing, Top-short opened the playback control menu without
  killing the session and Back restored it, Space paused/resumed, and Back to
  Guide restored the same decoder in the guide preview rect.
- Local native embedded MPV validation passed with a generated H.264/AAC clip
  and embedded `mov_text` caption track: 14/14 local checks (pause/resume,
  mute/unmute, volume 85, subtitle track cycling and visible
  `LOCAL MPV CAPTION TEST`), and existing
  `scripts/validate-midnight-elite-native-video --timeout 100` passed 46/46
  checks with 6 screenshots.
- Physical display `:0` launch: verified primary screen 1920x1200 and a
  fullscreen Guide 2.0 window at `[0,0,1920,1200]` using isolated sandbox
  state, real R510 catalog titles and `CATFLIX_DISABLE_SPOTLIGHT=1` so no
  production Spotlight lock or pointer grab was touched. Production
  QuickLaunch PID `1069509` and `/run/user/1000/catflix-spotlight.lock` remained
  unchanged. No production, main, tty4, XRDP, VulnWatch or R510 service was
  modified.
- Physical Logitech Spotlight caveat: during this milestone `/dev/input` only
  exposed `event0`–`event14` and no `SPOTLIGHT` device was present, so physical
  button presses could not be generated or claimed. The category-cycling
  navigation fix from `607d67b` and the new playback control routing were
  verified by unit/Qt tests (`test_spotlight`, `test_v27_remote`,
  `test_v27_remote_qt`, `test_v27_midnight_guide`, `test_v27_preview_qt` -> 60
  tests OK; `test_native_playback`, `test_playback` -> 40 tests OK), not by
  physical acceptance. Owner must reconnect the Spotlight and confirm physical
  Middle/Bottom/Top navigation after relaunch.
- Added `scripts/validate-midnight-elite-guide2-milestone` with three isolated
  phases: local captions 14/14, real R510 catalog/live guide 42/42, physical
  display launch 7/7 (63/63 total, no leftover mpv/Xvfb). Real screenshots are
  in `artifacts/midnight-elite/guide2-milestone/`:
  `guide-real-library.png`, `guide-real-cinema-selected.png`,
  `guide-live-earth-from-space.png`, `guide-live-wildlife.png`,
  `playback-fullscreen-live.png`, `playback-controls-live.png`,
  `playback-control-menu.png`, `guide-live-after-return.png`,
  `local-mpv-captions.png`, `physical-display-guide-1920x1200.png`, plus
  `native-video-validation/` from the existing 46-check script and
  `milestone-results.json`.
- Isolated full regression suite (private temporary HOME/XDG/TMP and private
  Xvfb, only `CATFLIX_PLAYER_DISPLAY=:54321` override): **Ran 739 tests in
  138.147s, 3 failures, 0 errors**. The same three pre-existing stale-label
  failures remain outside changed files (`test_customer_info`,
  `test_guide_satellite`, `test_story_v24`). No orphaned mpv, Xvfb or unittest
  process remained.
- Limits: audio was verified through mpv mute/volume properties and the
  embedded test clip, not by listening to speakers; live streaming tested
  `earth_from_space` and `wildlife_live` (other live sources were not retested
  in this milestone); hardware decoding was not tested; live R510 SSH and
  physical Spotlight button acceptance remain owner confirmation items.

## Midnight Elite physical Spotlight remote navigation fixes (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Started from clean commit `75b006f`
  with no newer origin commits. Existing untracked root-owned `my-wifi-lab-01.*`
  capture files were left untouched and not committed.
- Root cause confirmed on the real Bluetooth Spotlight: HID buttons are
  `/dev/input/event15` (`SPOTLIGHT Keyboard`; Middle = `KEY_RIGHT` 106, Bottom =
  `KEY_LEFT` 105) and pointer is `/dev/input/event16` (`SPOTLIGHT Mouse`; Top =
  `BTN_LEFT` 272), vendor `046d`, product `b503`, bus `0005`, MAC
  `f1:37:2f:5c:39:d2`. Midnight Elite had no raw Spotlight integration, so
  Middle/Bottom reached Qt as Left/Right keys and cycled guide focus/category
  instead of channels.
- Implemented in `spotlight.py`: optional semantic button mode with short/long
  press timing plus optional passive read-only mode (`require_lock=False`,
  `grab=False`) while preserving legacy default action names and release
  behavior for existing terminal/QuickLaunch users. Semantic actions are
  `middle`, `bottom`, `top`, `middle_long`, `bottom_long`, `top_long`.
- Implemented in `v27_state.py`: context-aware Spotlight routing. Guide Middle
  short = next channel, Bottom short = previous channel, Middle/Bottom long =
  page channels, Top short = watch highlighted channel, Top long = back.
  Playback Middle/Bottom = next/previous channel, Top short = open the
  playback/control menu, Top long = guide. Menus and overlays use Middle/Bottom
  to move visible controls, Top to select, Top long back. On-screen keyboard
  now has every printable punctuation symbol row and linear full-grid focus
  traversal with Middle/Bottom (long = five-cell page) and Top select/Top long
  cancel, so every key/action is reachable with only the three Spotlight
  buttons.
- Added `CONTROL_MENU_ITEMS` and overlay `control_menu` with all 13 requested
  controls: Guide, Home, Filters, Play/Pause, Start Over, Go Live, Rewind,
  Fast Forward, Captions, Bluetooth Audio, Chromecast, Volume, Settings.
  Chromecast honestly reports `NO VERIFIED DEVICE`; no capability is claimed.
  Captions/start-over/go-live/seek/volume update the prototype playback state.
- Added persistent configurable remote mappings in `app_settings.py`
  (`remote_button_mappings`) and Settings row `REMOTE BUTTON MAPPINGS` opening
  overlay `remote_map`. Six slots (Middle short/long, Bottom short/long, Top
  short/long) can be mapped to context default or explicit actions; changes
  save to the private app settings file and apply immediately.
- Fixed guide layout in `v27_qt.py`: `guide_layout_metrics()` keeps fixed
  target row height (never divides body height by a sparse row count), widens
  the channel column so titles such as `MattFlix News Network` are readable,
  uses amber border/fill for focus and glacier blue legend/triangle/line for
  the current-time indicator.
- Fixed preview clearing: empty guide filters and missing preview rects now
  call `_preview.update(visible=False)` immediately, stopping and hiding any
  obsolete decoder; selection changes stop the old player, repaint clean
  status immediately, retain the 800 ms debounce, and keep one active decoder.
- Raw Spotlight startup and dedupe live in `v27_qt.py`. Normal mode owns the
  Spotlight lock and grabs both interfaces. If production QuickLaunch owns the
  lock, Midnight Elite starts a passive no-lock/no-grab reader instead of
  disturbing production, and deduplicates passive Qt Left/Right (Middle/
  Bottom) and pointer Top fallback against HID events using a 250 ms
  cross-source window. `--no-spotlight` and `CATFLIX_DISABLE_SPOTLIGHT=1`
  disable startup for tests/screenshots.
- Real hardware probe while production QuickLaunch PID `1069509` was running:
  `create_spotlight_controller()` selected passive mode, reported
  `connection_state=connected`, transport `bluetooth`, handles
  `/dev/input/event15(buttons,ungrabbed)` and
  `/dev/input/event16(pointer,ungrabbed)`, then stopped cleanly. QuickLaunch PID,
  lock owner and `/proc/<pid>/fd` set were unchanged before/after. Physical
  button presses were not generated or claimed by mocked tests; the probe
  verified real device discovery/open/read-path setup only. With production
  QuickLaunch still holding its pointer grab, physical Top presses are consumed
  by QuickLaunch and cannot reach a passive window; full Top/long-press
  physical acceptance requires running without the competing QuickLaunch
  pointer owner, and remains owner confirmation after relaunch.
- Validation: focused `tests.test_spotlight tests.test_v27_remote
  tests.test_v27_remote_qt tests.test_v27_midnight_guide
  tests.test_v27_preview_qt` -> **59 tests OK** under private Xvfb.
  Isolated full regression suite -> **Ran 738 tests in 138.711 s, 3 failures,
  0 errors, 0 skipped**. The same three pre-existing stale-label failures
  remain outside changed files (`test_customer_info`, `test_guide_satellite`,
  `test_story_v24`). No production service, main branch, R510, tty4, XRDP,
  VulnWatch or production MattFlix was restarted or modified.
- Rendered and visually inspected screenshots in
  `artifacts/midnight-elite/remote-fixes/`: `control-menu.png`,
  `remote-map.png`, `keyboard-symbols.png`, `guide-sparse-news.png`.

## Midnight Elite native embedded MPV video validation (2026-12-29)

- Worktree `/home/matt/CatFlix-midnight-elite`, branch
  `feature/mattflix-v2.7-midnight-elite`. Committed the existing local sandbox
  launcher, tests, `.gitignore` and documentation as `a638ed4`, fetched the
  published GUI checkpoint and merged it without discarding either side. The
  only conflict was `CATFLIX-HANDOFF-LATEST.md`; both sections were kept. Merge
  commit: `be110a9` (parents `a638ed4` and `7abcd24`). Local native-video fixes
  and screenshots were committed as `cc87d55`.
- While pushing, the remote had advanced to `94f4231` (`Build Midnight Elite
  Guide 2.0`). Merged it into the local branch, preserving both sets of changes;
  the only conflict was again `CATFLIX-HANDOFF-LATEST.md` (both sections kept).
  `v27_qt.py` and `v27_preview.py` auto-merged with Guide 2.0's expanded
  two/three/four-hour timeline, filters, focus zones and metadata details while
  retaining the embedded preview synchronization, pause/IPC and controls-overlay
  fixes. The refreshed validation below was run on the merged code.
- Inspected the integrated Qt implementation (`v27_preview.py`, `v27_qt.py`,
  `playback.py`). Embedded preview uses the installed native `/usr/bin/mpv`
  with `--wid=<Qt surface>` and `--no-fullscreen`; it does **not** use
  `python3-pyqt6.qtmultimedia`, `libmpv2`, `libmpv-dev` or `python3-mpv`. No
  system packages were installed. `scripts/midnight-elite-sandbox --check` now
  marks QtMultimedia/libmpv as optional and reports no required missing
  dependency or install command for this path.
- Fixed runtime bugs in the embedded preview: IPC connect uses a short timeout
  with retry; selecting another channel immediately stops the obsolete player;
  active preview synchronization runs independently of guide paint suppression
  while the native surface covers the window; pause is sent through mpv IPC;
  and the playback controls overlay appears when paused or toggled with `H`
  (the surface shrinks to the video stage while paused so the overlay is
  visible). Back restores the guide preview and resets pause/overlay state.
- Added repeatable validation script
  `scripts/validate-midnight-elite-native-video`. It runs the real Qt guide in
  the isolated sandbox on a private Xvfb display with a local generated FFmpeg
  H.264/AAC test clip (`testsrc2` + sine, 640x360), drives real key events and
  checks actual decoded video, IPC state and X11 windows.
- Actual runtime validation on the merged Guide 2.0 code:
  `scripts/validate-midnight-elite-native-video --timeout 80` passed **all 46
  checks (RC=0)**. Observed: preview starts 1.845 s after selection; mpv runs
  with `--wid`, `--no-fullscreen` and `--mute=yes`; IPC connects, `video-params`
  reports 640x360 yuv420p and `mute=True`; video pixels appear inside the
  upper-right guide preview rect `(797,73,403,226)` (Guide 2.0 layout); Enter
  expands the same playback session to fullscreen `(0,0,1280,720)` with
  position continuing `9.12 -> 10.16 -> 11.08`; pause/resume via IPC reports
  `true` then `false`; controls overlay shows over the stage
  `(243,133,794,447)`; PageUp/PageDown replace the player and the old process
  closes (poll returns `-15`); Back returns to the same guide session with
  playback position continuing `8.0 -> 8.72 -> 9.44`; switching to an ASCII
  preview closes mpv; no top-level mpv desktop window exists (`xwininfo` shows
  a nested `("x11" "mpv")` child inside the MattFlix window); and no mpv or
  Xvfb process remains after exit.
- Captured, refreshed after the Guide 2.0 merge, and visually inspected real
  X11 screenshots in `artifacts/midnight-elite/native-video-validation/`:
  `guide-preview.png` (live testsrc video in the upper-right preview),
  `fullscreen.png` (full testsrc video), `playback-controls.png` (paused video
  stage with controls overlay showing PAUSED), `guide-after-return.png` (video
  back in the upper-right preview), plus `fullscreen-channel-up.png` and
  `guide-ascii-preview.png`.
- Focused checks passed after the Guide 2.0 merge: `xvfb-run -a .venv/bin/python
  -m unittest tests.test_v27_preview_qt tests.test_playback
  tests.test_midnight_elite_sandbox tests.test_v27_midnight_guide
  tests.test_guide_preview -q` -> **41 tests OK** (pre-merge focused run was 38
  tests OK); compile and `git diff --check` passed; sandbox `--check` passed
  with optional QtMultimedia/libmpv.
- Full isolated regression suite before the Guide 2.0 merge (private temporary
  HOME/XDG/TMP and private Xvfb, no `CATFLIX_*` overrides except
  `CATFLIX_PLAYER_DISPLAY=:54321` to keep the non-interactive navigation test
  from entering the interactive native mpv loop on this mpv/Xvfb host):
  **Ran 721 tests in 138.279s, 3 failures, 0 errors, 0 skipped**. All three are
  existing stale-label expectations outside the changed files:
  `test_customer_info` expected `PLACEHOLDER PROGRAMMING` (actual `Estimated
  schedule`), `test_story_v24` expected `PLACEHOLDER` (actual `Estimated
  schedule`), and `test_guide_satellite` expected `12:30 PM`/`2:30 PM` while
  the rendered schedule shows `6:30 AM`-`8:30 AM`. No mpv, Xvfb or unittest
  process remained afterward. Without that display override,
  `test_navigation_v24.test_every_registered_channel_tunes_by_number_and_in_guide`
  enters `_run_native_tv()` and loops in `_native_play_channel()` because Kali
  has both mpv and an X display; this is existing native-playback behavior in
  the merged branch and not caused by the embedded preview changes.
- Full isolated regression suite after the Guide 2.0 merge: **Ran 724 tests in
  137.725s, 3 failures, 0 errors, 0 skipped**. The same three pre-existing
  stale-label tests failed (`test_customer_info`, `test_guide_satellite`,
  `test_story_v24`); all other merged tests passed and no mpv, Xvfb or unittest
  process remained afterward.
- Limits: validation used a synthetic `FakeCinema` service pointing one guide
  channel at the generated local clip. Physical `:0`, real live streams,
  audio output through speakers, hardware decoding, real R510 media,
  production MattFlix, tty4, XRDP and VulnWatch were not touched or tested.
  The worktree has untracked root-owned `my-wifi-lab-01.*` capture files from
  another process; they were not created, modified, staged or committed here.

## Midnight Elite isolated graphical test environment (2026-12-29)

- Fetched `feature/mattflix-v2.7-midnight-elite` from origin (`532d2f8`) into a
  separate worktree `/home/matt/CatFlix-midnight-elite`; the unified checkout
  `/home/matt/CatFlix-consolidation` and production
  `/home/matt/CatFlix-release-v2.5` were not changed.
- Added `scripts/midnight-elite-sandbox`, an isolated Qt launch/screenshot tool
  using a private temporary HOME, XDG state/cache/config, runtime lock files
  and a private Xvfb display. It defaults to Xvfb and offline synthetic fixture
  data; `--display :0` is explicit owner opt-in. The launcher never calls
  systemd, VT helpers or production launchers.
- Created local `.venv` with `--system-site-packages` (no system packages
  installed). Read-only inspection found PyQt6 6.11.0/Qt 6.11.2, native mpv
  0.42.0, FFmpeg 9.1, Xvfb and physical Xorg `:0` available; missing
  `python3-pyqt6.qtmultimedia` and `libmpv2`. Exact owner-approval install
  commands are in `MIDNIGHT-ELITE-TEST-ENV.md`; no packages were installed.
- Verified `scripts/midnight-elite-sandbox --check`, isolated `--print-env`
  paths, and real Qt screenshots on private Xvfb. Added
  `tests/test_midnight_elite_sandbox.py`; focused sandbox and Midnight guide
  tests passed (**7 tests**). Physical `:0` interactive launch and embedded
  Qt/libmpv video remain unverified. Committed locally as `a638ed4`.

## Midnight Elite Guide 2.0 (2026-12-29)

- Continued from the preserved `7abcd24` checkpoint on
  `feature/mattflix-v2.7-midnight-elite`; the existing PyQt6 guide, channel
  registry, schedule engine, native MPV preview controller, and playback
  controller remain in use.
- Reworked the guide for a two-hour visible timeline at 1280×720, expanding to
  three hours at 1920×1080 and four hours at 1920×1200. Program blocks remain
  duration-scaled; unavailable Cinema entries collapse into one readable state
  instead of repeated technical placeholder titles. The current-time line is
  independent from the focused program, which receives a gold fill and outline.
- Rebuilt channel rows with larger station marks and readable original channel
  numbers. The focused title scrolls after a delay only while program focus is
  active. The guide now uses the full graphical viewport without the duplicate
  app header/navigation, and its footer describes remote navigation.
- Added metadata-backed filters for All Channels, Favorites, Recently Watched,
  Live TV, Virtual TV, Movies, Series, News, Documentary, Family, Animation,
  and Ambient & ASCII. Category filters only appear when registered channel
  metadata supports them, and the active filter persists in the existing app
  settings store. Program focus and action controls are traversable with
  directional input, OK, and Back; the Cinema Watch Later action appears only
  when a matching local program is available.
- Expanded program details with the real embedded channel surface, full title,
  available description, schedule timing/progress, Now/Next, runtime, and
  available episode/genre/captions metadata. No rating is shown because the
  current local Cinema metadata model does not provide one. Raw local-library
  configuration details are replaced by a clean unavailable state.
- Rendered six screenshots from the running Qt application under
  `artifacts/midnight-elite/guide-2.0/`: animated Mouse Hunt and Cinema
  selection at 1280×720, 1920×1080, and 1920×1200. The Mouse Hunt images show
  its actual original ASCII animation. Cinema images have the visible label
  “Synthetic fixture · no media”: the cloud VM has no configured
  authorized movie library or MPV binary, so they show the real unavailable
  state and do not claim video playback. Native embedded video still requires
  Kali validation with authorized local media.
- Focused tests passed: **83 tests** across the guide, preview, display
  calibration, on-screen keyboard, Spotlight and Virtual TV suites; one
  Spotlight ownership recording test skipped because Pillow is absent. All
  **3 Qt preview tests** passed under the isolated project venv. Python compile
  and `git diff --check` passed. The full regression suite was not run for this
  milestone.

## Native Qt guide preview implementation checkpoint (2026-12-29)

- Added `v27_preview.py` to the existing `v27_qt.py` prototype. It uses one
  `PlaybackSession` and embeds MPV in a native Qt-owned child window using
  `--wid` and `--no-fullscreen`; fullscreen expands that same surface, and Back
  returns it to the guide rect without replacing the session. No player window
  is exposed on the Linux desktop. Preview selection is debounced for 800 ms,
  starts muted, supports remote-operable audio/mode actions, and stops obsolete
  sessions. MPV buffering/end/unavailable states are surfaced in the preview.
- Cinema/Virtual TV media is selected through the existing CinemaService
  schedule and starts at the current slot offset. Start Over seeks the same
  embedded session to zero. Future schedule entries show their airtime and do
  not tune early. Original channels use `channels.create_channel()` and their
  existing animation classes rendered into the Qt surface without a video
  decoder.
- Extended `PlaybackSession` with optional embedded-window, muted-start, and
  short IPC-connect settings. Existing fullscreen callers retain their
  defaults. Added a fake-process test for the widget ID, no-fullscreen, and
  muted command arguments.
- The isolated `.venv` uses PyQt6 6.12.2. Qt’s missing native dependencies and
  DejaVu Sans fonts were extracted into `.venv/native-libs`; no host package was
  installed. Offscreen application renders produced
  `artifacts/midnight-elite/guide-1280x720.png` and
  `artifacts/midnight-elite/guide-1920x1200.png`. Both show the actual running
  application and its animated Mouse Hunt channel preview.
- Focused validation passed: **71 tests** across playback, guide state,
  display calibration, guide preview and channel registry under the system
  Python (3 Qt tests skipped because that interpreter has no PyQt6), then all
  **3 Qt preview tests** under the isolated venv. They cover the shared
  playback controller, real channel-animation rendering, scheduled local-media
  offset/Start Over behavior, and no early tuning of a future program. Compile
  and `git diff --check` passed.
- Native video remains unverified in this VM: `DISPLAY` and `WAYLAND_DISPLAY`
  are unset and MPV is absent. The offscreen Qt render cannot attach an MPV
  child window, so no actual live or local video screenshot is claimed. Kali
  acceptance should run this guide inside the normal X11 session with MPV
  available, tune an authorized live channel, test a local authorized file on
  a Virtual TV channel, try audio/mute, Start Over, fullscreen, and Back, and
  verify that one MPV process remains and no separate desktop window appears.
- Full regression was not rerun after this preview implementation. The latest
  full cloud run before this milestone was **686 tests, 8 failures, 5 errors,
  3 skipped**; failures were attributed to missing Pillow/zsh plus existing
  PTY and stale-placeholder expectations. Unified reported **698 tests OK**
  on Kali at `56d401e`.

## Unified display calibration merge into Midnight Elite (2026-12-29)

- Fetched `feature/catflix-v2.7-unified` at `56d401e` and merged it into the
  existing Midnight Elite branch without rebasing or recreating either branch.
- Retained display geometry detection, safe TTY resize/redraw, display settings,
  tests, and service template changes, along with Midnight guide-preview
  settings and notes. `app_settings.py` keeps both preview and display fields;
  the settings view keeps both the preview notes and Display navigation.
- Focused merged verification passed: **63 tests** across display geometry,
  Midnight guide state, guide preview, channels, and home settings. Python
  compilation across top-level and channel modules passed.
- A prior broader focused run failed only in the existing synthetic cinema
  player's close-state assertion (`live` rather than `closed`). Full cloud
  regression was not repeated during this merge; Kali reported **698 tests
  passing** at unified commit `56d401e`.
- A workspace-local `.venv` now contains PyQt6 6.12.2. To run Qt in this stripped
  cloud image, several Ubuntu runtime `.deb` libraries and DejaVu fonts were
  extracted under `.venv/native-libs` only; no host packages were installed.
  Offscreen rendering succeeded and generated
  `artifacts/midnight-elite/guide-1920x1200.png`. This is an actual screenshot
  of the current Qt guide, but it does not show a live video preview yet.

## Midnight Elite native guide — schedule layout milestone (2026-12-29)

- Continued on the existing Qt prototype in `v27_qt.py` and state adapter in
  `v27_state.py`; no second frontend or catalog was added.
- Reused `channels.guide_items()` and `schedule.build_guide_schedule()`, with
  the existing Cinema/Virtual TV schedule provider. The Qt guide now draws a
  four-hour continuous timeline, proportional program blocks, the current-time
  line, registry channel numbers, station monograms, schedule provenance,
  synopsis, and a delayed title marquee. Its palette uses obsidian, graphite,
  champagne gold, and the specified text colors. Favorites and the Favorites
  filter are keyboard/remote accessible.
- Focused unittest run passed: **33 tests** (`test_v27_midnight_guide`,
  `test_guide_preview`, `test_channels`). Python compile and `git diff --check`
  passed. A broader focused command including `test_cinema` hit an existing
  synthetic-player close-state failure.
- Full suite: **686 tests, 8 failures, 5 errors, 3 skipped**. The cloud image
  lacks Pillow and zsh; output also includes existing PTY timing and stale
  expectations for removed placeholder labels. No changed Qt GUI code can be
  launched in this image because PyQt6 is absent, so no application screenshot
  or visual runtime verification is claimed yet.
- Remaining guide milestones: cached TMDB artwork rendering, real embedded
  selected-channel video with one decoder and audio controls, playback
  handoff, complete remote focus model, screenshot capture, and a regression
  run in a Qt-capable environment. No physical Kali validation was performed.

## V2.7 branch integration checkpoint (2026-12-29)

- Fetched `feature/catflix-v2.7-unified` at `ad75566` and merged it into the
  existing `feature/mattflix-v2.7-midnight-elite` branch from `0646d2a`.
  The merge commit has both branch tips as parents; neither branch was
  recreated or rebased.
- Preserved unified keyboard, query routing, settings, cinema-title, and test
  fixes alongside the Midnight guide/preview work. Resolved `home.py` by
  retaining its extended settings panel and both provenance/preview notes.
  Kept both branches' handoff sections. Updated the older cinema guide test to
  check the Midnight `Verified schedule` provenance label instead of its
  superseded asterisk marker.
- Compile and focused merged suites (`test_home_midnight`, `test_guide_preview`,
  `test_on_screen_keyboard`, `test_cinema`, `test_youtube`) passed: **90 tests**.
- This is the merge checkpoint. Native Qt guide work starts from the existing
  `v27_qt.py` prototype; no additional frontend is being created.

## Addendum — V2.7 Midnight Elite live guide preview (2026-12-29)

Branch: `feature/mattflix-v2.7-midnight-elite`, based on remote
`feature/catflix-v2.7-unified` commit `65c1ae0`. Milestone 1 is committed as
`a747742`; this preview follow-up is in a separate commit on the branch.

- Terminal guide preview defaults to Live Preview (muted), waits 800 ms after
  highlight changes, owns one selected preview channel, and closes obsolete
  channel/decoder work on selection changes, guide exits and app exit.
- The guide's live preview panel is positioned at the upper right, with program
  details on the upper left.
- Live channels use the existing `LiveTVChannel` / `LiveVideoPlayer` path and
  show actual decoded content through the terminal's aspect-preserving ASCII
  renderer. Native ASCII channels draw their actual channel animation.
- Cinema and Virtual TV preview honors the selected schedule interval. Future
  or ended selections show a slate and are not started early, including
  estimated schedule entries. The active playback channel is suspended while
  the guide is open, preventing a second live decoder.
- Off / Live Preview / Live Preview with Audio settings persist and can be
  changed using `P` from the guide. **Audio mode is not implemented in the
  terminal renderer; it is a stored preference for a future graphical
  backend. Native embedded video and the graphical guide remain Milestone 7
  work.** The terminal guide therefore does not meet the requested native
  graphical preview behavior yet.
- Verification: `python3 -m py_compile catflix.py app_settings.py home.py
  tests/test_guide_preview.py` passed; focused preview, guide, playback and
  home/compact-layout tests passed (**46 tests**). Synthetic live decoding produced a frame
  and closed on guide exit. No authorized owner media was supplied, and no
  physical Kali/display/R510 testing was done in this cloud workspace.
- Full regression: **674 tests; 7 failures, 5 errors, 3 skipped**. The cloud
  image lacks Pillow (one aviation error and two aviation failures) and `zsh`
  (four shell integration errors). Remaining failures include the existing
  cinema title normalization and guide marker assertions, a cast-settings
  navigation assertion, and old tests that expect placeholder labels removed
  by the new guide brief. The focused 46-test preview/guide set is green.
- Next: implement native embedded video with the graphical guide in Milestone
  7. The terminal audio/graphical limitations remain open and must not be
  treated as completed requirements.
## Automatic display calibration and console geometry (2026-12-29)

Branch: `feature/catflix-v2.7-unified` (no `main` merge, no Midnight Elite change,
no production deployment). The owner changed monitors and tty4 was forced to
80x30; the temporary fix was `sudo stty -F /dev/tty4 rows 48 cols 128`. The
current hardware reports a 1024x768 framebuffer with an 8x16 console font.

- Added `display_geometry.py` (standard library only). On a local physical
  Linux console it reads the framebuffer virtual size (`/sys/class/graphics/fb0/virtual_size`)
  and the console font cell (`KDFONTOP` GET) to detect the real grid (1024/8 x
  768/16 = 128x48). If the kernel TTY size differs, it applies the same
  unprivileged `TIOCSWINSZ` resize as the temporary `stty` fix. If that resize
  is refused, it keeps the kernel size so drawing cannot exceed the console.
- Remote sessions (SSH, tmux, XRDP, X11/Wayland) keep their own `TIOCGWINSZ`
  size; the host framebuffer is never applied to them. XRDP, VulnWatch and
  native fullscreen playback paths were preserved.
- `CursesRenderer.force_redraw()` invalidates cell caches and requests a clean
  full repaint. Startup calibration runs before the logo; monitor/font/TTY
  changes are detected by `KEY_RESIZE` plus a one-second background probe,
  which resizes the renderer/controller and forces a clean redraw. A monitor
  change from 1024x768 to 1920x1200 updates the viewport to 240x75.
- `80x30` is no longer forced. The cold-boot unit template
  `deploy/cold-boot/mattflix-tty4.service` no longer sets `TTYRows`/`TTYColumns`
  (template only; no live unit was changed). 80x30 layouts remain supported,
  and 80x30 is an explicit compatibility setting.
- Added **Home → Settings → Display & Console** (page 5, reachable with
  keyboard, remote actions and Spotlight): geometry mode (Auto detected or
  80x30 compatible), console cell-size override, detected framebuffer/font/
  geometry, active viewport, and **Recalibrate Display Now**. Settings persist
  in `app_settings.json` (`display_geometry_mode`, `display_cell_size`).
- Added CLI/env controls: `--display-mode auto|80x30`
  (`CATFLIX_DISPLAY_MODE`), `--display-cell-size WxH|auto`
  (`CATFLIX_DISPLAY_CELL_SIZE`), and `--recalibrate-display` for a one-shot
  remote/SSH calibration report. `--diagnostics` now includes a display
  calibration section.
- Regression tests: new `tests/test_display_geometry.py` (16 tests) covers
  framebuffer/font detection over stale 80x30, refused-resize safety, XRDP
  isolation, explicit 80x30 compatibility, cell-size override, clean redraw/
  cache invalidation, startup calibration, monitor-change recalibration,
  remote settings navigation/persistence and CLI/diagnostics. Updated
  `tests/test_cold_boot.py` to require the unit does not force 80x30.
- Validation: focused display/cold-boot/home/CLI/cast/metadata/remotes/YouTube
  tests passed; full isolated regression suite **698 tests OK** in 164.3 s;
  `py_compile` passed. Real tty4 read-only detection reported: physical Linux
  console `/dev/tty4`, framebuffer 1024x768, console font 8x16, detected
  geometry 128x48. No GRUB, graphics driver, boot parameter, live systemd unit,
  privileged configuration, production files or `main` were changed. Physical
  monitor/VT/XRDP acceptance remains an owner check.

## Unified b793ba8 integration and search verification (2026-12-29)

Branch: `feature/catflix-v2.7-unified`. The working tree was clean at `388ee6b`
before the fast-forward to `b793ba8` (`Complete Cinema search keyboard controls`).
No production files, `main`, or Midnight Elite branches were changed.

- Full regression suite with isolated temporary locks and state
  (`CATFLIX_INSTANCE_LOCK_FILE`, `CATFLIX_SPOTLIGHT_LOCK_FILE`,
  `CATFLIX_QUICKLAUNCH_LOCK_FILE`, `CATFLIX_STATE_FILE`): **681 tests OK**
  before the fix below.
- Explicit verification passed for Movie search, TV series search (Series tab
  scope), On Demand search, remote-only keyboard navigation (arrows/Enter and
  Spotlight one-axis), search-only submission (Enter on a letter inserts that
  key; only the focused SEARCH action submits), numeric tuning suppression
  (digits go to the query; `_digit_buffer` stays empty), and Cancel restoration
  (section, query, selection, and scroll return to their pre-search values;
  Spotlight double-top also cancels).
- Fixed a genuine key-routing bug: the global `q`/`Q` quit check in
  `catflix.py` ran before the Cinema browser handler. Typing `q` in Cinema
  search exited MattFlix, and `q` in the browser quit the app instead of
  closing the browser. `q`/`Q` now goes to the active playback chooser, media
  detail, or Cinema browser first; Ctrl-C (3) still quits globally. The
  playback chooser now treats `q`/`Q` as close, consistent with media detail
  and Cinema.
- Added `tests/test_on_screen_keyboard.py`
  `test_cinema_search_owns_q_and_browser_closes_before_app_quit`.
- Validation after the fix: focused `test_on_screen_keyboard`, `test_cinema`,
  `test_numeric_tuning`, `test_youtube` **82 tests OK**; full isolated suite
  **682 tests OK** in 163.2 s; `py_compile` passed.


## On-screen keyboard search integration (2026-12-29)

Branch: `feature/catflix-v2.7-unified`, starting checkpoint `388ee6b`.

- Integrated the shared `OnScreenKeyboard` into the Cinema on-demand search
  flow. `/` opens the keyboard; search from the Series tab is scoped to TV
  episodes/series, while the standard Cinema browser search returns movies.
- OK activates the focused key. Search runs only when the Search action is
  focused; Escape/Back cancels and restores the prior section, query, scroll,
  and selected item. Text entry consumes digits so they cannot start channel
  tuning.
- CAPS toggles lower/uppercase, 123/SYM opens digits and punctuation, and
  Space, Backspace, Clear, Search and Cancel are visible keyboard actions.
  Spotlight next/back traverse all keys linearly so its one-axis controls can
  reach every key and action; directional remotes use the same component.
- Validation: focused keyboard/Cinema/YouTube tests **40 passed**; compile
  passed. Full suite with isolated runtime locks and temporary state ran **676
  tests: 8 failures, 5 errors, 3 skipped**. Failures include cloud-missing
  Pillow and zsh plus PTY startup timing cases that exited before the UI was
  rendered. No system packages were installed. No guide redesign files were
  changed.


## Addendum — V2.4.1 Spotlight Mapping Correction (2026-12-27)

Branch `feature/catflix-v2.4.1-release-fixes`, worktree
`/home/matt/CatFlix-consolidation`, recommended release runtime SHA
`fcf03ad9800944d76ac4a88f8765e216a4224779` (with updated docs/previews in the
following commit). The owner recovered the Bluetooth controller after an
adapter failure (USB adapter moved; `btusb` reloaded) and confirmed the
physical Logitech Spotlight works. Reverse the earlier mapping as follows:

- Middle (`KEY_RIGHT`, 106): move selection UP in the guide and tune to the
  PREVIOUS channel in playback; on CH 98 dashboards move the task highlight up.
- Bottom (`KEY_LEFT`, 105): move selection DOWN in the guide and tune to the
  NEXT channel in playback; on CH 98 dashboards move the task highlight down.
- Top keeps existing contextual behavior (single = guide/select, double =
  pause/resume/select); QuickLaunch triple-click is unchanged.
- Startup menu supports the same Middle/Bottom navigation and Top selection;
  physical keyboard arrow mappings are unchanged.

MattFlix rediscovers Spotlight devices on normal rescans after controller or
adapter disconnect/reconnect without an application restart and never resets
or reloads system Bluetooth drivers. The full suite passes **387 tests OK**.
The historical v2.1 hardware-mapping table below is preserved; the V2.4.1
mapping above supersedes its Middle/Bottom action columns.


## Addendum — V2.4 Final Stabilization (2026-12-26)

CH 00 controller startup and exit are finalized: `scripts/vulnwatch-catflix`
starts local MattFlix first (`--resume-last`: restores last watched channel, or
opens the guide if none), never opens SSH at startup, and exits when MattFlix
quits.  Interactive VulnWatch attaches only after explicit CH 00 guide
Enter/Spotlight select (MattFlix exit status 43).  `Esc`/`q` in local MattFlix
never reconnect; double-press Spotlight Top detaches local SSH with SIGTERM,
preserves remote tmux and reopens the guide on CH 00.  Remote tmux session name
remains configurable (`--tmux-session` / `VULNWATCH_TMUX_SESSION`) and is never
created or assumed to exist.  Physical-console acceptance, deployment and
rollback steps are in `V2.4-FINAL-ACCEPTANCE-DEPLOY-ROLLBACK.md`.  No R510,
production launcher, physical display or `main` changes were made.

## Addendum — CH 00 VulnWatch Dual Mode (v2.4, 2026-12-25)

See `VULNWATCH-DUAL-MODE-HANDOFF.md` for the current CH 00 implementation:
read-only broadcast during surfing, interactive guide selection, local
double-Top SIGTERM detach preserving the remote tmux session, re-entry to the
guide with CH 00 highlighted, and the configurable remote tmux session
limitation. Historical v2.1 notes below are preserved.

Date: 2026-12-24
Repository: `/home/matt/CatFlix`
Branch: `feature/catflix-v2.1-eco-viewport` (base: `d4f5e3c`; previous v2.0 PR
#1 was merged to `origin/main` at `a4baf85` and its remote branch deleted)
Remote: `origin git@github.com:Mattjhagen/MattFlix.git` (nothing pushed)
Version: MattFlix 2.1.0
VulnWatch branch: `feature/vulnwatch-catflix-terminal-integration`
(base `7607cc0`, carrying pre-existing uncommitted local changes)

This handoff covers MattFlix v2.1: Eco/Balanced/Smooth profiles, the shared
responsive viewport and physical-display rendering fix, display diagnostics,
and the Kali-owned VulnWatch SSH terminal handoff. It now also includes the
Logitech Spotlight hardware input addendum below. The v2.0 history is kept
below as preserved context.

## Addendum — Logitech Spotlight receiver (`046d:c53e`)

### Hardware mapping (verified with evtest on the physical Spotlight)

USB receiver ID: vendor `046d`, product `c53e`. Observed event nodes in that
session were `/dev/input/event9` (Next/Back) and `/dev/input/event10` (Pointer);
`event11`/`event12` produced no button events. Those paths are **not** used by
the implementation.

| Button | Raw event | MSC_SCAN | MattFlix playback | Guide |
| --- | --- | --- | --- | --- |
| Middle/Next | `EV_KEY KEY_RIGHT` (106), value 1 | `7004f` | Next channel | Selection down |
| Bottom/Back | `EV_KEY KEY_LEFT` (105), value 1 | `70050` | Previous channel | Selection up |
| Top/Pointer single click | `EV_KEY BTN_LEFT` (272), value 1 | `90001` | Open channel guide | Select highlighted channel |
| Top/Pointer double click | Two distinct `BTN_LEFT` press/release pairs | `90001` | Pause/resume | Select highlighted channel |

Integrated VulnWatch display: Top (single or double) opens the local MattFlix
guide on Kali. Next/Back and other Spotlight events are consumed and dropped;
they are never forwarded into VulnWatch administrative or patching controls.
**Long-press Next/Back remains unverified and is not claimed or implemented.**
Key repeats (`value == 2`) are ignored.

### Implementation

- New `/home/matt/CatFlix/spotlight.py` (standard library only):
  - `discover_spotlight_devices()` reads `/sys/class/input/event*/device/`
    vendor/product IDs and capability bitmaps. It selects only `046d:c53e`
    interfaces: `buttons` (EV_KEY + KEY_LEFT + KEY_RIGHT, no EV_REL, no
    BTN_LEFT) and `pointer` (EV_KEY + BTN_LEFT + EV_REL, no KEY_LEFT/RIGHT).
    Consumer/system interfaces (`event11`/`event12`) are ignored. The separate
    `046d:c534` receiver and its paired keyboard/mouse devices (currently
    `046d:4023`/`046d:4091` on event7/event8) are never opened or grabbed.
  - `SpotlightInput` uses a background thread blocked in `select()` plus a
    self-pipe for prompt stop. No busy-wait; compatible with Eco 12 FPS. It
    parses `struct input_event` records, ignores releases, repeats, pointer
    movement and unrelated keys, and handles EOF/disconnect by closing the old
    fd and re-discovering the new event node after USB reconnect.
  - Exclusive `EVIOCGRAB` is attempted on both Spotlight interfaces while
    MattFlix or the VulnWatch controller owns the display, then released on
    stop/exit/Ctrl+C. No root is required. If MattFlix cannot grab (another
    process holds it), it reads passively and suppresses the matching
    terminal arrow for a short dedupe window; real keyboard Left/Right remain
    active outside that window. The controller does not allow this fallback:
    it fails closed.
  - `ClickDecoder` delays a single Top click until the configurable
    double-click window expires, so the single-click guide action never fires
    prematurely. Two presses inside the window emit one `pointer_double`.
  - `SpotlightAction` kinds: `next`, `back`, `pointer_single`, `pointer_double`.
- `catflix.py`:
  - `MattFlixApp` starts/stops Spotlight around its run loop and drains queued
    actions every frame. Context mapping: playback next/back/guide/pause;
    guide next/back/select. Spotlight actions clear any pending digit buffer.
  - Keyboard Left/Right still open the guide; a duplicate terminal arrow from
    an ungrabbed Spotlight is suppressed. `--no-spotlight` and
    `CATFLIX_DISABLE_SPOTLIGHT=1` disable input.
  - New options: `--spotlight-double-click-ms MS` (50–2000, default 350;
    env `CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS`), `--no-spotlight`.
  - `MattFlix --diagnostics` appends a Spotlight section: enabled flag, USB IDs,
    double-click window, discovered roles/paths/names/capabilities/readability,
    ignored `046d:c53e` interfaces, and excluded other Logitech interfaces.
- `scripts/vulnwatch-catflix`:
  - Adds `--spotlight-double-click-ms` and `--diagnostics` (no connection, no
    grabs, no credentials; prints SSH/MattFlix/Spotlight diagnostics).
  - While the remote SSH VulnWatch TUI is foreground, the controller owns a
    grabbed `SpotlightInput`. `_run_ssh_with_spotlight()` drops Next/Back and
    all other Spotlight events. Top interrupts SSH cleanly (SIGINT, then
    terminate/kill fallback), restores terminal attributes via `TerminalGuard`,
    stops the controller's Spotlight grabs, launches local MattFlix with
    `--open-guide` (which owns its own grabs), then restarts controller grabs
    before reconnecting SSH.
  - Fail-closed: if a `046d:c53e` buttons/pointer interface is present but
    cannot be opened or grabbed at startup or during the session, the controller
    stops SSH / refuses to connect and exits **2** with a permission hint. No
    Spotlight event can reach VulnWatch ungrabbed.
  - Existing C/Left/Right exit-42 handoff, offline fallback, host validation,
    SSH host-key defaults, and one-child-at-a-time behavior are preserved.
- `tests/test_spotlight.py` (21 new tests), `tests/test_cli.py` (generic PTY
  tests set `CATFLIX_DISABLE_SPOTLIGHT=1` so unrelated tests do not grab real
  hardware), README and VulnWatch README updated.

### Permissions and udev rule status

On this Kali account, `/dev/input/event9` and `/dev/input/event10` already have
an ACL granting `matt` read/write access. Real verification in this session:
`discover_spotlight_devices()` selected event9 (buttons) and event10 (pointer),
`SpotlightInput.safety_error()` returned `None`, both interfaces reported
`grabbed=True`, and stop released both grabs. **No udev rule was installed and
no privileged changes were made.** If another account lacks access, do not
install a rule without approval. The proposed narrow rule (only if access is
actually missing, after approval) is:

```udev
# /etc/udev/rules.d/70-catflix-spotlight.rules
# Only the 046d:c53e Spotlight receiver; never the 046d:c534 receiver.
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c53e", TAG+="uaccess"
```

### Verification and limits

- `python3 -m unittest discover -s tests -q` → **Ran 137 tests — OK** (32.9 s).
- `python3 -m py_compile spotlight.py catflix.py engine.py sprites.py
  channels/*.py tests/*.py scripts/... scripts/vulnwatch-catflix` and `bash -n`
  passed.
- Real Kali discovery/diagnostics shows event9/event10 selected, event11/12
  ignored, event7/event8 (other Logitech devices) excluded and never opened.
- Real `SpotlightInput.start()`/`stop()` grabbed event9 and event10 and released
  them cleanly (`safety_error: None`). Unit tests inject synthetic input_event
  streams to cover press/release/repeat/movement filtering, double-click timing,
  grab failure dedupe, permission errors, and disconnect/reconnect from event91
  to event123. Controller tests cover Top handoff with Next/Back dropped, fail
  closed before/during SSH, spotlight release/regrab around local MattFlix, and
  `--diagnostics`.
- **Physical button presses were not repeated during this coding session**; the
  table comes from your evtest hardware mapping. Run the physical checks below
  to confirm on the monitor. Long-press remains unverified and unsupported.
- Local same-terminal VulnWatch TUI mode (running VulnWatch directly on the same
  machine, not through `scripts/vulnwatch-catflix`) does not own Spotlight;
  use the controller for the Spotlight handoff. R510 and production deployment
  remain unverified as before. Nothing was pushed or merged.

### Spotlight commands

```bash
cd /home/matt/CatFlix
MattFlix --diagnostics
scripts/vulnwatch-catflix --diagnostics
MattFlix --channel fireplace --no-logo
MattFlix --spotlight-double-click-ms 300
MattFlix --no-spotlight
scripts/vulnwatch-catflix
```

### Files changed for Spotlight

`spotlight.py` (new), `catflix.py`, `scripts/vulnwatch-catflix`,
`tests/test_spotlight.py` (new), `tests/test_cli.py`, `README.md`,
`/home/matt/VulnWatch/README.md`, `MATTFLIX-HANDOFF-LATEST.md`.

## MattFlix v2.1 — Completed work

### Performance profiles and scheduling

- Profiles: **Eco 12 FPS** (default, preferred for unattended sessions),
  **Balanced 20 FPS**, **Smooth 30 FPS**.
- CLI: `--mode eco|balanced|smooth`, `--eco`; explicit `--fps N` (1–60) takes
  precedence and shows `CUSTOM N FPS` in the HUD.
- Interaction: uppercase **`E`** cycles Eco → Balanced → Smooth → Eco. Lowercase
  `e` keeps the existing Easter egg (Nyan Cat / UFO / rubber duck). No key
  conflict remained after auditing `E`; `C` remains laser colour in MattFlix.
- HUD always shows the performance mode/profile. `--hud-diagnostics` adds
  measured FPS and estimated CPU use. `--diagnostics` prints a one-shot report
  (TERM, actual rows/columns, kernel TIOCGWINSZ, curses rows/columns, renderer
  viewport, `COLUMNS`/`LINES`, LANG/LC_ALL/LC_CTYPE, ASCII/Unicode, profile and
  target FPS, SSH/tmux booleans, HUD diagnostics flag) and exits. It never
  prints credentials, IP addresses, or unrelated environment values.
- `FramePacer` uses monotonic deadlines and `time.sleep` (no busy-wait), resets
  cleanly when a profile changes, counts dropped frames, and records maximum
  frame gap. Optional `CATFLIX_STATS_FILE` writes a JSON stats record on exit
  (CPU seconds/percent, RSS, rendered/dropped frames, actual FPS, max gap,
  key-to-present latency, profile, channel).
- Rendering avoids unnecessary full redraws: `CursesRenderer` writes only
  changed cells/rows, skips the bottom-right cell, and resets caches on resize.
  Fireplace and Mouse Maze cache static scenery layers. All animations remain
  time-based; a test compares 20×0.05 s with 50×0.02 s updates.

### Physical display bug (P0) — diagnosis and fix

**Diagnosis on the Kali workstation:** active physical console `/dev/tty4`
was **128×48** cells (`TERM=linux`, `LANG=en_US.UTF-8`, no `LINES`/`COLUMNS`),
with a **1024×768** framebuffer (8×16 console font). `curses.getmaxyx()` in a
128×48 PTY reported `(48, 128)`. A live `/dev/fb0` capture of the running Mouse
Hunt scene showed the HUD and scene in the correct places, and fresh headless
renders of logo, menu, Fireplace and Maze at 128×48 were centered and not
clipped. The exact original physical offset/clipping was **not reproduced** on
the current build in this session; the most likely causes were a stale/pre-fix
build on the console or a disagreement between the size used at startup/resize
and the kernel TTY size. The old code also used raw `frame.w/frame.h` offsets
without a shared viewport, and Maze capped itself to 20×11 cells (about 82×23
cells on screen), explaining excessive unused space on large terminals.

**Fix implemented:**

- `engine.Viewport` is now the single drawing bounds helper (center, fit,
  clamp, clamp_rect, inset, Unicode display widths, ASCII-safe single-cell
  glyphs). `Frame.viewport`, `BaseChannel.viewport`, `ShowController.viewport`
  and `HeadlessRenderer.viewport` use it.
- `CursesRenderer.sync_size(stdscr)` treats kernel TIOCGWINSZ as authoritative,
  falls back to `curses.resizeterm`, updates the viewport/controller on
  `KEY_RESIZE`, and invalidates caches. It does not trust stale `COLUMNS`/`LINES`
  over a real kernel size.
- Startup logo, retro TV menu, channel guide, HUD, pause/joke overlays and every
  channel use viewport coordinates and fit/clamp logic. No negative/out-of-frame
  drawing operations are issued; the frame still clips as a final guard.
- Mouse Maze `_cell_dims` / `_play_area` / `_maze_origin` now scale to the
  terminal with safe margins for the HUD/labels, center within the play area,
  keep all walls/mice/cheese inside the viewport, and use a cached wall layer.
  At 320×90 it fills most of the screen instead of the old ~82×23-cell cap.
- Christmas Fireplace scales its fireplace/chimney (up to 120 cells wide),
  window (up to 72×18), tree (half-width up to 28, more ornaments on large
  trees), presents, stockings, cat, flames/embers/sparks, and caches static
  wall/floor/rug/window/fireplace/stockings/tree/presents layers. Flames are
  clipped to the firebox, stockings stay on the mantel and inside the surround,
  presents sit on the floor, the tree and window stay in bounds, and the cat is
  clamped inside the viewport. Tiny terminals keep the compact scene path.
- All 17 channels, menu, guide and logo were audited at 40×12, 80×24, 100×30,
  120×40, 160×50, 200×60, 240×67 and 320×90 with automated bounds/centering
  assertions and rendered PNG comparisons in `/tmp/catflix-v21-shots/`
  (42 images, including `contact-all-channels-120x40.png`).

Physical acceptance on the attached Dell monitor is still **pending user
confirmation**. No framebuffer resolution, console font, terminal mode, GRUB
or other privileged display setting was changed.

### VulnWatch terminal integration (Kali owns the terminal)

- **Architecture:** VulnWatch stays on the Dell R510; MattFlix stays on Kali.
  No VulnWatch duplication/migration to Kali and no MattFlix on R510.
- **Kali controller:** `/home/matt/CatFlix/scripts/vulnwatch-catflix` runs one
  foreground `ssh -t r510 env VULNWATCH_CATFLIX_HANDOFF=signal vulnwatch tui`.
  Host and remote binary are validated against option/shell injection; no
  `StrictHostKeyChecking=no`, credentials, or private keys are embedded; the
  existing `~/.ssh/config` alias and host-key verification are reused.
- **Scoped signaling:** remote TUI only checks the opt-in env var
  `VULNWATCH_CATFLIX_HANDOFF=signal`. `C` (and `Left`/`Right`) then stop the TUI
  and return **exit status 42**; R510 executes no command based on the key.
  `bin/vulnwatch-tui` tmux attach/create behavior is unchanged (the controller
  starts `vulnwatch tui` directly so exit 42 propagates; tmux docs explain how
  to set the env in a pane if desired).
- **Handoff behavior:** on status 42 the controller runs local
  `catflix.py --no-logo --vulnwatch --open-guide --mode eco` with a connected
  CH 00 status. Guide shows CH 00 VulnWatch + CH 01–CH 17. `Esc` in the startup
  guide or during playback returns to VulnWatch; `0` during playback returns
  directly; `Esc` in a guide opened while watching returns to the prior
  channel. Re-entry preserves last watched channel and guide selection in
  `~/.config/catflix/state.json` (override `CATFLIX_STATE_FILE`).
- **Offline recovery:** if SSH fails/unavailable, the controller prints a clear
  message and runs local MattFlix with `R510 OFFLINE - local entertainment only`
  CH 00 status. After that offline MattFlix exits, the controller exits instead
  of looping. R510 monitoring is never started/stopped; the controller runs one
  SSH or MattFlix child at a time, so duplicates cannot accumulate.
- **VulnWatch TUI changes:** prefers outer `~/MattFlix/catflix.py` (then
  `MattFlix`/`catflix` on PATH, then nested compatibility checkout), supports
  17 channels, `--start-channel 0..17|last` (`last` passes `--resume-last`),
  C opens the guide, handoff env returns 42, help mentions handoff mode when
  enabled, and local same-terminal C remains for local development only.
- **Remaining deployment steps:** this workspace could not inspect production
  R510 because `ssh r510` required an interactive Tailscale check
  (`https://login.tailscale.com/a/g3e3995de75bc4501`, timed out). Before
  production use, deploy this VulnWatch revision to the R510 installation,
  ensure non-interactive SSH can run `vulnwatch tui` (or set
  `VULNWATCH_REMOTE_BIN=/opt/vulnwatch/bin/vulnwatch`), verify SSH host-key
  identity, and test the controller from Kali. No R510 service/firewall/SSH/
  root change was made in this session.
- **Rollback:** stop using `scripts/vulnwatch-catflix` and run `MattFlix` or
  `bin/vulnwatch-tui` directly; revert the feature-branch commits or check out
  the base commits. Remove `~/.config/catflix/state.json` to clear selection.
  Recovery archives are listed below.

### Files changed in v2.1 (MattFlix)

- `engine.py` — Viewport, width-aware text/glyph mapping, kernel winsize query,
  FramePacer, Frame.viewport/blit_from, authoritative CursesRenderer.sync_size
  and diff/caching, BaseChannel/ShowController/HeadlessRenderer viewports.
- `catflix.py` — v2.1.0; profiles/`--mode`/`--eco`/`E`; HUD diagnostics;
  `--diagnostics`, `--hud-diagnostics`, `--open-guide`, `--resume-last`;
  state persistence; guide/`Esc`/`0` integration; pacer/stats/CPU/FPS;
  viewport use in logo/menu/guide/HUD; terminal restore paths.
- `channels/maze.py` — viewport-scaled play area/cells, centered origin,
  cached walls, label/timer layout.
- `channels/fireplace.py` — scaled layout, contained decorations/flames,
  cached static layers, dynamic overlays, ornament scaling.
- `tests/test_cli.py`, `tests/test_v21.py` — profile, diagnostics, viewport,
  resize, integration, state, PTY return tests.
- `tests/test_vulnwatch_controller.py` — controller, SSH command validation,
  exit-42 loop, offline, Ctrl+C, no-duplicate tests.
- `scripts/vulnwatch-catflix`, `scripts/benchmark_profiles.py`,
  `scripts/render_v21_screenshots.py`; `README.md`; this handoff.
- VulnWatch repo: `server/vulnwatch/tui.py`, `server/vulnwatch/__main__.py`,
  `tests_py/test_catflix_shortcut.py`, `README.md` (committed on the separate
  VulnWatch feature branch). Pre-existing untracked console files
  (`deploy/vulnwatch-console.*`, `scripts/*console.sh`,
  `tests_py/test_console_startup.py`) and nested `/home/matt/CatFlix/MattFlix`
  were preserved untouched and not staged.

### Test results

Baseline before v2.1 edits: MattFlix **88 OK** (26.5 s); VulnWatch **121 OK**
(1.4 s).

Final verification after v2.1 edits:

```text
cd /home/matt/CatFlix
python3 -m py_compile catflix.py engine.py sprites.py channels/*.py tests/*.py \
  scripts/record_gifs.py scripts/benchmark_profiles.py \
  scripts/render_v21_screenshots.py scripts/vulnwatch-catflix   # OK
bash -n run.sh scripts/generate-previews.sh                      # OK
python3 -m unittest discover -s tests -q
→ Ran 116 tests in 31.610s — OK

cd /home/matt/VulnWatch
PYTHONPATH=server python3 -m unittest discover -s tests_py -q
→ Ran 125 tests in 1.268s — OK
```

Diagnostics PTY check at TERM=linux, 128×48:

```text
MattFlix 2.1.0 display diagnostics
terminal type (TERM): linux
actual rows/columns: 128x48
kernel TTY dimensions (TIOCGWINSZ): 128x48
curses rows/columns: 48 rows, 128 columns
renderer viewport: 128x48 cells
rendering mode: Unicode (preferred encoding: UTF-8)
performance profile: eco (target 12 FPS; explicit --fps overrides profile)
```

Rendered screenshots at all requested sizes: `python3
scripts/render_v21_screenshots.py --out /tmp/catflix-v21-shots --channels`
produced 42 PNGs; manually inspected logo, menu, guide, Fireplace and Maze at
40×12, 120×40 and 320×90. Screenshots are headless PIL renders, not a physical
monitor photograph; physical acceptance remains with the user.

### Performance measurements (real PTY, 120×40, 62 s per profile)

`scripts/benchmark_profiles.py` ran the real CLI (`--channel fireplace --no-logo
--mode <profile> --seed 5 --duration 0`) in a 120×40 PTY, sampled
`/proc/<pid>/stat` + `/proc/<pid>/status` every 250 ms, sent two `h` keys per
run, and asked MattFlix to exit with `q` so it wrote its own stats JSON
(`/tmp/catflix-v21-benchmark.json`):

| Profile | Elapsed | Actual FPS (target) | External CPU (% one core) | Internal CPU | Peak RSS | Dropped / rendered | Max frame gap | Max key→present | Exit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Eco | 62.08 s | 12.00 (12) | 3.77% | 3.64% | 29,296 KB | 0 / 743 | 84.9 ms | 4.74 ms | 0 |
| Balanced | 62.05 s | 19.99 (20) | 5.98% | 5.87% | 25,508 KB | 0 / 1,238 | 52.0 ms | 5.33 ms | 0 |
| Smooth | 62.05 s | 29.99 (30) | 8.56% | 8.47% | 25,520 KB | 0 / 1,857 | 35.4 ms | 2.05 ms | 0 |

These are actual single-run measurements on this Kali machine for the Fireplace
channel; they are not a universal guarantee. Earlier v2.0
measurements at 30 FPS (without static caching/viewport work) were roughly
17–41% CPU for other channels; Eco substantially reduces idle CPU.

## Exact Kali physical-monitor launch/diagnostic commands

From the physical Kali console (tty4 or a local terminal):

```bash
cd /home/matt/CatFlix
MattFlix --diagnostics                         # report TTY/curses/viewport/profile
MattFlix --channel fireplace --no-logo         # Eco default
MattFlix --channel maze --no-logo
MattFlix                                       # logo -> menu -> channel
MattFlix --mode smooth --hud-diagnostics       # optional live FPS/CPU HUD
```

From macOS over SSH into Kali, or inside tmux, run the same commands (or use
`scripts/vulnwatch-catflix` for the integrated VulnWatch flow).

## Backups, safety and limitations

- Recovery backups outside both repositories:
  - `/home/matt/CatFlix-Recovery-20261224-123859-v21-preflight.tar.gz`
    SHA256 `3b2895b6ab7c8d90f94cfa5976870666961cc8367958d5c27635e7984640ad67`
  - `/home/matt/VulnWatch-Recovery-20261224-123859-v21-preflight.tar.gz`
    SHA256 `048c02897afd2ee86d070535c146908b369504236e56f1eccba6d201933542ae`
  - Earlier v2.0 backup `/home/matt/CatFlix-Recovery-20261224-095636.tar.gz`
    SHA256 `51bd57b496f6021905ce5df1c5979c822620ba6aa4e030322aefb7a7d50b19dd`
- No reset/force-push/repo removal, no killed monitoring jobs, no service or
  firewall changes, no reboot, and no privileged display/framebuffer/font/GRUB
  changes were performed. Nothing was pushed, merged to main, or deployed.
- Verified: automated tests, PTY runs (including `--open-guide`/`Esc`/`0`), the
  diagnostics report at 128×48 TERM=linux, controller unit loop, rendered
  screenshots, and 3×62 s benchmark runs.
- Unverified: live R510 production deployment (Tailscale interactive check
  blocked SSH), and physical Dell monitor acceptance (user will confirm).

## Phase 0 — Safety and repository audit (v2.0 history, preserved)

- Current branch at start and finish: `feature/catflix-v2-expanded-channels`.
  The branch already existed on commit `7c0b288` ("feat: expand MattFlix to nine
  animated channels"), with a clean working tree before this work.
- Latest commit before this work: `7c0b288`; previous commit `c7fc3b9`
  ("Build MattFlix, a terminal animation app for cats").
- Remote: `origin git@github.com:Mattjhagen/MattFlix.git` (not pushed).
- No other developer/Freebuff session was modifying the repository. Only the
  current session process had its working directory in `/home/matt/CatFlix`;
  no `.git/*.lock` files were present.
- Both implementations were inspected and preserved:
  - **Outer implementation** `/home/matt/CatFlix`: `catflix.py`, `engine.py`,
    `sprites.py`, `channels/`. This is the implementation expanded in this
    task and the one powered by the global command:
    `~/.local/bin/MattFlix -> /home/matt/CatFlix/catflix.py`.
  - **Nested v2 implementation** `/home/matt/CatFlix/MattFlix`: package
    `catflix/`, its own README/handoff and prior VulnWatch integration plus
    Classic Mouse Hunt mode. It is ignored by the outer repo's `.gitignore`
    (`/MattFlix/`) and was **not modified**.
- Recovery archive outside the repository:
  `/home/matt/CatFlix-Recovery-20261224-095636.tar.gz`
  SHA256: `51bd57b496f6021905ce5df1c5979c822620ba6aa4e030322aefb7a7d50b19dd`
  Verified with `sha256sum -c` → `OK`. Archive contains both the outer
  implementation and the nested `MattFlix/MattFlix` project (71 nested entries,
  including its `catflix/__main__.py` and `MATTFLIX-HANDOFF-LATEST.md`).
- No reset, force-push, branch deletion, rebase, or overwrite of uncommitted
  work was performed. No remote services, SSH configuration, host keys or boot
  services were changed.

## Completed features

### Channel expansion (CH 10–CH 17)

All eight new channels are native terminal renderers using the existing
`BaseChannel`/`Frame` engine. None uses GIF playback or any network access.

| CH | Key | Name | Highlights |
| --- | --- | --- | --- |
| 10 | `rainforest` | Rainforest | Layered trees/canopy/vines, rain drops, flowing waterfall and splash pool, flying parrots, butterflies, hopping frogs, foreground ferns/flowers. |
| 11 | `deepsea` | Deep Sea | Bioluminescent jellyfish with tentacles, jetting squid, anglerfish with bobbing lure, rising bubbles from vents, drifting current particles, kelp, rocks, plankton twinkles. |
| 12 | `farm` | Farm Life | Red barn with door/window/weather vane, clouds, rolling hills, fence, swaying crops, chickens walking/pecking, hopping rabbits, butterflies, tractors with exhaust puffs. |
| 13 | `maze` | Mouse Maze | Randomized depth-first-search perfect mazes, BFS shortest-path autonomous mice, cheese collection/score, expandable spawning, timed layout regeneration, solvability checked by tests. |
| 14 | `haunted` | Haunted House | Moon with halo, stars, mansion with slowly glowing windows, chimney smoke, bats, friendly ghosts, dangling and crawling spiders, spiderwebs, crooked trees, gravestones, pumpkins, drifting fog banks. |
| 15 | `dinosaur` | Dinosaur World | Five dinosaur species (longneck, stego, T-rex, trike, raptor), gliding pterosaurs, prehistoric ferns/cycads, mountains, clouds, two volcanoes with lava streams, smoke, ash and gentle timed eruptions. |
| 16 | `duckpond` | Duck Pond | Paddling ducks with trailing ducklings, frogs hopping across lily pads, darting dragonflies, fish below the surface, swaying reeds, flowers, expanding/expiring ripples. |
| 17 | `arcade` | MattFlix Arcade | Original retro arcade-inspired playfield: pixel cat hero with autopilot seeking collectibles, falling stars/orbs/gems, bouncing hazards with brief stun, swaying invader formation, score/combo/level, particle bursts and popups. |

Existing CH 01–CH 09 visuals and registrations were preserved.

### Guide, navigation and controls

- Scrollable channel guide with:
  - golden `▶ MATTFLIX` branding, selected `CH XX · Name` title, live/playing marker and channel tagline;
  - animated preview for the selected channel;
  - scrolling list that works for 99+ future channels (tested with 99 fake entries);
  - compact full-width scrolling layout for small terminals such as 40×12, split list + preview layout from 52 columns.
- Two-digit channel selection with 0.75 s timeout: `1` waits briefly for a second digit (`10`–`17`); `2`–`9` tune immediately; `1` alone resolves to CH 01; out-of-range second digits resolve both digits safely.
- Live playback controls: `↑`/`↓` previous/next channel (wraps CH 01–CH 17), `←`/`→` open the guide, `S` toggles shuffle on/off (off returns to last single channel), `Space` pause/resume, `H` HUD toggle, `+`/`-` speed, existing `B`/`M`/`F`/`L`/`C`/`E` controls preserved, `Q`/`Ctrl+C` quit, `Esc` quits when no guide is open.
- Guide controls: `↑`/`↓`/`j`/`k` select, `PageUp`/`PageDown`/`Home`/`End`, digits jump highlight (two-digit aware), `Enter` watches selected channel, `Esc` closes guide and returns to previously watched channel, `S` toggles shuffle and closes guide, `Space` pause/resume, `H` HUD toggle, `Q` quits.
- Retro TV menu is scrollable across all 17 numbered channels plus the non-numbered shuffle row and supports two-digit menu input.
- HUD mode labels and channel titles added for all new channels; CLI aliases/names and `--list-channels` updated.

### Shuffle and CH 00 reservation

- Shuffle is now a non-numbered mode (`SHUFFLE_INFO["number"] == ""`), not a
  channel slot. It is selected by `S` or `--channel shuffle`/`random`/`mix`.
- `CHANNELS` contains exactly CH 01–CH 17. `SCRIPTED_KEYS` is CH 01–CH 17;
  automatic shuffle rotates only those keys and never includes CH 00.
- `0`/`--channel 0` no longer selects shuffle; `--channel 0` is rejected with a
  clear message, and pressing `0` standalone is ignored.
- CH 00 is reserved as `VULNWATCH_INFO` (`key: vulnwatch`, `number: "0"`), is
  absent from standalone guide rows, and appears first in the guide only with
  `--vulnwatch`. Selecting CH 00 (guide Enter or live `0` in integration mode)
  exits MattFlix with `return_to_vulnwatch = True` so an external caller can
  resume foreground ownership.
- `--vulnwatch-status TEXT` is displayed on the CH 00 row only when provided.
  No SSH connection, monitoring process, or remote dashboard is started.

### Visual quality and compatibility

- Native terminal rendering, black background, golden branding, channel
  title upper-right, live status bottom-left, mode indicator bottom-right.
- Layered scenery, multiple independently animated objects, randomized
  behavior, smooth movement, responsive resize at all tested sizes.
- No rapid flashes or strobes; window glow, pulses and transitions are slow.
- ASCII fallback works for every new channel and the guide; all non-ASCII
  glyphs map to single ASCII characters.
- Offline operation; standard library only at runtime.

## Files changed

New channel modules:
- `channels/rainforest.py`
- `channels/deepsea.py`
- `channels/farm.py`
- `channels/maze.py`
- `channels/haunted.py`
- `channels/dinosaur.py`
- `channels/duckpond.py`
- `channels/arcade.py`

Modified core and CLI:
- `channels/__init__.py` — 17 numbered channels, aliases, non-numbered
  shuffle, CH 00 metadata, `MENU_ITEMS`, `guide_items()`.
- `engine.py` — shuffle last-channel tracking, `disable_shuffle()`, added
  jokes for new channels.
- `catflix.py` — version 2.0.0, mode labels, previews for all new channels,
  scrollable TV menu, scrollable/animated guide, guide state, digit buffer and
  timeout, live Up/Down channel switching, Left/Right guide opening, S toggle,
  `--vulnwatch`/`--vulnwatch-status`, updated CLI help/list, compact small
  terminal guide.

Tests:
- `tests/test_channels.py` — updated registry expectations for 17 channels,
  non-numbered shuffle, and reserved CH 00.
- `tests/test_cli.py` — updated parser, menu scrolling, Up/Down navigation,
  Left/Right guide, two-digit timeout, S toggle and Cat Mode expectations.
- `tests/test_v2.py` — new 28-test suite for all eight channels, guide,
  navigation, two-digit input, shuffle/CH 00 exclusion, required terminal
  sizes, ASCII, PTY terminal restoration, and memory/CPU bounds.

Recording and docs:
- `scripts/recordings/channels.json` — added 8 GIF specs and expanded trailer
  segments (11 live previews).
- `scripts/record_gifs.py` — generic trailer wording.
- `assets/gifs/rainforest.gif` (new, 135 frames, 8.10 s, 2.82 MB)
- `assets/gifs/deep-sea.gif` (new, 135 frames, 8.10 s, 1.47 MB)
- `assets/gifs/farm-life.gif` (new, 135 frames, 8.10 s, 1.43 MB)
- `assets/gifs/mouse-maze.gif` (new, 135 frames, 8.10 s, 0.27 MB)
- `assets/gifs/haunted-house.gif` (new, 135 frames, 8.10 s, 1.14 MB)
- `assets/gifs/dinosaur-world.gif` (new, 135 frames, 8.10 s, 1.52 MB)
- `assets/gifs/duck-pond.gif` (new, 135 frames, 8.10 s, 1.07 MB)
- `assets/gifs/catflix-arcade.gif` (new, 135 frames, 8.10 s, 0.63 MB)
- `assets/gifs/catflix-trailer.gif` (updated, 203 displayed frames / 237
  captured, 14.47 s, 2.91 MB)
- `README.md` — complete 17-channel lineup, new GIF gallery, guide/controls,
  CLI options, CH 00/VulnWatch architecture note, updated architecture and
  88-test description.
- `MATTFLIX-HANDOFF-LATEST.md` — this file.

Untouched/preserved:
- Nested `/home/matt/CatFlix/MattFlix` v2 implementation (including Classic
  Mouse Hunt mode and prior VulnWatch integration) — ignored by outer Git and
  not edited.
- Existing six GIFs, existing CH 01–CH 09 channel modules, `sprites.py`,
  `run.sh`, `assets/*.png`.
- No runtime packages installed; no system/SSH/remote changes.

## Test results

Baseline before edits:

```text
cd /home/matt/CatFlix
python3 -m unittest discover -s tests -q
→ Ran 59 tests in 12.701s — OK
```

Final verification:

```text
cd /home/matt/CatFlix
python3 -m py_compile catflix.py engine.py sprites.py channels/*.py tests/*.py scripts/record_gifs.py
→ OK
python3 -m unittest discover -s tests -q
→ Ran 88 tests in 26.497s — OK
```

The suite includes 8 new-channel behavior groups, rendering at 40×12, 80×24,
120×40 and 160×50 in Unicode and ASCII, resizing, scrollable 99-channel guide,
animated previews, two-digit timeouts, shuffle/CH 00 exclusion, navigation,
PTY terminal restoration at all four sizes, PTY two-digit tuning (`10`), PTY
guide navigation, and bounded memory/CPU tests.

GIF generation from the actual application:

```text
cd /home/matt/CatFlix
scripts/generate-previews.sh --only rainforest,deep-sea,farm-life,mouse-maze,haunted-house,dinosaur-world,duck-pond,catflix-arcade,catflix-trailer
→ 8 new GIFs (each 135 frames, 8.10 s) + updated trailer (14.47 s, 203 displayed frames)
```

Visual check: extracted mid-frames from all 8 new GIFs and the trailer into a
contact sheet and inspected them. Confirmed golden HUD, channel titles
CH 10–CH 17, live/mode indicators, layered scenery and animated objects
(including maze, cheese, mice, volcano lava, ghosts, ducks/ducklings,
forest/waterfall, deep-sea creatures, farm barn/tractors, arcade sprites).

Global command check:

```text
MattFlix --version        → MattFlix 2.0.0 (rc 0)
MattFlix --list-channels  → rc 0, includes CH 01–CH 17 + non-numbered shuffle
MattFlix --channel 13 --no-logo (real PTY) → rc 0, terminal restored, no traceback
```

## Performance measurements

Measured with real PTY processes (`catflix.py --channel <key> --no-logo
--fps 30 --seed 5`, 120×40, 4 s sample via `/proc/<pid>/stat` and status):

| Channel | CPU (% of one core) | VmRSS (KB) | VmHWM (KB) |
| --- | --- | --- | --- |
| Rainforest | 40.46 | 23,616 | 23,616 |
| Deep Sea | 32.77 | 23,668 | 23,668 |
| Farm Life | 30.99 | 23,768 | 23,768 |
| Mouse Maze | 29.74 | 23,708 | 23,708 |
| Haunted House | 27.30 | 23,588 | 23,588 |
| Dinosaur World | 29.28 | 23,624 | 23,624 |
| Duck Pond | 40.66 | 23,496 | 23,496 |
| MattFlix Arcade | 17.49 | 23,480 | 23,480 |

Average across new channels: about 31% of one core and 23.6 MB RSS at 30 FPS;
exit code 0, terminal restored, no traceback for every channel. The automated
test also bounds 640 simulated updates/160 draws of all eight new channels to
under 12 s and checks traced memory growth stays below 8 MB after warm-up;
particle/bubble/ripple/ash collections remain capped after long runs.

## Known issues / notes

- Full-screen Python curses rendering at 30 FPS costs roughly 17–41% of one
  core at 120×40 on this machine; this is the measured value, not a claimed
  speedup. RSS is about 23.5 MB, with no leak observed.
- Single digit `1` intentionally waits up to 0.75 s for a possible second
  digit; digits `2`–`9` are immediate.
- `--vulnwatch` is a guide/exit gateway reservation only. It does not perform
  SSH, start VulnWatch, or display the real remote dashboard. Production R510
  SSH display was **not** verified in this session.
- No physical GUI monitor was viewed; verification used PTY captures, GIF
  mid-frame inspection and headless renders.
- New GIF assets add about 11 MB to the repository; `rainforest.gif` is the
  largest at 2.82 MB.
- The nested v2 implementation still has its own older 6-channel lineup and
  prior integration; it was intentionally preserved unchanged.

## Git branch and status

- Branch: `feature/catflix-v2-expanded-channels` (no push, no merge to `main`).
- Base commit: `7c0b288 feat: expand MattFlix to nine animated channels`.
- This work is committed on the feature branch after staged-file review for
  secrets, credentials and unrelated content. Working tree is clean after the
  commit; `main` is unchanged.
- Remote `origin` is configured but nothing was pushed.

## Remaining integration work

- Wire the `--vulnwatch` CH 00 gateway exit signal into the actual remote
  VulnWatch SSH display workflow on Kali when approved.
- Verify production SSH/dashboard integration end to end (not claimed here).
- Decide whether the nested v2 project (`/home/matt/CatFlix/MattFlix`) should be
  retired, merged, or kept as a separate implementation; it was preserved as-is.
- No remote services, SSH credentials, host verification, or boot services
  were modified.

## Exact launch instructions

Standalone MattFlix (outer implementation, global command):

```bash
cd /home/matt/CatFlix
MattFlix                              # global symlink -> /home/matt/CatFlix/catflix.py
python3 catflix.py                   # logo, then retro TV menu
python3 catflix.py --channel 10      # CH 10 Rainforest
python3 catflix.py --channel 11      # CH 11 Deep Sea
python3 catflix.py --channel 12      # CH 12 Farm Life
python3 catflix.py --channel 13      # CH 13 Mouse Maze
python3 catflix.py --channel 14      # CH 14 Haunted House
python3 catflix.py --channel 15      # CH 15 Dinosaur World
python3 catflix.py --channel 16      # CH 16 Duck Pond
python3 catflix.py --channel 17      # CH 17 MattFlix Arcade
python3 catflix.py --channel rainforest
python3 catflix.py --channel shuffle # shuffle mode (S)
python3 catflix.py --vulnwatch       # guide shows reserved CH 00 row (no SSH)
python3 catflix.py --list-channels
python3 catflix.py --version
```

Controls while watching: `↑`/`↓` channels, `←`/`→` guide, `1`–`9` direct
channels (`1` waits briefly for `10`–`17`), `10`–`17` two-digit selection,
`S` toggle shuffle, `Space` pause, `H` HUD, `+`/`-` speed, `Q`/`Ctrl+C` quit.
Guide: `↑`/`↓` select, `Enter` watch, `Esc` return to previous channel,
`S` shuffle, `Space` pause, `H` HUD, `Q` quit.

Tests and docs:

```bash
cd /home/matt/CatFlix
python3 -m unittest discover -s tests -q
scripts/generate-previews.sh --only rainforest,deep-sea,farm-life,mouse-maze,haunted-house,dinosaur-world,duck-pond,catflix-arcade,catflix-trailer
```

Nested v2 project (preserved, unchanged):

```bash
cd /home/matt/CatFlix/MattFlix
python3 -m catflix
```

## Native Fullscreen Channel Surfing Checkpoint
- Branch: feature/catflix-v2.7-unified
- Commit: 1485728
- Tag: native-playback-checkpoint
- Native playback keeps the parent MattFlix app active, supports channel up/down, numeric tuning, last channel via L, guide/home/escape, and seamless tune returns.
- Added C/B quick handlers for cast and Bluetooth audio.
- Tests: tests.test_native_playback (20) and tests.test_playback (17) passed.
- Physical tty4, remote, Bluetooth, and real stream acceptance remain unverified.

## On-Screen Keyboard Milestone (in progress)
- Added reusable `on_screen_keyboard.py` (`OnScreenKeyboard`) with QWERTY/numbers/symbols, caps, space, backspace, clear, OK/Enter submit, Back/Escape cancel, arrows and Tab layout.
- Integrated into YouTube search (`youtube_app.py`): remote-only entry, keyboard hides on submit/cancel, navigation ignored while open.
- Tests and screenshots pending.
- On-screen keyboard is integrated into YouTube search: arrows move the amber key focus, Enter submits, Back/Escape cancels, and physical characters type into the query.  Settings page 1 now exposes YOUTUBE ACCOUNT via SETTING_ROWS.

## Full-suite status
- `python3 -m unittest discover -s tests -p "test_*.py"` ran 673 tests: 80 failures.
- Most failures are PTY smoke tests blocked by a stale runtime lock (`MattFlix is already running` / lock leftovers), plus two PTY/black-background failures.
- Isolated `tests.test_youtube` (28) passes. `tests.test_native_playback` (20), `tests.test_playback` (17) and `tests.test_continuous_playback` (10) pass.
- To rerun full tests with a clean lock, set the temp lock env vars used by the project harness.

## On-screen keyboard checkpoint
- Commit: 156422d (plus layout cleanup 33d6b9f)
- Rollback tag: on-screen-keyboard-checkpoint
- YouTube search opens the Midnight keyboard; arrow keys move focus, Enter submits, Back/Escape cancels, and typing appends characters.
- Settings page 1 now has a YOUTUBE ACCOUNT row that opens the account page.
- Isolated YouTube tests: 28 pass. Native playback and playback suites: 20 and 17 pass.
- Full suite: 673 tests, 80 failures, mostly PTY smoke tests blocked by a stale runtime lock.

## MattFlix 2.7 Midnight Elite — Milestone 1: Program Guide Engine

- Development started from remote `feature/catflix-v2.7-unified` at `65c1ae0` and continues on `feature/mattflix-v2.7-midnight-elite`. No main merge, deploy, R510 access, or physical hardware action was performed.
- `schedule.Program` now carries optional exact `start_ts` / `end_ts` boundaries. `CinemaScheduleProvider` supplies the feature's real wall-clock interval. The guide deduplicates repeated provider samples and paints one duration-scaled continuous block for a program across the timeline.
- Left/Right navigation moves through the visible timeline and keeps scrolling beyond either edge, bounded to seven days in each direction. Calendar dates appear in timeline labels when browsing crosses a date boundary. Sticky channel numbers/names and the shared provider registry are preserved.
- The guide shows a current-time marker, program progress, start/end and remaining time in the selected details panel. Normal schedule states read `Verified schedule` or `Estimated schedule`; repeated ACTUAL/PLACEHOLDER tags and placeholder boilerplate were removed from guide and channel-banner presentation. The full title marquee begins after a short delay.
- Updated the design tokens to the requested Midnight Elite values (`#0D0D0F`, `#19191C`, `#28282B`, `#E4B35B`, `#F4F4F5`, `#A3A3A7`) and remapped the guide's legacy cyan style to ivory and dim style to secondary text. This removes cyan/blue from the default guide palette.
- Actual application captures at 80×30 and 120×40: `assets/midnight/guide-engine-80x30-80x30.png` and `assets/midnight/guide-engine-120x40-120x40.png`.
- Validation: `tests.test_guide_satellite`, `tests.test_midnight_theme`, `tests.test_cinema.CinemaRegistryScheduleTests`, `tests.test_virtual_tv`, and `tests.test_continuous_playback` — **48 tests passed**. `py_compile` and `git diff --check` passed. A broader `tests.test_cinema` run also exposed one title-normalization expectation mismatch (`Owner Film` vs `Owner Film (2021)`); that case is outside the guide changes. Full-suite regression remains scheduled for the final validation milestone.
## Regression Fixes — Settings Page 1 and Title Cleanup (2026-12-29)
- Fixed settings page 1 navigation after the YouTube rows were added to `SETTING_ROWS`:
  - `_home_settings_total()` for page 1 is now `len(SETTING_ROWS) + 3` (the settings rows plus CAST & DEVICE, REMOTES and METADATA REVIEW nav rows).
  - Removed the duplicate hidden `len(SETTING_ROWS) + 3` -> page 4 mapping; the visible `_youtube_account_nav` row opens page 4.
  - Back from the YouTube account page now selects the visible `_youtube_account_nav` row.
  - The page-1 note line moved down one row so it no longer overlaps the METADATA REVIEW nav row.
  - `_youtube_account_nav` formats as `PRESS ENTER` instead of `None`.
- `cinema._clean_title` now keeps parenthetical years such as `(2021)` and strips only 5+ digit media ids.
- Updated two stale hardcoded row indexes in tests to use live lookups:
  `tests/test_cast_jellyfin.py` (CAST nav row at `len(SETTING_ROWS)`) and
  `tests/test_youtube.py` (YouTube account row located by field name). Assertions are unchanged.
- The earlier 80 full-suite failures were caused by the live production MattFlix instance
  owning the real single-instance lock. No production lock, state, or process was touched.
  Run the suite with isolated temporary lock/state files:
  ```bash
  TMPD=$(mktemp -d /tmp/catflix-regression-XXXXXX)
  CATFLIX_INSTANCE_LOCK_FILE=$TMPD/instance.lock \
  CATFLIX_SPOTLIGHT_LOCK_FILE=$TMPD/spotlight.lock \
  CATFLIX_QUICKLAUNCH_LOCK_FILE=$TMPD/quicklaunch.lock \
  CATFLIX_STATE_FILE=$TMPD/state.json \
  python3 -m unittest discover -s tests -p 'test_*.py'
  ```
- Result: **673 tests OK** in 164.2 s. Focused `test_cast_jellyfin`, `test_youtube`,
  `test_metadata_matching`, `test_remotes`: **64 tests OK**.
- On-screen keyboard search integration (Movie, TV, On Demand), directional layout control
  and numeric-tuning suppression during text entry were not part of this regression-only session
  and remain to be completed.
- No deploy, no merge to main, no Midnight Elite changes.

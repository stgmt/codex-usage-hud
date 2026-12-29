# Tokenplan fork of codex-usage-hud

Base: `fengbuming/codex-usage-hud` release **v1.7.1** (commit `5a97ea8`), MIT License.
This branch (`tokenplan-pill`) is the Tokenplan integration branch. It is consumed
by `stgmt/codex-desktop-tokenplan-plugin` as the `hud/` git submodule, pinned to
this branch. Decisions are recorded in the Tokenplan repository
(`balancer-bpmn/codex-desktop-tokenplan-plugin.bpmn`, `contracts.json`:
DEC-CODEX-HUD-FORK, T-CDTP-16/17/18).

## Goal

Keep the upstream renderer-injection technology (CDP launch of Codex Desktop +
injected pill). Cut everything else. The fork ships **inside** the Tokenplan
Codex plugin, not as a separate product.

## Keep

- The Windows launcher waits for the verified local Desktop endpoint and
  attaches the panel in the background. Keep existing chats open. Show no
  standalone loading, retry or restart windows and no startup overlay in the
  composer. When the current process exits, watch for the next launch.
- Only the installed Start menu shortcut requests Desktop activation. For a
  windowless Store login task in its first five minutes, verify the user, session, package, shell,
  arguments and startup state. Require the current local Desktop log to show
  only hidden, unfocused renderer windows before requesting a graceful exit.
  Missing, rotated or inconclusive history permits activation only.
  Never force an exit. Check again before launching with the panel. Keep an
  existing interactive session open, including minimized windows.
- Renderer injection transport (CDP publish/apply of the payload snapshot).
- Single-line status and Tokenplan account gear in the composer footer. The gear opens
  the account menu. The activation button starts device sign-in directly when
  signed out and links to plan selection when signed in without a subscription.
  A trusted click sends login/logout over
  the settings binding. The Windows host confirms logout before invoking the CLI.
  Session credentials never enter the renderer.
- Fit one line at the model picker's font size. At narrow widths shorten the
  activation label or show the action in the gear menu. Keep the full
  accessible name, and remeasure on footer and model changes.
- In the packaged Windows plugin, each new Desktop process triggers the installed
  CLI's signed whole-package update check. The renderer cannot choose a feed,
  start setup or update the standalone HUD.
- Minimal settings persistence (`hud_settings.json`) limited to pill needs.

## Cut

- Top bar / title-bar HUD panel and menus — removed; only the pill in chat stays.
- Provider gateway (`provider_gateway_enabled`) — permanently off. The gateway
  rewrites Codex `config.toml` providers to `127.0.0.1:57324` and keeps its own
  backup/restore; that conflicts with the Tokenplan plugin provider, shim and
  uninstall restore. Two config-rewriting tools overwrite each other (upstream
  PROVIDER_GATEWAY.md says so itself).
- Pricing sync and the OpenAI pricing snapshot as a source of truth.
- Session management/cleanup UI, rest reminder, sponsor assets, PySide desktop
  work bubbles, settings-shell beyond the pill minimum.
- Chinese UI strings: upstream has no i18n; strings are hardcoded in
  `renderer_assets/*.py` (~1,300 UI lines of 4,564 CJK lines repo-wide).
  Replace user-facing strings with Russian; regenerate
  `assets/renderer.bundle.js` via `tools/update_renderer_contract.py --update`.

## Pill requirements (Tokenplan)

- Show remaining weekly and monthly percentages before the model selector.
  Compare rolling seven-day usage to the server's weekly limit and period
  usage to 100. Floor positive values, with <1% for a positive fraction.
  Missing limits show dashes. Clear old values after account changes.
- Only a confirmed inactive subscription shows the Активировать Токенплан link.
  Open the billing tab and leave checkout to the user.
- The collector reads the plugin credential locally. The API key never reaches
  renderer JS. Refresh without a model turn.

## Maintenance

- Track upstream tags of `fengbuming/codex-usage-hud`; rebase the minimal
  RU + collector + strip patches onto each release.
- Regenerate the renderer bundle, run `tools/run_validation.py`.
- Build: `tools/build_exe.py` (PyInstaller) + `tools/build_installer.py`
  (Inno Setup 6). Re-test injection on new Codex Desktop builds (DOM/CDP
  breakage is the main upstream churn).

## Status

Implemented 2026-12-16 (T-CDTP-16): pill-only composer-footer RU Tokenplan
pill with collector; gateway/proxy/pricing-sync/sponsor stubbed to passthrough
semantics (gateway forced off in config load, desktop bubbles disabled via
config), feature tests removed. Dormant renderer fragments (settings shell,
session cleanup, background usage) remain in the bundle but are unreachable
from the pill UI; deeper deletion is deferred maintenance. Live-verified on
Codex Desktop 26.1212.4238.

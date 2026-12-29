# Tokenplan fork of codex-usage-hud

Base: `fengbuming/codex-usage-hud` release **v1.7.1** (commit `5a97ea8`), MIT License.
This branch (`tokenplan-pill`) is the Tokenplan integration branch. It is consumed
by `stgmt/codex-desktop-tokenplan-plugin` as the `hud/` git submodule, pinned to
this branch. Decisions are recorded in the Tokenplan repository
(`balancer-bpmn/codex-desktop-tokenplan-plugin.bpmn`, `contracts.json`:
DEC-CODEX-HUD-FORK, T-CDTP-16/17/18).

## Goal

Ship the subscription panel **inside** the Tokenplan Codex plugin. Windows
users open their existing Codex application, including from the taskbar.

## Keep

- The Windows installer starts the ordinary Desktop application once. On
  later launches its configured app-server adapter starts the same panel in
  observation mode for one Desktop process. Another launch must validate
  its own profile before showing account information. An observer never
  opens or closes Desktop. The Windows control
  uses UI Automation button geometry to fit the free space in the composer.
  Keep the control owned by the active Codex window. Hide on uncertain layout,
  focus loss, minimize and exit. Never show a separate startup or retry prompt.
  Preserve existing chats and minimized windows.
- Single-line status and Tokenplan account gear in the composer footer. The gear opens
  the account menu. The activation button starts device sign-in directly when
  signed out and links to plan selection when signed in without a subscription.
  A click sends an action bound to the displayed session through a private pipe.
  The Windows host confirms logout before invoking the CLI.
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
- Build with `tools/build_exe.py` (Windows .NET Framework and PyInstaller).
  Use the plugin repository's Inno installer. On new Codex Desktop builds
  verify the ordinary app launch, composer layout and account actions.

## Status

Implemented 2026-12-16 (T-CDTP-16): pill-only composer-footer RU Tokenplan
pill with collector; gateway/proxy/pricing-sync/sponsor stubbed to passthrough
semantics (gateway forced off in config load, desktop bubbles disabled via
config), feature tests removed. Dormant renderer fragments (settings shell,
session cleanup, background usage) remain in the bundle but are unreachable
from the pill UI; deeper deletion is deferred maintenance. Live-verified on
Codex Desktop 26.1212.4238.

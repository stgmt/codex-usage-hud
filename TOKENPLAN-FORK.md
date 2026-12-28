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

- Daemon/launcher: starts Codex Desktop with the fixed CDP debug port and
  injects the renderer HUD; reconnect/restart handling.
- Renderer injection transport (CDP publish/apply of the payload snapshot).
- Single-line status in the composer footer.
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

- Place a compact, noninteractive status before the model selector. Match
  the native caption font and colour. Show `week 12% · mo 38%` without a brand,
  account name or expanded card. In tight spaces keep both labelled values.
- Use `weekly.used_percent` and `monthly.used_percent` as supplied by
  `GET /api/client/usage` with `X-Tokenplan-Usage-View: remaining`. Both values
  are shares of the monthly budget. The first is a rolling seven-day period.
  Round down and show `<1%` for a positive value below one. Only the exhausted
  month gets `mo 100% !`.
- Display `Нет подписки` when `account.has_active_subscription` is false and
  dashes when data is unavailable. Never retain another account's readings.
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

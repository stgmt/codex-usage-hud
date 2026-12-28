"""Static raw Renderer layout asset fragment."""

TEXT = r"""
      function resizeEdgesMarkup() {
        return `
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-edge-left" data-action="resize" data-edge="left" aria-hidden="true"></div>
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-edge-right" data-action="resize" data-edge="right" aria-hidden="true"></div>
        `;
      }

      function topExpandedResizeMarkup() {
        return `
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-corner codex-usage-hud-resize-corner-bottom-left" data-action="resize" data-edge="bottom-left" aria-hidden="true"></div>
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-corner codex-usage-hud-resize-corner-bottom-right" data-action="resize" data-edge="bottom-right" aria-hidden="true"></div>
        `;
      }

      function requestExpandedResizeMarkup() {
        return `
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-corner codex-usage-hud-resize-corner-top-left" data-action="resize" data-edge="top-left" aria-hidden="true"></div>
          <div class="codex-usage-hud-resize-zone codex-usage-hud-resize-corner codex-usage-hud-resize-corner-top-right" data-action="resize" data-edge="top-right" aria-hidden="true"></div>
        `;
      }

      function backgroundUsageNotificationMarkup() {
        return ``;
      }

      function settingsButtonMarkup() {
        // The pricing-alert dot mirrors background pricing-sync differences. It
        // stays hidden until the settings domain reports unread changes.
        return `<button class="codex-usage-hud-settings-button" data-action="settings-open" title="设置" aria-label="设置">⚙<span class="codex-usage-hud-settings-alert-dot" data-pricing-settings-dot="true" aria-hidden="true" hidden></span></button>`;
      }

      function panelMarkup(name) {
        return `
          <div class="codex-usage-hud-panel ${PANEL[name].className}" data-panel="${name}" data-expanded="false" role="status" aria-live="polite" aria-atomic="true">
            <div class="codex-usage-hud-collapsed" data-has-settings="false" data-has-badge="false" data-notification-visible="false">
              <a class="codex-usage-hud-main" target="_blank" rel="noopener noreferrer">
                <span class="codex-usage-hud-line" data-field="requestLine"></span>
              </a>
              <span class="codex-usage-hud-output-speed" data-field="outputSpeed" hidden><span data-field="outputSpeedValue"></span><span class="codex-usage-hud-speed-icon" data-field="outputSpeedIcon" role="img"></span></span>
            </div>
          </div>
        `;
      }
"""

__all__ = ["TEXT"]

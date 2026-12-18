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

      function panelMarkup(name, glyph, ariaLabel) {
        const glyphMarkup = glyph ? `<span class="codex-usage-hud-glyph">${glyph}</span>` : "";
        const panelSettingsMarkup = "";  // Tokenplan fork: no settings button on the pill
        const tokenBadgeMarkup = "";
        const updateButtonMarkup = name === "top"
          ? `<button class="codex-usage-hud-update-button" data-action="update-action" title="" aria-label="" hidden>↓</button>`
          : "";
        const leftControlsMarkup = "";
        const backgroundNotificationMarkup = name === "request"
          ? backgroundUsageNotificationMarkup()
          : "";
        return `
          <div class="codex-usage-hud-panel ${PANEL[name].className}" data-panel="${name}" data-expanded="false" role="status" aria-live="polite">
            ${resizeEdgesMarkup()}
            <div class="codex-usage-hud-collapsed" data-has-settings="${name === "top" ? "true" : "false"}" data-has-badge="${name === "request" && composerBadgeEnabled ? "true" : "false"}" data-notification-visible="false">
              ${leftControlsMarkup}
              <button class="codex-usage-hud-main" data-action="toggle" data-has-glyph="${glyph ? "true" : "false"}" aria-label="${ariaLabel}">
                ${glyphMarkup}
                ${name === "top" ? `<span class="codex-usage-hud-progress-strip-viewport"><span class="codex-usage-hud-progress-strip" data-field="topCollapsedProgress"></span></span>` : ""}
                <span class="codex-usage-hud-line" data-field="${name}Line"></span>
              </button>
              ${panelSettingsMarkup}
              ${tokenBadgeMarkup}
              ${name === "request" ? `<span class="codex-usage-hud-output-speed" data-field="outputSpeed" hidden><span data-field="outputSpeedValue"></span><span class="codex-usage-hud-speed-icon" data-field="outputSpeedIcon" role="img"></span></span>` : ""}
              ${backgroundNotificationMarkup}
            </div>
            ${name === "top" ? topExpandedMarkup() : requestExpandedMarkup()}
          </div>
        `;
      }

      function topExpandedMarkup() {
        return `
          <div class="codex-usage-hud-expanded-shell">
            <div class="codex-usage-hud-panel-header" data-action="toggle">
              <div class="codex-usage-hud-title" data-action="toggle">Tokenplan usage</div>
            </div>
            <div class="codex-usage-hud-top-body">
              <section class="codex-usage-hud-top-card">
                <div class="codex-usage-hud-card-head">
                  <div class="codex-usage-hud-card-title">Подписка Tokenplan</div>
                </div>
                <div class="codex-usage-hud-value" data-field="tokenplanPlan"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanWeek"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanMonth"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanPeriod"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanError"></div>
              </section>
            </div>
          </div>
        `;
      }

      function requestExpandedMarkup() {
        return `
          <div class="codex-usage-hud-expanded-shell">
            <button type="button" class="codex-usage-hud-panel-header" data-action="toggle" aria-label="Свернуть Tokenplan">
              <span class="codex-usage-hud-title">Tokenplan</span><span aria-hidden="true">⌄</span>
            </button>
            <div class="codex-usage-hud-top-body">
              <section class="codex-usage-hud-top-card">
                <div class="codex-usage-hud-card-head">
                  <div class="codex-usage-hud-card-title">Подписка Tokenplan</div>
                </div>
                <div class="codex-usage-hud-value" data-field="tokenplanPlan"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanWeek"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanMonth"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanPeriod"></div>
                <div class="codex-usage-hud-value" data-field="tokenplanError"></div>
              </section>
            </div>
            ${requestExpandedResizeMarkup()}
          </div>
        `;
      }
"""

__all__ = ["TEXT"]

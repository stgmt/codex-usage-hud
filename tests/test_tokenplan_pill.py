from playwright.sync_api import sync_playwright

from codex_usage_hud.renderer_bundle import read_renderer_template


def test_pill_disappears_in_settings_and_returns_with_composer():
    # РИСК: проверяем смену экранов на фрагменте разметки, не навигацию Codex.
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('<main></main><div id="hud"><div data-panel="request">Tokenplan</div></div>')
        page.add_style_tag(content=css.replace('${rootId}', 'hud'))
        pill = page.locator('[data-panel="request"]')
        for markup, shown in [('<div class="ProseMirror" contenteditable="true"></div>', True),
                              ('<input type="search"><textarea></textarea>', False),
                              ('<div hidden class="_ComposerLayoutRoot_a"><div class="ProseMirror" contenteditable="true"></div></div>', False),
                              ('<div class="composer-footer" style="display:none"></div>', False),
                              ('<div style="display: none;"><div class="_ComposerLayoutRoot_a"><div class="ProseMirror" contenteditable="true"></div></div></div>', False),
                              ('<div class="ProseMirror" contenteditable="true"></div>', True)]:
            page.locator('main').evaluate('(node, html) => node.innerHTML = html', markup)
            assert pill.is_visible() is shown
        browser.close()


def test_remaining_percent_and_rolling_week_never_imply_a_reset():
    # РИСК: фрагмент интерфейса в Chromium с данными тестового клиента.
    script = read_renderer_template()
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('<a class="codex-usage-hud-main"><span data-field="requestLine"></span></a>')
        page.add_script_tag(content=pill)
        for value, expected in [(0, "100%"), (0.09636667, ">99%"), (0.1, ">99%"), (40, "60%"),
                                (85, "15%"), (99.9, "<1%"), (99.96, "<1%"), (100, "0%"), (101, "0%")]:
            page.evaluate("v => renderTokenplanPill(document, {tokenplan:{available:true,weekly:{usedPercent:20,limitPercent:50},monthly:{usedPercent:v}}})", value)
            assert page.locator("a").get_attribute("aria-label") == (
                f"Tokenplan · Осталось {expected} месячного бюджета. За последние 7 дней потрачено 20% месячного бюджета.")
            assert page.locator(".tokenplan-full").inner_text() == "Tokenplan · Осталось " + expected
        browser.close()


def test_pill_is_borderless_centered_and_clear_of_footer_neighbours():
    # РИСК: композер собран из кнопок-подложек, без настоящего Codex.
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1024, 'height': 200})
        page.set_content('''<div class="ProseMirror" contenteditable="true"></div>
          <div style="position:relative;height:40px">
            <button id="left" style="position:absolute;left:0;top:6px;width:160px;height:28px">Full access</button>
            <div id="hud">
              <div id="panel" data-panel="request" data-expanded="false" style="position:absolute;top:4px;height:32px">
                <div class="codex-usage-hud-collapsed"><a class="codex-usage-hud-main">
                  <span class="codex-usage-hud-line" data-field="requestLine"></span></a></div></div></div>
            <button id="model" style="position:absolute;right:0;top:6px;width:180px;height:28px">deepseek-flash Medium</button>
          </div>''')
        page.add_style_tag(content='''* {box-sizing:border-box;font:12px system-ui;white-space:nowrap}
          .codex-usage-hud-main {display:grid;grid-template-columns:minmax(0,1fr)}
          .codex-usage-hud-line {overflow:hidden;text-overflow:ellipsis;min-width:0}
          .codex-usage-hud-collapsed {display:grid}''' + css.replace('${rootId}', 'hud'))
        page.add_style_tag(content='@layer host { [hidden] {display:none !important} }')
        page.add_script_tag(content=pill)
        page.evaluate('renderTokenplanPill(document, {tokenplan:{available:true,weekly:{usedPercent:99.9},monthly:{usedPercent:100}}})')
        main = page.locator('.codex-usage-hud-main')
        panel = page.locator('#panel')
        left = page.locator('#left').bounding_box()
        model = page.locator('#model').bounding_box()
        for width in (320, 240, 200, 144, 120):
            panel.evaluate('(n,w) => {n.style.width=w+"px";n.style.left=(828-w)+"px"}', width)
            box, pbox = main.bounding_box(), panel.bounding_box()
            assert abs((box['x']+box['width']/2) - (pbox['x']+pbox['width']/2)) <= 3, (width, box, pbox)
            assert abs((box['y']+box['height']/2) - (pbox['y']+pbox['height']/2)) <= 3, (width, box, pbox)
            assert box['x'] >= left['x']+left['width'] and box['x']+box['width'] <= model['x'], (width, box)
            style = main.evaluate('n => {const s=getComputedStyle(n);return [s.backgroundColor,s.borderTopWidth]}')
            assert style[0] in ('rgba(0, 0, 0, 0)', 'transparent') and style[1] == '0px', (width, style)
            text = main.inner_text()
            assert "0%" in text
            assert ("Tokenplan" if width >= 190 else "TP") in text
        browser.close()


def test_tokenplan_never_targets_native_menubar():
    # РИСК: Chromium воспроизводит меню Electron, но не полный запуск Codex.
    script = read_renderer_template()
    start = script.index('function codexDesktopApplicationMenu()')
    finder = script[start:script.index('function ensureCodexCliQuickLaunchMenuStyle()', start)]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_script_tag(content="const rootId = 'hud';" + finder)
        for trigger in ['id="application-menu-trigger-file"', 'role="menuitem" aria-haspopup="menu"']:
            page.evaluate('(html) => document.body.innerHTML = html',
                          f'<div role="menubar"><button {trigger}>File</button></div>')
            assert page.evaluate('codexDesktopApplicationMenu() === null')
        browser.close()


def test_pill_fits_native_model_gap_when_sidebar_opens():
    # РИСК: размеры из Codex 840x600, DOM ограничен строкой кнопок.
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 840, 'height': 600})
        page.set_content('''<div class="ProseMirror" contenteditable="true"></div><div id="hud">
          <div data-panel="request" data-expanded="false" style="position:fixed;left:403px;width:144px">
            <div class="codex-usage-hud-collapsed"><a class="codex-usage-hud-main">
              <span class="codex-usage-hud-line" data-field="requestLine"></span></a></div></div></div>''')
        page.add_style_tag(content='''* {box-sizing:border-box;font:12px monospace;white-space:nowrap}
          [data-panel] {backdrop-filter:blur(12px)}
          .codex-usage-hud-main {display:grid;grid-template-columns:minmax(0,1fr)}
          .codex-usage-hud-line {overflow:hidden; text-overflow:ellipsis;min-width:0}
          .codex-usage-hud-collapsed {display:grid;padding:4px 7px 4px 8px}''' + css.replace('${rootId}', 'hud'))
        page.add_style_tag(content='@layer host { [hidden] {display:none !important} }')
        page.add_script_tag(content=pill)
        for data in [
            {"error": "401"}, {}, {"error": "Нет активной подписки"},
            {"available": True, "billingSource": "wallet", "walletUnits": 199.969028},
            {"available": True, "weekly": {"usedPercent": 99.9}, "monthly": {"usedPercent": 99.96}},
        ]:
            page.evaluate("tp => renderTokenplanPill(document, {tokenplan: tp})", data)
            for width in (375, 240, 190, 180, 154, 144, 120, 116, 95, 72, 64, 54, 375):
                page.locator('[data-panel]').evaluate('(n,w) => n.style.width = w + "px"', width)
                main = page.locator(".codex-usage-hud-main")
                assert ("Tokenplan" if width >= 190 else "TP") in main.inner_text()
                assert main.inner_text().strip()
                assert page.locator('[data-panel]').evaluate('n=>getComputedStyle(n).backdropFilter') == 'none'
                assert page.locator('[data-field=requestLine]').evaluate('n=>n.scrollWidth <= n.clientWidth'), (width,main.inner_text())
                assert 'Tokenplan' in main.get_attribute('aria-label')
                assert main.evaluate('(n,w) => n.getBoundingClientRect().right <= 403+w && n.scrollWidth <= n.clientWidth', width)
        browser.close()


def test_tiny_pill_keeps_brand_and_changing_balance_in_both_themes():
    # РИСК: границы слота и цвета Codex заданы в тестовом DOM, без запуска Desktop.
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('''<div class="ProseMirror" contenteditable="true"></div><div id="hud">
          <div data-panel="request" data-expanded="false">
            <div class="codex-usage-hud-collapsed"><a class="codex-usage-hud-main">
              <span class="codex-usage-hud-line" data-field="requestLine"></span></a></div>
          </div></div>''')
        page.add_style_tag(content='''* {box-sizing:border-box}
          body {background:#f7f8fb; color:#171717}
          @media (prefers-color-scheme: dark) { body {background:#0f0f11; color:#e3e4e6} }
          .codex-usage-hud-collapsed {display:grid}''' + css.replace('${rootId}', 'hud'))
        page.add_script_tag(content=pill)
        line = page.locator('[data-field=requestLine]')
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (54, 64, 72, 120, 240, 320):
                page.locator('[data-panel]').evaluate('(n,w) => n.style.width = w + "px"', width)
                for units, exact in [
                    (1000.02, "1000"), (1000.01, "1000"), (1000, "1000"), (999.99999, "999"),
                    (199.969028, "199"), (199.968942, "199"), (10000.01, "10000"),
                    (0.000001, "<1"), (0.99, "<1"), (0, "0"), (None, "60%"),
                ]:
                    compact = exact
                    if units is None:
                        data = {"available": True, "weekly": {"usedPercent": 20}, "monthly": {"usedPercent": 40}}
                        expected = "Tokenplan · Осталось " + exact if width >= 240 else "TP · Ост. " + compact
                    else:
                        data = {"available": True, "billingSource": "wallet", "walletUnits": units}
                        expected = "Tokenplan · Кошелёк " + exact + " ед." if width >= 240 else "TP · " + compact + " ед."
                    if width < 116:
                        expected = "TP " + compact
                    page.evaluate("tp => renderTokenplanPill(document, {tokenplan: tp})", data)
                    assert line.inner_text() == expected, (theme, width, units)
                    label = line.locator("..").get_attribute("aria-label") or ""
                    if units is not None:
                        assert label == f"Tokenplan · В кошельке осталось {exact} ед."
                    assert line.locator(".tokenplan-pill-name:visible").inner_text() == expected.split()[0]
                    assert line.evaluate('''n => {
                      const range = document.createRange();
                      range.selectNodeContents(n);
                      const text = range.getBoundingClientRect(), box = n.closest('[data-panel]').getBoundingClientRect();
                      return n.scrollWidth <= n.clientWidth && text.width > 0 && text.left >= box.left && text.right <= box.right;
                    }'''), (theme, width, expected)
        browser.close()


def test_no_stale_amount_or_action_after_identity_switch():
    # РИСК: смена состояний панели без живого ключа и сети.
    script = read_renderer_template()
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('<a class="codex-usage-hud-main"><span data-field="requestLine"></span></a>')
        page.add_script_tag(content=pill)
        main = page.locator("a")
        for data, expected, link in [
            ({"available": True, "billingSource": "wallet", "walletUnits": 199.969028}, "Кошелёк 199 ед.", None),
            ({"error": "Нет активной подписки"}, "Проверить баланс", "https://tokenplan.aipomogator.ru/wallet"),
            ({"error": "Tokenplan: ключ отклонён (401)"}, "Войти через установщик", None),
            ({"error": "Tokenplan: шлюз недоступен"}, "Нет связи", None),
            (None, "Нет данных", None),
        ]:
            page.evaluate("tp => renderTokenplanPill(document,{tokenplan:tp})", data)
            assert expected in main.inner_text()
            assert main.get_attribute("href") == link
            if not (data or {}).get("available"):
                assert "199" not in main.inner_text() + main.get_attribute("aria-label")
        browser.close()

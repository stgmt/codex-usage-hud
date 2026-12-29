from playwright.sync_api import sync_playwright

from codex_usage_hud.renderer_bundle import read_renderer_template
from codex_usage_hud.renderer_catalog import renderer_hud_script_with_model_catalog
from codex_usage_hud.renderer_payloads import payload_domains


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


def _usage(week, month):
    return {"available": True, "weekly": {"usedPercent": week, "limitPercent": 50},
            "monthly": {"usedPercent": month, "limitPercent": 100}}


def _composer(page, theme="dark"):
    # РИСК: размеры строки воспроизводим в Chromium без реального окна Codex.
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    page.set_content("""<div class="ProseMirror" contenteditable="true"></div>
        <button id="left">Full access</button><button id="model">Select model</button>
        <div id="hud"><div data-panel="request" data-expanded="false" role="status">
          <div class="codex-usage-hud-collapsed"><span class="codex-usage-hud-main">
            <span class="codex-usage-hud-line" data-field="requestLine"></span>
          </span></div></div></div>""")
    page.add_style_tag(content="""* {box-sizing:border-box;font:inherit;white-space:nowrap}
      html {font:13px 'Segoe UI',system-ui}
      #hud {--tp-size:13px;--tp-weight:500;--tp-family:'Segoe UI',system-ui}
      #left,#model,[data-panel] {position:absolute;top:80px;height:32px}
      #left {width:160px;left:8px} #model {left:720px}
      [data-panel] {right:136px;width:320px}
      .codex-usage-hud-collapsed {display:grid}
      .codex-usage-hud-line {overflow:hidden; text-overflow:ellipsis}
    """ + css.replace('${rootId}', 'hud'))
    page.locator('#hud').evaluate('(n, theme) => n.dataset.themeVariant=theme', theme)
    page.add_script_tag(content=pill)


def _show(page, usage):
    page.evaluate('tp => renderTokenplanPill(document, {tokenplan: tp})', usage)
    return page.locator('.codex-usage-hud-main')


def test_direct_percentages_floor_and_warn_only_for_exhausted_month():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 840, "height": 600})
        _composer(page)
        for week, month, expected in [
            (0, 0, "нед. 100% · мес. 100%"),
            (0.008, 0.02, "нед. 99% · мес. 99%"),
            (12.99, 38.8, "нед. 74% · мес. 61%"),
            (20, 40, "нед. 60% · мес. 60%"),
            (50, 99.999, "нед. 0% · мес. <1%"),
            (100, 99.9, "нед. 0% · мес. <1%"),
            (50, 100, "нед. 0% · мес. 0%"),
            (20, 101, "нед. 60% · мес. 0%"),
        ]:
            main = _show(page, _usage(week, month))
            assert main.inner_text() == expected
            assert main.locator("[data-exhausted]").count() == int(month >= 100) + int(week >= 50)
            if month >= 100:
                assert main.locator("[data-exhausted]").last.inner_text() == "мес. 0%"
        browser.close()


def test_footer_aligns_before_model_and_preserves_both_values_in_narrow_slots():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for theme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 840, "height": 600}, color_scheme=theme)
            _composer(page, theme)
            panel = page.locator("[data-panel]")
            left = page.locator("#left").bounding_box()
            model = page.locator("#model").bounding_box()
            page.evaluate("""() => {
                window.settingsCommandBindingName = "bridge";
                window.ctx = {bindings: {available: () => true}};
            }""")
            for data, full, short in [
                (_usage(12, 38), "нед. 76% · мес. 62%", "н. 76% · м. 62%"),
                (_usage(0, 0), "нед. 100% · мес. 100%", "н. 100% · м. 100%"),
                (_usage(50, 99.9), "нед. 0% · мес. <1%", "н. 0% · м. <1%"),
                ({"error": "Нет подписки"}, "Активировать Токенплан", "Активировать"),
                ({}, "нед. — · мес. —", "н. — · м. —"),
            ]:
                main = _show(page, dict(data, authState="signedIn", sessionKey="a", canLogout=True))
                for width in (375, 240, 190, 180, 175, 172, 171, 160, 154, 144, 130, 120, 95, 72, 64, 54, 32, 375):
                    panel.evaluate('(n,w) => { n.style.width=w+"px"; fitTokenplanInline(n) }', width)
                    info = (theme, width, main.inner_text())
                    assert main.inner_text() in (full, short, ""), info
                    if width >= 240:
                        assert main.inner_text() == full, info
                    if main.inner_text() == short:
                        assert panel.evaluate("""p => {
                            p.dataset.tpFit = 'full';
                            const line = p.querySelector('[data-field=requestLine]');
                            const main = line.parentElement;
                            const overflow = line.scrollWidth > line.clientWidth || main.scrollWidth > main.clientWidth;
                            p.dataset.tpFit = 'short';
                            return overflow;
                        }"""), info
                    if width >= 160:
                        assert main.inner_text(), info
                    if width <= 64:
                        assert main.inner_text() == "", info
                    box = main.bounding_box()
                    assert box["x"] > left["x"] + left["width"], info
                    assert abs(box["x"]+box["width"]-model["x"]+16) <= 1, info
                    assert box["width"] <= width and box["height"] <= 32, info
                    for node in [main, main.locator('[data-field=requestLine]')]:
                        assert node.evaluate('n=>n.scrollWidth<=n.clientWidth && n.scrollHeight<=n.clientHeight'), info
            page.close()
        browser.close()


def test_native_inline_controls_follow_model_text_and_live_footer_width():
    # РИСК: действующий HUD в Chromium на макете строки Codex. Размеры
    # кнопок задаёт тест, реальные привязки и обработчики берём из bundle.
    script = renderer_hud_script_with_model_catalog([], template=read_renderer_template())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for theme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 570, "height": 360}, color_scheme=theme)
            page.set_default_timeout(3000)
            page.route("**/*", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body="""
              <main class="_ComposerLayoutRoot_test">
                <div class="ProseMirror" contenteditable="true"></div>
                <div class="composer-footer">
                  <button>+</button><button id="permissions">⛉</button>
                  <button id="model"><span class="truncate whitespace-nowrap">GPT-6.3 Astra Extra High</span></button>
                  <button>♩</button><button id="send">↑</button>
                </div>
              </main>"""))
            page.goto("http://127.0.0.1/")
            page.add_style_tag(content="""
              * {box-sizing:border-box}
              body {color:#e0e0e0; background:#19191b; font:500 14px/20px "Segoe UI"; letter-spacing:.1px}
              main {height:122px; position:fixed; left:1px; right:1px; bottom:18px;
                    border-radius:26px; padding:12px; background:#353535}
              .ProseMirror {height:65px}
              .composer-footer {display:flex; align-items:center}
              button {width:32px; height:32px; display:inline-flex; align-items:center; justify-content:center;
                      font:inherit; letter-spacing:inherit; color:inherit; padding:0; border:none;
                      background:none; white-space:nowrap}
              a:hover {text-decoration:underline}
              #permissions {width:36px}
              #model {margin-left:auto; width:201px}
              #model .truncate {color:rgba(128,128,128,0.65)}
              #send {margin-left:4px}
              @media (prefers-color-scheme:light) {body{color:#222;background:#fafafa} main{background:#eee}}
            """)
            page.evaluate("() => {window.commands=[]; window.codexUsageHudSettingsCommand=msg=>commands.push(JSON.parse(msg))}")
            page.add_script_tag(content=script)
            panel = page.locator('[data-panel="request"]')
            gear = panel.get_by_role("button", name="Настройки Токенплана")
            line = panel.locator('[data-field="requestLine"]')
            model = page.locator("#model")
            title = "Активировать Токенплан"
            active = dict(authState="signedIn", sessionKey="a", canLogout=True)

            def update(data):
                domains = payload_domains({"theme": {"variant": theme}, "tokenplan": data})
                assert page.evaluate("d => window.__codexUsageHudUpdate({payloadDomains: d})", domains)

            def wait_slot(width):
                page.wait_for_function(
                    "w => document.querySelector('[data-panel=request]')?.clientWidth === w", arg=width,
                )

            def assert_aligned():
                # The native caption, text and icon must share one centre and font.
                style = """n => {const s=getComputedStyle(n); return [s.fontFamily,s.fontSize,
                    s.fontWeight,s.lineHeight,s.letterSpacing,s.color,s.textDecorationLine]}"""
                native = model.locator("span")
                caption = native.bounding_box()
                for el in [line, gear, gear.locator("svg")]:
                    rect = el.bounding_box()
                    assert abs(rect["y"] + rect["height"]/2 - caption["y"] - caption["height"]/2) <= 1
                    assert rect["x"] + rect["width"] <= model.bounding_box()["x"]
                    assert rect["x"] >= page.locator("#permissions").bounding_box()["x"] + 36
                expected = native.evaluate(style)
                expected[5] = page.locator(".ProseMirror").evaluate("n => getComputedStyle(n).color")
                assert line.evaluate(style) == expected
                assert gear.evaluate("n => getComputedStyle(n).color") == expected[5]
                assert line.evaluate("n => n.scrollWidth <= n.clientWidth && n.scrollHeight <= n.clientHeight")
                assert line.bounding_box()["x"] + line.bounding_box()["width"] <= gear.bounding_box()["x"]
                assert gear.bounding_box()["width"] == gear.bounding_box()["height"] == 28
                assert gear.locator("svg").bounding_box()["width"] == 16

            update(dict(active, error="Нет подписки"))
            link = line.get_by_role("link", name=title)
            for width in (175, 160, 169, 171, 172, 179, 180, 320, 175):
                page.set_viewport_size({"width": 395 + width, "height": 360})
                wait_slot(width)
                assert link.inner_text() == (title if width == 320 else "Активировать")
                assert link.get_attribute("title") == title
                assert link.get_attribute("href") == "https://tokenplan.aipomogator.ru/#plans"
                assert_aligned()
            link.hover()
            assert link.evaluate("n => getComputedStyle(n).textDecorationLine") == "none"
            page.wait_for_function("() => getComputedStyle(document.querySelector('.tokenplan-buy')).backgroundColor !== 'rgba(0, 0, 0, 0)'")
            gear.focus()
            page.keyboard.press("Shift+Tab")
            assert link.evaluate("n => n.matches(':focus-visible') && getComputedStyle(n).outlineStyle !== 'none'")
            page.keyboard.press("Tab")
            assert gear.evaluate("n => n.matches(':focus-visible') && getComputedStyle(n).outlineStyle !== 'none'")
            # A longer model label reduces the gap without a window resize.
            model.evaluate("""m => {m.style.width='311px';m.firstChild.textContent='Tokenplan · DeepSeek V4.1 Flash 1214 High'}""")
            wait_slot(65)
            assert not line.is_visible()
            gear.click()
            assert panel.get_by_role("menu").get_by_role("link", name=title).is_visible()
            page.keyboard.press("Escape")
            model.evaluate("""m => {m.style.width='201px';m.firstChild.textContent='GPT-6.3 Astra Extra High'}""")
            wait_slot(175)
            update(dict(active, **_usage(12, 38)))
            assert line.inner_text() in ("нед. 76% · мес. 62%", "н. 76% · м. 62%")
            assert_aligned()
            # A theme transition can finish after the renderer has positioned
            # the footer. Neither the slot nor the usage payload changes.
            page.add_style_tag(content="""
                body {transition: color 350ms linear}
                html[data-theme=contrast] body {color: rgb(40, 73, 110)}
            """)
            for mode in ("contrast", theme):
                page.evaluate("""async mode => {
                    document.documentElement.dataset.theme = mode;
                    await Promise.all(document.body.getAnimations().map(a => a.finished));
                }""", mode)
                assert_aligned()
                assert "76%" in line.inner_text() and "62%" in line.inner_text()
            page.add_style_tag(content=".ProseMirror {color:var(--color-text-foreground, inherit)}")
            for ink in ("#eeeedd", "#222233", ""):
                page.evaluate("ink => document.documentElement.style.setProperty('--color-text-foreground', ink)", ink)
                assert_aligned()
            update(dict(authState="signedOut", sessionKey="b", canLogout=False))
            login = line.get_by_role("button", name=title)
            assert login.inner_text() == "Активировать"
            assert_aligned()
            login.press("Enter")
            assert page.evaluate("commands.map(c=>c.action)") == ["tokenplanLogin"]
            page.close()
        browser.close()


def test_no_stale_usage_or_action_after_identity_switch():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 840, "height": 600})
        _composer(page)
        for data, expected in [
            (_usage(11, 33), "нед. 78% · мес. 67%"),
            (_usage(22, 44), "нед. 56% · мес. 56%"),
            ({"error": "Нет подписки"}, "Активировать Токенплан"),
            (_usage(12, 100), "нед. 76% · мес. 0%"),
            ({"error": "ключ отклонён (401)"}, "нед. — · мес. —"),
            ({"error": "шлюз недоступен"}, "нед. — · мес. —"),
            (None, "нед. — · мес. —"),
        ]:
            main = _show(page, data)
            assert main.inner_text() == expected
            link = main.locator("a")
            if expected == "Активировать Токенплан":
                assert link.get_attribute("href") == "https://tokenplan.aipomogator.ru/#plans"
                link.click(trial=True, timeout=1500)
            else:
                assert link.count() == 0
            if not (data or {}).get("available"):
                assert "%" not in page.get_by_role("status").get_attribute("aria-label")
        browser.close()


def test_account_menu_dispatch_and_identity_change():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for theme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 840, "height": 600})
            _composer(page, theme)
            page.evaluate("""() => {
              window.settingsCommandBindingName = "bridge";
              window.messages = [];
              window.ctx = {lifecycle: {timeout: (owner, callback, delay) => window.setTimeout(callback, delay),
                clearTimeout: id => window.clearTimeout(id)}, bindings:{available: () => true,
                send: (name, data) => messages.push([name, data])}};
            }""")
            active = dict(_usage(0, 0), authState="signedIn", sessionKey="a", canLogout=True)
            main = _show(page, active)
            gear = page.get_by_role("button", name="Настройки Токенплана")
            menu = page.get_by_role("menu")
            for width in (32, 54, 64):
                panel = page.locator("[data-panel]")
                panel.evaluate("(p,w) => p.style.width=w+'px'", width)
                for data, action in [(active, "Выйти из Токенплана"),
                                     (dict(active, error="Нет подписки"), "Выйти из Токенплана"),
                                     (dict(authState="signedOut", sessionKey="b", canLogout=False), "Войти в Токенплан")]:
                    _show(page, data)
                    gear.click(timeout=2000)
                    assert menu.get_by_role("menuitem").inner_text() == action
                    if data.get("error"):
                        link = menu.get_by_role("link")
                        assert link.inner_text() == "Активировать Токенплан"
                        assert link.get_attribute("href") == "https://tokenplan.aipomogator.ru/#plans"
                    if data is active:
                        assert "100%" in menu.inner_text()
                    assert menu.evaluate("m => [...m.children].every(c => !c.offsetWidth || parseFloat(getComputedStyle(c).fontSize) >= 12)")
                    page.keyboard.press("Escape")
            panel.evaluate("p => p.style.width='320px'")
            _show(page, active)
            gear.click(timeout=2000)
            assert menu.is_visible()
            gear.click()
            assert not menu.is_visible()
            gear.press("Enter")
            page.keyboard.press("Escape")
            assert not menu.is_visible()
            gear.click()
            page.locator("#model").click()
            assert not menu.is_visible()
            gear.click()
            signed_out = dict(authState="signedOut", sessionKey="b", canLogout=False)
            _show(page, signed_out)
            assert main.inner_text() == "Активировать Токенплан" and not menu.is_visible()
            assert page.evaluate("messages") == []
            activate = main.get_by_role("button", name="Активировать Токенплан")
            assert main.locator("a").count() == 0
            activate.evaluate("node => node.click()")
            assert page.evaluate("messages") == []
            activate.click(timeout=1500)
            assert not menu.is_visible()
            assert page.evaluate("messages.map(([, msg]) => msg.action)") == ["tokenplanLogin"]
            assert activate.is_disabled()
            _show(page, signed_out)
            assert activate.is_disabled()
            # A quick failure can skip the intermediate busy snapshot.
            _show(page, dict(signed_out, sessionKey="retry", authState="error", authMessage="Вход отменён"))
            menu.get_by_text("Вход отменён").wait_for(timeout=2000)
            assert activate.is_enabled()
            page.keyboard.press("Escape")
            _show(page, dict(signed_out, authState="busy"))
            gear.click()
            assert menu.get_by_role("menuitem").is_disabled()
            _show(page, dict(active, error="Нет подписки"))
            assert main.get_by_role("link").inner_text() == "Активировать Токенплан"
            gear.click()
            menu.get_by_text("Выйти из Токенплана").click()
            error = dict(signed_out, authState="error", sessionKey="c", authMessage="Отзыв ключа не подтверждён.")
            _show(page, error)
            menu.get_by_text(error["authMessage"]).wait_for(timeout=2000)
            page.keyboard.press("Escape")
            _show(page, error)
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(resolve))")
            assert not menu.is_visible()
            # Same visible label, different action. Neither the old href nor
            # the previous account command may survive the transition.
            for state in [dict(active, error="Нет подписки"), signed_out]:
                _show(page, state)
                assert main.inner_text() == "Активировать Токенплан"
                gear.click()
                if state["canLogout"]:
                    assert main.get_by_role("link").get_attribute("href") == "https://tokenplan.aipomogator.ru/#plans"
                    assert main.locator("button.tokenplan-buy").count() == 0
                    assert menu.locator("a").count() == 1
                else:
                    assert panel.locator("a").count() == 0
                    assert activate.is_enabled()
                    menu.get_by_text("Войти в Токенплан").click(timeout=1500)
                page.keyboard.press("Escape")
            commands = page.evaluate("messages")
            assert len(commands) == 3
            for (name, data), action, key in zip(commands, ["tokenplanLogin", "tokenplanLogout", "tokenplanLogin"], ["b", "a", "b"]):
                assert name == "bridge" and data["action"] == action and data["sessionKey"] == key
                assert set(data) == {"id", "createdAt", "action", "sessionKey"}
            # A server denial can change canLogout without changing the file.
            _show(page, dict(active, sessionKey="b", error="Нет подписки"))
            assert main.get_by_role("link").is_visible()
            gear.click()
            menu.get_by_text("Выйти из Токенплана").click(timeout=1500)
            _show(page, signed_out)
            activate.press("Enter", timeout=1500)
            assert page.evaluate("messages.slice(-2).map(([,d]) => d.action)") == ["tokenplanLogout", "tokenplanLogin"]
            page.close()
        browser.close()

def test_activation_recovers_from_missing_listener_without_replaying():
    # РИСК: JS-функция доступна, но команда не дошла до обработчика CDP.
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 840, "height": 600})
        _composer(page)
        page.clock.install()
        page.evaluate("""() => {
          window.calls = 0;
          window.settingsCommandBindingName = "bridge";
          window.ctx = {lifecycle: {timeout: (owner, cb, ms) => window.setTimeout(cb, ms),
            clearTimeout: id => window.clearTimeout(id)}, bindings: {
            available: () => true, send: () => { calls++; return true; }
          }};
        }""")
        out = dict(authState="signedOut", sessionKey="a", canLogout=False)
        main = _show(page, out)
        activate = main.get_by_role("button", name="Активировать Токенплан")
        menu = page.get_by_role("menu")
        activate.click(timeout=1500)
        assert activate.is_disabled()
        page.clock.fast_forward(15_000)
        _show(page, out)
        assert activate.is_enabled()
        assert menu.is_visible() and "Повторите" in menu.inner_text()
        assert page.evaluate("calls") == 1
        page.keyboard.press("Escape")
        page.evaluate("() => { ctx.bindings.send = () => { calls++; throw Error('private data'); }; }")
        activate.click(timeout=1500)
        assert activate.is_enabled() and menu.is_visible()
        assert "Повторите" in menu.inner_text() and "private data" not in menu.inner_text()
        page.evaluate("() => { ctx.bindings.send = () => { calls++; return true; }; }")
        menu.get_by_role("menuitem").click(timeout=1500)
        _show(page, dict(out, authState="busy"))
        page.clock.fast_forward(90_000)
        assert not menu.is_visible() and page.evaluate("calls") == 3
        assert main.inner_text() == "Подождите…"
        _show(page, dict(_usage(0, 0), authState="signedIn", sessionKey="b", canLogout=True))
        assert not menu.is_visible() and "нед." in main.inner_text()
        browser.close()

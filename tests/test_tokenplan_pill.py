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


def test_pill_distinguishes_first_charge_zero_and_missing_subscription():
    # РИСК: проверяем разметку и подпись индикатора на фрагменте окна Codex.
    script = read_renderer_template()
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('<button><span data-field="requestLine"></span></button>')
        page.add_script_tag(content=pill)
        for value, expected in [(0, "0"), (100/15_000_000, "<0.1"), (0.0999, "<0.1"), (0.1, "0.1")]:
            page.evaluate("v => renderTokenplanPill(document, {tokenplan:{available:true,weekly:{usedPercent:v},monthly:{usedPercent:v}}})", value)
            assert page.locator("button").get_attribute("aria-label") == f"Tokenplan · нед. {expected}% · мес. {expected}%"
            for size in ["full", "short", "mini"]:
                assert page.locator(".tokenplan-" + size).text_content().count(expected + "%") == 2
        page.evaluate("renderTokenplanPill(document, {tokenplan:{available:false,error:'Нет активной подписки'}})")
        assert page.locator("button").get_attribute("aria-label") == "Tokenplan · нет подписки"
        assert "%" not in page.locator("button").text_content()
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
                <div class="codex-usage-hud-collapsed"><button class="codex-usage-hud-main">
                  <span class="codex-usage-hud-line" data-field="requestLine"></span></button></div></div></div>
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
            if width >= 240:
                assert 'Tokenplan' in text and 'нед.' in text and 'мес.' in text
            elif width >= 170:
                assert 'Tokenplan' in text and '99.9%' in text and 'нед.' not in text
            else:
                assert '99.9%' in text and 'нед.' not in text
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
            <div class="codex-usage-hud-collapsed"><button class="codex-usage-hud-main">
              <span class="codex-usage-hud-line" data-field="requestLine"></span></button></div></div></div>''')
        page.add_style_tag(content='''* {box-sizing:border-box;font:12px monospace;white-space:nowrap}
          [data-panel] {backdrop-filter:blur(12px)}
          .codex-usage-hud-main {display:grid;grid-template-columns:minmax(0,1fr)}
          .codex-usage-hud-line {overflow:hidden; text-overflow:ellipsis;min-width:0}
          .codex-usage-hud-collapsed {display:grid;padding:4px 7px 4px 8px}''' + css.replace('${rootId}', 'hud'))
        page.add_style_tag(content='@layer host { [hidden] {display:none !important} }')
        page.add_script_tag(content=pill)
        for data, short, full in [({'error': '401'}, 'нужен вход', 'Tokenplan'),
                                  ({}, 'нет данных', 'Tokenplan'),
                                  ({'available': True, 'weekly': {'usedPercent': 99.9},
                                    'monthly': {'usedPercent': 100}}, '99.9%', 'нед.')]:
            page.evaluate('tp => renderTokenplanPill(document, {tokenplan: tp})', data)
            for width, expected in [(375, full), (144, short), (375, full)]:
                page.locator('[data-panel]').evaluate('(n,w) => n.style.width = w + "px"', width)
                button = page.locator('button')
                assert expected in button.inner_text()
                assert page.locator('[data-panel]').evaluate('n=>getComputedStyle(n).backdropFilter') == 'none'
                assert page.locator('[data-field=requestLine]').evaluate('n=>n.scrollWidth <= n.clientWidth')
                assert 'Tokenplan' in button.get_attribute('aria-label')
                if data.get('available'):
                    assert '100%' in button.inner_text() and '99.9%' in button.get_attribute('aria-label')
                    assert button.locator('.tokenplan-pill-pct-hot:visible').count() == 2
                assert button.evaluate('(n,w) => n.getBoundingClientRect().right <= 403+w && n.scrollWidth <= n.clientWidth', width)
        browser.close()


def test_subscription_card_grows_outside_slot_without_moving_collapsed_pill():
    # РИСК: размеры из гостя, без остальной страницы Codex.
    from codex_usage_hud.renderer_assets.layout_markup import TEXT
    script = read_renderer_template()
    start = script.index('/* Tokenplan fork: single composer pill')
    css = script[start:script.index('#${rootId} .codex-usage-hud-budget-rails', start)]
    geometry = script[script.index('function applyRect('):script.index('function applyRuntimeErrorsPanelState(')]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 840, 'height': 600})
        page.set_content('<div class="composer-footer"></div><main id="hud"></main>')
        page.add_style_tag(content='''[data-panel]{position:fixed;overflow:hidden}
            .codex-usage-hud-expanded-shell{position:relative;width:100%;box-sizing:border-box;padding:5px 8px}
            [data-expanded=true] .codex-usage-hud-collapsed{display:none}''' + css.replace('${rootId}', 'hud'))
        page.add_script_tag(content=TEXT + geometry + '''
          const PANEL = {request:{className:'request'}}, composerBadgeEnabled=false, px=n=>n+'px';
          document.querySelector('main').innerHTML=panelMarkup('request','','Tokenplan');
        ''')
        panel = page.locator('[data-panel=request]')
        for left in (403, 680):
            panel.evaluate('(p,x)=>{p.dataset.expanded="true";applyRect(p,x,398,144,176)}', left)
            card = panel.locator('.codex-usage-hud-expanded-shell').bounding_box()
            assert card['width'] >= 280 and 8 <= card['x'] <= 832 - card['width']
            assert panel.evaluate('p=>getComputedStyle(p).overflow') == 'visible'
            panel.evaluate('p=>p.dataset.expanded="false"')
            assert panel.bounding_box()['width'] == 144 and panel.bounding_box()['x'] == left
        browser.close()


def test_header_title_and_collapse_arrow_use_the_same_theme_as_the_card():
    # РИСК: передаём цвета темы напрямую, не подключаясь к окну Codex.
    from codex_usage_hud.renderer_assets import layout_markup, layout_style

    css = layout_style.TEXT.split('style.textContent = `', 1)[1].split('`;', 1)[0]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('<div class="composer-footer"></div><main id="hud"></main>')
        page.add_style_tag(content=css.replace('${rootId}', 'hud').replace('${requestClass}', 'request'))
        page.add_script_tag(content=layout_markup.TEXT + '''
          const PANEL = {request:{className:'request'}}, composerBadgeEnabled=false;
          document.querySelector('main').innerHTML=panelMarkup('request','','Tokenplan');
        ''')
        header = page.locator('.codex-usage-hud-panel-header')
        for background, text in [('rgb(240, 240, 240)', 'rgb(25, 25, 25)'),
                                 ('rgb(30, 30, 30)', 'rgb(239, 239, 239)')]:
            page.locator('#hud').evaluate('''(root, [surface, text]) => {
              root.style.setProperty('--codex-usage-hud-request-header-surface', surface);
              root.style.setProperty('--codex-usage-hud-request-text', text);
            }''', [background, text])
            assert header.evaluate('n => getComputedStyle(n).backgroundColor') == background
            assert header.locator('span').evaluate_all('nodes => nodes.map(n => getComputedStyle(n).color)') == [text, text]
        browser.close()


def test_keyboard_toggle_returns_focus_to_tokenplan():
    # РИСК: используем разметку и обработчики поставки без геометрии и хранилища Codex.
    from codex_usage_hud.renderer_assets.layout_markup import TEXT
    script = read_renderer_template()
    toggle = script[script.index('if (action.dataset.action !== "toggle") return;'):].split('\n    });', 1)[0]
    escape = script[script.index('if (event.key === "Escape") {\n        const modal = document.getElementById(settingsModalId);'):].split('const modelSelect =', 1)[0]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content('''<style>[data-expanded=false] .codex-usage-hud-expanded-shell,
          [data-expanded=true] .codex-usage-hud-collapsed {display:none}</style><main></main>''')
        page.add_script_tag(content=TEXT + '''
          const PANEL = {request:{className:'request'}}, composerBadgeEnabled=false;
          const root=document.querySelector('main'), settingsModalId='settings';
          function setPanelState() {} function applyPanelToggleGeometry() {} function scheduleLayoutReport() {}
          root.innerHTML=panelMarkup('request','','Tokenplan');
          root.addEventListener('keydown', event=>{''' + escape + '''});
          root.addEventListener('click', event=>{
            const action=event.target.closest('[data-action]');
        ''' + toggle + '});')
        main = page.locator('.codex-usage-hud-main')
        main.focus()
        for key in ('Escape', 'Enter', 'Space'):
            page.keyboard.press('Enter')
            assert page.locator('.codex-usage-hud-panel-header:focus').count() == 1
            page.keyboard.press(key)
            assert main.evaluate('node => node === document.activeElement && node.checkVisibility()')
        browser.close()


def test_pill_clears_previous_subscription_on_denial():
    # РИСК: проверяем код поставляемого рендера в Chromium, не размещение в Codex.
    script = read_renderer_template()
    pill = script[script.index('function renderTokenplanPill('):script.index('function applyCurrentSessionPayload(')]
    budget = script[script.index('function renderTopProgress('):].split('let installed = false;', 1)[0]
    fields = ['requestLine', 'requestLineExpanded', 'tokenplanPlan', 'tokenplanWeek',
              'tokenplanMonth', 'tokenplanPeriod', 'tokenplanError', 'topCollapsedProgress']
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(''.join(f'<div data-field="{field}"></div>' for field in fields))
        page.add_script_tag(content='''
          const ctx = {lifecycle: {frame() {}}}, topClass = 'top';
          function setText(root, field, value) { root.querySelector(`[data-field="${field}"]`).textContent = value; }
          function draw(tokenplan) {
            renderTokenplanPill(document, {tokenplan});
            renderTopProgress(document, {tokenplan});
          }
        ''' + pill + budget)
        page.evaluate('draw({available:true, plan:"Previous",weekly:{usedPercent:17,limitPercent:50},monthly:{usedPercent:41}})')
        assert 'Previous' in page.inner_text('body') and '17%' in page.inner_text('body')
        page.evaluate('draw({available:false,error:"Tokenplan: ключ отклонён (401)"})')
        text = page.inner_text('body')
        assert text.count('Tokenplan · нужен вход') == 2 and '401' in text
        assert 'Previous' not in text and '%' not in text
        page.evaluate('draw(null)')
        assert page.inner_text('body').count('Tokenplan · нет данных') == 2
        browser.close()

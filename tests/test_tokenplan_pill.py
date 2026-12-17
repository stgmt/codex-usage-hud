from playwright.sync_api import sync_playwright

from codex_usage_hud.renderer_bundle import read_renderer_template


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

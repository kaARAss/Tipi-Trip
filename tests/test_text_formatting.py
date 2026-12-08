import asyncio, json, shutil
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from playwright.async_api import async_playwright, expect
from test_admin_cms import Github

ROOT=Path(__file__).resolve().parents[1]
TEXT='🎄 Первая строка\n\n💰 Вторая строка\n🔥 Третья строка\n\nПоследний абзац'
DESC='Краткое описание\n\nНовый абзац'
DETAIL='Полное описание\n\nНовый абзац\nСтрока'
FAQ='Вопросы\n\nОтветы и условия'

async def check_text(el, value):
 await el.wait_for()
 await expect(el).to_have_text(value, timeout=10000)
 await el.evaluate("e=>new Promise((resolve,reject)=>{const end=Date.now()+5000;function check(){if(['pre-wrap','break-spaces'].includes(getComputedStyle(e).whiteSpace))resolve();else if(Date.now()>end)reject(new Error('Missing preserved whitespace: '+e.outerHTML));else requestAnimationFrame(check)}check()})")

async def run(url):
 async with async_playwright() as p:
  b=await p.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox'])
  try:
   for width in (390,1440):
    ctx=await b.new_context(viewport={'width':width,'height':900});page=await ctx.new_page()
    data=json.loads((ROOT/'site-content.json').read_text())
    data['revision']='format-test-revision'
    data['site']['services']['promotions'][0]['text']=TEXT
    data['site']['services']['cards'][0]['desc']=DESC
    data['details'][0]=DETAIL
    data['faq'][0]['blocks'][0][1]=FAQ
    data['labels']['Подробнее']='Подробно\nо нас'
    await ctx.route('**/site-content.json',lambda r:r.fulfill(content_type='application/json',body=json.dumps(data)))
    await page.goto(url+'/services/');await check_text(page.locator('.tt-promobar__text').first,TEXT)
    await check_text(page.locator('.tt-card').first.locator('.tt-card__body p').first,DESC)
    await page.locator('.tt-card__img').first.click();await check_text(page.locator('.tt-detail__info p'),DETAIL);await page.locator('.tt-detail__close').click()
    await page.locator('.tt-faq details').first.locator('summary').click();await check_text(page.get_by_text(FAQ,exact=True),FAQ)
    await page.goto(url+'/services/tipi/');await check_text(page.locator('.sp-lead'),DESC);await check_text(page.locator('.sp-prose p').first,DETAIL)
    await ctx.close()
    # No JS: freshly generated HTML also preserves line breaks.
    ctx=await b.new_context(java_script_enabled=False,viewport={'width':width,'height':900});page=await ctx.new_page();await page.goto(url+'/services/tipi/')
    details=json.loads((ROOT/'site-content.json').read_text())['details'][0]
    await check_text(page.locator('.sp-prose p').first,details);await ctx.close()
    # Exercise real admin input, preview and publication using a synthetic GitHub API.
    gh=Github();ctx=await b.new_context(viewport={'width':width,'height':900});await ctx.route('https://api.github.com/**',gh.handle)
    module_requested=asyncio.Event()
    async def delay_module(route):
     module_requested.set();await asyncio.sleep(2);await route.continue_()
    await ctx.route('**/assets/site-cms-entry.js*',delay_module)
    async def vault(r):
     v=gh.files.get('admin-vault.json');await r.fulfill(status=200 if v else 404,content_type='application/json',body=v or '{}')
    await ctx.route('**/admin-vault.json?*',vault);page=await ctx.new_page();await page.goto(url+'/admin.html')
    await page.locator('#admin-username').fill('test-admin');await page.locator('#admin-password').fill('long-test-password-123');await page.locator('#admin-token').fill('synthetic-test-token');await page.locator('#login-submit').click();await page.locator('#dashboard').wait_for(state='visible');await page.locator('body:not(.busy)').wait_for(state='attached')
    await asyncio.wait_for(module_requested.wait(),timeout=10);await page.locator('[data-section="cards"]').click();field=page.locator('[data-path="site.services.promotions.0.text"]');await field.evaluate("e=>{for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true}");await field.fill(TEXT)
    assert await page.locator('[data-path="site.services.promotions.1.text"]').evaluate("e=>e.tagName")=='TEXTAREA'
    await page.locator('#preview-toggle').click();preview=page.frame_locator('#site-preview');await check_text(preview.locator('.tt-promobar__text').first,TEXT)
    await page.locator('#publish').click();await page.locator('body:not(.busy)').wait_for(state='attached');assert json.loads(gh.files['site-content.json'])['site']['services']['promotions'][0]['text']==TEXT
    await ctx.close();print('PASS',width,'CMS entry, preview, publish, promotion, card, FAQ and static/dynamic service pages')
  finally:await b.close()

if __name__=='__main__':
 server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=ROOT));Thread(target=server.serve_forever,daemon=True).start()
 try:asyncio.run(run(f'http://127.0.0.1:{server.server_port}'))
 finally:server.shutdown()

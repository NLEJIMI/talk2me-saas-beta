"""Optional Playwright + Chromium smoke test. No real provider connections."""
from playwright.sync_api import sync_playwright
from test_activity import ActivityTests
from activity import now
from urllib.parse import urlsplit, parse_qs
import json, os

ActivityTests.setUpClass();t=ActivityTests();base='http://127.0.0.1:'+str(t.port);t.app.origin=base
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);errors=[]
  creator=browser.new_context(viewport={'width':1366,'height':900});creator.add_cookies([{'name':'t2beta','value':t.at,'url':base}]);page=creator.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.goto(base);page.locator('[data-tab=activity]').click();page.locator('#xp-sources .data-row').first.wait_for();assert page.locator('#xp-rule-rows .xp-rule').count()==4
  # Update Telegram rules using the actual browser and enable the provider.
  page.locator('.xp-rule[data-provider=telegram] [data-key=points]').fill('2');page.locator('#save-xp-rules').click();page.wait_for_function("document.querySelector('.xp-rule[data-provider=telegram] [data-key=points]').value==='2' && document.querySelector('#message').textContent.includes('saved')")
  page.locator('#xp-sources .data-row').filter(has_text='Telegram').get_by_role('button',name='Enable tracking').click();page.locator('#xp-sources .data-row').filter(has_text='Telegram').get_by_role('button',name='Pause').wait_for();assert t.db.rules(t.a['id'],t.ca)[-1]['points']==2
  member=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True);member.add_cookies([{'name':'t2beta','value':t.mt,'url':base}]);m=member.new_page();m.on('pageerror',lambda e:errors.append(str(e)));m.goto(base+'/?community='+t.ca);m.locator('#xp-member-identities .data-row').first.wait_for();assert not m.locator('#owner').is_visible();m.locator('#xp-member-identities .data-row').filter(has_text='Telegram').get_by_role('button',name='Link account').click();a=m.get_by_role('link',name='Open Telegram and press Start');a.wait_for();code=parse_qs(urlsplit(a.get_attribute('href')).query)['start'][0]
  # Simulate the authenticated Telegram bot delivering the private start event then group message.
  _,key=t.db.hook_source(t.ca,'telegram');private={'message':{'date':now(),'message_id':5,'from':{'id':115,'username':'browser_member'},'chat':{'id':115,'type':'private'},'text':'/start '+code}};t.db.telegram_hook(t.ca,{'X-Telegram-Bot-Api-Secret-Token':key},private);group={'message':{'date':now(),'message_id':6,'from':{'id':115,'username':'browser_member'},'chat':{'id':-204,'type':'supergroup'},'text':'Hello world'}};t.db.telegram_hook(t.ca,{'X-Telegram-Bot-Api-Secret-Token':key},group);m.locator('#refresh-member').click();m.locator('#xp-member-ranking').get_by_text('2 XP',exact=True).wait_for();assert 'browser_member' in m.locator('#xp-member-identities').inner_text();assert '2 / 100 XP' in m.locator('#xp-progress').inner_text();assert not errors,errors
  page.locator('#refresh-activity').click();page.locator('#xp-owner-ranking').get_by_text('2 XP',exact=True).wait_for();assert not errors,errors
  print('Chromium smoke: Creator XP settings and activation, mobile Member link/refresh, signed Telegram event and matching ranks passed.')
  browser.close()
finally:ActivityTests.tearDownClass()

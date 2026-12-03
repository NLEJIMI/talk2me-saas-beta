"""Local HTTP browser smoke test with real server, two sessions and OBS URLs."""
import tempfile,threading,os,http.client,base64,json,re
from pathlib import Path
from widgets import WidgetPlatform
from server import App
from platform_db import now
from activity import utc_day
from playwright.sync_api import sync_playwright

def main():
 with tempfile.TemporaryDirectory() as tmp:
  db=WidgetPlatform(Path(tmp)/'demo.sqlite',{});ot,o=db.register('owner@example.com','Studio Owner','owner-password-1234','creator');mt,m=db.register('member@example.com','Alex Morgan','member-password-1234','member');a=db.create(o['id'],'Floto Community','floto')['id'];db.join(m['id'],db.invite(o['id'],a)['code']);
  with db.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(a,m['id'],'kick',utc_day(now()),100,100,now()))
  app=App(('127.0.0.1',0),db,'http://127.0.0.1','beta-code-0123456789012345',False);app.origin='http://127.0.0.1:'+str(app.server_port);t=threading.Thread(target=app.serve_forever,daemon=True);t.start()
  try:
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);errors=[]
    def page(token,w,h,tab):
     p=browser.new_page(viewport={'width':w,'height':h});p.set_default_timeout(10000);p.on('pageerror',lambda e:errors.append(str(e)));root=Path(__file__).parent
     def bridge(path,method,body):
      conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=10);conn.request(method,path,body,{'Cookie':'t2beta='+token,'Origin':app.origin,'Content-Type':'application/json'});r=conn.getresponse();data=json.loads(r.read());status=r.status;conn.close();return {'ok':200<=status<300,'value':data}
     p.expose_function('testBridge',bridge);logo=base64.b64encode((root/'brand-talk2me.png').read_bytes()).decode();html=(root/'index.html').read_text().replace('<link href="/style.css?v=280" rel="stylesheet"/>','').replace('<script defer="" src="/ui.js?v=280"></script>','').replace('src="/brand-talk2me.png"','src="data:image/png;base64,'+logo+'"');p.set_content(html);p.add_style_tag(content=(root/'style.css').read_text());p.evaluate("""()=>{window.fetch=async(path,opt={})=>{const r=await testBridge(path,opt.method||'GET',opt.body||null);return {ok:r.ok,json:async()=>r.value}};window.testStorage={};Object.defineProperty(window,'localStorage',{value:{getItem:k=>testStorage[k]||null,setItem:(k,v)=>{testStorage[k]=v}}});history.replaceState=()=>{};}""");script=(root/'ui.js').read_text().replace('new URLSearchParams(location.search)', 'new URLSearchParams('+json.dumps('community='+a+'&tab='+tab)+')',1);p.add_script_tag(content=script);return p
    def overlay(token,w,h):
     p=browser.new_page(viewport={'width':w,'height':h});p.set_default_timeout(10000);p.on('pageerror',lambda e:errors.append(str(e)))
     def bridge(path):
      conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=10);conn.request('GET',path);r=conn.getresponse();data=json.loads(r.read());status=r.status;conn.close();return {'ok':200<=status<300,'value':data}
     p.expose_function('testBridge',bridge);root=Path(__file__).parent;p.set_content('<main id="overlay" hidden></main>');p.add_style_tag(content=(root/'game-overlay.css').read_text());p.evaluate("""()=>{window.fetch=async(path)=>{const r=await testBridge(path);return {ok:r.ok,json:async()=>r.value}};}""");script=(root/'game-overlay.js').read_text().replace("location.pathname.split('/').pop()",json.dumps(token));script=script.replace("'/brand-talk2me.png'",json.dumps('data:image/png;base64,'+base64.b64encode((root/'brand-talk2me.png').read_bytes()).decode()));images=['data:image/png;base64,'+base64.b64encode((root/f'widget-horse-{i}.png').read_bytes()).decode() for i in range(1,7)];script=script.replace("'/widget-horse-'+i+'.png'",json.dumps(images)+'[i-1]');p.add_script_tag(content=script);return p
    owner=page(ot,1440,1000,'widgets');owner.locator('#widget-library').get_by_text('Blackjack',exact=True).wait_for();cards=owner.locator('#widget-library article');bj=cards.filter(has=owner.get_by_role('heading',name='Blackjack',exact=True));bj.get_by_role('checkbox').check();bj.get_by_role('button',name='Save widget').click();owner.locator('#widget-library [data-game=blackjack]').wait_for();horse=cards.filter(has=owner.get_by_role('heading',name='Horse Racing',exact=True));horse.get_by_role('checkbox').check();horse.get_by_role('button',name='Save widget').click();owner.locator('#widget-library [data-game=horse]').wait_for();owner.screenshot(path='/mnt/data/TALK2ME_V280_WIDGET_LIBRARY.png',full_page=True);print('creator settings passed',flush=True)
    member=page(mt,390,844,'home');member.locator('#member-games [data-game=blackjack]').get_by_role('button',name='Play Blackjack').wait_for();member.locator('#member-games [data-game=blackjack] input').fill('20');member.locator('#member-games [data-game=blackjack]').get_by_role('button',name='Play Blackjack').click();member.wait_for_function("document.querySelector('#member-games [data-game=blackjack] .widget-game-state strong').textContent!=='Ready'");member.locator('#member-games').scroll_into_view_if_needed();member.screenshot(path='/mnt/data/TALK2ME_V280_MEMBER_GAMES.png',full_page=True);print('member game passed',flush=True)
    tok=next(x['token'] for x in db.widgets(o['id'],a) if x['kind']=='blackjack');obs=overlay(tok,960,540);obs.locator('#overlay').wait_for();obs.screenshot(path='/mnt/data/TALK2ME_V280_BLACKJACK_OBS.png',omit_background=True);print('blackjack overlay passed',flush=True)
    if db.game(o['id'],a,'blackjack')['phase']=='playing':db.game(o['id'],a,'blackjack',{'action':'cancel'})
    owner.locator('#widget-library [data-game=horse]').get_by_role('button',name='Start race').click();member.locator('#member-games [data-game=horse]').get_by_role('button',name='#1 · 0').wait_for();member.locator('#member-games [data-game=horse]').get_by_role('button',name='#1 · 0').click();member.locator('#member-games [data-game=horse]').get_by_text('You selected horse #1').wait_for();tok2=next(x['token'] for x in db.widgets(o['id'],a) if x['kind']=='horse');assert tok!=tok2
    with db.db() as c:c.execute('UPDATE widget_games SET deadline=0 WHERE community_id=? AND kind=?',(a,'horse'))
    race=overlay(tok2,1280,720);race.locator('#overlay').wait_for();race.locator('.horse img').last.wait_for();race.wait_for_timeout(1200);race.screenshot(path='/mnt/data/TALK2ME_V280_HORSE_OBS.png',omit_background=True);assert not errors,errors;print('horse and OBS passed; no JS exceptions',flush=True);browser.close()
  finally:app.shutdown();app.server_close();t.join()
if __name__=='__main__':main()

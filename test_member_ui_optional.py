"""Local browser end-to-end: isolated temporary DB; no external provider calls."""
import tempfile,threading,base64,io,http.client
from urllib.parse import urlsplit
from pathlib import Path
from PIL import Image,ImageDraw
from activity import ActivityPlatform,utc_day,now
from server import App
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp:
 db=ActivityPlatform(Path(tmp)/'demo.sqlite',{})
 ot,owner=db.register('owner@example.com','Studio owner','owner-password-1234','creator')
 mt,member=db.register('member@example.com','Alex Morgan','member-password-1234','member')
 a=db.create(owner['id'],'Floto Community','floto')['id'];b=db.create(owner['id'],'North Studio','north-studio')['id']
 for tid in (a,b):db.join(member['id'],db.invite(owner['id'],tid)['code'])
 db.brand(owner['id'],a,dict(name='Floto Community',description='',tagline='',color='#018DFF'))
 db.brand(owner['id'],b,dict(name='North Studio',description='',tagline='',color='#52b999'))
 # A simple abstract sample banner, only in the temporary database.
 im=Image.new('RGB',(1400,400),'#152132');d=ImageDraw.Draw(im);d.polygon([(780,0),(1400,0),(1400,400),(500,400)],fill='#192e46');d.polygon([(1130,0),(1400,0),(1400,400),(820,400)],fill='#203952');d.line((780,0,500,400),fill='#344860',width=2);buf=io.BytesIO();im.save(buf,format='PNG');db.image(owner['id'],a,'banner',{'image':base64.b64encode(buf.getvalue()).decode()})
 day=utc_day(now());db.rewards(owner['id'],a,day[:7],{'items':[{'rank':1,'reward':'VIP membership'},{'rank':2,'reward':'Community badge'},{'rank':3,'reward':'Featured member'}]})
 with db.db() as c:c.executemany('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',[(a,member['id'],p,day,x,x,now()) for p,x in [('kick',82),('twitch',44),('discord',67),('telegram',25)]])
 for i,(name,xp) in enumerate([('Nova',360),('Pixel',280),('Echo',145),('Atlas',90),('Sora',55)]):
  _,u=db.register(f'demo{i}@example.com',name,'sample-password-1234','member');db.join(u['id'],db.invite(owner['id'],a)['code'])
  with db.db() as c:c.executemany('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',[(a,u['id'],p,day,min(100,max(0,xp-j*100)),min(100,max(0,xp-j*100)),now()) for j,p in enumerate(('kick','twitch','discord','telegram'))])
 app=App(('127.0.0.1',0),db,'http://127.0.0.1','beta-code-0123456789012345',False);origin=f'http://127.0.0.1:{app.server_port}';app.origin=origin;thread=threading.Thread(target=app.serve_forever,daemon=True);thread.start()
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);ctx=browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1);page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));
   root=Path(__file__).parent
   def bridge(path,method,body):
    conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=10);headers={'Cookie':'t2beta='+mt}
    if method=='POST':headers.update({'Origin':origin,'Content-Type':'application/json'})
    conn.request(method,path,body,headers);res=conn.getresponse();data=res.read();out={'ok':200<=res.status<300,'value':__import__('json').loads(data)};conn.close();return out
   page.expose_function('testBridge',bridge)
   logo64=base64.b64encode((root/'brand-talk2me.png').read_bytes()).decode();banner64=base64.b64encode(db.image(member['id'],a,'banner')).decode()
   html=(root/'index.html').read_text().replace('<link rel="stylesheet" href="/style.css?v=230">','').replace('<script defer src="/ui.js?v=230"></script>','').replace('src="/brand-talk2me.png"','src="data:image/png;base64,'+logo64+'"')
   page.set_content(html);page.add_style_tag(content=(root/'style.css').read_text())
   page.evaluate("""()=>{window.fetch=async(path,opt={})=>{const r=await testBridge(path,opt.method||'GET',opt.body||null);return {ok:r.ok,json:async()=>r.value}};window.testStorage={};Object.defineProperty(window,'localStorage',{value:{getItem:k=>testStorage[k]||null,setItem:(k,v)=>{testStorage[k]=v}}});} """)
   # Use the real UI logic, replacing only the local image transport (browser direct networking is unavailable).
   js=(root/'ui.js').read_text().replace("im.src='/api/'+route(c.id,'image/'+kind)+'?v='+Date.now()", "im.src=kind==='banner'?'data:image/jpeg;base64,"+banner64+"':''").replace("api('me').then(show).catch(e=>{if(e.message!=='Sign in required')msg(e.message)});",'')
   page.add_script_tag(content=js);page.evaluate("async id=>{initial.set('community',id);await show(await api('me'))}",a)
   page.locator('#home-month-xp').get_by_text('218',exact=True).wait_for(timeout=8000)
   assert page.locator('#auth').is_hidden();assert page.locator('#member-greeting').inner_text()=='Home';assert page.locator('#banner').evaluate('(e)=>e.complete&&e.naturalWidth>0');assert page.locator('header img').evaluate('(e)=>e.complete&&e.naturalWidth>0');assert page.locator('#xp-progress .brand-logo svg').count()==4;assert page.locator('#home-rank').inner_text()=='#3';assert page.locator('#home-podium .podium-place').count()==3
   page.screenshot(path='/mnt/data/TALK2ME_V230_DESKTOP.png',full_page=True)
   page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1');page.screenshot(path='/mnt/data/TALK2ME_V230_MOBILE.png',full_page=True)
   page.locator('[data-member-tab=ranking]').click();page.locator('#rank-own').get_by_text('Your position · #3 · 218 XP',exact=True).wait_for();assert page.locator('.community-hero').is_hidden();assert page.locator('#member-rewards').get_by_text('VIP membership').is_visible();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1');page.screenshot(path='/mnt/data/TALK2ME_V230_RANKING.png',full_page=True)
   page.locator('[data-member-tab=profile]').click();page.locator('#xp-member-identities .data-row').first.wait_for();page.locator('#profile-form input[name=name]').fill('Alex Updated');page.get_by_role('button',name='Save profile').click();page.locator('#profile-status').get_by_text('Profile saved.').wait_for();assert db.account(mt)['name']=='Alex Updated';assert page.locator('.community-hero').is_hidden();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
   page.locator('#password-form input[name=current_password]').fill('member-password-1234');page.locator('#password-form input[name=new_password]').fill('member-password-5678');page.locator('#password-form input[name=confirm_password]').fill('member-password-5678');page.get_by_role('button',name='Change password').click();page.locator('#password-status').get_by_text('Password changed.',exact=False).wait_for();assert db.account(mt)['name']=='Alex Updated'
   page.locator('#switch').select_option(b);page.locator('#profile-name').get_by_text('Alex Updated',exact=True).wait_for();page.locator('[data-member-tab=home]').click();page.locator('#home-month-xp').get_by_text('0',exact=True).wait_for();assert page.locator('#community-name').inner_text()=='North Studio';assert page.locator('#banner').is_hidden();assert page.locator('#home-rank').inner_text()=='—';assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1');assert page.evaluate("Object.values(testStorage).includes("+repr(b)+")");page.evaluate("async()=>{initial.delete('community');await show(await api('me'))}");page.locator('#home-month-xp').get_by_text('0',exact=True).wait_for();assert page.locator('#community-name').inner_text()=='North Studio'
   assert not errors,errors;browser.close();print('PASS: offline Chromium + API bridge to real local HTTP and SQLite: authenticated desktop/mobile, logo, banner, four platform bars, ranking, profile save, password change, tenant switch, persistence on reload; no JS exceptions.')
 finally:app.shutdown();app.server_close();thread.join()

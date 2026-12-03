from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).parent
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1000,'height':750})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    html=(root/'index.html').read_text().replace('<link rel="stylesheet" href="/style.css?v=225">','').replace('<script defer src="/ui.js?v=225"></script>','')
    page.set_content(html);page.add_style_tag(content=(root/'style.css').read_text())
    page.evaluate('''()=>{window.mock={guilds:[{id:'100',name:'Server A'},{id:'200',name:'Server B'}],linked:false,installed:false,tracking:false,direct:null,fail:true,posts:[]};const community={id:'c1',role:'owner',name:'Floto',color:'#018dff',description:'',tagline:'',images:[]};window.fetch=async(path,options)=>{let v,ok=true;const m=window.mock;if(path==='/api/me'){ok=false;v={error:'Sign in required'}}else if(path==='/api/communities')v=[community];else if(path==='/api/communities/c1')v=community;else if(path==='/api/communities/c1/connections'){const p=['kick','discord','telegram','twitch'].map(provider=>({provider,configured:true}));if(m.linked)Object.assign(p[1],{label:'Server B',external_id:'200',bot:{gateway:'Gateway connected',installed:m.installed,tracking:m.tracking,last_event:0,direct:m.direct,identity:{name:'New SaaS bot',id:'123',application_id:'123'},guild:m.installed?{name:'Server B',id:'200',visible_text_channels:0,text_channels:5}:null}});Object.assign(p[2],{label:'Telegram group',external_id:'300'});v={providers:p,discord_guilds:m.guilds,discord_client_id:'123'}}else if(path==='/api/communities/c1/discord/verify'){m.direct={installed:m.installed,status:m.installed?'Bot membership verified by Discord REST':'Discord reports bot or server not found',identity:{name:'New SaaS bot',id:'123',application_id:'123'}};v=m.direct}else if(path==='/api/communities/c1/xp/sources'){m.tracking=true;v={ok:true}}else if(path==='/api/communities/c1/discord/select'){m.posts.push(JSON.parse(options.body));if(m.fail){ok=false;v={error:'Authorize Discord again'}}else{m.guilds=[];m.linked=true;v={ok:true}}}else{ok=false;v={error:'Unexpected '+path}}return {ok,json:async()=>v}}}''')
    page.add_script_tag(content=(root/'ui.js').read_text())
    page.evaluate("async()=>{initial.set('community','c1');initial.set('tab','connections');initial.set('notice','Authorization received');await show({name:'Floto',kind:'creator'})}")
    form=page.locator('[data-provider=discord] #discord-select');form.wait_for(state='visible',timeout=5000)
    assert page.locator('#discord-select').count()==1
    assert form.locator('select').input_value()==''
    assert form.locator('option').count()==3
    assert 'Authorized' in page.locator('[data-provider=discord]').inner_text()
    form.locator('select').select_option('200');form.get_by_role('button',name='Link server').click()
    form.get_by_text('Authorize Discord again').wait_for(timeout=5000)
    assert form.locator('select').input_value()=='200'
    page.evaluate('mock.fail=false');form.get_by_role('button',name='Link server').click()
    page.locator('[data-provider=discord]').get_by_text('Linked: Server B',exact=False).wait_for(timeout=5000)
    assert form.is_hidden();assert page.locator('[data-provider=discord]').get_by_role('link',name='Install bot').is_visible()
    from urllib.parse import urlsplit, parse_qs
    install=page.get_by_role('link',name='Install bot');q=parse_qs(urlsplit(install.get_attribute('href')).query)
    assert q['scope']==['bot applications.commands'] and q['permissions']==['1024'] and q['integration_type']==['0'] and q['guild_id']==['200']
    page.evaluate('mock.installed=true');page.get_by_role('button',name='Verify with Discord').click()
    page.get_by_text('✓ Bot installed · REST verified').wait_for(timeout=5000);assert not install.is_visible();assert page.get_by_text('Gateway bot: New SaaS bot · Bot ID: 123').is_visible();assert page.get_by_text('Visible text channels: 0 / 5').is_visible();assert page.get_by_text('Bot cannot see any text channels.',exact=False).is_visible()
    page.once('dialog',lambda dialog:dialog.accept());page.get_by_role('button',name='Enable tracking',exact=True).click()
    page.get_by_text('Tracking enabled · all accessible text channels').wait_for(timeout=5000)
    page.evaluate('mock.installed=false');page.get_by_role('button',name='Verify with Discord').click();install.wait_for(timeout=5000)
    assert page.locator('[data-provider=telegram]').get_by_text('Linked: Telegram group',exact=False).is_visible()
    assert page.evaluate('mock.posts')==[{'guild':'200'},{'guild':'200'}]
    page.evaluate("async()=>{mock.guilds=[{id:'200',name:'Server B'}];await activate('connections')}")
    form.wait_for(state='visible');assert form.locator('select').input_value()=='200';assert page.locator('#discord-select').count()==1
    page.set_viewport_size({'width':390,'height':844});assert form.evaluate('(e)=>e.getBoundingClientRect().right <= innerWidth')
    assert not errors,errors
    print('PASS: offline Chromium DOM, mocked API: return, placement, selection, inline error, retry, linked state, bot link, Telegram preservation, rerender, single server and mobile bounds.')
    browser.close()

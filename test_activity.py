import base64, json, hmac, hashlib, tempfile, threading, http.client, unittest, secrets
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import parse_qs,urlsplit,urlencode
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from activity import ActivityPlatform,PLATFORMS,utc_day,now
from studio import StudioPlatform
from platform_db import Problem
from server import App

class ActivityTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'beta.sqlite3';cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
  cls.config={'STUDIO_ENCRYPTION_KEY':Fernet.generate_key().decode(),'KICK_CLIENT_ID':'kid','KICK_CLIENT_SECRET':'secret','KICK_ACTIVITY_ENABLED':'1','DISCORD_CLIENT_ID':'did','DISCORD_CLIENT_SECRET':'secret','DISCORD_BOT_TOKEN':'dedicated-token','TWITCH_CLIENT_ID':'tid','TWITCH_CLIENT_SECRET':'secret'}
  cls.calls=[];cls.tg_webhook='';cls.kick_subs=[];cls.twitch_subs=[]
  def fake(url,form=None,bearer=None,client_id=None):
   cls.calls.append((url,form))
   if 'oauth/token' in url or '/oauth2/token' in url:return {'access_token':'mock-token'}
   if url.endswith('/public-key'):return {'data':{'public_key':cls.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()}}
   if url.endswith('/public/v1/users'):return {'data':[{'user_id':112,'name':'KickMember'}]}
   if url.endswith('/users/@me'):return {'id':'113','username':'DiscordMember'}
   if url.endswith('/oauth2/validate'):return {'client_id':'tid','user_id':'114'}
   if url.endswith('/helix/users'):return {'data':[{'id':'114','login':'twitchmember'}]}
   if url.endswith('/getMe'):return {'ok':True,'result':{'id':400,'username':'Talk2MeTestBot','is_bot':True}}
   if url.endswith('/getWebhookInfo'):return {'ok':True,'result':{'url':cls.tg_webhook}}
   if url.endswith('/setWebhook'):cls.tg_webhook=form['url'];return {'ok':True,'result':True}
   if url.endswith('/sendMessage'):return {'ok':True,'result':{}}
   raise AssertionError('Unexpected mocked provider call')
  def json_api(url,body=None,bearer=None,client_id=None,method=None):
   if 'kick.com' in url:
    if body is None:return {'data':cls.kick_subs}
    cls.kick_subs=[{'id':'kick-sub','event':'chat.message.sent','version':1,'broadcaster_user_id':body['broadcaster_user_id']}];return {'data':[{'name':'chat.message.sent','subscription_id':'kick-sub'}]}
   if body is None:
    q=parse_qs(urlsplit(url).query);assert set(q)-{'after'}=={'user_id'},q
    return {'data':cls.twitch_subs}
   cls.twitch_subs=[{'id':'twitch-sub','type':'channel.chat.message','status':'enabled','condition':body['condition'],'transport':body['transport']}];return {'data':cls.twitch_subs}
  # Seed exact previous data layer and persisted connection secrets.
  old=StudioPlatform(cls.path,cls.config,fake);cls.at,cls.a=old.register('owner@example.com','Owner','test-password-123','creator');cls.bt,cls.b=old.register('other@example.com','Other','test-password-123','creator');cls.mt,cls.m=old.register('member@example.com','Member','test-password-123','member');cls.ct,cls.c=old.register('clone@example.com','Clone','test-password-123','member');cls.ca=old.create(cls.a['id'],'Floto','floto')['id'];cls.cb=old.create(cls.b['id'],'Other','other')['id'];old.join(cls.m['id'],old.invite(cls.a['id'],cls.ca)['code']);old.join(cls.c['id'],old.invite(cls.a['id'],cls.ca)['code']);old.join(cls.m['id'],old.invite(cls.b['id'],cls.cb)['code']);old.brand(cls.a['id'],cls.ca,{'name':'Floto','color':'#42AA11','description':'Original','tagline':'Keep me'});old.rewards(cls.a['id'],cls.ca,utc_day(now())[:7],{'items':[{'rank':1,'reward':'Badge'}]});cls.obs=old.live(cls.a['id'],cls.ca)['token']
  with old.db() as c:
   for p,ext,secret in [('kick','201',{}),('discord','202',{}),('twitch','203',{'identity_verified':True}),('telegram','-204',{'token':'400:example-dedicated-token','bot_id':'400'})]:old.save_connection(c,cls.a['id'],cls.ca,p,ext,p,secret)
  cls.db=ActivityPlatform(cls.path,cls.config,fake,json_api);cls.db.discord_state='Gateway connected';cls.db.discord_guild_ids={'202'};cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start();cls.port=cls.app.server_port;cls.month=utc_day(now())[:7]
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,data=None,token=None,headers=None,raw=None):
  h={'Cookie':'t2beta='+token} if token else {};h.update(headers or {});body=raw
  if data is not None:h.update({'Content-Type':'application/json','Origin':'http://127.0.0.1'});body=json.dumps(data).encode()
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10);c.request('POST' if body is not None else 'GET',path,body,h);r=c.getresponse();b=r.read();out=(r.status,json.loads(b) if r.getheader('Content-Type','').startswith('application/json') else b,r.getheader('Location'));c.close();return out
 def p(self,action,tid=None):return '/api/communities/'+(tid or self.ca)+'/'+action
 def enable(self,p,token=None):return self.call(self.p('xp/sources'),{'provider':p,'enabled':True},token or self.at)
 def oauth(self,p,token):
  status,v,_=self.call(self.p('identity/oauth/'+p),{},token);self.assertEqual(status,200);q=parse_qs(urlsplit(v['url']).query);return '/oauth/'+p+'/callback?'+urlencode({'state':q['state'][0],'code':'fake-code'})
 def test_01_migration_isolation(self):
  self.assertEqual(self.call('/health')[1]['build'],'2.2.7-integrations');self.assertEqual(self.call(self.p('live'),token=self.at)[1]['token'],self.obs);self.assertEqual(self.call(self.p('rewards')+'?month='+self.month,token=self.mt)[1][0]['reward'],'Badge');self.assertEqual(self.call(self.p('xp/rules'),token=self.mt)[1][0]['cap'],100);self.assertEqual(self.call(self.p('xp/sources'),token=self.mt)[0],403);self.assertEqual(self.call(self.p('xp/analytics')+'?month='+self.month,token=self.bt)[0],404);self.assertEqual(self.call(self.p('xp/leaderboard')+'?month='+self.month,token=self.bt)[0],404);self.assertEqual(self.call(self.p('xp/award'),{'points':99999},self.mt)[0],404)
 def test_01b_discord_installation_status(self):
  def status(token=None):
   code,v,_=self.call(self.p('connections'),token=token or self.at);self.assertEqual(code,200)
   return next(x for x in v['providers'] if x['provider']=='discord')['bot']
  self.assertEqual(status()['installed'],True);self.assertFalse(status()['tracking'])
  old_state,old_ids=self.db.discord_state,self.db.discord_guild_ids
  try:
   self.db.discord_guild_ids={'999'};self.assertIs(status()['installed'],False)
   self.db.discord_state='Gateway disconnected';self.assertIsNone(status()['installed'])
   self.db.discord_state='Bot token / Client ID mismatch';self.assertIn('mismatch',status()['gateway']);self.assertIsNone(status()['installed'])
   self.assertEqual(self.call(self.p('connections'),token=self.mt)[0],403)
   self.assertEqual(self.call(self.p('connections'),token=self.bt)[0],404)
   self.assertNotIn('999',json.dumps(status()))
  finally:self.db.discord_state,self.db.discord_guild_ids=old_state,old_ids
 def test_01c_discord_diagnostics(self):
  from types import SimpleNamespace as N
  def channel(visible):return N(permissions_for=lambda m:N(view_channel=visible))
  client=N(user=N(id=123,name='SaaS bot'),application_id=123,guilds=[N(id=202,name='Mybet',me=object(),unavailable=False,text_channels=[channel(True),channel(False)]),N(id=999,name='Unrelated server',me=object(),unavailable=False,text_channels=[])])
  old=(self.db.discord_identity,self.db.discord_details,self.db.discord_guild_ids)
  try:
   self.db.discord_snapshot(client)
   code,v,_=self.call(self.p('connections'),token=self.at);self.assertEqual(code,200)
   bot=next(x for x in v['providers'] if x['provider']=='discord')['bot']
   self.assertEqual(bot['identity']['id'],'123');self.assertEqual(bot['guild']['visible_text_channels'],1);self.assertEqual(bot['guild']['text_channels'],2)
   self.assertNotIn('Unrelated server',json.dumps(bot));self.assertNotIn('dedicated-token',json.dumps(bot))
   self.db.discord_state='Gateway disconnected';code,v,_=self.call(self.p('connections'),token=self.at);bot=next(x for x in v['providers'] if x['provider']=='discord')['bot'];self.assertIsNone(bot['identity']);self.assertIsNone(bot['guild'])
  finally:
   self.db.discord_identity,self.db.discord_details,self.db.discord_guild_ids=old;self.db.discord_state='Gateway connected'
 def test_01d_discord_rest_verification(self):
  old=self.db.discord_rest_get
  try:
   answers={'users/@me':(200,{'id':'123','username':'New bot','bot':True}),'oauth2/applications/@me':(200,{'id':'did'}),'guilds/202/members/123':(200,{'user':{'id':'123'},'nick':'New bot nickname'})}
   self.db.discord_rest_get=lambda path:answers[path]
   self.assertEqual(self.call(self.p('discord/verify'),{},self.mt)[0],403)
   self.assertEqual(self.call(self.p('discord/verify'),{},self.bt)[0],404)
   code,v,_=self.call(self.p('discord/verify'),{},self.at);self.assertEqual(code,200);self.assertIs(v['installed'],True);self.assertEqual(v['identity']['nickname'],'New bot nickname')
   answers['guilds/202/members/123']=(404,{'code':10007});v=self.call(self.p('discord/verify'),{},self.at)[1];self.assertIs(v['installed'],False)
   data=self.call(self.p('connections'),token=self.at)[1];self.assertIs(next(p for p in data['providers'] if p['provider']=='discord')['bot']['installed'],False)
   answers['oauth2/applications/@me']=(200,{'id':'wrong'});self.assertIn('mismatch',self.call(self.p('discord/verify'),{},self.at)[1]['status'])
  finally:
   self.db.discord_rest_get=old;self.db.discord_checks.clear()
 def test_02_member_oauth(self):
  for p in ('kick','discord','twitch'):
   cb=self.oauth(p,self.mt);self.assertIn('session+mismatch',self.call(cb,token=self.ct)[2]);self.assertIn('Authorization+received',self.call(cb,token=self.mt)[2]);self.assertIn('expired',self.call(cb,token=self.mt)[2]);self.assertIn('already+linked',self.call(self.oauth(p,self.ct),token=self.ct)[2])
  v=self.call(self.p('identities'),token=self.mt)[1];self.assertEqual({x['provider'] for x in v if x.get('label')},{'kick','discord','twitch'});self.assertNotIn('mock-token',json.dumps(v))
 def test_03_enable_and_tg_guard(self):
  self.assertEqual(self.enable('telegram',self.mt)[0],403)
  type(self).tg_webhook='https://mybet.example/hook';self.assertEqual(self.enable('telegram')[0],409);self.assertEqual(self.tg_webhook,'https://mybet.example/hook');type(self).tg_webhook=''
  for p in PLATFORMS:self.assertEqual(self.enable(p)[0],200,p)
  self.assertEqual(self.tg_webhook,'http://127.0.0.1/hooks/telegram/'+self.ca)
  self.assertEqual(self.enable('kick')[0],200);self.assertEqual(self.enable('twitch')[0],200)
  self.assertEqual(self.call(self.p('xp/sources'),token=self.at)[1][0]['enabled'],1)
 def tg(self,m,key=None):
  _,sec=self.db.hook_source(self.ca,'telegram');raw=json.dumps({'update_id':123,'message':m}).encode();return self.call('/hooks/telegram/'+self.ca,headers={'X-Telegram-Bot-Api-Secret-Token':sec if key is None else key,'Content-Type':'application/json'},raw=raw)
 def test_04_telegram_private_link(self):
  v=self.call(self.p('identity/telegram'),{},self.mt)[1];code=parse_qs(urlsplit(v['url']).query)['start'][0];self.assertIn('Talk2MeTestBot',v['url']);m={'date':now(),'message_id':10,'from':{'id':115,'username':'membertg'},'chat':{'id':115,'type':'private'},'text':'/start '+code}
  self.assertEqual(self.tg(m,'wrong')[0],403);self.assertEqual(self.tg(m)[0],200);self.assertEqual(next(x for x in self.db.identities(self.m['id'],self.ca) if x['provider']=='telegram')['label'],'membertg');m['from']['id']=116;m['chat']['id']=116;self.assertEqual(self.tg(m)[0],200);self.assertEqual(next(x for x in self.db.identities(self.m['id'],self.ca) if x['provider']=='telegram')['label'],'membertg')
 def test_05_rules_award_cap_and_replay(self):
  rules=[{'provider':p,'points':2,'cap':3,'cooldown':5} for p in PLATFORMS];self.assertEqual(self.call(self.p('xp/rules'),{'items':rules},self.mt)[0],403);self.assertEqual(self.call(self.p('xp/rules'),{'items':rules},self.at)[0],200);t=now()-20
  a=self.db.award;self.assertEqual(a('discord','999','113','unknown',t),0);self.assertEqual(a('discord','202','999','unknown',t),0);self.assertEqual(a('discord','202','113','stale',t-1000),0);self.assertEqual(a('discord','202','113','a',t),2);self.assertEqual(a('discord','202','113','a',t+5),0);self.assertEqual(a('discord','202','113','b',t+1),0);self.assertEqual(a('discord','202','113','b',t+10),0);self.assertEqual(a('discord','202','113','c',t+10),1);self.assertEqual(a('discord','202','113','d',t+20),0);self.assertEqual(a('discord','202','113','wrong-tenant',t+20,self.cb),0)
  self.assertEqual(self.db.leaderboard(self.m['id'],self.ca,self.month)['me']['xp'],3);self.assertEqual(self.db.leaderboard(self.m['id'],self.cb,self.month)['top'],[])
 def test_06_signed_telegram_kick_twitch(self):
  t=now();m={'date':t,'message_id':22,'from':{'id':115,'username':'membertg'},'chat':{'id':-204,'type':'supergroup'},'text':'Hello world'};self.assertEqual(self.tg(m,'bad')[0],403);self.assertEqual(self.tg(m)[0],200);self.assertEqual(self.tg(m)[0],200);m['message_id']=23;m['chat']['id']=-999;self.assertEqual(self.tg(m)[0],200)
  ts=datetime.fromtimestamp(t,timezone.utc).isoformat();payload={'broadcaster':{'user_id':201},'sender':{'user_id':112},'content':'Hello','message_id':'kick-message','created_at':ts};raw=json.dumps(payload).encode();mid='kick-delivery';sig=base64.b64encode(self.key.sign(mid.encode()+b'.'+ts.encode()+b'.'+raw,padding.PKCS1v15(),hashes.SHA256())).decode();h={'Kick-Event-Message-Id':mid,'Kick-Event-Message-Timestamp':ts,'Kick-Event-Signature':sig,'Kick-Event-Subscription-Id':'kick-sub','Kick-Event-Type':'chat.message.sent','Kick-Event-Version':'1'};self.assertEqual(self.call('/hooks/kick',headers=dict(h,**{'Kick-Event-Signature':'wrong'}),raw=raw)[0],403);self.assertEqual(self.call('/hooks/kick',headers=h,raw=raw)[0],200);self.assertEqual(self.call('/hooks/kick',headers=h,raw=raw)[0],200)
  _,sec=self.db.hook_source(self.ca,'twitch');sub={'id':'twitch-sub','type':'channel.chat.message','condition':{'broadcaster_user_id':'203','user_id':'203'}};payload={'subscription':sub,'challenge':'test-challenge'}
  def tw(payload,kind,bad=False):
   raw=json.dumps(payload).encode();sig='sha256='+hmac.new(sec.encode(),b'twitch-delivery'+ts.encode()+raw,hashlib.sha256).hexdigest();h={'Twitch-Eventsub-Message-Id':'twitch-delivery','Twitch-Eventsub-Message-Timestamp':ts,'Twitch-Eventsub-Message-Type':kind,'Twitch-Eventsub-Message-Signature':'bad' if bad else sig};return self.call('/hooks/twitch/'+self.ca,headers=h,raw=raw)
  self.assertEqual(tw(payload,'webhook_callback_verification')[1],b'test-challenge');payload={'subscription':sub,'event':{'broadcaster_user_id':'203','chatter_user_id':'114','message_id':'twitch-message','message':{'text':'Hello'}}};self.assertEqual(tw(payload,'notification',True)[0],403);self.assertEqual(tw(payload,'notification')[0],200);self.assertEqual(tw(payload,'notification')[0],200)
  v=self.db.leaderboard(self.m['id'],self.ca,self.month);self.assertEqual(v['me']['xp'],9);self.assertEqual(v['me']['reward'],'Badge');self.assertEqual(sum(r['xp'] for r in self.db.analytics(self.a['id'],self.ca,self.month)),9)
 def test_07_pause_reopen_month(self):
  self.assertEqual(self.call(self.p('xp/sources'),{'provider':'telegram','enabled':False},self.at)[0],200);self.assertEqual(self.db.award('telegram','-204','115','paused',now()),0)
  reopened=ActivityPlatform(self.path,self.config);self.assertEqual(reopened.account(self.mt)['name'],'Member');self.assertEqual(reopened.leaderboard(self.m['id'],self.ca,self.month)['me']['xp'],9);self.assertEqual(reopened.leaderboard(self.m['id'],self.ca,'2099-01')['top'],[]);self.assertEqual(reopened.live(self.a['id'],self.ca)['token'],self.obs)
  self.assertEqual(self.call(self.p('identity/unlink'),{'provider':'twitch'},self.mt)[0],200)
  self.assertIn('reserved',self.call(self.oauth('twitch',self.ct),token=self.ct)[2]);self.assertIn('Authorization+received',self.call(self.oauth('twitch',self.mt),token=self.mt)[2])
  # Removing membership immediately stops awarding and listing the member.
  self.db.remove(self.a['id'],self.ca,self.m['id']);self.assertEqual(self.db.award('kick','201','112','removed',now()),0);self.assertEqual(self.db.leaderboard(self.a['id'],self.ca,self.month)['top'],[])

 def test_02b_member_callback_recovery(self):
  cb=self.oauth('kick',self.mt);q=parse_qs(urlsplit(cb).query);payload={'provider':'kick','state':q['state'][0],'code':q['code'][0]}
  self.assertEqual(self.call(cb)[0],200)
  self.assertEqual(self.call('/api/oauth/complete',payload)[0],401)
  self.assertIn('session+mismatch',self.call('/api/oauth/complete',payload,self.ct)[1]['location'])
  self.assertIn('Authorization+received',self.call('/api/oauth/complete',payload,self.mt)[1]['location'])
if __name__=='__main__':unittest.main()

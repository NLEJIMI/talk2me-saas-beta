import base64, io, json, http.client, tempfile, threading, unittest
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from PIL import Image
from cryptography.fernet import Fernet
from platform_db import Platform, Problem
from studio import StudioPlatform
from server import App

class StudioTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory(); cls.path=Path(cls.tmp.name)/'talk2me-beta.sqlite3'
  # Seed with exact original V2.0 data layer before migration.
  old=Platform(cls.path);cls.at,cls.a=old.register('owner@example.com','Owner','test-password-123','creator');cls.bt,cls.b=old.register('other@example.com','Other','test-password-123','creator');cls.mt,cls.m=old.register('member@example.com','Member','test-password-123','member')
  cls.ca=old.create(cls.a['id'],'Floto','floto')['id'];cls.cb=old.create(cls.b['id'],'Other club','other-club')['id'];old.settings(cls.a['id'],cls.ca,'Original description','#42AA11');old.join(cls.m['id'],old.invite(cls.a['id'],cls.ca)['code'])
  cls.config={'STUDIO_ENCRYPTION_KEY':Fernet.generate_key().decode(),'KICK_CLIENT_ID':'kid','KICK_CLIENT_SECRET':'ksecret','DISCORD_CLIENT_ID':'did','DISCORD_CLIENT_SECRET':'dsecret','TWITCH_CLIENT_ID':'tid','TWITCH_CLIENT_SECRET':'tsecret'}
  cls.calls=[]
  def fake(url,form=None,bearer=None,client_id=None):
   cls.calls.append((url,form,bearer))
   if 'oauth/token' in url or '/oauth2/token' in url:return {'access_token':'mock-access','refresh_token':'mock-refresh','expires_in':3600}
   if url=='https://id.twitch.tv/oauth2/validate':return {'client_id':'tid','user_id':'456','login':'floto_live','scopes':[],'expires_in':3600}
   if url=='https://api.twitch.tv/helix/users':
    assert client_id=='tid' and bearer=='mock-access'
    return {'data':[{'id':'456','login':'floto_live','display_name':'Floto Live'}]}
   if url.endswith('/channels'):return {'data':[{'broadcaster_user_id':123,'slug':'floto'}]}
   if url.endswith('/guilds'):return [{'id':'101','name':'Allowed','permissions':'32'},{'id':'102','name':'Denied','permissions':'0'},{'id':'103','name':'Owner','owner':True,'permissions':'0'}]
   if url.endswith('/getMe'):return {'ok':True,'result':{'id':400,'is_bot':True}}
   if url.endswith('/getChat'):return {'ok':True,'result':{'id':-12345,'type':'supergroup','title':'Telegram test'}}
   if url.endswith('/getChatMember'):return {'ok':True,'result':{'status':'administrator'}}
   raise AssertionError('Unexpected URL')
  cls.db=StudioPlatform(cls.path,cls.config,fake);cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.port=cls.app.server_port;cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,data=None,token=None):
  con=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10);headers={'Cookie':'t2beta='+token} if token else {};body=None
  if data is not None:headers.update({'Content-Type':'application/json','Origin':'http://127.0.0.1'});body=json.dumps(data)
  con.request('POST' if data is not None else 'GET',path,body,headers);r=con.getresponse();raw=r.read();out=(r.status,json.loads(raw) if r.getheader('Content-Type','').startswith('application/json') else raw,r.getheader('Location'));con.close();return out
 def p(self,tid,action=''):return '/api/communities/'+tid+('/'+action if action else '')
 def test_01_migration(self):
  self.assertEqual(self.call('/api/me',token=self.at)[1]['name'],'Owner');v=self.call(self.p(self.ca),token=self.mt)[1];self.assertEqual((v['color'],v['description'],v['role']),('#42AA11','Original description','member'));self.assertEqual(len(self.call('/api/communities',token=self.mt)[1]),1)
  self.assertEqual(self.call('/health')[1]['build'],'2.2.7-integrations')
 def test_02_brand_image_rewards(self):
  p=self.p(self.ca,'brand');data={'name':'Floto v2','tagline':'Hello','description':'Private brand','color':'#0099ff'}
  self.assertEqual(self.call(p,data,self.mt)[0],403);self.assertEqual(self.call(p,data,self.bt)[0],404);self.assertEqual(self.call(p,data,self.at)[0],200)
  b=io.BytesIO();Image.new('RGB',(32,32),'red').save(b,'PNG');image={'image':base64.b64encode(b.getvalue()).decode()};p=self.p(self.ca,'image/logo')
  self.assertEqual(self.call(p,image,self.mt)[0],403);self.assertEqual(self.call(p,{'image':'bad'},self.at)[0],400);self.assertEqual(self.call(p,image,self.at)[0],200);self.assertTrue(self.call(p,token=self.mt)[1].startswith(b'\x89PNG'));self.assertEqual(self.call(p,token=self.bt)[0],404)
  p=self.p(self.ca,'rewards');data={'month':'2026-12','items':[{'rank':1,'reward':'Community badge'},{'rank':2,'reward':'Merch'}]};self.assertEqual(self.call(p,data,self.mt)[0],403);self.assertEqual(self.call(p,data,self.at)[0],200);self.assertEqual(self.call(p+'?month=2026-12',token=self.mt)[1],data['items']);self.assertEqual(self.call(self.p(self.cb,'rewards')+'?month=2026-12',token=self.bt)[1],[]);self.assertEqual(self.call(p+'?month=2027-01',token=self.mt)[1],[])
  self.assertEqual(self.call(p,{'month':'2026-12','items':[data['items'][0]]*2},self.at)[0],400);self.assertEqual(self.call(p+'?month=2026-12',token=self.mt)[1],data['items'])
 def test_03_live_overlay(self):
  p=self.p(self.ca,'live');q=self.p(self.cb,'live');self.assertEqual(self.call(p,token=self.mt)[0],403);self.assertEqual(self.call(p,token=self.bt)[0],404);v=self.call(p,token=self.at)[1];t=v['token'];other=self.call(q,token=self.bt)[1];self.assertNotEqual(t,other['token']);o='/public/overlay/'+t
  self.assertEqual(self.call(o)[1],{'visible':0});self.assertEqual(self.call('/overlay/'+t)[0],200);data={'action':'save','title':'Test giveaway','message':'A badge','participants':'Alice\nBob\nALICE'};v=self.call(p,data,self.at)[1];self.assertEqual(v['participants'],['Alice','Bob']);self.assertEqual(v['token'],t)
  v=self.call(p,{'action':'draw'},self.at)[1];self.assertIn(v['winner'],['Alice','Bob']);overlay=self.call(o)[1];self.assertEqual(overlay['winner'],v['winner']);self.assertNotIn('participants',overlay);self.assertNotIn('token',overlay);self.assertEqual(self.call('/public/overlay/'+other['token'])[1],{'visible':0});self.assertEqual(self.call(p,{'action':'hide'},self.at)[0],200);self.assertEqual(self.call(o)[1],{'visible':0});v=self.call(p,{'action':'rotate'},self.at)[1];self.assertNotEqual(v['token'],t);self.assertEqual(self.call(o)[0],404)
 def oauth(self,tid,token,provider):
  status,v,_=self.call(self.p(tid,'oauth/'+provider),{},token);self.assertEqual(status,200);q=parse_qs(urlsplit(v['url']).query);self.assertEqual(q['code_challenge_method'],['S256']);return '/oauth/'+provider+'/callback?'+urlencode({'state':q['state'][0],'code':'fake-code'})
 def test_04_connections(self):
  self.assertEqual(self.call(self.p(self.ca,'connections'),token=self.mt)[0],403);self.assertEqual(self.call(self.p(self.ca,'oauth/kick'),{},self.bt)[0],404)
  callback=self.oauth(self.ca,self.at,'kick');self.assertEqual(self.call(callback,token=self.bt)[0],303);self.assertIn('session+mismatch',self.call(callback,token=self.bt)[2]);status,_,loc=self.call(callback,token=self.at);self.assertEqual(status,303);self.assertIn('Authorization+received',loc);self.assertIn('expired',self.call(callback,token=self.at)[2]);
  self.assertIn('already+linked',self.call(self.oauth(self.cb,self.bt,'kick'),token=self.bt)[2]);v=self.call(self.p(self.ca,'connections'),token=self.at)[1];self.assertEqual(v['providers'][0]['label'],'floto');self.assertNotIn('mock-access',json.dumps(v));self.assertNotIn('mock-refresh',json.dumps(v));self.assertIn('code_verifier',next(form for url,form,bearer in self.calls if url.endswith('/oauth/token')))
  cb=self.oauth(self.ca,self.at,'discord');self.assertEqual(self.call(cb,token=self.at)[0],303);v=self.call(self.p(self.ca,'connections'),token=self.at)[1];self.assertEqual({g['id'] for g in v['discord_guilds']},{'101','103'});self.assertEqual(self.call(self.p(self.ca,'discord/select'),{'guild':'102'},self.at)[0],403);self.assertEqual(self.call(self.p(self.ca,'discord/select'),{'guild':'101'},self.at)[0],200)
  tg={'token':'400:abcdefghijklmnopqrstuv','chat':'-12345'};self.assertEqual(self.call(self.p(self.ca,'telegram/connect'),tg,self.mt)[0],403);self.assertEqual(self.call(self.p(self.ca,'telegram/connect'),tg,self.at)[0],200);self.assertEqual(self.call(self.p(self.cb,'telegram/connect'),tg,self.bt)[0],409)
  with self.db.db() as c:
   for r in c.execute('SELECT secret FROM studio_connections'):self.assertNotIn(b'mock-access',r['secret']);self.assertNotIn(b'abcdefghijklmnopqrstuv',r['secret'])
  self.assertEqual(self.call(self.p(self.ca,'disconnect'),{'provider':'telegram'},self.mt)[0],403);self.assertEqual(self.call(self.p(self.ca,'disconnect'),{'provider':'telegram'},self.at)[0],200)
 def test_05_persistence(self):
  db=StudioPlatform(self.path,self.config);self.assertEqual(db.community(self.m['id'],self.ca)['role'],'member');self.assertEqual(db.community(self.a['id'],self.ca)['tagline'],'Hello');self.assertEqual(len(db.rewards(self.m['id'],self.ca,'2026-12')),2);self.assertEqual(db.connections(self.a['id'],self.ca,self.at)['providers'][0]['label'],'floto');self.assertEqual(StudioPlatform(self.path,{}).connections(self.a['id'],self.ca,self.at)['providers'][0]['configured'],False)
  with db.db() as c:self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
 def test_06_twitch(self):
  p=self.p(self.ca,'oauth/twitch');self.assertEqual(self.call(p,{},self.mt)[0],403);self.assertEqual(self.call(p,{},self.bt)[0],404)
  status,v,_=self.call(p,{},self.at);self.assertEqual(status,200);q=parse_qs(urlsplit(v['url']).query,keep_blank_values=True);self.assertEqual(urlsplit(v['url']).netloc,'id.twitch.tv');self.assertEqual(q['scope'],['user:read:chat user:bot channel:bot']);self.assertEqual(q['force_verify'],['true']);self.assertEqual(q['redirect_uri'],['http://127.0.0.1/oauth/twitch/callback'])
  cb='/oauth/twitch/callback?'+urlencode({'state':q['state'][0],'code':'fake-code'})
  self.assertIn('session+mismatch',self.call(cb,token=self.bt)[2]);self.assertIn('Authorization+received',self.call(cb,token=self.at)[2]);self.assertIn('expired',self.call(cb,token=self.at)[2]);self.assertIn('already+linked',self.call(self.oauth(self.cb,self.bt,'twitch'),token=self.bt)[2])
  v=self.call(self.p(self.ca,'connections'),token=self.at)[1];t=next(x for x in v['providers'] if x['provider']=='twitch');self.assertEqual((t['external_id'],t['label'],t['configured']),('456','floto_live',True));self.assertNotIn('mock-access',json.dumps(v));self.assertEqual(len(v['providers']),4)
  with self.db.db() as c:
   r=c.execute("SELECT secret FROM studio_connections WHERE community_id=? AND provider='twitch'",(self.ca,)).fetchone();saved=self.db.unseal(self.ca,'twitch',r['secret']);self.assertTrue(saved['identity_verified']);self.assertNotIn('access_token',saved);self.assertNotIn('refresh_token',saved)
  reopened=StudioPlatform(self.path,self.config);self.assertEqual(next(x for x in reopened.connections(self.a['id'],self.ca)['providers'] if x['provider']=='twitch')['label'],'floto_live');self.assertFalse(next(x for x in StudioPlatform(self.path,{}).connections(self.a['id'],self.ca)['providers'] if x['provider']=='twitch')['configured'])
  self.assertEqual(self.call(self.p(self.ca,'disconnect'),{'provider':'twitch'},self.mt)[0],403);self.assertEqual(self.call(self.p(self.ca,'disconnect'),{'provider':'twitch'},self.at)[0],200)
  self.assertEqual(self.call(self.p(self.cb,'connections'),token=self.bt)[1]['providers'][3].get('label'),None)
 def test_07_telegram_diagnostics(self):
  token='400:abcdefghijklmnopqrstuv';data={'token':token,'chat':'-12345'};original=self.db.request
  try:
   for method,hint in [('getMe','bot verification failed'),('getChat','group lookup failed'),('getChatMember','membership lookup failed')]:
    def fail(url,form=None,bearer=None,client_id=None):
     if url.endswith('/'+method):raise Problem(502,'sensitive simulated detail '+token)
     return original(url,form,bearer,client_id)
    self.db.request=fail
    status,v,_=self.call(self.p(self.ca,'telegram/connect'),data,self.at)
    self.assertEqual(status,502);self.assertIn(hint,v['error']);self.assertNotIn(token,str(v))
   self.db.request=original
   self.assertEqual(self.call(self.p(self.ca,'telegram/connect'),data,self.at)[0],200)
   self.assertEqual(next(x for x in self.call(self.p(self.ca,'connections'),token=self.at)[1]['providers'] if x['provider']=='telegram')['label'],'Telegram test')
   self.assertEqual(self.call('/ui.js?v=212')[0],200)
  finally:self.db.request=original
 def test_08_oauth_missing_cookie_and_recovery(self):
  # A cross-site callback without a cookie must not consume the pending state.
  cb=self.oauth(self.ca,self.at,'kick');q=parse_qs(urlsplit(cb).query);payload={'provider':'kick','state':q['state'][0],'code':q['code'][0]}
  status,html,_=self.call(cb);self.assertEqual(status,200);self.assertIn(b'Continue authorization',html);self.assertNotIn(payload['code'].encode(),html);self.assertNotIn(payload['state'].encode(),html)
  self.assertEqual(self.call('/oauth/continue.js')[0],200)
  self.assertEqual(self.call('/api/oauth/complete',payload)[0],401)
  self.assertIn('session+mismatch',self.call('/api/oauth/complete',payload,self.bt)[1]['location'])
  self.assertIn('Authorization+received',self.call('/api/oauth/complete',payload,self.at)[1]['location'])
  self.assertIn('expired',self.call('/api/oauth/complete',payload,self.at)[1]['location'])
  v=self.call(self.p(self.ca,'connections'),token=self.at)[1];self.assertEqual(next(p['redirect_uri'] for p in v['providers'] if p['provider']=='discord'),'http://127.0.0.1/oauth/discord/callback')
if __name__=='__main__':unittest.main(verbosity=2)

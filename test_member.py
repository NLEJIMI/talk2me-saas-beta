import http.client,json,tempfile,threading,unittest
from pathlib import Path
from activity import ActivityPlatform,utc_day,now
from server import App

class MemberProfileTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.db=ActivityPlatform(Path(self.tmp.name)/'test.sqlite',{})
  self.token,self.a=self.db.register('member@example.com','Member A','old-password-1234','member')
  self.other_token,self.b=self.db.register('other@example.com','Member B','other-password-1234','member')
  self.ot,self.owner=self.db.register('owner@example.com','Owner','owner-password-1234','creator')
  self.tid=self.db.create(self.owner['id'],'Community A','community-a')['id'];_,self.owner2=self.db.register('owner2@example.com','Owner 2','owner-password-1234','creator');self.tid2=self.db.create(self.owner2['id'],'Community B','community-b')['id']
  self.db.join(self.a['id'],self.db.invite(self.owner['id'],self.tid)['code']);self.db.join(self.a['id'],self.db.invite(self.owner2['id'],self.tid2)['code'])
  with self.db.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(self.tid,self.a['id'],'kick',utc_day(now()),17,17,now()))
  self.app=App(('127.0.0.1',0),self.db,'http://127.0.0.1','beta-code-0123456789012345',False);self.thread=threading.Thread(target=self.app.serve_forever,daemon=True);self.thread.start()
 def tearDown(self):self.app.shutdown();self.app.server_close();self.thread.join();self.tmp.cleanup()
 def call(self,path,data=None,token=None,origin='http://127.0.0.1'):
  c=http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10);h={'Cookie':'t2beta='+token} if token else {};body=None
  if data is not None:h.update({'Content-Type':'application/json','Origin':origin});body=json.dumps(data)
  c.request('POST' if data is not None else 'GET',path,body,h);r=c.getresponse();raw=r.read();out=(r.status,json.loads(raw) if r.getheader('Content-Type','').startswith('application/json') else raw);c.close();return out
 def test_profile_and_community_isolation(self):
  self.assertEqual(self.call('/api/profile',{'name':'Invalid'},None)[0],401)
  self.assertEqual(self.call('/api/profile',{'name':'A'},self.token)[0],400)
  self.assertEqual(self.call('/api/profile',{'name':'Valid','account_id':self.b['id']},self.token,'https://evil.example')[0],403)
  status,a=self.call('/api/profile',{'name':'New display name','account_id':self.b['id'],'kind':'creator'},self.token);self.assertEqual(status,200);self.assertEqual(a['name'],'New display name');self.assertEqual(a['kind'],'member');self.assertEqual(self.db.account(self.other_token)['name'],'Member B')
  p='/api/communities/';m=utc_day(now())[:7]
  self.assertEqual(self.call(p+self.tid+'/xp/leaderboard?month='+m,token=self.token)[1]['me']['xp'],17)
  self.assertIsNone(self.call(p+self.tid2+'/xp/leaderboard?month='+m,token=self.token)[1]['me'])
  self.assertEqual(self.call(p+self.tid+'/xp/leaderboard?month='+m,token=self.other_token)[0],404)
  self.assertEqual(self.call(p+self.tid+'/xp/leaderboard?month='+m,token=self.token)[1]['me']['name'],'New display name')
 def test_password_change(self):
  session,_=self.db.login('member@example.com','old-password-1234')
  self.assertEqual(self.call('/api/password',{'current_password':'wrong','new_password':'new-password-1234'},self.token)[0],403)
  self.assertEqual(self.call('/api/password',{'current_password':'old-password-1234','new_password':'short'},self.token)[0],400)
  self.assertEqual(self.call('/api/password',{'current_password':'old-password-1234','new_password':'new-password-1234'},self.token)[0],200)
  self.assertEqual(self.call('/api/me',token=self.token)[0],200);self.assertEqual(self.call('/api/me',token=session)[0],401);self.assertEqual(self.call('/api/me',token=self.other_token)[0],200)
  self.assertEqual(self.call('/api/login',{'email':'member@example.com','password':'old-password-1234'})[0],401)
  self.assertEqual(self.call('/api/login',{'email':'member@example.com','password':'new-password-1234'})[0],200)
 def test_assets(self):
  for path in ['/','/ui.js','/style.css','/manifest.webmanifest','/app-icon-192.png','/app-icon-512.png','/brand-talk2me.png']:
   self.assertEqual(self.call(path)[0],200,path)
  self.assertEqual(self.call('/health')[1]['build'],'2.9.0-live-tools')
if __name__=='__main__':unittest.main()

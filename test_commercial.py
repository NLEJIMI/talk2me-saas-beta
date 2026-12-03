import unittest,tempfile,threading,http.client,json
from pathlib import Path
from commercial import CommercialPlatform,current_month
from growth import GrowthPlatform
from platform_db import Problem,now
from activity import utc_day
from server import App

class CommercialTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'beta.sqlite';old=GrowthPlatform(cls.path,{})
  cls.tokens={};cls.ids={}
  for name,kind in [('admin','creator'),('owner','creator'),('other','creator'),('member','member')]:
   t,a=old.register(name+'@test.example',name,'test-password-123',kind);cls.tokens[name]=t;cls.ids[name]=a['id']
  cls.a=old.create(cls.ids['owner'],'Alpha','alpha')['id'];cls.b=old.create(cls.ids['other'],'Bravo','bravo')['id'];old.join(cls.ids['member'],old.invite(cls.ids['owner'],cls.a)['code']);cls.overlay=old.live(cls.ids['owner'],cls.a)['token'];old.growth_settings(cls.ids['owner'],cls.a,dict(public=True,referrals=True));cls.link=old.referral(cls.ids['member'],cls.a)['code'];old.rewards(cls.ids['owner'],cls.a,current_month(),{'items':[{'rank':1,'reward':'Badge'}]})
  with old.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(cls.a,cls.ids['member'],'kick',utc_day(now()),100,100,now()))
  cls.db=CommercialPlatform(cls.path,{},admin_id=cls.ids['admin']);cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,role=None,data=None):
  con=http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10);h={'Cookie':'t2beta='+self.tokens[role]} if role else {};body=None
  if data is not None:h.update({'Content-Type':'application/json','Origin':'http://127.0.0.1'});body=json.dumps(data)
  con.request('GET' if data is None else 'POST','/api/'+path,body,h);r=con.getresponse();v=json.loads(r.read());con.close();return r.status,v
 def p(self,tid,action):return 'communities/'+tid+'/'+action
 def test_01_access_migration(self):
  self.assertEqual(self.call('commercial/access')[0],401)
  for role in ['owner','other','member']:
   s,v=self.call('commercial/access',role);self.assertEqual(s,200);self.assertFalse(v['super_admin']);self.assertFalse(v['billing_enabled']);self.assertEqual(v['price_cents'],0 if role=='member' else 599)
   self.assertEqual(self.call('commercial/admin',role)[0],403);self.assertEqual(self.call('commercial/admin',role,{'action':'ad_note','slot':'hub','note':'forged'})[0],403)
  self.assertTrue(self.call('commercial/access','admin')[1]['super_admin']);self.assertFalse(CommercialPlatform(self.path,{},admin_id='').is_admin(self.ids['admin']));self.assertEqual(self.db.live(self.ids['owner'],self.a)['token'],self.overlay);self.assertEqual(self.db.referral(self.ids['member'],self.a)['code'],self.link)
 def test_02_workflow(self):
  admin='commercial/admin';p=self.p(self.a,'sponsors');q=self.p(self.b,'sponsors')
  self.assertEqual(self.call(p,'member')[0],403);self.assertEqual(self.call(p,'other')[0],404);self.assertEqual(self.call(p,'admin')[0],404)
  payload=dict(action='create_campaign',sponsor='Test sponsor',title='December reward',prize='Headphones',month=current_month(),min_members=1,min_active=1,quantity=1)
  self.assertEqual(self.call(admin,'admin',dict(payload,quantity=True))[0],400)
  s,v=self.call(admin,'admin',payload);self.assertEqual(s,200);cid=v['campaigns'][0]['id'];self.assertEqual(self.call(p,'owner')[1]['campaigns'],[]);self.assertEqual(self.call(p,'owner',dict(action='apply',id=cid))[0],404)
  self.assertEqual(self.call(admin,'admin',dict(action='publish',id=cid))[0],200)
  self.assertTrue(self.call(p,'owner')[1]['campaigns'][0]['eligible']);self.assertFalse(self.call(q,'other')[1]['campaigns'][0]['eligible']);self.assertEqual(self.call(q,'other',dict(action='apply',id=cid))[0],403)
  self.assertEqual(self.call(p,'owner',dict(action='assign',id=cid,rank=1))[0],403)
  self.assertEqual(self.call(p,'owner',dict(action='apply',id=cid))[0],200);self.assertEqual(self.call(p,'owner',dict(action='apply',id=cid))[0],409)
  self.assertEqual(self.call(admin,'owner',dict(action='approve',id=cid,community_id=self.a))[0],403);self.assertEqual(self.call(admin,'admin',dict(action='approve',id=cid,community_id=self.a))[0],200);self.assertEqual(self.call(admin,'admin',dict(action='approve',id=cid,community_id=self.a))[0],409)
  self.assertEqual(self.call(q,'other',dict(action='assign',id=cid,rank=1))[0],403);self.assertEqual(self.call(p,'owner',dict(action='assign',id=cid,rank=1))[0],200);self.assertEqual(self.call(p,'owner',dict(action='assign',id=cid,rank=2))[0],409)
  self.assertEqual(self.call(admin,'admin',dict(action='close',id=cid))[0],200)
  self.assertEqual(self.db.rewards(self.ids['owner'],self.a,current_month()),[{'rank':1,'reward':'Badge'}]);self.assertEqual(self.db.rewards(self.ids['member'],self.a,current_month()),[{'rank':1,'reward':'Badge + Test sponsor · Headphones'}]);self.assertEqual(self.db.leaderboard(self.ids['member'],self.a,current_month())['me']['reward'],'Badge + Test sponsor · Headphones');self.assertEqual(self.db.rewards(self.ids['other'],self.b,current_month()),[])
  self.db.rewards(self.ids['owner'],self.a,current_month(),{'items':[]});self.assertEqual(self.db.rewards(self.ids['member'],self.a,current_month())[0]['reward'],'Test sponsor · Headphones')
  reopened=CommercialPlatform(self.path,{},admin_id=self.ids['admin']);self.assertEqual(reopened.sponsor_rewards(self.ids['member'],self.a,current_month())[0]['rank'],1)
 def test_03_ad_and_tenant_isolation(self):
  s,v=self.call('commercial/admin','admin',{'action':'ad_note','slot':'hub','note':'Reserved for later'});self.assertEqual(s,200);self.assertEqual(len(v['ads']),3);self.assertTrue(all(not a['enabled'] for a in v['ads']));self.assertFalse(v['billing_enabled']);self.assertNotIn('password_hash',json.dumps(v));self.assertNotIn('secret',json.dumps(v));self.assertEqual(self.call('commercial/admin','admin',{'action':'ad_note','slot':'evil','note':'x'})[0],400)
  for action in ['overview','members','connections','xp/leaderboard?month='+current_month(),'rewards?month='+current_month(),'contests','missions','referral','sponsors','last-button']:
   self.assertEqual(self.call(self.p(self.a,action),'other')[0],404,action)
  with self.db.db() as c:self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
if __name__=='__main__':unittest.main()

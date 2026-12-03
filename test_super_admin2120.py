import unittest,tempfile,threading,http.client,json
from beta import BetaPlatform
from server import App
from platform_db import Problem
class SuperAdminTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.db=BetaPlatform(cls.tmp.name+'/test.sqlite',{});cls.ids={};cls.tokens={}
  for n,k in [('admin','creator'),('owner','creator'),('member','member')]:
   t,a=cls.db.register(n+'@example.com',n,'test-password-1234',k,'Alpha community' if n=='owner' else None);cls.ids[n]=a['id'];cls.tokens[n]=t
  cls.db.admin_id=cls.ids['admin'];cls.tid=cls.db.list_communities(cls.ids['owner'])[0]['id'];cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,role=None,data=None,origin='http://127.0.0.1'):
  c=http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10);h={'Cookie':'t2beta='+self.tokens[role]} if role else {};body=None
  if data is not None:h.update({'Content-Type':'application/json','Origin':origin});body=json.dumps(data)
  c.request('GET' if data is None else 'POST',path,body,h);r=c.getresponse();raw=r.read();v=json.loads(raw) if r.getheader('Content-Type').startswith('application/json') else raw;c.close();return r.status,v
 def test_01_access(self):
  for section in ['overview','accounts','communities','beta']:
   p='/api/super-admin/'+section;self.assertEqual(self.call(p)[0],401);self.assertEqual(self.call(p,'owner')[0],403);self.assertEqual(self.call(p,'member')[0],403);self.assertEqual(self.call(p,'admin')[0],200)
  self.assertEqual(self.call('/super-admin')[0],200);self.assertEqual(self.call('/super-admin.js')[0],200);self.assertEqual(self.call('/super-admin.css')[0],200)
  self.assertEqual(self.call('/api/super-admin/accounts','owner',{'action':'suspend','id':self.ids['member'],'reason':'forged'})[0],403)
  self.assertEqual(self.call('/api/super-admin/beta','admin',{'action':'registration','kind':'creator','enabled':False},'https://evil.example')[0],403)
 def test_02_directory(self):
  p='/api/super-admin/accounts';s,v=self.call(p+'?q=member','admin');self.assertEqual(s,200);self.assertEqual(v['total'],1);self.assertEqual(v['items'][0]['id'],self.ids['member']);self.assertNotIn('password_hash',json.dumps(v));self.assertNotIn('salt',json.dumps(v));self.assertEqual(self.call(p+'?page=0','admin')[0],400);self.assertEqual(self.call(p+'?page=bad','admin')[0],400)
  _,v=self.call('/api/super-admin/communities?q=Alpha','admin');self.assertEqual(v['items'][0]['id'],self.tid);self.assertEqual(v['items'][0]['owner_email'],'owner@example.com')
 def test_03_account_controls(self):
  p='/api/super-admin/accounts';self.assertEqual(self.call(p,'admin',{'action':'suspend','id':self.ids['admin'],'reason':'x'})[0],403)
  self.assertEqual(self.call(p,'admin',{'action':'suspend','id':self.ids['member'],'reason':'Test'})[0],200);self.assertEqual(self.call('/api/me','member')[0],401)
  self.assertEqual(self.call('/api/login',data={'email':'member@example.com','password':'test-password-1234'})[0],403)
  self.assertEqual(self.call(p,'admin',{'action':'restore','id':self.ids['member']})[0],200);self.tokens['member']=self.db.login('member@example.com','test-password-1234')[0];self.assertEqual(self.call('/api/me','member')[0],200)
  self.assertEqual(self.call(p,'admin',{'action':'revoke_sessions','id':self.ids['member']})[0],200);self.assertEqual(self.call('/api/me','member')[0],401);self.tokens['member']=self.db.login('member@example.com','test-password-1234')[0]
 def test_04_registration(self):
  p='/api/super-admin/beta';self.assertEqual(self.call(p,'admin',{'action':'registration','kind':'creator','enabled':False})[0],200)
  payload={'email':'new@example.com','name':'New test','password':'test-password-1234','kind':'creator','beta_code':'beta-code-0123456789012345'}
  self.assertEqual(self.call('/api/register',data=payload)[0],403);self.assertEqual(self.call('/api/me','owner')[0],200)
  self.assertEqual(self.call(p,'admin',{'action':'registration','kind':'creator','enabled':True})[0],200);self.assertEqual(self.call('/api/register',data=payload)[0],200)
 def test_05_community_hold(self):
  p='/api/super-admin/communities';self.db.growth_settings(self.ids['owner'],self.tid,{'public':True,'referrals':True});slug=self.db.list_communities(self.ids['owner'])[0]['slug'];self.assertEqual(self.call('/api/public-community/'+slug)[0],200)
  self.assertEqual(self.call(p,'admin',{'action':'unlist','id':self.tid,'reason':'Test visibility'})[0],200);self.assertEqual(self.call('/api/public-community/'+slug)[0],404)
  self.assertEqual(self.call('/api/communities/'+self.tid+'/growth','owner',{'public':True,'referrals':True})[0],403);self.assertEqual(self.call('/api/join-public','member',{'id':self.tid})[0],404)
  self.assertEqual(self.call(p,'admin',{'action':'release','id':self.tid})[0],200);self.assertEqual(self.call('/api/public-community/'+slug)[0],404);self.db.growth_settings(self.ids['owner'],self.tid,{'public':True,'referrals':True});self.assertEqual(self.call('/api/public-community/'+slug)[0],200)
  _,a=self.call('/api/commercial/admin','admin');self.assertIn('community.unlist',[x['action'] for x in a['audit']]);self.assertIn('account.suspend',[x['action'] for x in a['audit']])
if __name__=='__main__':unittest.main()

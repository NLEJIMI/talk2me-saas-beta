import http.client,json,tempfile,threading,unittest,sqlite3
from pathlib import Path
from platform_db import Platform,Problem
from server import App
class FoundationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'beta.sqlite3';cls.db=Platform(cls.path)
  cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.port=cls.app.server_port;cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,data=None,cookie='',origin='http://127.0.0.1'):
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10);h={'Cookie':cookie};body=None
  if data is not None:h.update({'Content-Type':'application/json','Origin':origin});body=json.dumps(data)
  c.request('POST' if data is not None else 'GET',path,body,h);r=c.getresponse();out=(r.status,json.loads(r.read()),r.getheader('Set-Cookie','').split(';')[0]);c.close();return out
 def test_http_isolation(self):
  def reg(name,kind):
   status,a,c=self.call('/api/register',{'name':name,'email':name+'@example.com','password':'long-test-password','kind':kind,'beta_code':self.app.signup_code});self.assertEqual(status,200);return a,c
  a,ac=reg('Alpha','creator');b,bc=reg('Bravo','creator');m,mc=reg('Member','member');n,nc=reg('Other','member')
  self.assertEqual(self.call('/api/communities')[0],401)
  self.assertEqual(self.call('/api/communities',{'name':'Bad','slug':'bad'},mc)[0],403)
  _,ca,_=self.call('/api/communities',{'name':'Alpha club','slug':'alpha'},ac);_,cb,_=self.call('/api/communities',{'name':'Bravo club','slug':'bravo'},bc);pa='/api/communities/'+ca['id'];pb='/api/communities/'+cb['id']
  self.assertEqual(self.call(pa,cookie=bc)[0],404)
  self.assertEqual(self.call(pa+'/settings',{'description':'attack','color':'#ffffff'},bc)[0],404)
  self.assertEqual(self.call(pa+'/members',cookie=bc)[0],404)
  self.assertEqual(self.call(pa+'/invite',{},bc)[0],404)
  self.assertEqual(self.call(pa+'/remove',{'account_id':a['id']},bc)[0],404)
  self.assertEqual(self.call(pa+'/settings',{'description':'Alpha only','color':'#018DFF'},ac)[0],200)
  self.assertEqual(self.call(pb,cookie=bc)[1]['description'],'')
  _,inv,_=self.call(pa+'/invite',{},ac);self.assertEqual(self.call('/api/join',{'code':inv['code']},mc)[0],200)
  self.assertEqual(self.call('/api/join',{'code':inv['code']},nc)[0],404)
  self.assertEqual(self.call(pa,cookie=mc)[1]['role'],'member')
  self.assertEqual(self.call(pb,cookie=mc)[0],404)
  self.assertEqual(self.call(pa+'/settings',{'description':'attack','color':'#ffffff'},mc)[0],403)
  self.assertEqual(self.call(pa+'/invite',{},mc)[0],403)
  self.assertEqual(self.call(pa+'/members',cookie=mc)[0],403)
  self.assertEqual(self.call(pa+'/remove',{'account_id':a['id']},mc)[0],403)
  _,inv,_=self.call(pb+'/invite',{},bc);self.assertEqual(self.call('/api/join',{'code':inv['code']},ac)[0],200)
  self.assertEqual(self.call(pb+'/settings',{'description':'attack','color':'#ffffff'},ac)[0],403)
  self.assertEqual(len(self.call('/api/communities',cookie=ac)[1]),2)
  self.assertEqual(self.call(pa+'/remove',{'account_id':m['id']},ac)[0],200)
  self.assertEqual(self.call(pa,cookie=mc)[0],404)
  self.assertEqual(self.call(pa+'/remove',{'account_id':a['id']},ac)[0],404)
  self.assertEqual(self.call(pa+'/settings',{'description':'x','color':'#ffffff'},ac,origin='https://evil.example')[0],403)
  self.assertEqual(self.call('/api/logout',{},ac)[0],200);self.assertEqual(self.call('/api/me',cookie=ac)[0],401)
  self.assertEqual(Platform(self.path).community(b['id'],cb['id'])['role'],'owner')
 def test_no_plaintext_secrets(self):
  t,a=self.db.register('secret@example.org','Secret','another-long-password','creator');c=self.db.create(a['id'],'Secret club','secret-club');inv=self.db.invite(a['id'],c['id']);
  with self.db.db() as conn:
   row=conn.execute('SELECT * FROM accounts WHERE id=?',(a['id'],)).fetchone();self.assertNotEqual(row['password_hash'],b'another-long-password');self.assertIsNone(conn.execute('SELECT 1 FROM sessions WHERE token_hash=?',(t,)).fetchone());self.assertIsNone(conn.execute('SELECT 1 FROM invites WHERE token_hash=?',(inv['code'],)).fetchone());self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
 def test_registration_gate(self):
  self.assertEqual(self.call('/api/register',{'beta_code':'wrong'})[0],403)
  self.assertEqual(self.call('/api/login',{'email':'nonexistent@example.com','password':'incorrect'})[0],401)
if __name__=='__main__':unittest.main(verbosity=2)

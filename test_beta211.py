import tempfile,unittest,sqlite3,concurrent.futures,threading,http.client,json
from pathlib import Path
from beta import BetaPlatform,pre_upgrade_backup
from growth_completion import GrowthCompletionPlatform
from platform_db import Problem,now
from server import App

class BetaTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'db.sqlite';self.old=GrowthCompletionPlatform(self.path,{})
  self.ot,o=self.old.register('owner@test.example','Owner','test-password-123','creator','Alpha');self.mt,m=self.old.register('member@test.example','Member','test-password-123','member');self.xt,x=self.old.register('other@test.example','Other','test-password-123','creator','Bravo');self.o=o['id'];self.m=m['id'];self.x=x['id'];self.a=self.old.list_communities(self.o)[0]['id'];self.b=self.old.list_communities(self.x)[0]['id'];self.old.join(self.m,self.old.invite(self.o,self.a)['code'])
 def cmd(self,action,**kw):return self.d.live_tools(self.o,self.a,'giveaway',dict(action=action,**kw))
 def test_migration_unifies_entries_history_and_sources(self):
  old=self.old;rows=old.live_tools(self.o,self.a);tokens={x['kind']:x['token'] for x in rows}
  for k,n in [('cases','Alice'),('cards','Bob'),('slots','Alice')]:old.live_tools(self.o,self.a,k,dict(action='add',name=n))
  old.live(self.o,self.a,dict(action='save',title='Old',message='',participants='Carl'));old.live(self.o,self.a,dict(action='draw'));legacy=old.live(self.o,self.a)['token']
  old.live_tools(self.o,self.a,'cards',dict(action='draw'));self.d=BetaPlatform(self.path,{})
  v=self.d.live_tools(self.o,self.a);self.assertEqual(len(v),1);v=v[0];self.assertEqual(v['token'],tokens['cases']);self.assertEqual(v['animation'],'cards');self.assertEqual({x['name'] for x in v['participants']},{'Alice','Bob','Carl'});self.assertEqual({x['status'] for x in v['history']},{'cancelled','legacy'});self.assertFalse(self.d.overlay(legacy)['visible'])
  for k in ('cards','slots'):
   self.assertTrue(self.d.live_overlay(tokens[k])['retired']);self.assertFalse(self.d.live_overlay(tokens[k])['visible']);
   with self.assertRaises(Problem):self.d.live_tools(self.o,self.a,k,dict(action='add',name='D'))
  with self.assertRaises(Problem):self.d.live(self.o,self.a,dict(action='draw'))
  self.d=BetaPlatform(self.path,{});self.assertEqual(len(self.d.live_tools(self.o,self.a)[0]['history']),2)
 def test_one_token_three_animations_repeat_and_restart(self):
  self.d=BetaPlatform(self.path,{});self.cmd('add',name='Alice');self.cmd('add',name='Bob');token=self.d.live_tools(self.o,self.a)[0]['token']
  for k in ('cases','cards','slots'):
   v=self.cmd('draw',animation=k);self.assertEqual(v['token'],token);self.assertEqual(v['animation'],k);self.assertEqual(self.d.live_overlay(token)['reveal_style'],k);self.assertEqual(len(v['participants']),2)
   self.d=BetaPlatform(self.path,{});self.assertEqual(self.d.live_tools(self.o,self.a)[0]['phase'],'running')
   with self.assertRaises(Problem):self.cmd('settings',keyword='join',duration=45,volume=42,sound=True,animation='cards')
   self.cmd('cancel')
  self.assertEqual(len(self.d.live_tools(self.o,self.a)[0]['history']),3)
  with self.assertRaises(Problem):self.cmd('draw',animation='invalid')
 def test_concurrent_draw_and_isolation(self):
  self.d=BetaPlatform(self.path,{});self.cmd('add',name='Alice')
  def start(k):
   try:return self.cmd('draw',animation=k)['phase']
   except Problem as e:return e.status
  with concurrent.futures.ThreadPoolExecutor(8) as pool:out=list(pool.map(start,['cases','cards','slots','cards','slots','cases','cards','cases']))
  self.assertEqual(out.count('running'),1);self.assertEqual(out.count(409),7)
  for aid in (self.m,self.x):
   with self.assertRaises(Problem):self.d.live_tools(aid,self.a,'giveaway',dict(action='reset'))
  self.assertNotEqual(self.d.live_tools(self.x,self.b)[0]['token'],self.d.live_tools(self.o,self.a)[0]['token'])
 def test_backup_restore_and_settings_do_not_reenable(self):
  self.d=BetaPlatform(self.path,{});self.cmd('add',name='Alice');self.d.widgets(self.o,self.a,dict(kind='horse',enabled=True));horse=next(x for x in self.d.widgets(self.o,self.a) if x['kind']=='horse');self.d.widgets(self.o,self.a,dict(kind='horse',enabled=False));v=self.d.widgets(self.o,self.a,dict(kind='horse',config={**horse['config'],'max_bet':200}));self.assertFalse(next(x for x in v if x['kind']=='horse')['enabled']);self.d.last_button(self.o,self.a,dict(action='settings',enabled=False,reward=10));self.assertFalse(self.d.last_button(self.o,self.a,dict(action='settings',reward=20))['enabled'])
  p=self.d.backup(Path(self.tmp.name)/'restore.sqlite');self.assertEqual(p.stat().st_mode&0o777,0o600);restored=BetaPlatform(p,{});self.assertEqual(restored.live_tools(self.o,self.a)[0]['participants'][0]['name'],'Alice');self.assertEqual(restored.live_tools(self.o,self.a)[0]['token'],self.d.live_tools(self.o,self.a)[0]['token'])
  with restored.db() as c:self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
 def test_unified_chat_and_preupgrade_snapshot(self):
  old=self.old;rows=old.live_tools(self.o,self.a);snapshot=pre_upgrade_backup(self.path);self.assertIsNotNone(snapshot)
  with sqlite3.connect(snapshot) as c:self.assertEqual(c.execute('SELECT count(*) FROM live_tool WHERE community_id=?',(self.a,)).fetchone()[0],3)
  self.d=BetaPlatform(self.path,{});self.assertIsNone(pre_upgrade_backup(self.path));self.cmd('settings',keyword='join',duration=45,volume=42,sound=True,animation='slots');self.cmd('open')
  with self.d.db() as c:
   c.execute('INSERT INTO studio_connections VALUES(?,?,?,?,?,?)',(self.a,'kick','201','Kick',b'fixture',now()));c.execute('INSERT INTO xp_sources VALUES(?,?,?,?,?,?,?,?)',(self.a,'kick','201',b'fixture',1,'Ready','sub-1',0))
  self.d.live_chat('201','12','ev1',now(),'join','sub-1','Viewer');self.d.live_chat('201','12','ev1',now(),'join','sub-1','Viewer');v=self.d.live_tools(self.o,self.a)[0];self.assertEqual(len(v['participants']),1);token=v['token'];self.cmd('draw',animation='cards')
  with self.d.db() as c:c.execute("UPDATE live_tool SET ends=? WHERE community_id=? AND kind='cases'",(now(),self.a))
  v=self.d.live_tools(self.o,self.a)[0];self.assertEqual(v['phase'],'claim_window');self.assertEqual(v['history'][0]['chat_status'],'pending');self.d.live_chat('201','12','ev2',now(),'hello','sub-1','Viewer');self.assertEqual(self.d.live_tools(self.o,self.a)[0]['phase'],'claimed');self.assertEqual(self.d.live_overlay(token)['reveal_style'],'cards')
 def test_http_permissions_and_csrf(self):
  self.d=BetaPlatform(self.path,{});app=App(('127.0.0.1',0),self.d,'http://127.0.0.1','beta-code-0123456789012345',False);app.origin='http://127.0.0.1:'+str(app.server_port);th=threading.Thread(target=app.serve_forever,daemon=True);th.start()
  def call(path,token='',data=None,origin=None):
   conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=10);conn.request('GET' if data is None else 'POST',path,None if data is None else json.dumps(data),{'Cookie':'t2beta='+token,'Origin':origin or app.origin,'Content-Type':'application/json'});r=conn.getresponse();out=(r.status,json.loads(r.read()));conn.close();return out
  try:
   self.assertEqual(call('/health')[1]['build'],'2.12.0-super-admin');self.assertEqual(call('/ready')[0],200);p='/api/communities/'+self.a+'/live-tools/giveaway';self.assertEqual(call(p)[0],401);self.assertEqual(call(p,self.mt)[0],403);self.assertEqual(call(p,self.xt)[0],404);self.assertEqual(call(p,self.ot,dict(action='add',name='Alice'),'https://wrong.example')[0],403);self.assertEqual(call(p,self.ot,dict(action='add',name='Alice'))[0],200)
  finally:app.shutdown();app.server_close();th.join()
if __name__=='__main__':unittest.main()

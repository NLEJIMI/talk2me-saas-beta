import tempfile,unittest,time
from pathlib import Path
from live_tools import LivePlatform,TOOLS
from widgets import WidgetPlatform
from platform_db import Problem,now
class LiveTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name)/'db.sqlite';old=WidgetPlatform(p,{})
  self.ot,o=old.register('owner@test.example','Owner','test-password-123','creator','Alpha');self.mt,m=old.register('member@test.example','Member','test-password-123','member');_,x=old.register('other@test.example','Other','test-password-123','creator','Bravo');self.o=o['id'];self.m=m['id'];self.x=x['id'];self.a=old.list_communities(self.o)[0]['id'];self.b=old.list_communities(self.x)[0]['id'];old.join(self.m,old.invite(self.o,self.a)['code']);self.legacy=old.live(self.o,self.a)['token'];self.d=LivePlatform(p,{})
 def cmd(self,k,action,**kw):return self.d.live_tools(self.o,self.a,k,dict(action=action,**kw))
 def get(self,k):return self.d.live_tools(self.o,self.a,k)
 def end(self,k,offset=0):
  with self.d.db() as c:c.execute('UPDATE live_tool SET ends=? WHERE community_id=? AND kind=?',(now()-offset,self.a,k))
 def test_migration_tokens_permissions(self):
  d=self.d;self.assertEqual(d.live(self.o,self.a)['token'],self.legacy);rows=d.live_tools(self.o,self.a);self.assertEqual(len(set(x['token'] for x in rows)),3);self.assertEqual([x['token'] for x in rows],[x['token'] for x in d.live_tools(self.o,self.a)]);self.assertFalse(d.live_overlay(rows[0]['token'])['visible'])
  for aid in (self.m,self.x):
   with self.assertRaises(Problem):d.live_tools(aid,self.a,'cases',{'action':'reset'})
  self.assertNotEqual(d.live_tools(self.x,self.b)[0]['token'],rows[0]['token'])
 def test_cases_draw_claim_reset(self):
  self.cmd('cases','add',name='Alice');self.cmd('cases','add',name='Bob');v=self.cmd('cases','draw');token=v['token'];self.assertIsNone(v['winner']);self.assertEqual(v['phase'],'running');overlay=self.d.live_overlay(token);self.assertEqual(len(overlay['slots']),8);self.assertIsNone(next(s for s in overlay['slots'] if s['gold'])['name']);self.assertIsNone(overlay['winner']);self.assertTrue(overlay['visible']);self.end('cases');v=self.get('cases');self.assertIn(v['winner'],['Alice','Bob']);self.assertEqual(v['phase'],'claim_window');self.assertEqual(self.cmd('cases','claimed')['phase'],'claimed');self.assertEqual(len(self.get('cases')['participants']),2);self.cmd('cases','reset');v=self.get('cases');self.assertEqual(len(v['participants']),0);self.assertEqual(len(v['history']),1);self.assertEqual(v['token'],token)
 def test_timeout_removal_and_repeat(self):
  self.cmd('cards','add',name='One');self.cmd('cards','add',name='Two');self.cmd('cards','draw');self.end('cards',31);v=self.get('cards');self.assertEqual(v['phase'],'unclaimed');winner=v['winner'];self.assertFalse(self.d.live_overlay(v['token'])['visible']);v=self.cmd('cards','unclaimed');self.assertEqual(len(v['participants']),1);self.assertNotEqual(v['participants'][0]['name'],winner);self.cmd('cards','draw');self.assertEqual(self.get('cards')['round'],2)
 def test_chat_identity_and_replay(self):
  d=self.d;self.cmd('slots','settings',keyword='join',duration=45,sound=True,volume=42);self.cmd('slots','open')
  with d.db() as c:
   c.execute('INSERT INTO studio_connections VALUES(?,?,?,?,?,?)',(self.a,'kick','201','Kick',b'fixture',now()));c.execute('INSERT INTO xp_sources VALUES(?,?,?,?,?,?,?,?)',(self.a,'kick','201',b'fixture',1,'Ready','sub-1',0))
  def chat(uid,event,text,sub='sub-1'):d.live_chat('201',uid,event,now(),text,sub,'Viewer'+uid)
  chat('12','ev1','join','wrong');self.assertEqual(len(self.get('slots')['participants']),0);chat('12','ev1','join');chat('12','ev1','join');chat('12','ev2','join');self.assertEqual(len(self.get('slots')['participants']),1);self.cmd('slots','draw');self.end('slots');v=self.get('slots');self.assertEqual(v['winner'],'Viewer12');self.assertEqual(v['history'][0]['chat_status'],'pending');chat('99','ev3','hello');self.assertEqual(self.get('slots')['phase'],'claim_window');chat('12','ev4','hello');self.assertEqual(self.get('slots')['phase'],'claimed')
 def test_one_draw_at_time(self):
  for k in ('cases','cards'):self.cmd(k,'add',name='One')
  self.cmd('cases','draw');
  with self.assertRaises(Problem):self.cmd('cards','draw')
  self.cmd('cases','cancel');self.assertEqual(self.cmd('cards','draw')['phase'],'running')
 def test_widget_toggle_preserves_config(self):
  d=self.d;items=d.widgets(self.o,self.a);horse=next(x for x in items if x['kind']=='horse');cfg={**horse['config'],'max_bet':200};d.widgets(self.o,self.a,dict(kind='horse',enabled=True,config=cfg));v=d.widgets(self.o,self.a,dict(kind='horse',enabled=False));self.assertEqual(next(x for x in v if x['kind']=='horse')['config'],cfg)
if __name__=='__main__':unittest.main()

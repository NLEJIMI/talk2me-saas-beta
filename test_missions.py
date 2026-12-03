import unittest,tempfile,threading,http.client,json,concurrent.futures
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from missions import MissionsPlatform,day
from activity import ActivityPlatform,utc_day,now
from server import App

class MissionContestTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'test.sqlite'
  old=ActivityPlatform(cls.path,{})
  cls.ot,cls.o=old.register('owner@example.com','Owner','test-password-1234','creator')
  cls.mt,cls.m=old.register('member@example.com','Member','test-password-1234','member')
  cls.xt,cls.x=old.register('other@example.com','Other','test-password-1234','creator')
  cls.tid=old.create(cls.o['id'],'Community','community')['id'];cls.other=old.create(cls.x['id'],'Other','other')['id']
  old.join(cls.m['id'],old.invite(cls.o['id'],cls.tid)['code']);old.join(cls.m['id'],old.invite(cls.x['id'],cls.other)['code'])
  cls.today=utc_day(now());cls.week=(day(cls.today)-timedelta(days=day(cls.today).weekday())).isoformat();cls.weekend=(day(cls.week)+timedelta(days=6)).isoformat()
  with old.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(cls.tid,cls.m['id'],'discord',cls.today,7,7,now()))
  cls.obs=old.live(cls.o['id'],cls.tid)['token'];cls.db=MissionsPlatform(cls.path,{})
  cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,data=None,token=None):
  c=http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10);headers={'Cookie':'t2beta='+token} if token else {};body=None
  if data is not None:headers.update({'Content-Type':'application/json','Origin':'http://127.0.0.1'});body=json.dumps(data)
  c.request('POST' if data is not None else 'GET',path,body,headers);r=c.getresponse();out=(r.status,json.loads(r.read()));c.close();return out
 def p(self,action,tid=None):return '/api/communities/'+(tid or self.tid)+'/'+action
 def create(self,kind,**extra):
  d=dict(kind=kind,title=kind,description='Question or task',xp=10,start_day=self.today,end_day=self.today);d.update(extra);st,v=self.call(self.p('missions'),d,self.ot);self.assertEqual(st,200,v);return v['id']
 def test_01_migration_and_authority(self):
  self.assertEqual(self.call(self.p('xp/leaderboard')+'?month='+self.today[:7],token=self.mt)[1]['me']['xp'],7)
  self.assertEqual(self.call(self.p('live'),token=self.ot)[1]['token'],self.obs)
  self.assertEqual(self.call(self.p('missions')+'?owner=1',token=self.mt)[0],403)
  self.assertEqual(self.call(self.p('missions'),token=self.xt)[0],404)
  d=dict(kind='checkin',title='x',xp=9999,start_day=self.today,end_day=self.today)
  self.assertEqual(self.call(self.p('missions'),d,self.ot)[0],400)
  d['xp']=10;self.assertEqual(self.call(self.p('missions'),d,self.mt)[0],403)
 def test_02_checkin_concurrent_and_replace(self):
  mid=self.create('checkin');path=self.p('missions/claim')
  with concurrent.futures.ThreadPoolExecutor(4) as pool:out=list(pool.map(lambda _:self.call(path,{'id':mid,'xp':9999},self.mt)[0],range(4)))
  self.assertEqual(sorted(out),[200,409,409,409]);self.assertEqual(self.call(self.p('xp/leaderboard')+'?month='+self.today[:7],token=self.mt)[1]['me']['xp'],17)
  self.assertEqual(self.call(self.p('missions/archive'),{'id':mid},self.ot)[0],200)
  new=self.create('checkin');self.assertEqual(self.call(path,{'id':new},self.mt)[0],409)
  self.assertEqual(self.call(self.p('missions/claim',self.other),{'id':new},self.mt)[0],404)
 def test_03_poll_weekly_and_quiz(self):
  poll=self.create('poll',start_day=self.week,end_day=self.weekend,options=['A','B']);quiz=self.create('quiz',options=['A','B'],answer=1)
  v=self.call(self.p('missions'),token=self.mt)[1];self.assertTrue(all('answer' not in x and 'code_hash' not in x for x in v))
  self.assertEqual(self.call(self.p('missions/claim'),{'id':poll,'choice':1},self.mt)[1]['earned'],10)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':poll,'choice':0},self.mt)[0],409)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':quiz,'choice':0},self.mt)[1],{'earned':0,'correct':False})
  self.assertEqual(self.call(self.p('missions/claim'),{'id':quiz,'choice':1},self.mt)[0],409)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':quiz,'choice':1},self.ot)[1],{'earned':10,'correct':True})
  owner=self.call(self.p('missions')+'?owner=1',token=self.ot)[1];self.assertEqual(next(x for x in owner if x['id']==poll)['votes'],[0,1])
 def test_04_hotkey_custom_and_restart(self):
  hot=self.create('hotkey',code='TEST-CODE');custom=self.create('custom',xp=15)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':hot,'code':'wrong'},self.mt)[0],400)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':hot,'code':'test-code'},self.mt)[1]['earned'],10)
  self.assertEqual(self.call(self.p('missions/claim'),{'id':custom},self.mt)[1]['earned'],15)
  reopened=MissionsPlatform(self.path,{});self.assertEqual(reopened.leaderboard(self.m['id'],self.tid,self.today[:7])['me']['xp'],52)
  self.assertIsNone(reopened.leaderboard(self.m['id'],self.other,self.today[:7])['me'])
 def test_05_contests_and_notices(self):
  d=dict(title='Competition',description='Submit a link',prize='Community badge',visibility='public',start_day=self.today,end_day=self.today)
  st,v=self.call(self.p('contests'),d,self.ot);self.assertEqual(st,200,v);cid=v['id'];d['visibility']='private';private=self.call(self.p('contests'),d,self.ot)[1]['id']
  visible=self.call('/api/public-contests',token=self.xt)[1];self.assertIn(cid,[x['id'] for x in visible]);self.assertNotIn(private,[x['id'] for x in visible]);self.assertEqual(self.call(self.p('contests/enter'),{'id':cid},self.xt)[0],404)
  self.assertEqual(self.call(self.p('contests/enter'),{'id':cid,'submission':'My entry'},self.mt)[0],200);self.assertEqual(self.call(self.p('contests/enter'),{'id':cid},self.mt)[0],409)
  self.assertEqual(self.call(self.p('contests/entries')+'?id='+cid,token=self.mt)[0],403)
  cmd=dict(id=cid,account_id=self.m['id'],action='winner');self.assertEqual(self.call(self.p('contests/manage'),cmd,self.ot)[0],409)
  self.assertEqual(self.call(self.p('contests/manage'),dict(id=cid,action='archive'),self.ot)[0],200);self.assertEqual(self.call(self.p('contests/manage'),cmd,self.ot)[0],200)
  self.assertEqual(self.call(self.p('prize-notices'),token=self.mt)[1][0]['delivered'],0)
  cmd['action']='deliver';self.assertEqual(self.call(self.p('contests/manage'),cmd,self.ot)[0],200);self.assertEqual(self.call(self.p('prize-notices'),token=self.mt)[1][0]['delivered'],1)
  self.assertEqual(self.call(self.p('prize-notices',self.other),token=self.mt)[1],[])
 def test_06_schedule_period(self):
  with patch('missions.now',return_value=now()+86400*10):
   self.assertEqual(self.db.mission_list(self.m['id'],self.tid),[])
if __name__=='__main__':unittest.main()

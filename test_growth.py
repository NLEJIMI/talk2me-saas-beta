import unittest,tempfile,datetime
from pathlib import Path
from unittest.mock import patch
from growth import GrowthPlatform
from missions import MissionsPlatform
from platform_db import Problem,now
from activity import utc_day
class GrowthTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name)/'db.sqlite';old=MissionsPlatform(p,{})
  _,o=old.register('owner@test.example','Owner','test-password-123','creator');_,m=old.register('member@test.example','Member','test-password-123','member');_,x=old.register('other@test.example','Other','test-password-123','creator');self.o=o['id'];self.m=m['id'];self.x=x['id'];self.a=old.create(self.o,'Alpha','alpha')['id'];self.b=old.create(self.x,'Bravo','bravo')['id'];old.join(self.m,old.invite(self.o,self.a)['code']);self.obs=old.live(self.o,self.a)['token'];self.db=GrowthPlatform(p,{})
 def test_migration_public_and_permissions(self):
  d=self.db;self.assertEqual(d.live(self.o,self.a)['token'],self.obs);self.assertEqual(d.discover(self.x),[]);self.assertEqual(d.hub(self.m)[0]['id'],self.a)
  with self.assertRaises(Problem):d.growth_settings(self.m,self.a,dict(public=True,referrals=True))
  with self.assertRaises(Problem):d.join_public(self.x,self.a)
  d.growth_settings(self.o,self.a,dict(public=True,referrals=False));self.assertEqual([x['id'] for x in d.discover(self.x)],[self.a]);d.join_public(self.x,self.a);self.assertEqual(d.community(self.x,self.a)['role'],'member');self.assertEqual(d.hub(self.x)[0]['id'],self.a)
 def test_referrals_verified_once(self):
  d=self.db;d.growth_settings(self.o,self.a,dict(public=False,referrals=True));code=d.referral(self.m,self.a)['code'];self.assertEqual(code,d.referral(self.m,self.a)['code']);_,new=d.register('new@test.example','New user','test-password-123','member');aid=new['id'];d.join_referral(aid,code);self.assertFalse(d.join_referral(aid,code)['joined']);t=now();
  with self.assertRaises(Problem):d.join_referral(self.m,code)
  with self.assertRaises(Problem):d.claim_referrals(self.m,self.a)
  with d.db() as c:
   d.save_identity(c,self.m,'discord','12345','Member');d.save_identity(c,aid,'discord','54321','New user');c.execute('UPDATE growth_referrals SET joined=? WHERE invited_id=?',(t-172800,aid))
  self.assertEqual(d.claim_referrals(self.m,self.a)['xp'],0)
  with d.db() as c:
   for stamp in (t-86400,t):c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(self.a,aid,'discord',utc_day(stamp),5,5,stamp))
  self.assertEqual(d.claim_referrals(self.m,self.a)['xp'],100);self.assertEqual(d.claim_referrals(self.m,self.a)['xp'],0);self.assertEqual(d.leaderboard(self.m,self.a,utc_day(t)[:7])['me']['xp'],100);self.assertEqual(d.all_time(self.m,self.a)['me']['xp'],100)
  with self.assertRaises(Problem):d.referral(self.m,self.b)
 def test_last_button_isolated_and_settled_once(self):
  d=self.db;v=d.last_button(self.o,self.a);token=v['token'];self.assertNotEqual(token,self.obs);self.assertFalse(d.last_button(self.m,self.a)['enabled']);
  with self.assertRaises(Problem):d.last_button(self.m,self.a,{'action':'settings','enabled':True,'reward':50})
  d.last_button(self.o,self.a,{'action':'settings','enabled':True,'reward':50});d.last_button(self.o,self.a,{'action':'start'});v=d.last_button(self.m,self.a,{'action':'press'});self.assertNotIn('token',v);self.assertEqual(v['presses'],1)
  with self.assertRaises(Problem):d.last_button(self.m,self.a,{'action':'press'})
  with self.assertRaises(Problem):d.last_button(self.x,self.a)
  with d.db() as c:c.execute('UPDATE widget_last SET deadline=? WHERE community_id=?',(now()-1,self.a))
  self.assertEqual(d.last_overlay(token)['status'],'finished');d.last_overlay(token);self.assertEqual(d.leaderboard(self.m,self.a,utc_day(now())[:7])['me']['xp'],50);self.assertEqual(d.last_button(self.o,self.a)['token'],token)
  d.last_button(self.o,self.a,{'action':'settings','enabled':False,'reward':50});self.assertFalse(d.last_overlay(token)['visible'])
if __name__=='__main__':unittest.main()

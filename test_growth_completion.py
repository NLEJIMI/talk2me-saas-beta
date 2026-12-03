import tempfile,unittest,datetime
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from platform_db import Problem,now
from activity import utc_day
from live_tools import LivePlatform
from growth_completion import GrowthCompletionPlatform

class GrowthCompletionTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'db.sqlite';old=LivePlatform(self.path,{})
  _,a=old.register('owner@example.com','Alpha Owner','owner-password-123','creator','Alpha');_,b=old.register('second@example.com','Beta Owner','owner-password-123','creator','Beta');_,m=old.register('member@example.com','Member Name','member-password-123','member');self.a=a['id'];self.b=b['id'];self.m=m['id'];self.t=old.list_communities(self.a)[0]['id'];self.u=old.list_communities(self.b)[0]['id'];old.join(self.m,old.invite(self.a,self.t)['code']);self.old_obs=old.live(self.a,self.t)['token'];self.d=GrowthCompletionPlatform(self.path,{})
 def settings(self,aid,tid,category='gaming',public=True,referrals=True):return self.d.growth_settings(aid,tid,dict(public=public,referrals=referrals,category=category))
 def test_migration_categories_and_access(self):
  d=self.d;self.assertEqual(d.live(self.a,self.t)['token'],self.old_obs);self.assertEqual(d.discover(self.m),[]);self.assertEqual(d.growth_settings(self.a,self.t)['category'],'other')
  self.settings(self.a,self.t);self.settings(self.b,self.u);rows=d.discover(self.m);self.assertEqual(len(rows),2);self.assertTrue(next(x for x in rows if x['id']==self.u)['recommended']);self.assertFalse(next(x for x in rows if x['id']==self.t)['recommended']);self.settings(self.b,self.u,public=False);self.assertEqual([x['id'] for x in d.discover(self.m)],[self.t])
  with self.assertRaises(Problem):self.settings(self.m,self.t)
  with self.assertRaises(Problem):self.settings(self.a,self.t,'invalid')
 def contest(self,vis):
  return self.d.contest_create(self.a,self.t,dict(title='Winter competition',description='Public rules',prize='Sticker',visibility=vis,start_day=utc_day(now()),end_day=utc_day(now()+86400)))['id']
 def test_contest_permalink_public_only(self):
  d=self.d;public=self.contest('public');private=self.contest('private');v=d.public_contest_link(public);self.assertEqual(v['title'],'Winter competition');self.assertFalse(v['joinable']);self.assertNotIn('submission',v);self.assertNotIn('entries',v)
  with self.assertRaises(Problem):d.public_contest_link(private)
  self.settings(self.a,self.t);self.assertTrue(d.public_contest_link(public)['joinable']);d.contest_manage(self.a,self.t,dict(id=public,action='archive'))
  with self.assertRaises(Problem):d.public_contest_link(public)
 def test_live_provider_refresh_privacy_and_staleness(self):
  d=self.d;self.settings(self.a,self.t);self.settings(self.b,self.u,public=False);d.config.update(KICK_CLIENT_ID='id',KICK_CLIENT_SECRET='secret',TWITCH_CLIENT_ID='id',TWITCH_CLIENT_SECRET='secret');t=now()
  with d.db() as c:
   for tid,p,ext in [(self.t,'kick','123'),(self.t,'twitch','456'),(self.u,'kick','789')]:c.execute('INSERT INTO studio_connections VALUES(?,?,?,?,?,?)',(tid,p,ext,'channel',b'not-used',t))
  calls=[];d.request=lambda url,**kwargs:{'access_token':'test','expires_in':3600}
  def api(url,**kwargs):
   calls.append(url);q=parse_qs(urlsplit(url).query)
   if 'kick.com' in url:
    self.assertEqual(q['broadcaster_user_id'],['123']);return {'data':[{'broadcaster_user_id':123,'slug':'alpha','stream_title':'Live Alpha','stream':{'is_live':True}}]}
   self.assertEqual(q['user_id'],['456']);return {'data':[{'user_id':'456','user_login':'alpha_twitch','title':'Stream','type':'live'}]}
  d.json_api=api;d.refresh_discovery_streams();v=d.discover(self.m)[0];self.assertEqual({x['provider'] for x in v['live']},{'kick','twitch'});self.assertEqual(len(calls),2);self.assertNotIn('external_id',v['live'][0]);self.assertNotIn('secret',v['live'][0]);d.json_api=lambda *a,**k: {'data':[]};d.refresh_discovery_streams();self.assertEqual(d.discover(self.m)[0]['live'],[]);d.json_api=api;d.refresh_discovery_streams()
  with d.db() as c:c.execute('UPDATE discovery_stream SET checked=?',(now()-181,))
  self.assertEqual(d.discover(self.m)[0]['live'],[]);d.refresh_discovery_streams();self.settings(self.a,self.t,public=False);self.assertEqual(d.discover(self.m),[])
 def test_referrals_same_platform_and_owner_stats(self):
  d=self.d;self.settings(self.a,self.t);code=d.referral(self.m,self.t)['code'];_,new=d.register('new@example.com','New Member','member-password-123','member');aid=new['id'];d.join_referral(aid,code);t=now()
  with d.db() as c:
   c.execute('UPDATE growth_referrals SET joined=? WHERE invited_id=?',(t-172800,aid));d.save_identity(c,self.m,'discord','12345','Member');d.save_identity(c,aid,'kick','54321','New')
   for stamp in (t-86400,t):c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(self.t,aid,'discord',utc_day(stamp),5,5,stamp))
  self.assertEqual(d.claim_referrals(self.m,self.t)['xp'],0);self.assertEqual(d.referral_analytics(self.a,self.t)['summary']['qualified'],0)
  with d.db() as c:d.save_identity(c,aid,'discord','54321','New')
  self.assertEqual(d.referral_analytics(self.a,self.t)['summary']['qualified'],1);self.assertEqual(d.claim_referrals(self.m,self.t)['xp'],100);self.assertEqual(d.claim_referrals(self.m,self.t)['xp'],0);v=d.referral_analytics(self.a,self.t);self.assertEqual(v['summary']['rewarded'],1);self.assertEqual(v['summary']['xp'],100);self.assertEqual(v['top'][0]['name'],'Member Name');self.assertEqual(d.referral_analytics(self.b,self.u)['summary']['invited'],0)
  with self.assertRaises(Problem):d.referral_analytics(self.m,self.t)
  with self.assertRaises(Problem):d.referral_analytics(self.b,self.t)
if __name__=='__main__':unittest.main()

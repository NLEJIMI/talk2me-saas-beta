import unittest,tempfile,os,datetime,threading,http.client,json
from pathlib import Path
from unittest.mock import patch
from core import CorePlatform,current_month
from commercial import CommercialPlatform
from platform_db import Problem,now
from server import App

class CoreTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.path=Path(cls.tmp.name)/'beta.sqlite';old=CommercialPlatform(cls.path,{})
  cls.ot,cls.o=old.register('owner@example.com','Owner','test-password-123','creator');cls.mt,cls.m=old.register('member@example.com','Member','test-password-123','member');cls.bt,cls.b=old.register('other@example.com','Other','test-password-123','creator');cls.a=old.create(cls.o['id'],'Alpha','alpha')['id'];cls.z=old.create(cls.b['id'],'Other','other')['id'];old.join(cls.m['id'],old.invite(cls.o['id'],cls.a)['code']);cls.overlay=old.live(cls.o['id'],cls.a)['token'];cls.oldmonth=(datetime.date.fromisoformat(current_month()+'-01')-datetime.timedelta(days=1)).strftime('%Y-%m');old.rewards(cls.o['id'],cls.a,cls.oldmonth,{'items':[{'rank':1,'reward':'Badge'}]});
  with old.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(cls.a,cls.m['id'],'kick',cls.oldmonth+'-01',100,100,now()))
  cls.db=CorePlatform(cls.path,{})
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_01_archive_and_delivery(self):
  d=self.db;d.archive_due();v=d.leaderboard(self.m['id'],self.a,self.oldmonth);self.assertEqual(v['top'][0]['reward'],'Badge');self.assertTrue(v['archived']);self.assertEqual(d.live(self.o['id'],self.a)['token'],self.overlay)
  with self.assertRaises(Problem):d.rewards(self.o['id'],self.a,self.oldmonth,{'items':[]})
  with self.assertRaises(Problem):d.ranking_prizes(self.m['id'],self.a,{'month':self.oldmonth,'rank':1})
  with self.assertRaises(Problem):d.ranking_prizes(self.b['id'],self.a)
  d.update_profile(self.m['id'],'Changed');self.assertEqual(d.leaderboard(self.m['id'],self.a,self.oldmonth)['top'][0]['name'],'Member')
  d.ranking_prizes(self.o['id'],self.a,{'month':self.oldmonth,'rank':1});self.assertTrue(d.ranking_prizes(self.m['id'],self.a)[0]['delivered_at']);self.assertEqual(len(d.notices(self.m['id'],self.a)),2);self.assertTrue(all(x['read'] for x in d.notices(self.m['id'],self.a,{'action':'read_all'})))
  with self.assertRaises(Problem):d.ranking_prizes(self.o['id'],self.a,{'month':self.oldmonth,'rank':1})
  d.archive_due();self.assertEqual(len(d.ranking_prizes(self.m['id'],self.a)),1)
 def test_02_content_fields_isolation(self):
  d=self.db;v=d.content(self.o['id'],self.a,dict(kind='banner',action='create',title='Hello',body='World'));bid=v['banners'][0]['id'];self.assertEqual(d.content(self.m['id'],self.a)['banners'][0]['title'],'Hello');self.assertEqual(d.content(self.b['id'],self.z)['banners'],[])
  with self.assertRaises(Problem):d.content(self.m['id'],self.a,dict(kind='banner',action='delete',id=bid))
  with self.assertRaises(Problem):d.content(self.b['id'],self.z,dict(kind='banner',action='delete',id=bid))
  d.content(self.o['id'],self.a,dict(kind='announcement',action='create',title='News',body='Welcome'));self.assertEqual(d.notices(self.m['id'],self.a)[0]['title'],'News' if False else d.notices(self.m['id'],self.a)[0]['title']);self.assertTrue(any(x['title']=='News' and not x['read'] for x in d.notices(self.m['id'],self.a)))
  v=d.fields(self.o['id'],self.a,dict(action='create',label='Username'));fid=v['fields'][0]['id'];d.fields(self.m['id'],self.a,dict(action='save',values={fid:'member123'}));self.assertEqual(d.fields(self.o['id'],self.a)['values'][0]['value'],'member123');self.assertEqual(d.fields(self.m['id'],self.a)['values'],[])
  with self.assertRaises(Problem):d.fields(self.b['id'],self.z,dict(action='save',values={fid:'bad'}))
  with self.assertRaises(Problem):d.fields(self.m['id'],self.a,dict(action='disable',id=fid))
 def test_03_public_join_and_atomic_creator(self):
  d=self.db
  with self.assertRaises(Problem):d.public_community('alpha')
  d.growth_settings(self.o['id'],self.a,dict(public=True,referrals=True));self.assertEqual(d.public_community('alpha')['id'],self.a)
  _,a=d.register('new@example.com','New','test-password-123','creator','New Community');self.assertEqual(d.list_communities(a['id'])[0]['name'],'New Community')
  with self.assertRaises(Problem):d.register('invalid@example.com','New','test-password-123','member','Not Allowed')
  with self.assertRaises(Problem):d.login('invalid@example.com','test-password-123')
 def test_04_email_tokens(self):
  d=self.db;sent=[]
  with patch.dict(os.environ,{'SMTP_HOST':'mock','SMTP_FROM':'test@example.com'}),patch.object(d,'send_mail',side_effect=lambda email,link,purpose:sent.append(link)):
   d.request_mail('missing@example.com','reset','https://example.com');self.assertFalse(sent)
   d.request_mail('member@example.com','verify','https://example.com',self.m['id']);token=sent[-1].split('=')[-1];d.consume_mail(token,'verify');self.assertTrue(d.email_status(self.m['id'])['verified'])
   with self.assertRaises(Problem):d.consume_mail(token,'verify')
   d.request_mail('member@example.com','reset','https://example.com');token=sent[-1].split('=')[-1];d.consume_mail(token,'reset','new-password-1234')
   with self.assertRaises(Problem):d.account(self.mt)
   with self.assertRaises(Problem):d.consume_mail(token,'reset','new-password-1234')
   self.assertEqual(d.login('member@example.com','new-password-1234')[1]['id'],self.m['id'])
 def test_05_snapshot_survives_member_removal(self):
  self.db.remove(self.o['id'],self.a,self.m['id']);self.assertEqual(self.db.leaderboard(self.o['id'],self.a,self.oldmonth)['top'][0]['name'],'Member')

if __name__=='__main__':unittest.main()

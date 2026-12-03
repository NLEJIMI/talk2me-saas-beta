import tempfile,unittest,datetime
from pathlib import Path
from unittest.mock import patch
from core import CorePlatform,current_month
from widgets import WidgetPlatform
from platform_db import Problem,now
from activity import utc_day

class WidgetTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);p=Path(self.tmp.name)/'db.sqlite';old=CorePlatform(p,{})
  _,o=old.register('owner@test.example','Owner','test-password-123','creator');_,m=old.register('member@test.example','Member','test-password-123','member');_,x=old.register('other@test.example','Other','test-password-123','creator');self.o=o['id'];self.m=m['id'];self.x=x['id'];self.a=old.create(self.o,'Alpha','alpha')['id'];self.b=old.create(self.x,'Bravo','bravo')['id'];old.join(self.m,old.invite(self.o,self.a)['code']);self.obs=old.last_button(self.o,self.a)['token'];self.d=WidgetPlatform(p,{})
  with self.d.db() as c:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(self.a,self.m,'kick',utc_day(now()),100,100,now()))
 def enable(self,k):
  v=self.d.widgets(self.o,self.a,{'kind':k,'enabled':True});return next(x for x in v if x['kind']==k)
 def balance(self):
  with self.d.db() as c:return self.d._balance(c,self.a,self.m,utc_day(now()))
 def force(self,k):
  with self.d.db() as c:c.execute('UPDATE widget_games SET deadline=0 WHERE community_id=? AND kind=?',(self.a,k))
 def test_registry_and_disabled_missions(self):
  d=self.d;self.assertEqual(d.last_button(self.o,self.a)['token'],self.obs)
  w=self.enable('blackjack');self.assertEqual(w['token'],self.enable('blackjack')['token']);self.assertNotEqual(w['token'],self.enable('horse')['token']);self.assertNotEqual(w['token'],next(x for x in d.widgets(self.x,self.b) if x['kind']=='blackjack')['token']);self.assertNotIn('token',next(x for x in d.widgets(self.m,self.a) if x['kind']=='blackjack'))
  with self.assertRaises(Problem):d.widgets(self.m,self.a,{'kind':'quiz','enabled':False})
  with self.assertRaises(Problem):d.game(self.x,self.a,'blackjack')
  with d.db() as c:self.assertTrue(d.mission_widget_enabled(c,self.a,'quiz'))
  d.widgets(self.o,self.a,{'kind':'quiz','enabled':False})
  with d.db() as c:self.assertFalse(d.mission_widget_enabled(c,self.a,'quiz'));self.assertTrue(d.mission_widget_enabled(c,self.b,'quiz'))
 def test_blackjack_same_xp_win_and_replay(self):
  d=self.d;w=self.enable('blackjack');shoe=[['2','S'],['7','D'],['10','S'],['10','D'],['10','H']]
  with patch('widgets.deck',return_value=shoe):v=d.game(self.m,self.a,'blackjack',{'action':'start','bet':20})
  self.assertEqual(self.balance(),80);self.assertEqual(v['phase'],'playing');self.assertIsNone(v['dealer'][1]);self.assertNotIn('deck',v);self.assertNotIn('balance',d.game_overlay(w['token']))
  v=d.game(self.m,self.a,'blackjack',{'action':'stand','round':v['round'],'cards':len(v['player'])});self.assertEqual(v['outcome'],'WIN');self.assertEqual(self.balance(),120);self.assertEqual(d.leaderboard(self.m,self.a,current_month())['me']['xp'],120);d.game_overlay(w['token']);self.assertEqual(self.balance(),120)
  with self.assertRaises(Problem):d.game(self.m,self.a,'blackjack',{'action':'stand','round':v['round'],'cards':2})
 def test_cancel_refund_and_disabled(self):
  d=self.d;w=self.enable('blackjack')
  with patch('widgets.deck',return_value=[['5','S'],['8','D'],['10','S'],['7','H'],['10','H']]):d.game(self.m,self.a,'blackjack',{'action':'start','bet':30})
  self.assertEqual(self.balance(),70);d.widgets(self.o,self.a,{'kind':'blackjack','enabled':False});self.assertEqual(self.balance(),100);self.assertFalse(d.game_overlay(w['token'])['visible']);d.widgets(self.o,self.a,{'kind':'blackjack','enabled':False});self.assertEqual(self.balance(),100)
  with self.assertRaises(Problem):d.game(self.m,self.a,'blackjack',{'action':'start','bet':10})
 def test_horse_shared_balance_and_sixfold(self):
  d=self.d;w=self.enable('horse');v=d.game(self.o,self.a,'horse',{'action':'start'});n=v['round'];d.game(self.m,self.a,'horse',{'action':'choose','horse':1,'round':n,'bet':20});self.assertEqual(self.balance(),80)
  with self.assertRaises(Problem):d.game(self.m,self.a,'horse',{'action':'choose','horse':2,'round':n,'bet':20})
  self.force('horse')
  with patch('widgets.secrets.SystemRandom.shuffle',lambda self,x:None):v=d.game_overlay(w['token'])
  self.assertEqual(v['phase'],'racing');self.assertNotIn('winner',v);self.force('horse');v=d.game_overlay(w['token']);self.assertEqual(v['winner'],1);self.assertEqual(self.balance(),200);d.game_overlay(w['token']);self.assertEqual(self.balance(),200)
 def test_cross_game_no_overdraft(self):
  d=self.d;self.enable('blackjack');self.enable('horse');v=d.game(self.o,self.a,'horse',{'action':'start'});d.game(self.m,self.a,'horse',{'action':'choose','horse':1,'round':v['round'],'bet':80})
  with self.assertRaises(Problem):d.game(self.m,self.a,'blackjack',{'action':'start','bet':30})
  self.assertEqual(self.balance(),20);d.game(self.o,self.a,'horse',{'action':'cancel'});self.assertEqual(self.balance(),100)
 def test_month_archive_refunds(self):
  d=self.d;self.enable('horse');past=(datetime.date.fromisoformat(current_month()+'-01')-datetime.timedelta(days=1)).isoformat();v=d.game(self.o,self.a,'horse',{'action':'start'});n=v['round']
  with d.db() as c:
   c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?)',(self.a,self.m,'kick',past,100,100,now()));c.execute('INSERT INTO widget_xp_stakes VALUES(?,?,?,?,?,?,NULL)',(self.a,'horse',n,self.m,past,20));d._game_delta(c,self.a,'horse',self.m,past,-20,now())
  d.archive_due();v=d.leaderboard(self.m,self.a,past[:7]);self.assertEqual(v['me']['xp'],100);self.assertTrue(v['archived'])
 def test_chat_command_replay_and_scope(self):
  d=self.d;self.enable('horse');d.game(self.o,self.a,'horse',{'action':'start'})
  with d.db() as c:
   c.execute('INSERT INTO studio_connections VALUES(?,?,?,?,?,?)',(self.a,'kick','201','Kick',b'fixture',now()));c.execute('INSERT INTO xp_sources VALUES(?,?,?,?,?,?,?,?)',(self.a,'kick','201',b'fixture',1,'Ready','sub-1',0));d.save_identity(c,self.m,'kick','112','Member')
  d.widget_chat('kick','201','112','msg-1',now(),'!horse 2 20','wrong');self.assertEqual(self.balance(),100)
  d.widget_chat('kick','201','112','msg-1',now(),'!horse 2 20','sub-1');self.assertEqual(self.balance(),80)
  d.widget_chat('kick','201','112','msg-1',now(),'!horse 2 20','sub-1');d.widget_chat('kick','201','112','msg-2',now(),'!horse 2 20','sub-1');self.assertEqual(self.balance(),80)
  self.assertEqual(d.game(self.m,self.a,'horse')['choice'],2)
 def test_blackjack_natural_payout(self):
  d=self.d;self.enable('blackjack')
  with patch('widgets.deck',return_value=[['8','S'],['9','D'],['10','S'],['A','H']]):v=d.game(self.m,self.a,'blackjack',{'action':'start','bet':20})
  self.assertEqual(v['outcome'],'BLACKJACK');self.assertEqual(v['net'],30);self.assertEqual(self.balance(),130)
if __name__=='__main__':unittest.main()

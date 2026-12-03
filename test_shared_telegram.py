import tempfile,unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from cryptography.fernet import Fernet
from activity import ActivityPlatform,now,utc_day
from platform_db import Problem

class SharedTelegramTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.origin='https://beta.example';self.webhook='';self.admin=True;self.bot_status='administrator';self.privacy_disabled=True;self.calls=[]
  self.db=ActivityPlatform(Path(self.tmp.name)/'test.sqlite',{'STUDIO_ENCRYPTION_KEY':Fernet.generate_key().decode(),'TELEGRAM_BOT_TOKEN':'456:test_token'},self.fake)
  self.st,self.owner=self.db.register('creator@example.com','Creator','password-1234567','creator');self.mt,self.member=self.db.register('member@example.com','Member','password-1234567','member');self.tid=self.db.create(self.owner['id'],'Group A','group-a')['id'];self.tid2=self.legacy_second_group();self.db.join(self.member['id'],self.db.invite(self.owner['id'],self.tid)['code']);self.a=self.owner['id'];self.m=self.member['id']
 def legacy_second_group(self):
  # Existing multi-community account: migration must keep access, but new creation is limited.
  import uuid
  tid=uuid.uuid4().hex
  with self.db.db() as c:
   c.execute('INSERT INTO communities VALUES(?,?,?,?)',(tid,'group-b','Group B',now()))
   c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,self.owner['id'],'owner',now()))
   c.execute('INSERT INTO community_settings(community_id) VALUES(?)',(tid,))
  return tid
 def tearDown(self):self.tmp.cleanup()
 def fake(self,url,form=None,**kwargs):
  self.calls.append((url,form));method=url.rsplit('/',1)[1]
  if method=='getMe':r={'id':456,'username':'Talk2MePlatformBot','is_bot':True,'can_read_all_group_messages':self.privacy_disabled}
  elif method=='getWebhookInfo':r={'url':self.webhook}
  elif method=='setWebhook':self.webhook=form['url'];r=True
  elif method=='getChat':r={'type':'supergroup','id':int(form['chat_id']),'title':'Group '+form['chat_id']}
  elif method=='getChatMember':r={'status':self.bot_status if str(form['user_id'])=='456' else 'administrator' if self.admin else 'member'}
  elif method=='getChatAdministrators':r=[{'user':{'id':901},'status':'administrator'}] if self.admin else []
  elif method=='sendMessage':r={}
  else:raise AssertionError(method)
  return {'ok':True,'result':r}
 def hook(self,text,chat,uid,kind='supergroup',mid=1,key=None):
  self.db.shared_telegram_hook({'X-Telegram-Bot-Api-Secret-Token':key if key is not None else self.db.shared_tg_key()},{'message':{'date':now(),'message_id':mid,'text':text,'chat':{'id':chat,'type':kind,'title':'Group'},'from':{'id':uid,'username':'testuser'}}})
 def start(self,tid):
  v=self.db.telegram_group_start(self.a,tid,self.st,self.origin);q=parse_qs(urlsplit(v['url']).query);self.assertNotIn('admin',q);self.assertEqual(v['command'],'/start@Talk2MePlatformBot '+q['startgroup'][0]);return q['startgroup'][0]
 def test_shared_flow_and_isolation(self):
  code=self.start(self.tid);self.assertEqual(self.webhook,self.origin+'/hooks/telegram/shared')
  with self.assertRaises(Problem):self.hook('/start '+code,-1001,901,key='wrong')
  self.hook('/start@Talk2MePlatformBot '+code,-1001,901)
  with self.assertRaises(Problem):self.db.telegram_group_confirm(self.a,self.tid,'wrong-session',self.origin)
  self.admin=False
  with self.assertRaises(Problem):self.db.telegram_group_confirm(self.a,self.tid,self.st,self.origin)
  self.admin=True;self.db.telegram_group_confirm(self.a,self.tid,self.st,self.origin)
  code=self.start(self.tid2);self.hook('/start '+code,-1002,901);self.db.telegram_group_confirm(self.a,self.tid2,self.st,self.origin)
  v=self.db.telegram_code(self.m,self.tid);code=parse_qs(urlsplit(v['url']).query)['start'][0];self.hook('/start '+code,902,902,'private')
  self.hook('hello',-1001,902,mid=2);self.hook('hello',-1001,902,mid=2);self.hook('other group',-1002,902,mid=2)
  self.assertEqual(self.db.leaderboard(self.m,self.tid,utc_day(now())[:7])['me']['xp'],1)
  self.assertEqual(next(x for x in self.db.analytics(self.a,self.tid2,utc_day(now())[:7]) if x['provider']=='telegram')['xp'],0)
  self.assertTrue(next(x for x in self.db.connections(self.a,self.tid,self.st)['providers'] if x['provider']=='telegram')['activity']['enabled'])
 def test_protect_existing_webhook_and_member(self):
  self.webhook='https://other.example/hook'
  with self.assertRaises(Problem):self.start(self.tid)
  self.assertEqual(self.webhook,'https://other.example/hook');self.assertFalse(any(u.endswith('/setWebhook') for u,_ in self.calls))
  with self.assertRaises(Problem):self.db.telegram_group_start(self.m,self.tid,self.mt,self.origin)
 def test_duplicate_group_rejected(self):
  code=self.start(self.tid);self.hook('/start '+code,-1001,901);self.db.telegram_group_confirm(self.a,self.tid,self.st,self.origin)
  code=self.start(self.tid2);self.hook('/start '+code,-1001,901)
  with self.assertRaises(Problem):self.db.telegram_group_confirm(self.a,self.tid2,self.st,self.origin)

 def test_existing_group_without_bot_admin(self):
  self.bot_status='member';code=self.start(self.tid)
  self.hook('/start@Talk2MePlatformBot '+code,-1001,903)
  self.assertFalse(next(p for p in self.db.connections(self.a,self.tid,self.st)['providers'] if p['provider']=='telegram')['pending']['selected'])
  self.hook('/start@Talk2MePlatformBot '+code,-1001,901)
  self.privacy_disabled=False
  with self.assertRaisesRegex(Problem,'privacy mode'):self.db.telegram_group_confirm(self.a,self.tid,self.st,self.origin)
  self.privacy_disabled=True
  self.db.telegram_group_confirm(self.a,self.tid,self.st,self.origin)
  self.db.source(self.a,self.tid,'telegram',False,self.origin)
  self.db.source(self.a,self.tid,'telegram',True,self.origin)
  v=self.db.telegram_code(self.m,self.tid);code=parse_qs(urlsplit(v['url']).query)['start'][0];self.hook('/start '+code,902,902,'private')
  self.hook('hello',-1001,902,mid=2)
  self.assertEqual(self.db.leaderboard(self.m,self.tid,utc_day(now())[:7])['me']['xp'],1)

import tempfile,unittest,concurrent.futures,uuid
from pathlib import Path
from widgets import WidgetPlatform
from platform_db import Problem,now
class CreatorLimitTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.db=WidgetPlatform(Path(self.tmp.name)/'test.sqlite',{})
 def tearDown(self):self.tmp.cleanup()
 def register(self,n,kind='creator',community=None):return self.db.register(n+'@example.com',n+' user','test-password-123',kind,community)[1]['id']
 def test_limit_and_member_joins(self):
  a=self.register('alpha',community='Alpha');b=self.register('beta');m=self.register('member','member')
  first=self.db.list_communities(a)[0]['id'];other=self.db.create(b,'Beta','beta')['id']
  with self.assertRaisesRegex(Problem,'one community'):self.db.create(a,'Again','again')
  for owner,tid in ((a,first),(b,other)):self.db.join(m,self.db.invite(owner,tid)['code'])
  self.assertEqual(len(self.db.list_communities(m)),2)
  with self.assertRaises(Problem):self.db.create(m,'Denied','denied')
  self.assertEqual(self.db.commercial_access(a)['community_limit'],1)
  self.assertEqual(self.db.commercial_access(m)['community_limit'],0)
 def test_racing_creates_serialized(self):
  a=self.register('alpha')
  def make(i):
   try:self.db.create(a,'Name '+str(i),'name-'+str(i));return 200
   except Problem as e:return e.status
  with concurrent.futures.ThreadPoolExecutor(4) as pool:out=list(pool.map(make,range(4)))
  self.assertEqual(sorted(out),[200,409,409,409]);self.assertEqual(len(self.db.list_communities(a)),1)
 def test_legacy_accounts_preserved(self):
  a=self.register('alpha',community='Alpha');tid=uuid.uuid4().hex
  with self.db.db() as c:
   c.execute('INSERT INTO communities VALUES(?,?,?,?)',(tid,'legacy','Legacy',now()));c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,a,'owner',now()));c.execute('INSERT INTO community_settings(community_id) VALUES(?)',(tid,))
  self.assertEqual(len(self.db.list_communities(a)),2);self.assertEqual(self.db.community(a,tid)['role'],'owner')
  with self.assertRaisesRegex(Problem,'one community'):self.db.create(a,'Third','third')
if __name__=='__main__':unittest.main()

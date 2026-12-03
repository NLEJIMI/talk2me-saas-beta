"""Exercise the complete production class, not just WidgetPlatform in isolation."""
import http.client
import json
import tempfile
import threading
import unittest
from billing import BillingPlatform
from server import App

class WidgetBillingIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = BillingPlatform(cls.tmp.name+'/test.sqlite', {}, billing_config={})
        cls.tokens, cls.ids = {}, {}
        for role, kind, community in [('owner','creator','Alpha'),('other','creator','Bravo'),('member','member',None),('outsider','member',None)]:
            token, account = cls.db.register(role+'@example.com', role, 'test-password-1234', kind, community)
            cls.tokens[role], cls.ids[role] = token, account['id']
        cls.tid = cls.db.list_communities(cls.ids['owner'])[0]['id']
        cls.other_tid = cls.db.list_communities(cls.ids['other'])[0]['id']
        cls.db.join(cls.ids['member'], cls.db.invite(cls.ids['owner'], cls.tid)['code'])
        cls.db.admin_id = cls.ids['other']
        cls.app = App(('127.0.0.1',0), cls.db, 'http://127.0.0.1', 'beta-code-0123456789012345', False)
        cls.thread = threading.Thread(target=cls.app.serve_forever, daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown(); cls.app.server_close(); cls.thread.join(); cls.tmp.cleanup()
    def call(self, path, role=None, data=None):
        headers = {'Cookie':'t2beta='+self.tokens[role]} if role else {}
        if data is not None: headers.update({'Content-Type':'application/json','Origin':'http://127.0.0.1'})
        with_connection = http.client.HTTPConnection('127.0.0.1', self.app.server_port, timeout=15)
        try:
            with_connection.request('GET' if data is None else 'POST', path, None if data is None else json.dumps(data), headers)
            response = with_connection.getresponse()
            return response.status, json.loads(response.read())
        finally: with_connection.close()
    def widgets(self, role='owner', data=None, tid=None):
        return self.call('/api/communities/'+(tid or self.tid)+'/widgets',role,data)
    def item(self, items, kind):
        return next(w for w in items if w['kind']==kind)
    def test_01_creator_library_and_stable_tokens(self):
        status, items = self.widgets(); self.assertEqual(status,200,items)
        self.assertEqual(len(items),7)
        self.assertEqual({w['kind'] for w in items},{'checkin','quiz','poll','hotkey','last','blackjack','horse'})
        for kind in ('blackjack','horse'):
            token=self.item(items,kind)['token']
            self.assertEqual(self.item(self.widgets()[1],kind)['token'],token)
            self.assertNotEqual(self.item(self.widgets('other',tid=self.other_tid)[1],kind)['token'],token)
    def test_02_toggle_and_settings_persistence(self):
        status, items = self.widgets(data={'kind':'quiz','enabled':False}); self.assertEqual(status,200,items)
        self.assertFalse(self.item(items,'quiz')['enabled'])
        self.assertFalse(self.item(self.widgets()[1],'quiz')['enabled'])
        self.assertTrue(self.item(self.widgets('other',tid=self.other_tid)[1],'quiz')['enabled'])
        status, items=self.widgets(data={'kind':'blackjack','enabled':True}); self.assertEqual(status,200,items)
        before=self.item(items,'blackjack'); cfg=dict(before['config'],decision_seconds=40)
        status, items=self.widgets(data={'kind':'blackjack','config':cfg}); self.assertEqual(status,200,items)
        after=self.item(items,'blackjack');self.assertEqual(after['config'],cfg);self.assertEqual(after['token'],before['token']);self.assertTrue(after['enabled'])
    def test_03_member_access_and_isolation(self):
        status, items=self.widgets('member');self.assertEqual(status,200,items)
        self.assertTrue(all(w['enabled'] for w in items));self.assertTrue(all('token' not in w for w in items))
        self.assertEqual(self.widgets('member',{'kind':'quiz','enabled':True})[0],403)
        self.assertEqual(self.widgets('outsider')[0],404)
        self.assertEqual(self.widgets('owner',tid=self.other_tid)[0],404)
        self.assertEqual(self.widgets(None)[0],401)
    def test_04_billing_and_admin_coexist(self):
        status,v=self.call('/api/billing/status','owner');self.assertEqual(status,200,v);self.assertTrue(v['beta_access'])
        path='/api/super-admin/billing'
        self.assertEqual(self.call(path,'owner')[0],403)
        self.assertEqual(self.call(path,'other')[0],200)
        d={'action':'beta_access','id':self.ids['owner'],'enabled':False}
        try:
            self.assertEqual(self.call(path,'other',d)[0],200)
            self.assertEqual(self.widgets()[0],200)
            self.assertEqual(self.widgets(data={'kind':'quiz','enabled':True})[0],403)
        finally:
            d['enabled']=True;self.assertEqual(self.call(path,'other',d)[0],200)
        self.assertEqual(self.widgets(data={'kind':'quiz','enabled':True})[0],200)

if __name__=='__main__': unittest.main()

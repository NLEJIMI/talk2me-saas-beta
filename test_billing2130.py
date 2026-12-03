import unittest,tempfile,threading,http.client,json,time,hashlib,hmac
from billing import BillingPlatform
from platform_db import Problem
from server import App
CFG={'BILLING_MODE':'test','STRIPE_SECRET_KEY':'sk_test_fake','STRIPE_PRICE_ID':'price_test','STRIPE_WEBHOOK_SECRET':'whsec_fake'}
class FakeBilling(BillingPlatform):
 def __init__(self,*a,**kw):
  super().__init__(*a,**kw);self.calls=[];self.subs=[];self.opened=[]
 def stripe(self,path,data=None,key=None):
  self.calls.append((path,data,key))
  if path.startswith('prices/'):return {'livemode':False,'active':True,'currency':'eur','unit_amount':599,'recurring':{'interval':'month','interval_count':1,'usage_type':'licensed'}}
  if path.startswith('customers/search?'):return {'data':[]}
  if path=='customers':return {'id':'cus_test','livemode':False,'metadata':{'talk2me_account':data['metadata[talk2me_account]']}}
  if path.startswith('subscriptions?'):return {'data':self.subs,'has_more':False}
  if path.startswith('checkout/sessions?'):return {'data':self.opened,'has_more':False}
  if path=='checkout/sessions':
   v={'id':'cs_test_demo','mode':'subscription','url':'https://checkout.stripe.com/c/pay/cs_test_demo'};self.opened=[v];return v
  if path=='billing_portal/sessions':return {'url':'https://billing.stripe.com/p/session/demo'}
  raise AssertionError(path)
class BillingTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.db=FakeBilling(cls.tmp.name+'/test.sqlite',{},billing_config=CFG);cls.ids={};cls.tokens={}
  for n,k in [('admin','creator'),('owner','creator'),('member','member')]:
   t,a=cls.db.register(n+'@example.com',n,'test-password-1234',k,'Alpha community' if n=='owner' else None);cls.ids[n]=a['id'];cls.tokens[n]=t
  cls.db.admin_id=cls.ids['admin'];cls.tid=cls.db.list_communities(cls.ids['owner'])[0]['id'];cls.app=App(('127.0.0.1',0),cls.db,'http://127.0.0.1','beta-code-0123456789012345',False);cls.thread=threading.Thread(target=cls.app.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.app.shutdown();cls.app.server_close();cls.thread.join();cls.tmp.cleanup()
 def call(self,path,role=None,data=None,origin='http://127.0.0.1',raw=None,sig=None):
  c=http.client.HTTPConnection('127.0.0.1',self.app.server_port,timeout=10);h={'Cookie':'t2beta='+self.tokens[role]} if role else {};body=None
  if data is not None:h.update({'Content-Type':'application/json','Origin':origin});body=json.dumps(data)
  if raw is not None:body=raw;h.update({'Content-Type':'application/json','Stripe-Signature':sig or ''})
  c.request('POST' if data is not None or raw is not None else 'GET',path,body,h);r=c.getresponse();v=json.loads(r.read());c.close();return r.status,v
 def event(self,eid,etype='customer.subscription.updated',live=False,offset=0):
  raw=json.dumps({'id':eid,'type':etype,'livemode':live,'data':{'object':{'customer':'cus_test'}}}).encode();t=int(time.time())+offset;sig=hmac.new(CFG['STRIPE_WEBHOOK_SECRET'].encode(),str(t).encode()+b'.'+raw,hashlib.sha256).hexdigest();return raw,f't={t},v1={sig}'
 def sub(self,status='active',invoice='paid',cancel=False):return {'id':'sub_test','customer':'cus_test','livemode':False,'status':status,'collection_method':'charge_automatically','metadata':{'talk2me_account':self.ids['owner']},'items':{'data':[{'quantity':1,'price':{'id':'price_test'}}]},'created':1,'current_period_end':int(time.time())+3600,'latest_invoice':{'status':invoice},'cancel_at_period_end':cancel}
 def hook(self,eid,etype='customer.subscription.updated',**kw):
  r,s=self.event(eid,etype,**kw);return self.call('/hooks/stripe',raw=r,sig=s)
 def test_01_roles_default(self):
  self.assertEqual(self.call('/api/billing/status')[0],401);self.assertEqual(self.call('/api/billing/status','member')[0],403);self.assertEqual(self.call('/api/super-admin/billing','owner')[0],403);self.assertTrue(self.call('/api/billing/status','owner')[1]['beta_access']);self.assertEqual(self.call('/api/super-admin/billing','admin')[1]['actual_mrr_cents'],0);self.assertEqual(self.call('/api/billing/checkout','owner',{},'https://evil.example')[0],403)
 def test_02_checkout_reuse_and_portal(self):
  p='/api/billing/checkout';self.assertEqual(self.call(p,'member',{})[0],403);self.assertEqual(self.call(p,'owner',{})[0],200);self.assertEqual(self.call(p,'owner',{})[0],200);self.assertEqual(sum(x[0]=='checkout/sessions' for x in self.db.calls),1);self.assertEqual(self.call('/api/billing/portal','owner',{})[0],200)
 def test_03_signature_and_lifecycle(self):
  self.db.opened=[];self.db.subs=[self.sub()];raw,sig=self.event('evt_test1');self.assertEqual(self.call('/hooks/stripe',raw=raw,sig='wrong')[0],400);self.assertEqual(self.hook('evt_stale',offset=-500)[0],400);self.assertEqual(self.hook('evt_live',live=True)[0],400);self.assertEqual(self.hook('evt_test1')[0],200);self.assertTrue(self.hook('evt_test1')[1]['duplicate']);self.assertTrue(self.call('/api/billing/status','owner')[1]['test_subscription']);self.assertEqual(self.call('/api/super-admin/billing','admin')[1]['test_mrr_cents'],599);self.assertEqual(self.call('/api/billing/checkout','owner',{})[0],409)
  self.db.subs=[self.sub(cancel=True)];self.assertEqual(self.hook('evt_test2')[0],200);self.assertTrue(self.call('/api/billing/status','owner')[1]['cancel_at_end'])
 def test_04_failure_access_and_recovery(self):
  p='/api/super-admin/billing';d={'action':'beta_access','id':self.ids['owner'],'enabled':False};self.assertEqual(self.call(p,'owner',d)[0],403);self.assertEqual(self.call(p,'admin',d)[0],200);self.db.subs=[self.sub('past_due','open')];self.assertEqual(self.hook('evt_failed','invoice.payment_failed')[0],200);v=self.call('/api/billing/status','owner')[1];self.assertFalse(v['workspace_write_access']);self.assertEqual(self.call('/api/communities/'+self.tid+'/settings','owner',{'description':'Test','color':'#018DFF'})[0],403);self.assertEqual(self.call('/api/communities','owner')[0],200);self.assertEqual(self.call('/api/super-admin/billing','admin')[1]['test_mrr_cents'],0);self.db.subs=[self.sub()];self.assertEqual(self.hook('evt_paid','invoice.paid')[0],200);self.assertTrue(self.call('/api/billing/status','owner')[1]['workspace_write_access']);self.assertEqual(self.call('/api/communities/'+self.tid+'/settings','owner',{'description':'Test','color':'#018DFF'})[0],200)
 def test_05_cancel_and_beta_grant(self):
  self.db.subs=[self.sub('canceled')];self.assertEqual(self.hook('evt_cancel','customer.subscription.deleted')[0],200);self.assertFalse(self.call('/api/billing/status','owner')[1]['workspace_write_access']);self.assertEqual(self.call('/api/super-admin/billing','admin',{'action':'beta_access','id':self.ids['owner'],'enabled':True})[0],200);self.assertTrue(self.call('/api/billing/status','owner')[1]['workspace_write_access'])
 def test_06_off_mode_and_live_key(self):
  off=BillingPlatform(self.tmp.name+'/off.sqlite',{},billing_config={});_,a=off.register('off@example.com','Off','test-password-1234','creator');self.assertTrue(off.billing_status(a['id'])['workspace_write_access']);self.assertFalse(off.commercial_access(a['id'])['billing_enabled']);self.assertRaises(Problem,off.billing_action,a['id'],'checkout','https://example.com');self.assertRaises(ValueError,BillingPlatform,self.tmp.name+'/live.sqlite',{},billing_config=dict(CFG,STRIPE_SECRET_KEY='sk_live_no'))
if __name__=='__main__':unittest.main()

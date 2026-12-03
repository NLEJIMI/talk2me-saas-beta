"""Stripe sandbox subscriptions. Live keys are intentionally rejected in this beta build."""
import os, re, json, time, hmac, hashlib, threading, uuid
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit
from urllib.error import URLError
from platform_db import Problem, now, clean
from commercial import PRICE_CENTS
from beta import BetaPlatform

SCHEMA='''
CREATE TABLE IF NOT EXISTS billing_accounts(account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, beta_access INTEGER NOT NULL DEFAULT 1 CHECK(beta_access IN (0,1)), customer TEXT UNIQUE, checkout_key TEXT, checkout_created INTEGER, checkout_id TEXT, subscription TEXT, status TEXT NOT NULL DEFAULT 'none', period_end INTEGER NOT NULL DEFAULT 0, cancel_at_end INTEGER NOT NULL DEFAULT 0, amount INTEGER NOT NULL DEFAULT 0, synced INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS billing_events(id TEXT PRIMARY KEY, created INTEGER NOT NULL);
'''
EVENTS={'checkout.session.completed','checkout.session.expired','customer.subscription.created','customer.subscription.updated','customer.subscription.deleted','customer.subscription.paused','customer.subscription.resumed','invoice.paid','invoice.payment_failed','invoice.payment_action_required'}
BLOCKING={'active','trialing','past_due','unpaid','incomplete','paused'}

def valid_id(v,prefix):return isinstance(v,str) and bool(re.fullmatch(prefix+r'[A-Za-z0-9_]+',v))

def stripe_signature(raw,header,secret,clock=None):
    try:
        fields={}
        for part in header.split(','):
            k,v=part.strip().split('=',1);fields.setdefault(k,[]).append(v)
        ts=int(fields['t'][0]); signatures=fields['v1']
        expected=hmac.new(secret.encode(),str(ts).encode()+b'.'+raw,hashlib.sha256).hexdigest()
        if abs((time.time() if clock is None else clock)-ts)>300 or not any(hmac.compare_digest(expected,s) for s in signatures):raise ValueError()
        event=json.loads(raw)
        if not isinstance(event,dict) or not valid_id(event.get('id'),'evt_') or event.get('livemode') is not False:raise ValueError()
        return event
    except (ValueError,TypeError,KeyError,AttributeError,UnicodeError):raise Problem(400,'Invalid Stripe test webhook')

class BillingPlatform(BetaPlatform):
    def __init__(self,*args,billing_config=None,**kwargs):
        super().__init__(*args,**kwargs)
        cfg=os.environ if billing_config is None else billing_config
        self.billing_mode=cfg.get('BILLING_MODE','off').strip();self.stripe_key=cfg.get('STRIPE_SECRET_KEY','');self.stripe_price=cfg.get('STRIPE_PRICE_ID','');self.stripe_secret=cfg.get('STRIPE_WEBHOOK_SECRET','');self.billing_lock=threading.RLock()
        if self.billing_mode not in ('off','test'):raise ValueError('BILLING_MODE must be off or test; live billing is not enabled in beta')
        if self.billing_mode=='test' and not (self.stripe_key.startswith('sk_test_') and valid_id(self.stripe_price,'price_') and self.stripe_secret.startswith('whsec_')):raise ValueError('Stripe test credentials required for BILLING_MODE=test')
        with self.db() as c:c.executescript(SCHEMA)
    def stripe(self,path,data=None,key=None):
        if self.billing_mode!='test':raise Problem(409,'Billing test mode is disabled')
        headers={'Authorization':'Bearer '+self.stripe_key,'Stripe-Version':'2024-06-20'}
        if key:headers['Idempotency-Key']=key
        if data is not None:headers['Content-Type']='application/x-www-form-urlencoded'
        try:
            req=Request('https://api.stripe.com/v1/'+path,data=urlencode(data).encode() if data is not None else None,headers=headers)
            with urlopen(req,timeout=12) as res:return json.loads(res.read(2_000_000))
        except (URLError,TimeoutError,ValueError,OSError):raise Problem(503,'Stripe test service unavailable; try again or check configuration')
    @staticmethod
    def _ensure_billing_account(c,aid):c.execute('INSERT OR IGNORE INTO billing_accounts(account_id) VALUES(?)',(aid,))
    @staticmethod
    def _creator(c,aid):
        a=c.execute('SELECT id,email,kind FROM accounts WHERE id=?',(aid,)).fetchone()
        if not a or a['kind']!='creator':raise Problem(403,'Creator account required')
        return a
    def _get(self,aid):
        with self.db() as c:
            self._creator(c,aid);self._ensure_billing_account(c,aid);return dict(c.execute('SELECT * FROM billing_accounts WHERE account_id=?',(aid,)).fetchone())
    def _paid(self,r):return self.billing_mode=='test' and r['status']=='active' and r['period_end']>now() and r['amount']==PRICE_CENTS
    def billing_status(self,aid):
        r=self._get(aid);paid=self._paid(r);beta=bool(r['beta_access']);return dict(mode=self.billing_mode,beta_access=beta,test_subscription=paid,workspace_write_access=beta or paid or self.is_admin(aid),status=r['status'],period_end=r['period_end'],cancel_at_end=bool(r['cancel_at_end']),has_customer=bool(r['customer']),synced=r['synced'],price_cents=PRICE_CENTS,currency='EUR',interval='month',community_limit=1)
    def commercial_access(self,aid):
        v=super().commercial_access(aid)
        if v['plan']=='creator':
            b=self.billing_status(aid);v.update(b);v.update(status='beta' if b['beta_access'] else 'test_active' if b['test_subscription'] else 'restricted',billing_enabled=self.billing_mode=='test',subscription_status=b['status'])
        return v
    def check_creator_write(self,aid):
        with self.db() as c:
            a=c.execute('SELECT kind FROM accounts WHERE id=?',(aid,)).fetchone()
        if a and a['kind']=='creator' and not self.billing_status(aid)['workspace_write_access']:raise Problem(403,'Creator access required. Open Creator Plan or contact support.')
    def _price(self):
        p=self.stripe('prices/'+self.stripe_price);rec=p.get('recurring') or {}
        if p.get('livemode') is not False or p.get('active') is not True or p.get('currency')!='eur' or p.get('unit_amount')!=PRICE_CENTS or rec.get('interval')!='month' or rec.get('interval_count')!=1 or rec.get('usage_type')!='licensed':raise Problem(409,'Stripe price must be an active EUR 5.99 monthly test price')
    def _customer(self,aid,r):
        if r['customer']:return r['customer']
        with self.db() as c:a=self._creator(c,aid);email=a['email']
        # Stable idempotency key and metadata search recover an earlier creation after a timeout/restart.
        found=self.stripe('customers/search?'+urlencode({'query':"metadata['talk2me_account']:'"+aid+"'",'limit':10}))
        if found.get('has_more') or len(found.get('data',[]))>1:raise Problem(409,'Multiple Stripe customers; contact administrator')
        v=found['data'][0] if found.get('data') else self.stripe('customers',{'email':email,'metadata[talk2me_account]':aid},'t2m-customer-'+aid)
        customer=v.get('id')
        if not valid_id(customer,'cus_') or v.get('livemode') is not False or (v.get('metadata') or {}).get('talk2me_account')!=aid:raise Problem(503,'Unexpected Stripe customer')
        with self.db() as c:c.execute('UPDATE billing_accounts SET customer=? WHERE account_id=?',(customer,aid))
        return customer
    def _sync(self,aid,customer):
        result=self.stripe('subscriptions?'+urlencode({'customer':customer,'status':'all','limit':100,'expand[]':'data.latest_invoice'}));subs=result.get('data')
        if not isinstance(subs,list) or result.get('has_more'):raise Problem(503,'Stripe subscription list requires manual review')
        blocking=[];matching=[]
        for s in subs:
            if s.get('customer')!=customer or s.get('livemode') is not False:raise Problem(503,'Unexpected Stripe subscription')
            if s.get('status') in BLOCKING:blocking.append(s)
            items=(s.get('items') or {}).get('data',[])
            if len(items)==1 and items[0].get('quantity')==1 and (items[0].get('price') or {}).get('id')==self.stripe_price and (s.get('metadata') or {}).get('talk2me_account')==aid:matching.append(s)
        matching.sort(key=lambda s:(s.get('status') in BLOCKING,s.get('created',0)),reverse=True)
        s=matching[0] if matching else {};status=s.get('status','none');end=int(s.get('current_period_end') or 0);invoice=s.get('latest_invoice') or {}
        valid=status=='active' and s.get('collection_method')=='charge_automatically' and not s.get('pause_collection') and isinstance(invoice,dict) and invoice.get('status')=='paid' and len(blocking)==1 and end>now()
        if status=='active' and not valid:status='review' # active but unpaid, paused, duplicate or wrong interval
        amount=PRICE_CENTS if valid else 0
        with self.db() as c:c.execute('UPDATE billing_accounts SET subscription=?,status=?,period_end=?,cancel_at_end=?,amount=?,synced=? WHERE account_id=?',(s.get('id'),status,end,int(bool(s.get('cancel_at_period_end'))),amount,now(),aid))
        return blocking
    @staticmethod
    def _url(v,host):
        url=v.get('url','');p=urlsplit(url)
        if p.scheme!='https' or p.netloc!=host:raise Problem(503,'Invalid Stripe redirect')
        return {'url':url}
    def billing_action(self,aid,action,origin):
        if action not in ('checkout','portal','refresh'):raise Problem(404,'Unknown billing action')
        if self.billing_mode!='test':raise Problem(409,'Billing test mode is disabled')
        with self.billing_lock:
            r=self._get(aid)
            if action=='refresh':
                if r['customer']:self._sync(aid,r['customer'])
                return self.billing_status(aid)
            if action=='portal':
                if not r['customer']:raise Problem(409,'Start a test subscription first')
                return self._url(self.stripe('billing_portal/sessions',{'customer':r['customer'],'return_url':origin+'/?billing=return'}),'billing.stripe.com')
            self._price();customer=self._customer(aid,r)
            if self._sync(aid,customer):raise Problem(409,'A subscription already exists. Use Manage billing.')
            # Reuse any open session; never issue a second one for this customer.
            sessions=self.stripe('checkout/sessions?'+urlencode({'customer':customer,'status':'open','limit':100}))
            if sessions.get('has_more'):raise Problem(409,'Too many checkout sessions; contact support')
            opened=[s for s in sessions.get('data',[]) if s.get('mode')=='subscription']
            if len(opened)>1:raise Problem(409,'Multiple open sessions; contact support')
            if opened:return self._url(opened[0],'checkout.stripe.com')
            # Recheck after listing open sessions: a customer may just have completed checkout.
            if self._sync(aid,customer):raise Problem(409,'A subscription already exists. Use Manage billing.')
            r=self._get(aid);key=r['checkout_key'];created=r['checkout_created'] or 0
            # If a response was lost, retry the same key during its 24h Stripe retention window.
            if not key or r['checkout_id'] or now()-created>23*3600:
                key='t2m-checkout-'+uuid.uuid4().hex;created=now()
                with self.db() as c:c.execute('UPDATE billing_accounts SET checkout_key=?,checkout_created=?,checkout_id=NULL WHERE account_id=?',(key,created,aid))
            v=self.stripe('checkout/sessions',{'customer':customer,'mode':'subscription','line_items[0][price]':self.stripe_price,'line_items[0][quantity]':1,'payment_method_types[0]':'card','client_reference_id':aid,'subscription_data[metadata][talk2me_account]':aid,'success_url':origin+'/?billing=return','cancel_url':origin+'/?billing=cancel'},key)
            if not valid_id(v.get('id'),'cs_test_'):raise Problem(503,'Unexpected test checkout session')
            with self.db() as c:c.execute('UPDATE billing_accounts SET checkout_id=? WHERE account_id=?',(v['id'],aid))
            return self._url(v,'checkout.stripe.com')
    def billing_webhook(self,raw,signature):
        if self.billing_mode!='test':raise Problem(404,'Billing test mode disabled')
        e=stripe_signature(raw,signature,self.stripe_secret)
        if e.get('type') not in EVENTS:return {'ok':True}
        obj=(e.get('data') or {}).get('object') or {};customer=obj.get('customer')
        if not valid_id(customer,'cus_'):raise Problem(400,'Invalid event customer')
        with self.billing_lock:
            with self.db() as c:
                if c.execute('SELECT 1 FROM billing_events WHERE id=?',(e['id'],)).fetchone():return {'ok':True,'duplicate':True}
                r=c.execute('SELECT account_id FROM billing_accounts WHERE customer=?',(customer,)).fetchone()
            if r:self._sync(r[0],customer)
            with self.db() as c:c.execute('INSERT INTO billing_events VALUES(?,?)',(e['id'],now()))
        return {'ok':True}
    def start_billing_worker(self):
        if self.billing_mode!='test':return
        def loop():
            while True:
                time.sleep(60)
                with self.db() as c:
                    rows=[tuple(r) for r in c.execute('SELECT account_id,customer FROM billing_accounts WHERE customer IS NOT NULL AND synced<? ORDER BY synced LIMIT 10',(now()-300,))]
                for aid,customer in rows:
                    try:
                        with self.billing_lock:self._sync(aid,customer)
                    except Exception as e:print('Billing reconciliation error:',type(e).__name__,flush=True)
        threading.Thread(target=loop,daemon=True,name='billing-reconcile').start()
    def billing_admin(self,aid,query='',page=1,data=None):
        self.require_admin(aid);query=clean(query,0,120,'search')
        if not 1<=page<=100000:raise Problem(400,'Invalid page')
        if data is not None:
            target=data.get('id');action=data.get('action')
            if not isinstance(target,str) or not re.fullmatch('[a-f0-9]{32}',target):raise Problem(400,'Invalid account')
            if action=='beta_access':
                enabled=data.get('enabled')
                if type(enabled) is not bool or self.is_admin(target):raise Problem(400,'Invalid beta access change')
                with self.db() as c:
                    c.execute('BEGIN IMMEDIATE');self._creator(c,target);self._ensure_billing_account(c,target);c.execute('UPDATE billing_accounts SET beta_access=? WHERE account_id=?',(int(enabled),target));self.commercial_log(c,aid,'billing.beta.'+('grant' if enabled else 'revoke'),target)
            elif action=='refresh':self.billing_action(target,'refresh','')
            else:raise Problem(400,'Unknown billing administration action')
        with self.db() as c:
            condition="a.kind='creator' AND (instr(lower(a.email||' '||a.name||' '||a.id),lower(?))>0 OR ?='')"
            source=' FROM accounts a LEFT JOIN billing_accounts b ON a.id=b.account_id WHERE '+condition
            total=c.execute('SELECT count(*)'+source,(query,query)).fetchone()[0]
            rows=[dict(x) for x in c.execute("SELECT a.id,a.email,a.name,COALESCE(b.beta_access,1) beta_access,COALESCE(b.status,'none') status,COALESCE(b.period_end,0) period_end,COALESCE(b.cancel_at_end,0) cancel_at_end,COALESCE(b.synced,0) synced,COALESCE(b.amount,0) amount,b.customer IS NOT NULL has_customer"+source+' ORDER BY a.created DESC,a.id LIMIT 50 OFFSET ?',(query,query,(page-1)*50))]
            test_count=c.execute("SELECT count(*) FROM billing_accounts WHERE status='active' AND amount=? AND period_end>?",(PRICE_CENTS,now())).fetchone()[0] if self.billing_mode=='test' else 0
            for r in rows:r.update(protected=self.is_admin(r['id']),workspace_write_access=bool(r['beta_access'] or self._paid(r) or self.is_admin(r['id'])))
            return dict(mode=self.billing_mode,items=rows,total=total,page=page,page_size=50,test_active_subscriptions=test_count,test_mrr_cents=test_count*PRICE_CENTS,actual_mrr_cents=0,active_paid_subscriptions=0,price_cents=PRICE_CENTS)
    def admin_directory(self,aid,section,query='',page=1,data=None):
        if section=='billing':return self.billing_admin(aid,query,page,data)
        v=super().admin_directory(aid,section,query,page,data)
        if section in ('overview','beta'):
            v['billing_mode']=self.billing_mode
            if section=='overview':
                b=self.billing_admin(aid);v.update(test_active_subscriptions=b['test_active_subscriptions'],test_mrr_cents=b['test_mrr_cents'])
        return v

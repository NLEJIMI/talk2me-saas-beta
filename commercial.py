"""Commercial infrastructure. Billing and ad delivery are deliberately disabled."""
import os,re,uuid,datetime
from platform_db import Problem,clean,now
from studio import month_value
from growth import GrowthPlatform

PRICE_CENTS=599
PLACEMENTS={'hub':'My communities','discover':'Discover','community_home':'Community Home'}
SCHEMA='''
CREATE TABLE IF NOT EXISTS commercial_plans(account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, plan TEXT NOT NULL CHECK(plan='creator'), status TEXT NOT NULL CHECK(status='beta'), created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS commercial_campaigns(id TEXT PRIMARY KEY, sponsor TEXT NOT NULL, title TEXT NOT NULL, prize TEXT NOT NULL, month TEXT NOT NULL, min_members INTEGER NOT NULL CHECK(min_members>=0), min_active INTEGER NOT NULL CHECK(min_active>=0), quantity INTEGER NOT NULL CHECK(quantity>0), status TEXT NOT NULL CHECK(status IN ('draft','open','closed')), created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS commercial_applications(campaign_id TEXT NOT NULL REFERENCES commercial_campaigns(id), community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')), rank INTEGER CHECK(rank BETWEEN 1 AND 100), created INTEGER NOT NULL, PRIMARY KEY(campaign_id,community_id));
CREATE TABLE IF NOT EXISTS commercial_ad_slots(slot TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS commercial_audit(id INTEGER PRIMARY KEY, actor_id TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, created INTEGER NOT NULL);
'''
def integer(v,lo,hi,label):
    if type(v) is not int or not lo<=v<=hi:raise Problem(400,'Invalid '+label)
    return v

def current_month():return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m')

class CommercialPlatform(GrowthPlatform):
    def __init__(self,*args,admin_id=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.admin_id=os.getenv('SUPER_ADMIN_ACCOUNT_ID','').strip() if admin_id is None else admin_id
        if self.admin_id and not re.fullmatch('[a-f0-9]{32}',self.admin_id):raise ValueError('SUPER_ADMIN_ACCOUNT_ID must be an existing account ID (32 lowercase hex characters)')
        with self.db() as c:
            c.executescript(SCHEMA)
            c.executemany('INSERT OR IGNORE INTO commercial_ad_slots(slot) VALUES(?)',[(k,) for k in PLACEMENTS])
    def is_admin(self,aid):return bool(self.admin_id and self.admin_id==aid)
    def require_admin(self,aid):
        if not self.is_admin(aid):raise Problem(403,'Platform administrator required')
    @staticmethod
    def commercial_log(c,aid,action,target):c.execute('INSERT INTO commercial_audit(actor_id,action,target,created) VALUES(?,?,?,?)',(aid,action,target,now()))
    def commercial_access(self,aid):
        with self.db() as c:
            r=c.execute('SELECT kind FROM accounts WHERE id=?',(aid,)).fetchone()
            if not r:raise Problem(401,'Sign in required')
            creator=r['kind']=='creator'
            if creator:c.execute("INSERT OR IGNORE INTO commercial_plans VALUES(?,'creator','beta',?)",(aid,now()))
            return dict(account_id=aid,super_admin=self.is_admin(aid),plan='creator' if creator else 'member',status='beta' if creator else 'free',price_cents=PRICE_CENTS if creator else 0,currency='EUR',interval='month',billing_enabled=False,community_limit=1 if creator else 0)
    @staticmethod
    def eligibility(c,tid):
        start=(datetime.datetime.now(datetime.timezone.utc).date()-datetime.timedelta(days=29)).isoformat()
        members=c.execute("SELECT count(*) FROM memberships WHERE community_id=? AND role='member'",(tid,)).fetchone()[0]
        active=c.execute("SELECT count(DISTINCT x.account_id) FROM xp_daily x JOIN memberships m ON m.community_id=x.community_id AND m.account_id=x.account_id WHERE x.community_id=? AND m.role='member' AND x.day>=? AND x.xp>0",(tid,start)).fetchone()[0]
        return {'members':members,'active':active}
    @staticmethod
    def eligible(r,counts):return counts['members']>=r['min_members'] and counts['active']>=r['min_active']
    def commercial_admin(self,aid,data=None):
        self.require_admin(aid)
        with self.db() as c:
            if data is not None:
                c.execute('BEGIN IMMEDIATE');action=data.get('action')
                if action=='create_campaign':
                    m=month_value(data.get('month'))
                    if m<current_month():raise Problem(400,'Choose current or future month')
                    cid=uuid.uuid4().hex
                    c.execute('INSERT INTO commercial_campaigns VALUES(?,?,?,?,?,?,?,?,?,?)',(cid,clean(data.get('sponsor'),1,80,'sponsor'),clean(data.get('title'),1,100,'title'),clean(data.get('prize'),1,140,'prize'),m,integer(data.get('min_members'),0,1000000,'minimum members'),integer(data.get('min_active'),0,1000000,'minimum active members'),integer(data.get('quantity'),1,10000,'quantity'),'draft',now()))
                    self.commercial_log(c,aid,action,cid)
                elif action in ('publish','close'):
                    cid=clean(data.get('id'),1,64,'campaign')
                    r=c.execute('SELECT * FROM commercial_campaigns WHERE id=?',(cid,)).fetchone()
                    if not r:raise Problem(404,'Campaign not found')
                    if action=='publish' and (r['status']!='draft' or r['month']<current_month()):raise Problem(409,'Campaign cannot be published')
                    if action=='close' and r['status']!='open':raise Problem(409,'Campaign is not open')
                    c.execute('UPDATE commercial_campaigns SET status=? WHERE id=?',('open' if action=='publish' else 'closed',cid));self.commercial_log(c,aid,action,cid)
                elif action in ('approve','reject'):
                    cid=clean(data.get('id'),1,64,'campaign');tid=clean(data.get('community_id'),1,64,'community')
                    r=c.execute('SELECT * FROM commercial_campaigns WHERE id=?',(cid,)).fetchone();a=c.execute('SELECT * FROM commercial_applications WHERE campaign_id=? AND community_id=?',(cid,tid)).fetchone()
                    if not r or not a:raise Problem(404,'Application not found')
                    if a['status']!='pending':raise Problem(409,'Application already decided')
                    if action=='approve':
                        if r['status']!='open' or r['month']<current_month():raise Problem(409,'Campaign is no longer accepting approvals')
                        if not self.eligible(r,self.eligibility(c,tid)):raise Problem(409,'Community no longer meets requirements')
                        used=c.execute("SELECT count(*) FROM commercial_applications WHERE campaign_id=? AND status='approved'",(cid,)).fetchone()[0]
                        if used>=r['quantity']:raise Problem(409,'All prizes reserved')
                    c.execute('UPDATE commercial_applications SET status=? WHERE campaign_id=? AND community_id=?',('approved' if action=='approve' else 'rejected',cid,tid));self.commercial_log(c,aid,action,cid+':'+tid)
                elif action=='ad_note':
                    slot=data.get('slot')
                    if not isinstance(slot,str) or slot not in PLACEMENTS:raise Problem(400,'Invalid placement')
                    c.execute('UPDATE commercial_ad_slots SET note=? WHERE slot=?',(clean(data.get('note',''),0,250,'note'),slot));self.commercial_log(c,aid,action,slot)
                else:raise Problem(400,'Unknown commercial action')
            counts={k:c.execute(q).fetchone()[0] for k,q in {'accounts':'SELECT count(*) FROM accounts','creators':"SELECT count(*) FROM accounts WHERE kind='creator'",'members':"SELECT count(*) FROM accounts WHERE kind='member'",'communities':'SELECT count(*) FROM communities','pending':"SELECT count(*) FROM commercial_applications WHERE status='pending'"}.items()}
            campaigns=[dict(r) for r in c.execute('SELECT * FROM commercial_campaigns ORDER BY created DESC,id LIMIT 200')]
            applications=[dict(r) for r in c.execute('SELECT a.*,t.name community,p.title campaign FROM commercial_applications a JOIN communities t ON t.id=a.community_id JOIN commercial_campaigns p ON p.id=a.campaign_id ORDER BY CASE a.status WHEN \'pending\' THEN 0 ELSE 1 END,a.created DESC LIMIT 500')]
            communities=[dict(r) for r in c.execute('SELECT t.id,t.name,t.slug,COUNT(m.account_id) members FROM communities t LEFT JOIN memberships m ON t.id=m.community_id GROUP BY t.id ORDER BY t.created DESC LIMIT 200')]
            ads=[dict(slot=r['slot'],label=PLACEMENTS[r['slot']],note=r['note'],enabled=False) for r in c.execute('SELECT * FROM commercial_ad_slots') if r['slot'] in PLACEMENTS]
            audit=[dict(r) for r in c.execute('SELECT action,target,created FROM commercial_audit ORDER BY id DESC LIMIT 50')]
            return dict(counts=counts,campaigns=campaigns,applications=applications,communities=communities,ads=ads,audit=audit,billing_enabled=False)
    def sponsors(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:c.execute('BEGIN IMMEDIATE')
            self.require(c,aid,tid,True);counts=self.eligibility(c,tid)
            if data is not None:
                cid=clean(data.get('id'),1,64,'campaign');action=data.get('action');r=c.execute('SELECT * FROM commercial_campaigns WHERE id=?',(cid,)).fetchone()
                if not r:raise Problem(404,'Campaign not found')
                if action=='apply':
                    if r['status']!='open' or r['month']<current_month():raise Problem(404,'Campaign unavailable')
                    if not self.eligible(r,counts):raise Problem(403,'Community does not meet requirements')
                    if c.execute("SELECT count(*) FROM commercial_applications WHERE campaign_id=? AND status='approved'",(cid,)).fetchone()[0]>=r['quantity']:raise Problem(409,'All prizes reserved')
                    if not c.execute("INSERT OR IGNORE INTO commercial_applications VALUES(?,?,'pending',NULL,?)",(cid,tid,now())).rowcount:raise Problem(409,'Already applied')
                elif action=='assign':
                    a=c.execute('SELECT * FROM commercial_applications WHERE campaign_id=? AND community_id=?',(cid,tid)).fetchone()
                    if not a or a['status']!='approved':raise Problem(403,'Approved application required')
                    if r['month']<current_month():raise Problem(409,'Prize month has ended')
                    rank=integer(data.get('rank'),1,100,'ranking position')
                    if a['rank'] is not None and a['rank']!=rank:raise Problem(409,'Prize placement is already locked')
                    if c.execute("SELECT 1 FROM commercial_applications a JOIN commercial_campaigns p ON p.id=a.campaign_id WHERE a.community_id=? AND a.campaign_id<>? AND a.status='approved' AND a.rank=? AND p.month=?",(tid,cid,rank,r['month'])).fetchone():raise Problem(409,'A sponsor prize is already assigned to this position')
                    c.execute('UPDATE commercial_applications SET rank=? WHERE campaign_id=? AND community_id=?',(rank,cid,tid))
                else:raise Problem(400,'Unknown sponsor action')
                self.audit(c,tid,aid,'sponsor.'+action);self.commercial_log(c,aid,'sponsor.'+action,cid+':'+tid)
            rows=c.execute("SELECT p.*,a.status application_status,a.rank,(SELECT count(*) FROM commercial_applications z WHERE z.campaign_id=p.id AND z.status='approved') reserved FROM commercial_campaigns p LEFT JOIN commercial_applications a ON p.id=a.campaign_id AND a.community_id=? WHERE (p.status='open' AND p.month>=?) OR a.status IS NOT NULL ORDER BY p.created DESC,p.id LIMIT 200",(tid,current_month()))
            return dict(counts=counts,campaigns=[dict(r,eligible=self.eligible(r,counts)) for r in rows])
    def sponsor_rewards(self,aid,tid,m):
        m=month_value(m)
        with self.db() as c:
            self.require(c,aid,tid)
            return [dict(rank=r['rank'],reward=r['sponsor']+' · '+r['prize']) for r in c.execute("SELECT a.rank,p.sponsor,p.prize FROM commercial_applications a JOIN commercial_campaigns p ON p.id=a.campaign_id WHERE a.community_id=? AND a.status='approved' AND a.rank IS NOT NULL AND p.month=? ORDER BY a.rank",(tid,m))]
    def rewards(self,aid,tid,month,data=None):
        base=super().rewards(aid,tid,month,data)
        if data is not None:return base
        with self.db() as c:role=self.require(c,aid,tid)
        if role=='owner':return base # owner edits only ordinary rewards; sponsor awards have their own UI
        merged={r['rank']:r['reward'] for r in base}
        for r in self.sponsor_rewards(aid,tid,month):merged[r['rank']]=' + '.join(filter(None,[merged.get(r['rank']),r['reward']]))
        return [dict(rank=k,reward=v) for k,v in sorted(merged.items())]
    def leaderboard(self,aid,tid,m):
        result=super().leaderboard(aid,tid,m);s={r['rank']:r['reward'] for r in self.sponsor_rewards(aid,tid,result['month'])}
        for r in result['top']:
            if r['rank'] in s:r['reward']=' + '.join(filter(None,[r['reward'],s[r['rank']]]))
        if result['me']:
            matching=next((r for r in result['top'] if r['me']),None)
            if matching:result['me']=matching
            elif result['me']['rank'] in s:result['me']['reward']=' + '.join(filter(None,[result['me']['reward'],s[result['me']['rank']]]))
        return result

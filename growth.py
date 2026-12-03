"""Opt-in discovery, referral ledger and optional community widget.
All writes are membership/owner checked; no provider credentials are exposed.
"""
import secrets, re
from platform_db import Problem, now, digest
from activity import utc_day
from missions import MissionsPlatform

SCHEMA='''
CREATE TABLE IF NOT EXISTS growth_settings(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, public INTEGER NOT NULL DEFAULT 0, referrals INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS growth_links(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, code TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, PRIMARY KEY(community_id,account_id));
CREATE TABLE IF NOT EXISTS growth_referrals(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, invited_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, inviter_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, joined INTEGER NOT NULL, rewarded INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,invited_id));
CREATE INDEX IF NOT EXISTS growth_inviter ON growth_referrals(community_id,inviter_id,joined);
CREATE TABLE IF NOT EXISTS widget_last(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, token TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'idle', presses INTEGER NOT NULL DEFAULT 0, interval_s INTEGER NOT NULL DEFAULT 21600, deadline INTEGER NOT NULL DEFAULT 0, last_id TEXT NOT NULL DEFAULT '', last_name TEXT NOT NULL DEFAULT '', reward INTEGER NOT NULL DEFAULT 50, round INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS widget_press(id INTEGER PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, round INTEGER NOT NULL, account_id TEXT NOT NULL, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS widget_press_round ON widget_press(community_id,round,id);
'''
class GrowthPlatform(MissionsPlatform):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with self.db() as c:c.executescript(SCHEMA)
    def growth_settings(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:c.execute('BEGIN IMMEDIATE')
            self.require(c,aid,tid,True)
            if data is not None:
                if any(type(data.get(k)) is not bool for k in ('public','referrals')):raise Problem(400,'Invalid settings')
                if data['public'] and c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Public visibility restricted by platform administrator')
                c.execute('INSERT INTO growth_settings VALUES(?,?,?) ON CONFLICT(community_id) DO UPDATE SET public=excluded.public,referrals=excluded.referrals',(tid,int(data['public']),int(data['referrals'])))
                self.audit(c,tid,aid,'growth.settings')
            r=c.execute('SELECT public,referrals FROM growth_settings WHERE community_id=?',(tid,)).fetchone()
            return dict(public=bool(r and r['public']),referrals=bool(r and r['referrals']))
    def hub(self,aid):
        with self.db() as c:
            rows=c.execute('''SELECT t.id,t.name,t.slug,m.role,s.description,s.color,EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='logo') has_logo, EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='banner') has_banner, (SELECT count(*) FROM memberships mm WHERE mm.community_id=t.id) members FROM memberships m JOIN communities t ON t.id=m.community_id JOIN community_settings s ON s.community_id=t.id WHERE m.account_id=? ORDER BY t.name''',(aid,)).fetchall()
            return [dict(r) for r in rows]
    def discover(self,aid):
        with self.db() as c:
            rows=c.execute('''SELECT t.id,t.name,t.slug,s.description,s.color,EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=t.id AND m.account_id=?) joined,(SELECT count(*) FROM memberships m WHERE m.community_id=t.id) members FROM growth_settings g JOIN communities t ON t.id=g.community_id JOIN community_settings s ON s.community_id=t.id WHERE g.public=1 ORDER BY t.name LIMIT 100''',(aid,)).fetchall()
            return [dict(r) for r in rows]
    def join_public(self,aid,tid):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM growth_settings WHERE community_id=? AND public=1',(tid,)).fetchone():raise Problem(404,'Community unavailable')
            if c.execute('INSERT OR IGNORE INTO memberships VALUES(?,?,?,?)',(tid,aid,'member',now())).rowcount:self.audit(c,tid,aid,'member.public_join')
        return self.community(aid,tid)
    def referral(self,aid,tid):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            enabled=c.execute('SELECT referrals FROM growth_settings WHERE community_id=?',(tid,)).fetchone()
            if not enabled or not enabled[0]:return dict(enabled=False)
            c.execute('INSERT OR IGNORE INTO growth_links VALUES(?,?,?,?)',(tid,aid,secrets.token_urlsafe(24),now()))
            code=c.execute('SELECT code FROM growth_links WHERE community_id=? AND account_id=?',(tid,aid)).fetchone()[0]
            r=c.execute('SELECT count(*) n,COALESCE(SUM(rewarded>0),0) rewarded FROM growth_referrals WHERE community_id=? AND inviter_id=?',(tid,aid)).fetchone()
            return dict(enabled=True,code=code,invited=r['n'],rewarded=r['rewarded'],xp=r['rewarded']*100)
    def join_referral(self,aid,code):
        if not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',code):raise Problem(400,'Invalid referral')
        t=now();today=utc_day(t)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT l.*,g.referrals FROM growth_links l JOIN growth_settings g ON g.community_id=l.community_id WHERE l.code=?',(code,)).fetchone()
            if not r or not r['referrals']:raise Problem(404,'Invitation unavailable')
            tid=r['community_id'];inv=r['account_id']
            if inv==aid:raise Problem(400,'Cannot use your own invitation')
            self.require(c,inv,tid)
            if c.execute('SELECT 1 FROM memberships WHERE community_id=? AND account_id=?',(tid,aid)).fetchone():return {'id':tid,'joined':False}
            # Never grant an invitation reward for an established account or a rejoin.
            created=c.execute('SELECT created FROM accounts WHERE id=?',(aid,)).fetchone()[0]
            eligible=not c.execute("SELECT 1 FROM audit WHERE community_id=? AND actor_id=? AND action IN ('member.join','member.public_join','member.referral_join')",(tid,aid)).fetchone() and created>=r['created'] and t-created<=86400 and not c.execute('SELECT 1 FROM growth_referrals WHERE community_id=? AND invited_id=?',(tid,aid)).fetchone()
            count=c.execute("SELECT count(*) FROM growth_referrals WHERE community_id=? AND inviter_id=? AND date(joined,'unixepoch')=?",(tid,inv,today)).fetchone()[0]
            if eligible and count>=5:raise Problem(429,'Daily referral limit reached. Try tomorrow or use a community invitation.')
            c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,aid,'member',t));self.audit(c,tid,aid,'member.referral_join')
            if eligible:c.execute('INSERT INTO growth_referrals VALUES(?,?,?,?,0)',(tid,aid,inv,t))
        return {'id':tid,'joined':True}
    def claim_referrals(self,aid,tid):
        t=now();today=utc_day(t)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            setting=c.execute('SELECT referrals FROM growth_settings WHERE community_id=?',(tid,)).fetchone()
            if not setting or not setting[0]:raise Problem(403,'Referral rewards disabled')
            if not c.execute('SELECT 1 FROM xp_identity WHERE account_id=?',(aid,)).fetchone():raise Problem(400,'Link a social account first')
            count=c.execute("SELECT count(*) FROM growth_referrals WHERE community_id=? AND inviter_id=? AND date(rewarded,'unixepoch')=?",(tid,aid,today)).fetchone()[0]
            rows=c.execute('''SELECT r.invited_id FROM growth_referrals r JOIN memberships m ON m.community_id=r.community_id AND m.account_id=r.invited_id WHERE r.community_id=? AND r.inviter_id=? AND r.rewarded=0 AND r.joined<=? AND EXISTS(SELECT 1 FROM xp_identity i WHERE i.account_id=r.invited_id) AND EXISTS(SELECT 1 FROM xp_daily d WHERE d.community_id=r.community_id AND d.account_id=r.invited_id AND d.provider IN ('kick','discord','telegram','twitch') AND d.day>=date(r.joined,'unixepoch') GROUP BY d.account_id HAVING SUM(d.messages)>=10 AND COUNT(DISTINCT d.day)>=2) ORDER BY r.joined LIMIT ?''',(tid,aid,t-86400,max(0,5-count))).fetchall()
            for r in rows:c.execute('UPDATE growth_referrals SET rewarded=? WHERE community_id=? AND invited_id=? AND rewarded=0',(t,tid,r['invited_id']))
            xp=len(rows)*100
            if xp:self.add_xp(c,tid,aid,'referrals',xp,t)
            return {'xp':xp,'count':len(rows)}
    @staticmethod
    def add_xp(c,tid,aid,provider,xp,t):
        if c.execute("SELECT 1 FROM admin_account_blocks WHERE account_id=?",(aid,)).fetchone():return
        c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,0,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET xp=xp+excluded.xp,last_at=excluded.last_at',(tid,aid,provider,utc_day(t),xp,t))
    def _last_tick(self,c,r,t):
        if r['status']=='running' and r['deadline']<=t:
            if r['last_id'] and r['reward'] and c.execute('SELECT 1 FROM memberships WHERE community_id=? AND account_id=?',(r['community_id'],r['last_id'])).fetchone():self.add_xp(c,r['community_id'],r['last_id'],'widgets',r['reward'],r['deadline'])
            c.execute("UPDATE widget_last SET status='finished' WHERE community_id=?",(r['community_id'],))
    def leaderboard(self,aid,tid,m):
        with self.db() as c:
            self.require(c,aid,tid)
            r=c.execute("SELECT 1 FROM widget_last WHERE community_id=? AND status='running' AND deadline<=?",(tid,now())).fetchone()
        if r:
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
                r=c.execute('SELECT * FROM widget_last WHERE community_id=?',(tid,)).fetchone()
                if r:self._last_tick(c,r,now())
        return super().leaderboard(aid,tid,m)
    def all_time(self,aid,tid):
        # Settle expired widget before reading the leaderboard, like monthly ranking.
        self.leaderboard(aid,tid,utc_day(now())[:7])
        with self.db() as c:
            self.require(c,aid,tid)
            rows=c.execute("SELECT a.id,a.name,COALESCE(SUM(d.xp),0) xp FROM memberships m JOIN accounts a ON a.id=m.account_id LEFT JOIN xp_daily d ON d.community_id=m.community_id AND d.account_id=a.id WHERE m.community_id=? GROUP BY a.id ORDER BY xp DESC,m.joined,a.id",(tid,)).fetchall()
            ranked=[dict(rank=i+1,name=r['name'],xp=r['xp'],me=r['id']==aid,reward='') for i,r in enumerate(rows) if r['xp']>0]
            return dict(top=ranked[:100],me=next((x for x in ranked if x['me']),None))
    def last_button(self,aid,tid,data=None):
        t=now()
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');role=self.require(c,aid,tid);owner=role=='owner'
            if owner:c.execute('INSERT OR IGNORE INTO widget_last(community_id,token) VALUES(?,?)',(tid,secrets.token_urlsafe(32)))
            r=c.execute('SELECT * FROM widget_last WHERE community_id=?',(tid,)).fetchone()
            if not r:return {'enabled':False}
            self._last_tick(c,r,t);r=c.execute('SELECT * FROM widget_last WHERE community_id=?',(tid,)).fetchone()
            if data is not None:
                action=data.get('action')
                if action=='press':
                    if not r['enabled'] or r['status']!='running':raise Problem(409,'No active round')
                    if r['last_id']==aid:raise Problem(409,'Wait for another member to press')
                    name=c.execute('SELECT name FROM accounts WHERE id=?',(aid,)).fetchone()[0];n=r['presses']+1;interval=max(60,r['interval_s']//2) if n%100==0 else r['interval_s']
                    c.execute('INSERT INTO widget_press(community_id,round,account_id,name,created) VALUES(?,?,?,?,?)',(tid,r['round'],aid,name,t));c.execute('UPDATE widget_last SET presses=?,interval_s=?,deadline=?,last_id=?,last_name=? WHERE community_id=?',(n,interval,t+interval,aid,name,tid))
                else:
                    if not owner:raise Problem(403,'Community owner required')
                    if action=='settings':
                        enabled=data.get('enabled',bool(r['enabled']));reward=data.get('reward')
                        if type(enabled) is not bool or type(reward) is not int or not 0<=reward<=500:raise Problem(400,'Invalid widget settings')
                        if r['status']=='running' and enabled and reward!=r['reward']:raise Problem(409,'Finish or cancel the round before changing the reward')
                        c.execute("UPDATE widget_last SET enabled=?,reward=?,status=CASE WHEN ?=0 AND status='running' THEN 'idle' ELSE status END WHERE community_id=?",(int(enabled),reward,int(enabled),tid))
                    elif action=='start':
                        if not r['enabled'] or r['status']=='running':raise Problem(409,'Enable widget and finish current round first')
                        c.execute("UPDATE widget_last SET status='running',presses=0,interval_s=21600,deadline=?,last_id='',last_name='',round=round+1 WHERE community_id=?",(t+21600,tid))
                    elif action=='cancel':c.execute("UPDATE widget_last SET status='idle',last_id='',last_name='' WHERE community_id=?",(tid,))
                    else:raise Problem(400,'Unknown widget action')
            r=c.execute('SELECT * FROM widget_last WHERE community_id=?',(tid,)).fetchone()
            if not owner and not r['enabled']:return {'enabled':False}
            v={k:r[k] for k in ('enabled','status','presses','interval_s','deadline','last_name','reward','round')};v['server_time']=t;v['mine']=r['last_id']==aid
            v['recent']=[dict(x) for x in c.execute('SELECT name,created FROM widget_press WHERE community_id=? AND round=? ORDER BY id DESC LIMIT 10',(tid,r['round']))]
            if owner:v['token']=r['token']
            return v
    def last_overlay(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Overlay not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM widget_last WHERE token=?',(token,)).fetchone()
            if not r:raise Problem(404,'Overlay not found')
            self._last_tick(c,r,now());r=c.execute('SELECT * FROM widget_last WHERE token=?',(token,)).fetchone()
            if not r['enabled'] or r['status']=='idle':return {'visible':False}
            return dict(visible=True,status=r['status'],presses=r['presses'],deadline=r['deadline'],last_name=r['last_name'],reward=r['reward'],server_time=now())

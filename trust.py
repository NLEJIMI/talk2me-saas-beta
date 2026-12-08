"""Privacy request and moderation workflows. Never expose credentials in exports."""
import base64, hashlib, hmac, os, re, secrets, struct, time, uuid
from billing import BillingPlatform
from platform_db import Problem, clean, now, digest, password_hash
VERSION='2026-12-03-beta-1'
SCHEMA='''
CREATE TABLE IF NOT EXISTS trust_acceptance(account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, version TEXT NOT NULL, accepted INTEGER NOT NULL, PRIMARY KEY(account_id,version));
CREATE TABLE IF NOT EXISTS trust_cases(id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL, community_id TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created INTEGER NOT NULL, updated INTEGER NOT NULL, resolution TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS trust_queue ON trust_cases(status,created);
CREATE TABLE IF NOT EXISTS trust_history(id INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES trust_cases(id) ON DELETE CASCADE, actor_id TEXT NOT NULL, action TEXT NOT NULL, note TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS trust_mfa(session_hash TEXT PRIMARY KEY REFERENCES sessions(token_hash) ON DELETE CASCADE, expires INTEGER NOT NULL,key_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trust_mfa_used(step INTEGER PRIMARY KEY, created INTEGER NOT NULL);
'''
class TrustPlatform(BillingPlatform):
    def __init__(self,*a,mfa_secret=None,**kw):
        super().__init__(*a,**kw)
        secret=(os.getenv('SUPER_ADMIN_TOTP_SECRET','') if mfa_secret is None else mfa_secret).strip().replace(' ','').upper()
        self.trust_key=None;self.trust_key_id=''
        self.trust_contact={'controller':os.getenv('TRUST_CONTROLLER_NAME','').strip()[:200],'contact':os.getenv('TRUST_PRIVACY_CONTACT','').strip()[:254]}
        if secret:
            try:self.trust_key=base64.b32decode(secret+'='*((-len(secret))%8),casefold=True)
            except Exception:raise ValueError('Invalid SUPER_ADMIN_TOTP_SECRET')
            if len(self.trust_key)<20:raise ValueError('SUPER_ADMIN_TOTP_SECRET must contain at least 160 bits')
            self.trust_key_id=hashlib.sha256(self.trust_key).hexdigest()
        with self.db() as c:c.executescript(SCHEMA)
    def trust_password(self,c,aid,password):
        if not isinstance(password,str) or not 1<=len(password)<=128:raise Problem(400,'Enter current password')
        r=c.execute('SELECT salt,password_hash FROM accounts WHERE id=?',(aid,)).fetchone()
        if not r or not hmac.compare_digest(password_hash(password,r['salt']),r['password_hash']):raise Problem(403,'Current password is incorrect')
    def trust_mfa_state(self,aid,token):
        self.require_admin(aid)
        with self.db() as c:
            ok=bool(c.execute('SELECT 1 FROM trust_mfa WHERE session_hash=? AND expires>? AND key_id=?',(digest(token),now(),self.trust_key_id)).fetchone())
        return {'configured':bool(self.trust_key),'verified':ok,'required':bool(self.trust_key) and not ok}
    def trust_mfa_verify(self,aid,token,code):
        self.require_admin(aid)
        if not self.trust_key:raise Problem(409,'Configure administrator TOTP first')
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):raise Problem(400,'Enter a six-digit code')
        step=now()//30; match=None
        for i in (step-1,step,step+1):
            raw=hmac.new(self.trust_key,struct.pack('>Q',i),hashlib.sha1).digest();off=raw[-1]&15
            expected=f'{(struct.unpack(">I",raw[off:off+4])[0]&0x7fffffff)%1000000:06d}'
            if hmac.compare_digest(code,expected):match=i
        if match is None:raise Problem(403,'Invalid authenticator code')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM sessions WHERE token_hash=? AND account_id=? AND expires>?',(digest(token),aid,now())).fetchone():raise Problem(401,'Sign in required')
            if not c.execute('INSERT OR IGNORE INTO trust_mfa_used VALUES(?,?)',(match,now())).rowcount:raise Problem(403,'Code already used; wait for the next code')
            c.execute('DELETE FROM trust_mfa_used WHERE step<?',(step-4,))
            c.execute('INSERT OR REPLACE INTO trust_mfa VALUES(?,?,?)',(digest(token),now()+8*3600,self.trust_key_id))
        return self.trust_mfa_state(aid,token)
    def trust_admin_gate(self,aid,token):
        state=self.trust_mfa_state(aid,token)
        if state['required']:raise Problem(403,'Administrator authenticator verification required')
    def trust_status(self,aid):
        with self.db() as c:
            return {'version':VERSION,'accepted':bool(c.execute('SELECT 1 FROM trust_acceptance WHERE account_id=? AND version=?',(aid,VERSION)).fetchone()),'cases':[dict(r) for r in c.execute('SELECT id,kind,target,status,created,updated,resolution FROM trust_cases WHERE actor_id=? ORDER BY created DESC LIMIT 100',(aid,))]}
    def trust_accept(self,aid,version):
        if version!=VERSION:raise Problem(400,'Review the current beta terms')
        with self.db() as c:c.execute('INSERT OR IGNORE INTO trust_acceptance VALUES(?,?,?)',(aid,VERSION,now()))
        return self.trust_status(aid)
    def trust_targets(self,aid):
        with self.db() as c:
            communities=[dict(r) for r in c.execute('''SELECT t.id,t.name,COALESCE(m.role,'public') role FROM communities t LEFT JOIN memberships m ON m.community_id=t.id AND m.account_id=? LEFT JOIN growth_settings g ON g.community_id=t.id WHERE m.account_id IS NOT NULL OR (g.public=1 AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=t.id)) ORDER BY t.name LIMIT 300''',(aid,))]
            users=[dict(r) for r in c.execute('''SELECT DISTINCT a.id,a.name,m.community_id FROM memberships own JOIN memberships m USING(community_id) JOIN accounts a ON a.id=m.account_id WHERE own.account_id=? AND a.id<>? ORDER BY a.name LIMIT 500''',(aid,aid))]
            contests=[dict(r) for r in c.execute('''SELECT d.id,d.title,d.community_id FROM contest_defs d WHERE d.archived=0 AND (EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=d.community_id AND m.account_id=?) OR (d.visibility='public' AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=d.community_id))) ORDER BY d.created DESC LIMIT 300''',(aid,))]
        return {'communities':communities,'users':users,'contests':contests}
    def trust_case(self,aid,data):
        kind=data.get('kind');target=data.get('target','');tid=data.get('community_id','');reason=clean(data.get('reason'),1,1500,'reason')
        if not isinstance(target,str) or not isinstance(tid,str) or len(target)>64 or len(tid)>64:raise Problem(400,'Invalid target')
        if kind not in ('delete_account','delete_community','report_user','report_community','report_competition','access_request'):raise Problem(400,'Invalid request type')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if kind in ('delete_account','delete_community'):
                self.trust_password(c,aid,data.get('password'))
                if data.get('confirm')!='DELETE':raise Problem(400,'Type DELETE to confirm')
            if kind in ('delete_account','access_request'):
                if kind=='delete_account' and self.is_admin(aid):raise Problem(403,'Transfer administrator responsibility first')
                target=aid;tid=''
            elif kind=='delete_community':
                self.require(c,aid,target,True);tid=target
            elif kind=='report_user':
                self.require(c,aid,tid)
                if target==aid or not c.execute('SELECT 1 FROM memberships WHERE account_id=? AND community_id=?',(target,tid)).fetchone():raise Problem(404,'User not found')
            elif kind=='report_community':
                tid=target
                if not c.execute('''SELECT 1 FROM communities t LEFT JOIN growth_settings g ON g.community_id=t.id WHERE t.id=? AND (EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=t.id AND m.account_id=?) OR (g.public=1 AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=t.id)))''',(tid,aid)).fetchone():raise Problem(404,'Community not found')
            else:
                r=c.execute('''SELECT d.community_id FROM contest_defs d WHERE d.id=? AND d.archived=0 AND (EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=d.community_id AND m.account_id=?) OR (d.visibility='public' AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=d.community_id)))''',(target,aid)).fetchone()
                if not r:raise Problem(404,'Competition not found')
                tid=r[0]
            if c.execute("SELECT 1 FROM trust_cases WHERE actor_id=? AND kind=? AND target=? AND status IN ('open','review')",(aid,kind,target)).fetchone():raise Problem(409,'A request is already open')
            if c.execute('SELECT count(*) FROM trust_cases WHERE actor_id=? AND created>?',(aid,now()-86400)).fetchone()[0]>=10:raise Problem(429,'Daily request limit reached')
            cid=uuid.uuid4().hex;t=now();c.execute('INSERT INTO trust_cases(id,actor_id,kind,target,community_id,reason,created,updated) VALUES(?,?,?,?,?,?,?,?)',(cid,aid,kind,target,tid,reason,t,t));c.execute('INSERT INTO trust_history(case_id,actor_id,action,note,created) VALUES(?,?,?,?,?)',(cid,aid,'submitted','',t))
        return {'id':cid,'status':'open'}
    def trust_export(self,aid,password):
        # Explicit field allowlist, never serialize arbitrary rows or secret-bearing tables.
        queries={
          'account':'SELECT id,email,name,kind,created FROM accounts WHERE id=?',
          'memberships':'SELECT community_id,role,joined FROM memberships WHERE account_id=?',
          'linked_accounts':'SELECT provider,external_id,label FROM xp_identity WHERE account_id=?',
          'xp_history':'SELECT community_id,provider,day,xp,messages,last_at FROM xp_daily WHERE account_id=?',
          'mission_claims':'SELECT mission_id,period,choice,xp,created FROM mission_claims WHERE account_id=?',
          'emoji_attempts':'SELECT i.id instance_id,i.community_id,i.day,i.question_id,json_extract(i.snapshot,\'$.version\') content_version,a.started,a.deadline,a.submitted,a.choice,a.options,a.status,a.awarded,a.completed FROM emoji_attempts a JOIN emoji_instances i ON i.id=a.instance_id WHERE a.account_id=?',
          'competition_entries':'SELECT contest_id,submission,created FROM contest_entries WHERE account_id=?',
          'competition_rewards':'SELECT w.contest_id,w.rank,COALESCE(p.reward,d.prize) prize,w.delivered,w.created,w.delivered_at FROM contest_winners w JOIN contest_defs d ON d.id=w.contest_id LEFT JOIN contest_prizes p ON p.contest_id=w.contest_id AND p.rank=w.rank WHERE w.account_id=?',
          'ranking_rewards':'SELECT community_id,month,rank,xp,reward,delivered_at FROM core_ranks WHERE account_id=?',
          'profile_fields':'SELECT field_id,value FROM core_values WHERE account_id=?',
          'game_stats':'SELECT community_id,kind,played,wins FROM widget_game_stats WHERE account_id=?',
          'game_transactions':'SELECT community_id,kind,round,day,stake,payout FROM widget_xp_stakes WHERE account_id=?',
          'terms':'SELECT version,accepted FROM trust_acceptance WHERE account_id=?',
          'requests':'SELECT id,kind,status,created,updated,resolution FROM trust_cases WHERE actor_id=?',
          'own_invitation_links':'SELECT community_id,created FROM growth_links WHERE account_id=?',
          'referrals_received':'SELECT community_id,joined,rewarded FROM growth_referrals WHERE invited_id=?',
          'referral_totals':'SELECT community_id,count(*) invited,sum(rewarded) rewarded FROM growth_referrals WHERE inviter_id=? GROUP BY community_id',
          'last_button_presses':'SELECT community_id,round,created FROM widget_press WHERE account_id=?',
          'read_notices':'SELECT community_id,notice_id FROM core_reads WHERE account_id=?',
          'billing_status':'SELECT status,period_end,cancel_at_end,amount,synced FROM billing_accounts WHERE account_id=?'}
        with self.db() as c:
            self.trust_password(c,aid,password)
            return {'format':'talk2me-personal-data-v1','generated':now(),'scope':'Account-linked records; request additional data through Privacy & Trust.',**{k:[dict(r) for r in c.execute(q,(aid,))] for k,q in queries.items()}}
    def _trust_local_erase(self,c,r):
        """Only a reviewed, dependency-free case is eligible for local erasure.
        Free-text archives, providers, backups and legal retention must be reviewed separately.
        """
        target=r['target'];kind=r['kind']
        if kind=='delete_community':
            if not c.execute("SELECT 1 FROM memberships WHERE account_id=? AND community_id=? AND role='owner'",(r['actor_id'],target)).fetchone():raise Problem(409,'Ownership changed; review manually')
            checks=[('SELECT 1 FROM studio_connections WHERE community_id=?','Disconnect and revoke provider connections first'),('SELECT 1 FROM widget_xp_stakes WHERE community_id=? AND payout IS NULL','Settle open games first'),("SELECT 1 FROM core_ranks WHERE community_id=? AND reward<>'' AND delivered_at=0",'Resolve undelivered ranking rewards first'),('SELECT 1 FROM contest_winners w JOIN contest_defs d ON d.id=w.contest_id WHERE d.community_id=? AND w.delivered=0','Resolve undelivered competition rewards first'),("SELECT 1 FROM live_tool WHERE community_id=? AND (collecting=1 OR phase IN ('drawing','claim_window'))",'Close live draws first')]
            for q,msg in checks:
                if c.execute(q,(target,)).fetchone():raise Problem(409,msg)
            c.execute('DELETE FROM communities WHERE id=?',(target,))
        elif kind=='delete_account':
            if self.is_admin(target):raise Problem(403,'Administrator protected')
            if not c.execute('SELECT 1 FROM accounts WHERE id=?',(target,)).fetchone():raise Problem(404,'Account not found')
            checks=[("SELECT 1 FROM memberships WHERE account_id=? AND role='owner'",'Delete or transfer owned communities first'),("SELECT 1 FROM billing_accounts WHERE account_id=? AND (customer IS NOT NULL OR subscription IS NOT NULL)",'Resolve Stripe records and subscription manually first'),('SELECT 1 FROM xp_identity WHERE account_id=?','Unlink personal platform accounts first'),('SELECT 1 FROM widget_xp_stakes WHERE account_id=? AND payout IS NULL','Settle open games first'),("SELECT 1 FROM core_ranks WHERE account_id=? AND reward<>'' AND delivered_at=0",'Resolve undelivered ranking rewards first'),('SELECT 1 FROM contest_winners WHERE account_id=? AND delivered=0','Resolve undelivered competition rewards first'),("SELECT 1 FROM widget_games WHERE instr(state,?)>0",'Clear matching game state after settling games'),("SELECT 1 FROM xp_identity_reservation WHERE account_id=? AND provider='kick'",'Review linked Kick giveaway records manually before local erasure')]
            for q,msg in checks:
                if c.execute(q,(target,)).fetchone():raise Problem(409,msg)
            c.execute("UPDATE core_ranks SET account_id='',name='Deleted member' WHERE account_id=?",(target,))
            c.execute("UPDATE widget_last SET last_id='',last_name='' WHERE last_id=?",(target,))
            c.execute('DELETE FROM widget_press WHERE account_id=?',(target,))
            for table in ('studio_oauth','studio_discord_pending'):c.execute('DELETE FROM '+table+' WHERE account_id=?',(target,))
            c.execute("UPDATE audit SET actor_id='deleted' WHERE actor_id=?",(target,))
            c.execute("UPDATE commercial_audit SET actor_id='deleted' WHERE actor_id=?",(target,))
            c.execute("UPDATE commercial_audit SET target='deleted' WHERE target=?",(target,))
            c.execute("UPDATE trust_cases SET actor_id='deleted',reason='[removed after local account erasure]',resolution='' WHERE actor_id=?",(target,))
            c.execute("UPDATE trust_cases SET target='deleted' WHERE target=?",(target,))
            c.execute("UPDATE trust_history SET actor_id='deleted' WHERE actor_id=?",(target,))
            c.execute('DELETE FROM accounts WHERE id=?',(target,))
        else:raise Problem(400,'Not a deletion request')
    def trust_admin(self,aid,data=None,page=1):
        self.require_admin(aid)
        if not 1<=page<=100000:raise Problem(400,'Invalid page')
        with self.db() as c:
            if data is not None:
                c.execute('BEGIN IMMEDIATE');cid=clean(data.get('id'),1,64,'case');action=data.get('action');note=clean(data.get('note'),1,1500,'decision note');r=c.execute('SELECT * FROM trust_cases WHERE id=?',(cid,)).fetchone()
                if not r:raise Problem(404,'Request not found')
                if r['status'] in ('completed','rejected'):raise Problem(409,'Request already closed')
                status='review'
                if action=='review':pass
                elif action=='reject':status='rejected'
                elif action=='complete':
                    if data.get('confirmed') is not True:raise Problem(400,'Confirm manual fulfillment before closing')
                    status='completed'
                elif action=='erase_local' and r['kind'] in ('delete_account','delete_community'):
                    if r['status']!='review' or data.get('confirmed') is not True:raise Problem(400,'Review and explicitly confirm local erasure first')
                    self._trust_local_erase(c,r)
                    status='review'
                elif action=='suspend_user' and r['kind']=='report_user':
                    target=r['target']
                    if self.is_admin(target):raise Problem(403,'Administrator protected')
                    if not c.execute('SELECT 1 FROM accounts WHERE id=?',(target,)).fetchone():raise Problem(404,'Account not found')
                    c.execute('INSERT OR REPLACE INTO admin_account_blocks VALUES(?,?,?)',(target,note[:250],now()));c.execute('DELETE FROM sessions WHERE account_id=?',(target,))
                elif action=='unlist_community' and r['kind']=='report_community':
                    if not c.execute('SELECT 1 FROM communities WHERE id=?',(r['target'],)).fetchone():raise Problem(404,'Community not found')
                    c.execute('INSERT OR REPLACE INTO admin_community_holds VALUES(?,?,?)',(r['target'],note[:250],now()));c.execute('UPDATE growth_settings SET public=0 WHERE community_id=?',(r['target'],))
                elif action=='archive_competition' and r['kind']=='report_competition':
                    if not c.execute('UPDATE contest_defs SET archived=1 WHERE id=? AND community_id=?',(r['target'],r['community_id'])).rowcount:raise Problem(404,'Competition not found')
                else:raise Problem(400,'Invalid action')
                c.execute('UPDATE trust_cases SET status=?,updated=?,resolution=? WHERE id=?',(status,now(),note,cid));c.execute('INSERT INTO trust_history(case_id,actor_id,action,note,created) VALUES(?,?,?,?,?)',(cid,aid,action,note,now()));self.commercial_log(c,aid,'trust.'+action,cid)
            rows=[dict(r) for r in c.execute("SELECT t.*,a.email reporter_email FROM trust_cases t LEFT JOIN accounts a ON a.id=t.actor_id ORDER BY CASE WHEN status IN ('open','review') THEN 0 ELSE 1 END,created DESC LIMIT 40 OFFSET ?",((page-1)*40,))]
            for r in rows:r['history']=[dict(x) for x in c.execute('SELECT action,note,created FROM trust_history WHERE case_id=? ORDER BY id',(r['id'],))]
            return {'items':rows,'total':c.execute('SELECT count(*) FROM trust_cases').fetchone()[0],'page':page,'page_size':40}

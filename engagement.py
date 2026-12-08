"""Tenant-scoped opt-in live engagement. Twitch roster presence; optional, explicitly unverified Kick browser playback samples."""
import json, secrets, threading, time, hmac, hashlib
from urllib.parse import urlencode
from platform_db import Problem, now, clean
from activity import PLATFORMS, utc_day, fresh, timestamp
from trust import TrustPlatform

EXTRAS={'platform_battle':('Platform Battle',{'duration_minutes':30,'join_seconds':60,'reward':250,'minimum_xp':10}), 'watchtime':('Watchtime & Presence',{'interval_minutes':30,'reward':5,'daily_cap':100,'kick':1,'twitch':1,'kick_extension':0})}
LIMITS={'duration_minutes':(1,43200),'join_seconds':(15,300),'reward':(1,10000),'minimum_xp':(1,1000),'interval_minutes':(5,120),'daily_cap':(1,1000),'kick':(0,1),'twitch':(0,1),'kick_extension':(0,1)}
ALERT_TYPES={'member':'New community member','battle':'Platform Battle winner','follow':'New follower','sub':'New subscriber','gift':'Gifted subscriptions','raid':'Incoming raid'}
KICK_EVENTS={'channel.followed':'follow','channel.subscription.new':'sub','channel.subscription.gifts':'gift'}
TWITCH_EVENTS={'channel.follow':('2','follow'),'channel.subscribe':('1','sub'),'channel.subscription.gift':('1','gift'),'channel.raid':('1','raid')}
SCHEMA='''
CREATE TABLE IF NOT EXISTS engagement_settings(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, kind TEXT, enabled INTEGER NOT NULL DEFAULT 0, config TEXT NOT NULL, token TEXT UNIQUE NOT NULL, PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS engagement_battle(id INTEGER PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, team_a TEXT NOT NULL, team_b TEXT NOT NULL, starts INTEGER NOT NULL, ends INTEGER NOT NULL, reward INTEGER NOT NULL, minimum INTEGER NOT NULL, phase TEXT NOT NULL, winner TEXT NOT NULL DEFAULT '', score_a INTEGER NOT NULL DEFAULT 0, score_b INTEGER NOT NULL DEFAULT 0, paid INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS engagement_battle_current ON engagement_battle(community_id,id DESC);
CREATE TABLE IF NOT EXISTS engagement_entry(battle_id INTEGER REFERENCES engagement_battle(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, team TEXT NOT NULL, score INTEGER NOT NULL DEFAULT 0, paid INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(battle_id,account_id));
CREATE TABLE IF NOT EXISTS engagement_live(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, provider TEXT, external_id TEXT, connection_updated INTEGER NOT NULL, checked INTEGER NOT NULL, online INTEGER NOT NULL, status TEXT NOT NULL, PRIMARY KEY(community_id,provider));
CREATE TABLE IF NOT EXISTS engagement_presence(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, provider TEXT, last_seen INTEGER NOT NULL, connection_updated INTEGER NOT NULL, PRIMARY KEY(community_id,account_id,provider));
CREATE TABLE IF NOT EXISTS engagement_watch_consent(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, accepted INTEGER NOT NULL, PRIMARY KEY(community_id,account_id));
CREATE TABLE IF NOT EXISTS engagement_watch_daily(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, provider TEXT, day TEXT, seconds INTEGER NOT NULL DEFAULT 0, xp INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,account_id,provider,day));
CREATE TABLE IF NOT EXISTS engagement_watch_cursor(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, last_end INTEGER NOT NULL, remainder INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,account_id));
CREATE TABLE IF NOT EXISTS engagement_kick_browser(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, token_hash TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL, connection_updated INTEGER NOT NULL, external_id TEXT NOT NULL, identity_id TEXT NOT NULL, last_request INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,account_id));
CREATE TABLE IF NOT EXISTS engagement_alertbox(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, token TEXT UNIQUE NOT NULL, secret TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, types TEXT NOT NULL, duration INTEGER NOT NULL DEFAULT 5, sound INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS engagement_alert(id INTEGER PRIMARY KEY AUTOINCREMENT, community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, event_key TEXT NOT NULL, kind TEXT NOT NULL, provider TEXT NOT NULL, name TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL, plays INTEGER NOT NULL, duration INTEGER NOT NULL, UNIQUE(community_id,event_key));
CREATE TABLE IF NOT EXISTS engagement_alert_media(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, slot TEXT NOT NULL, mime TEXT NOT NULL, revision TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(community_id,kind,slot));
CREATE TABLE IF NOT EXISTS engagement_alert_sub(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, provider TEXT, event_type TEXT, external_id TEXT NOT NULL, connection_updated INTEGER NOT NULL, subscription TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(community_id,provider,event_type));
CREATE TRIGGER IF NOT EXISTS engagement_member_alert AFTER INSERT ON memberships WHEN NEW.role='member' BEGIN
 INSERT OR IGNORE INTO engagement_alert(community_id,event_key,kind,provider,name,detail,created,plays,duration)
 SELECT NEW.community_id,'member:'||NEW.account_id,'member','talk2me',a.name,'',NEW.joined,MAX(NEW.joined,COALESCE((SELECT MAX(plays+duration) FROM engagement_alert WHERE community_id=NEW.community_id),0)),b.duration FROM engagement_alertbox b JOIN accounts a ON a.id=NEW.account_id WHERE b.community_id=NEW.community_id AND b.enabled=1 AND instr(b.types,'"member"')>0 AND NOT EXISTS(SELECT 1 FROM admin_community_holds WHERE community_id=NEW.community_id) AND COALESCE((SELECT MAX(plays+duration) FROM engagement_alert WHERE community_id=NEW.community_id),0)<=NEW.joined+120;
END;
CREATE TRIGGER IF NOT EXISTS engagement_member_erase AFTER DELETE ON accounts BEGIN
 DELETE FROM engagement_alert WHERE event_key='member:'||OLD.id OR event_key LIKE 'replay:member:'||OLD.id||':%';
END;
'''
class EngagementPlatform(TrustPlatform):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.engagement_lock=threading.Lock()
        with self.db() as c:
            c.executescript(SCHEMA)
            c.execute('BEGIN IMMEDIATE')
            for row in c.execute("SELECT community_id,config FROM engagement_settings WHERE kind='watchtime'").fetchall():
                cfg=json.loads(row['config'])
                if 'kick_extension' not in cfg:
                    cfg['kick_extension']=0
                    c.execute("UPDATE engagement_settings SET config=? WHERE community_id=? AND kind='watchtime'",(json.dumps(cfg),row['community_id']))
                    c.execute("DELETE FROM engagement_presence WHERE community_id=? AND provider='kick'",(row['community_id'],))

    def creator_oauth_scope(self,provider):
        return super().creator_oauth_scope(provider)+(' moderator:read:chatters moderator:read:followers channel:read:subscriptions' if provider=='twitch' else '')
    def _eng_setting(self,c,tid,k,create=False):
        if create:c.execute('INSERT OR IGNORE INTO engagement_settings VALUES(?,?,0,?,?)',(tid,k,json.dumps(EXTRAS[k][1]),secrets.token_urlsafe(32)))
        r=c.execute('SELECT * FROM engagement_settings WHERE community_id=? AND kind=?',(tid,k)).fetchone()
        return dict(r) if r else {'enabled':0,'config':json.dumps(EXTRAS[k][1]),'token':None}
    def widgets(self,aid,tid,data=None):
        if data is not None and data.get('kind') in EXTRAS:
            k=data['kind'];self._eng_change(aid,tid,k,data);data=None
        rows=super().widgets(aid,tid,data)
        with self.db() as c:
            owner=self.require(c,aid,tid)=='owner'
            for k,(title,_) in EXTRAS.items():
                r=self._eng_setting(c,tid,k,owner)
                if owner or r['enabled']:rows.append(dict(kind=k,title=title,category='engagement',enabled=bool(r['enabled']),config=json.loads(r['config']) if owner else {},width=960,height=540,**({'token':r['token']} if owner else {})))
        return rows
    def _eng_change(self,aid,tid,k,data):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);r=self._eng_setting(c,tid,k,True);old=json.loads(r['config']);cfg=data.get('config',old);enabled=data.get('enabled',bool(r['enabled']))
            if k=='watchtime' and isinstance(cfg,dict) and 'kick_extension' not in cfg:cfg=dict(cfg,kick_extension=old.get('kick_extension',0))
            if type(enabled) is not bool or not isinstance(cfg,dict) or set(cfg)!=set(old):raise Problem(400,'Invalid settings')
            for key,v in cfg.items():
                lo,hi=LIMITS[key]
                if type(v) is not int or not lo<=v<=hi:raise Problem(400,'Invalid '+key)
            if k=='watchtime' and (cfg['reward']>cfg['daily_cap'] or cfg['reward']>100 or not(cfg['kick'] or cfg['twitch'])):raise Problem(400,'Invalid watchtime reward or platforms')
            if k=='platform_battle':
                self._battle_tick(c,tid,now());b=self._battle_row(c,tid)
                if b and b['phase']=='open' and enabled and cfg!=old:raise Problem(409,'Finish or cancel the battle before changing settings')
                if not enabled:c.execute("UPDATE engagement_battle SET phase='cancelled' WHERE community_id=? AND phase='open'",(tid,))
            if k=='watchtime' and (cfg!=old or enabled!=bool(r['enabled'])):
                c.execute('DELETE FROM engagement_presence WHERE community_id=?',(tid,));c.execute('UPDATE engagement_watch_cursor SET remainder=0 WHERE community_id=?',(tid,))
                if not enabled or not cfg.get('kick') or not cfg.get('kick_extension'):c.execute('DELETE FROM engagement_kick_browser WHERE community_id=?',(tid,))
            c.execute('UPDATE engagement_settings SET enabled=?,config=? WHERE community_id=? AND kind=?',(int(enabled),json.dumps(cfg),tid,k));self.audit(c,tid,aid,'engagement.settings.'+k)
    def _battle_row(self,c,tid):return c.execute('SELECT * FROM engagement_battle WHERE community_id=? ORDER BY id DESC LIMIT 1',(tid,)).fetchone()
    def _battle_tick(self,c,tid,t):
        b=self._battle_row(c,tid)
        if not b or b['phase']!='open' or t<b['ends']:return
        # No retroactive month edits after an archive; award in settlement month.
        winner=b['team_a'] if b['score_a']>b['score_b'] else b['team_b'] if b['score_b']>b['score_a'] else '';paid=0
        if winner and not c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():
            for e in c.execute('''SELECT e.account_id FROM engagement_entry e JOIN memberships m ON m.account_id=e.account_id AND m.community_id=? WHERE e.battle_id=? AND e.team=? AND e.score>=? AND NOT EXISTS(SELECT 1 FROM admin_account_blocks x WHERE x.account_id=e.account_id)''',(tid,b['id'],winner,b['minimum'])).fetchall():
                self.add_xp(c,tid,e['account_id'],'platform_battle',b['reward'],t);c.execute('UPDATE engagement_entry SET paid=? WHERE battle_id=? AND account_id=?',(b['reward'],b['id'],e['account_id']));paid+=1
        c.execute("UPDATE engagement_battle SET phase='finished',winner=?,paid=? WHERE id=?",(winner,paid,b['id']))
        if winner:self._alert(c,tid,'battle','talk2me',winner.title(),f'{paid} winners · +{b["reward"]} XP',f'battle:{b["id"]}',t)
    def _battle_view(self,c,tid,aid,t,owner=False):
        r=self._eng_setting(c,tid,'platform_battle');b=self._battle_row(c,tid);out={'enabled':bool(r['enabled']),'server_time':t,'battle':None}
        if b:
            v={k:b[k] for k in ('id','team_a','team_b','starts','ends','reward','minimum','phase','winner','score_a','score_b','paid')};v['phase']='joining' if b['phase']=='open' and t<b['starts'] else 'running' if b['phase']=='open' else b['phase'];v['counts']={x['team']:x['n'] for x in c.execute('SELECT team,count(*) n FROM engagement_entry WHERE battle_id=? GROUP BY team',(b['id'],))};out['battle']=v
            if aid:
                e=c.execute('SELECT team,score,paid FROM engagement_entry WHERE battle_id=? AND account_id=?',(b['id'],aid)).fetchone();out['me']=dict(e) if e else None
        if owner:
            out['default_duration_minutes']=json.loads(r['config'])['duration_minutes'];out['platforms']=[r[0] for r in c.execute('SELECT x.provider FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.community_id=? AND x.enabled=1 AND x.external_id=s.external_id ORDER BY x.provider',(tid,))];out['history']=[dict(x) for x in c.execute("SELECT id,team_a,team_b,score_a,score_b,winner,paid,phase,ends FROM engagement_battle WHERE community_id=? AND phase<>'open' ORDER BY id DESC LIMIT 20",(tid,))]
        return out
    def battle(self,aid,tid,data=None):
        t=now()
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');owner=self.require(c,aid,tid)=='owner';r=self._eng_setting(c,tid,'platform_battle',owner);self._battle_tick(c,tid,t);b=self._battle_row(c,tid)
            if data is not None:
                if not r['enabled']:raise Problem(409,'Enable Platform Battle first')
                if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Community restricted')
                action=data.get('action')
                if action=='start':
                    self.require(c,aid,tid,True)
                    if b and b['phase']=='open':raise Problem(409,'Battle already active')
                    a,z=data.get('team_a'),data.get('team_b');available=self._battle_view(c,tid,aid,t,True)['platforms']
                    if a==z or a not in available or z not in available:raise Problem(400,'Choose two different connected tracking platforms')
                    cfg=json.loads(r['config']);duration=data.get('duration_minutes',cfg['duration_minutes'])
                    if type(duration) is not int or not 1<=duration<=43200:raise Problem(400,'Invalid battle duration')
                    starts=t+cfg['join_seconds'];c.execute("INSERT INTO engagement_battle(community_id,team_a,team_b,starts,ends,reward,minimum,phase) VALUES(?,?,?,?,?,?,?,'open')",(tid,a,z,starts,starts+duration*60,cfg['reward'],cfg['minimum_xp']))
                elif action=='join':
                    if not b or b['phase']!='open' or t>=b['starts']:raise Problem(409,'Team selection closed')
                    team=data.get('team')
                    if team not in (b['team_a'],b['team_b']):raise Problem(400,'Invalid team')
                    if not c.execute('SELECT 1 FROM xp_identity WHERE account_id=? AND provider=?',(aid,team)).fetchone():raise Problem(409,'Link your '+team+' account first')
                    if not c.execute('INSERT OR IGNORE INTO engagement_entry(battle_id,account_id,team) VALUES(?,?,?)',(b['id'],aid,team)).rowcount:raise Problem(409,'You already selected a team')
                elif action=='cancel':
                    self.require(c,aid,tid,True)
                    if not b or b['phase']!='open':raise Problem(409,'No active battle')
                    c.execute("UPDATE engagement_battle SET phase='cancelled' WHERE id=?",(b['id'],))
                else:raise Problem(400,'Unknown battle action')
            return self._battle_view(c,tid,aid,t,owner)
    def engagement_activity(self,c,tid,aid,p,at,grant):
        # Called from the authenticated activity transaction after replay check.
        t=now();r=self._eng_setting(c,tid,'platform_battle');b=self._battle_row(c,tid)
        if grant and r['enabled'] and b and b['phase']=='open' and b['starts']<=at<=t<b['ends'] and at<b['ends'] and p in (b['team_a'],b['team_b']) and not c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():
            if c.execute('UPDATE engagement_entry SET score=score+? WHERE battle_id=? AND account_id=? AND team=?',(grant,b['id'],aid,p)).rowcount:
                col='score_a' if p==b['team_a'] else 'score_b';c.execute(f'UPDATE engagement_battle SET {col}={col}+? WHERE id=?',(grant,b['id']))
        # Chat messages never contribute to watchtime.
    def _presence_sample(self,c,tid,aid,p,t):
        r=self._eng_setting(c,tid,'watchtime');cfg=json.loads(r['config'])
        if not r['enabled'] or not cfg.get(p) or not c.execute('SELECT 1 FROM engagement_watch_consent WHERE community_id=? AND account_id=?',(tid,aid)).fetchone() or c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():return
        live=c.execute('''SELECT l.* FROM engagement_live l JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.external_id=l.external_id AND s.updated=l.connection_updated WHERE l.community_id=? AND l.provider=? AND l.online=1 AND l.checked>=? AND l.checked<=?''',(tid,p,t-150,t+60)).fetchone()
        if not live or not c.execute('''SELECT 1 FROM memberships m JOIN xp_identity i ON i.account_id=m.account_id AND i.provider=? WHERE m.community_id=? AND m.account_id=? AND NOT EXISTS(SELECT 1 FROM admin_account_blocks WHERE account_id=m.account_id)''',(p,tid,aid)).fetchone():return
        old=c.execute('SELECT * FROM engagement_presence WHERE community_id=? AND account_id=? AND provider=?',(tid,aid,p)).fetchone()
        if old and t<=old['last_seen']:return
        c.execute('INSERT INTO engagement_presence VALUES(?,?,?,?,?) ON CONFLICT(community_id,account_id,provider) DO UPDATE SET last_seen=excluded.last_seen,connection_updated=excluded.connection_updated',(tid,aid,p,t,live['connection_updated']))
        if not old or old['connection_updated']!=live['connection_updated'] or not 1<=t-old['last_seen']<=(60 if p=='kick' else 120):return
        cur=c.execute('SELECT * FROM engagement_watch_cursor WHERE community_id=? AND account_id=?',(tid,aid)).fetchone();start=max(old['last_seen'],cur['last_end'] if cur else 0);delta=max(0,t-start)
        if not delta:return
        # Midnight intervals are assigned to the later sample; daily cap is shared by platforms.
        day=utc_day(t);total=c.execute('SELECT COALESCE(SUM(xp),0) FROM engagement_watch_daily WHERE community_id=? AND account_id=? AND day=?',(tid,aid,day)).fetchone()[0];remainder=(cur['remainder'] if cur and utc_day(cur['last_end'])==day else 0)+delta;steps,remainder=divmod(remainder,cfg['interval_minutes']*60);xp=min(steps*cfg['reward'],max(0,cfg['daily_cap']-total))
        c.execute('INSERT INTO engagement_watch_cursor VALUES(?,?,?,?) ON CONFLICT(community_id,account_id) DO UPDATE SET last_end=excluded.last_end,remainder=excluded.remainder',(tid,aid,t,remainder))
        c.execute('INSERT INTO engagement_watch_daily VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET seconds=seconds+excluded.seconds,xp=xp+excluded.xp',(tid,aid,p,day,delta,xp))
        if xp:self.add_xp(c,tid,aid,'watchtime',xp,t)
    def unlink_identity(self,aid,tid,provider):
        result=super().unlink_identity(aid,tid,provider)
        if provider in ('kick','twitch'):
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');c.execute('DELETE FROM engagement_presence WHERE account_id=? AND provider=?',(aid,provider))
                if provider=='kick':c.execute('DELETE FROM engagement_kick_browser WHERE account_id=?',(aid,))
        return result
    def disconnect(self,aid,tid,provider):
        result=super().disconnect(aid,tid,provider)
        if provider in ('kick','twitch'):
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');c.execute('DELETE FROM engagement_presence WHERE community_id=? AND provider=?',(tid,provider));c.execute('DELETE FROM engagement_live WHERE community_id=? AND provider=?',(tid,provider))
                if provider=='kick':c.execute('DELETE FROM engagement_kick_browser WHERE community_id=?',(tid,))
        return result
    def _kick_browser_context(self,c,aid,tid):
        self.require(c,aid,tid)
        r=self._eng_setting(c,tid,'watchtime');cfg=json.loads(r['config'])
        if not r['enabled'] or not cfg.get('kick') or not cfg.get('kick_extension'):raise Problem(409,'Creator has not enabled experimental Kick browser tracking')
        if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Community unavailable')
        if not c.execute('SELECT 1 FROM engagement_watch_consent WHERE community_id=? AND account_id=?',(tid,aid)).fetchone():raise Problem(403,'Enable watchtime consent first')
        link=c.execute("SELECT * FROM studio_connections WHERE community_id=? AND provider='kick'",(tid,)).fetchone()
        identity=c.execute("SELECT external_id FROM xp_identity WHERE account_id=? AND provider='kick'",(aid,)).fetchone()
        if not link or not identity:raise Problem(409,'Connect Kick in Creator and Member Connections first')
        return link,identity['external_id']
    def kick_browser_pair(self,aid,tid,revoke=False):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            if revoke:
                c.execute('DELETE FROM engagement_kick_browser WHERE community_id=? AND account_id=?',(tid,aid))
                c.execute("DELETE FROM engagement_presence WHERE community_id=? AND account_id=? AND provider='kick'",(tid,aid))
                return {'ok':True}
            link,identity=self._kick_browser_context(c,aid,tid);token=secrets.token_urlsafe(32);expires=now()+7*86400
            c.execute('INSERT OR REPLACE INTO engagement_kick_browser VALUES(?,?,?,?,?,?,?,0)',(tid,aid,hashlib.sha256(token.encode()).hexdigest(),expires,link['updated'],link['external_id'],identity))
            c.execute("DELETE FROM engagement_presence WHERE community_id=? AND account_id=? AND provider='kick'",(tid,aid))
            return {'token':token,'channel':link['label'],'expires':expires}
    def kick_browser_sample(self,data):
        token=data.get('token');slug=data.get('channel');playing=data.get('playing')
        if not isinstance(token,str) or len(token)!=43 or not isinstance(slug,str) or not 1<=len(slug)<=80 or type(playing) is not bool:raise Problem(400,'Invalid playback sample')
        t=now();key=hashlib.sha256(token.encode()).hexdigest()
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM engagement_kick_browser WHERE token_hash=? AND expires>?',(key,t)).fetchone()
            if not r:raise Problem(401,'Pairing expired or revoked')
            tid,aid=r['community_id'],r['account_id'];link,identity=self._kick_browser_context(c,aid,tid)
            if (r['connection_updated'],r['external_id'],r['identity_id'])!=(link['updated'],link['external_id'],identity):raise Problem(403,'Connection changed; pair again')
            if slug.lower()!=link['label'].lower():raise Problem(403,'Wrong Kick channel')
            if not playing:
                c.execute("DELETE FROM engagement_presence WHERE community_id=? AND account_id=? AND provider='kick'",(tid,aid));return {'ok':True,'tracking':False}
            if t-r['last_request']<15:return {'ok':True,'tracking':False,'status':'Sample too soon'}
            c.execute('UPDATE engagement_kick_browser SET last_request=? WHERE token_hash=?',(t,key))
            live=c.execute("SELECT 1 FROM engagement_live WHERE community_id=? AND provider='kick' AND external_id=? AND connection_updated=? AND online=1 AND checked BETWEEN ? AND ?",(tid,link['external_id'],link['updated'],t-150,t)).fetchone()
            if not live:
                c.execute("DELETE FROM engagement_presence WHERE community_id=? AND account_id=? AND provider='kick'",(tid,aid));return {'ok':True,'tracking':False,'status':'Waiting for verified live channel'}
            self._presence_sample(c,tid,aid,'kick',t)
            return {'ok':True,'tracking':True,'status':'Browser-reported playback (unverified)'}
    def watch(self,aid,tid,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');owner=self.require(c,aid,tid)=='owner';r=self._eng_setting(c,tid,'watchtime');t=now();day=utc_day(t);cfg=json.loads(r['config'])
            if data is not None:
                accept=data.get('consent')
                if type(accept) is not bool:raise Problem(400,'Invalid presence consent')
                if accept:
                    if not r['enabled']:raise Problem(409,'Enable Watchtime & Presence first')
                    c.execute('INSERT OR IGNORE INTO engagement_watch_consent VALUES(?,?,?)',(tid,aid,t))
                else:
                    c.execute('DELETE FROM engagement_watch_consent WHERE community_id=? AND account_id=?',(tid,aid));c.execute('DELETE FROM engagement_presence WHERE community_id=? AND account_id=?',(tid,aid));c.execute('DELETE FROM engagement_kick_browser WHERE community_id=? AND account_id=?',(tid,aid));c.execute('UPDATE engagement_watch_cursor SET remainder=0 WHERE community_id=? AND account_id=?',(tid,aid))
            consent=bool(c.execute('SELECT 1 FROM engagement_watch_consent WHERE community_id=? AND account_id=?',(tid,aid)).fetchone());where='' if owner else ' AND account_id=?';args=(tid,) if owner else (tid,aid)
            stats=[dict(x) for x in c.execute('SELECT provider,SUM(seconds) seconds,SUM(xp) xp,SUM(CASE WHEN day=? THEN seconds ELSE 0 END) today_seconds,SUM(CASE WHEN day=? THEN xp ELSE 0 END) today_xp,SUM(CASE WHEN substr(day,1,7)=? THEN seconds ELSE 0 END) month_seconds,SUM(CASE WHEN substr(day,1,7)=? THEN xp ELSE 0 END) month_xp FROM engagement_watch_daily WHERE community_id=?'+where+' GROUP BY provider',(day,day,day[:7],day[:7],*args))]
            top=[dict(x) for x in c.execute("""SELECT a.name,SUM(d.seconds) seconds FROM engagement_watch_daily d JOIN accounts a ON a.id=d.account_id JOIN memberships m ON m.account_id=a.id AND m.community_id=d.community_id WHERE d.community_id=? AND substr(d.day,1,7)=? AND EXISTS(SELECT 1 FROM engagement_watch_consent z WHERE z.community_id=d.community_id AND z.account_id=d.account_id) AND NOT EXISTS(SELECT 1 FROM admin_account_blocks WHERE account_id=a.id) GROUP BY a.id ORDER BY seconds DESC,a.id LIMIT 10""",(tid,day[:7]))]
            sources=[dict(x) for x in c.execute('SELECT l.provider,l.checked,l.online,l.status FROM engagement_live l JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.updated=l.connection_updated AND s.external_id=l.external_id WHERE l.community_id=?',(tid,))]
            linked={x[0] for x in c.execute('SELECT provider FROM xp_identity WHERE account_id=?',(aid,))};paired=c.execute('SELECT expires FROM engagement_kick_browser WHERE community_id=? AND account_id=? AND expires>?',(tid,aid,t)).fetchone()
            active={x['provider']:x['last_seen'] for x in c.execute("""SELECT p.provider,p.last_seen FROM engagement_presence p JOIN engagement_live l ON l.community_id=p.community_id AND l.provider=p.provider AND l.connection_updated=p.connection_updated JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.updated=l.connection_updated AND s.external_id=l.external_id JOIN xp_identity i ON i.account_id=p.account_id AND i.provider=p.provider WHERE p.community_id=? AND p.account_id=? AND l.online=1 AND l.checked>=? AND p.last_seen>=?""",(tid,aid,t-150,t-90)) if consent and r['enabled'] and cfg.get(x['provider']) and (x['provider']!='kick' or (paired and cfg.get('kick_extension') and x['last_seen']>=t-60))}
            cursor=c.execute('SELECT last_end,remainder FROM engagement_watch_cursor WHERE community_id=? AND account_id=?',(tid,aid)).fetchone();remainder=cursor['remainder'] if cursor and utc_day(cursor['last_end'])==day else 0
            return dict(enabled=bool(r['enabled']),consent=consent,config=cfg,stats=stats,top=top,sources=sources,server_time=t,linked=sorted(linked),active=active,kick_paired=bool(paired),reward_progress_seconds=remainder)
    def refresh_presence(self):
        # Poll private as well as public communities; no public discovery dependency.
        with self.db() as c:rows=[dict(x) for x in c.execute("SELECT s.community_id,s.provider,s.external_id,s.updated,e.config FROM studio_connections s JOIN engagement_settings e USING(community_id) WHERE e.kind='watchtime' AND e.enabled=1 AND s.provider IN ('kick','twitch') AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=s.community_id)")]
        for r in rows:
            tid,p,ext=r['community_id'],r['provider'],r['external_id']
            if not json.loads(r['config']).get(p) or not str(ext).isdigit():continue
            online=False;users=set();status='Offline';t=now()
            try:
                token=self._discovery_token(p);kw={'bearer':token};kw.update({'client_id':self.config['TWITCH_CLIENT_ID']} if p=='twitch' else {});url=('https://api.kick.com/public/v1/channels?'+urlencode({'broadcaster_user_id':ext})) if p=='kick' else ('https://api.twitch.tv/helix/streams?'+urlencode({'user_id':ext}));items=self.json_api(url,**kw)['data'];x=next((x for x in items if str(x.get('broadcaster_user_id' if p=='kick' else 'user_id'))==str(ext)),{});online=(x.get('stream') or {}).get('is_live') is True if p=='kick' else x.get('type')=='live'
                if online:
                    if p=='kick':status='Live · browser playback (unverified)' if json.loads(r['config']).get('kick_extension') else 'Live · browser tracking not enabled'
                    else:
                        status='Live · chat presence';cursor='';seen=set()
                        try:
                            for _ in range(20):
                                query={'broadcaster_id':ext,'moderator_id':ext,'first':1000}
                                if cursor:query['after']=cursor
                                v=self.json_api('https://api.twitch.tv/helix/chat/chatters?'+urlencode(query),**kw);users.update(str(u['user_id']) for u in v['data']);cursor=v.get('pagination',{}).get('cursor','')
                                if not cursor:break
                                if cursor in seen:raise ValueError('Repeated cursor')
                                seen.add(cursor)
                            else:raise ValueError('Roster too large')
                        except Problem as e:
                            users.clear();status='Live · reconnect Twitch for chatters permission' if e.status in (401,403) or 'HTTP 401' in str(e) or 'HTTP 403' in str(e) else 'Live · Twitch roster unavailable'
                        except Exception:users.clear();status='Live · Twitch roster unavailable'
            except Exception:online=False;status='Provider unavailable · no time credited'
            t=now()
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE')
                if not c.execute('SELECT 1 FROM studio_connections WHERE community_id=? AND provider=? AND external_id=? AND updated=?',(tid,p,ext,r['updated'])).fetchone():continue
                setting=self._eng_setting(c,tid,'watchtime')
                if not setting['enabled'] or setting['config']!=r['config'] or c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():continue
                c.execute('INSERT INTO engagement_live VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET external_id=excluded.external_id,connection_updated=excluded.connection_updated,checked=excluded.checked,online=excluded.online,status=excluded.status',(tid,p,ext,r['updated'],t,int(online),status))
                if not online or (p=='twitch' and status!='Live · chat presence') or (p=='kick' and not json.loads(r['config']).get('kick_extension')):c.execute('DELETE FROM engagement_presence WHERE community_id=? AND provider=?',(tid,p));continue
                if p=='twitch':
                    linked={x['account_id']:x['external_id'] for x in c.execute("SELECT i.account_id,i.external_id FROM xp_identity i JOIN memberships m ON m.account_id=i.account_id WHERE m.community_id=? AND i.provider='twitch'",(tid,))}
                    for account,external in linked.items():
                        if str(external) in users:self._presence_sample(c,tid,account,p,t)
                        else:c.execute('DELETE FROM engagement_presence WHERE community_id=? AND account_id=? AND provider=?',(tid,account,p))
    def start_engagement_worker(self):
        def worker():
            while True:
                try:
                    with self.db() as c:
                        c.execute('BEGIN IMMEDIATE');t=now()
                        for r in c.execute("SELECT DISTINCT community_id FROM engagement_battle WHERE phase='open' AND ends<=?",(t,)).fetchall():self._battle_tick(c,r[0],t)
                        c.execute('DELETE FROM engagement_alert WHERE created<?',(t-7*86400,));c.execute('DELETE FROM engagement_kick_browser WHERE expires<=?',(t,))
                except Exception as e:print('Engagement settlement:',type(e).__name__,flush=True)
                time.sleep(3)
        def poll():
            while True:
                try:self.refresh_presence()
                except Exception as e:print('Presence polling:',type(e).__name__,flush=True)
                time.sleep(30)
        threading.Thread(target=worker,daemon=True,name='engagement-settlement').start();threading.Thread(target=poll,daemon=True,name='engagement-presence').start()
    def _alertbox(self,c,tid,create=False):
        if create:c.execute('INSERT OR IGNORE INTO engagement_alertbox(community_id,token,secret,types) VALUES(?,?,?,?)',(tid,secrets.token_urlsafe(32),secrets.token_urlsafe(32),json.dumps(list(ALERT_TYPES))))
        return c.execute('SELECT * FROM engagement_alertbox WHERE community_id=?',(tid,)).fetchone()
    def _alert(self,c,tid,kind,provider,name,detail,key,t,force=False):
        b=self._alertbox(c,tid)
        if not b or not b['enabled'] or (not force and kind not in json.loads(b['types'])):return
        if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():return
        if c.execute('SELECT 1 FROM engagement_alert WHERE community_id=? AND event_key=?',(tid,key)).fetchone():return
        plays=max(t,c.execute('SELECT COALESCE(MAX(plays+duration),0) FROM engagement_alert WHERE community_id=?',(tid,)).fetchone()[0]);duration=b['duration']
        # Avoid hours of delayed alerts in a busy stream. History retains dropped entries.
        if plays>t+120:plays=0
        c.execute('INSERT INTO engagement_alert(community_id,event_key,kind,provider,name,detail,created,plays,duration) VALUES(?,?,?,?,?,?,?,?,?)',(tid,key,kind,provider,str(name)[:80],str(detail)[:120],t,plays,duration))
    @staticmethod
    def _media_slot(kind,slot):
        if kind not in ALERT_TYPES or slot not in ('visual','audio'):raise Problem(400,'Unknown alert media slot')
    @staticmethod
    def _media_mime(slot,raw):
        # Only inert, browser-supported media; never accept SVG, HTML or caller-provided MIME.
        if slot=='visual':
            if raw.startswith(b'\x89PNG\r\n\x1a\n'):return 'image/png'
            if raw.startswith(b'\xff\xd8\xff'):return 'image/jpeg'
            if raw.startswith((b'GIF87a',b'GIF89a')):return 'image/gif'
            if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':return 'image/webp'
            if raw[4:8]==b'ftyp' and len(raw)>=16 and raw[8:12] not in (b'avif',b'heic',b'heix',b'mif1'):return 'video/mp4'
            if raw.startswith(b'\x1a\x45\xdf\xa3'):return 'video/webm'
        else:
            if raw[:4]==b'RIFF' and raw[8:12]==b'WAVE':return 'audio/wav'
            if raw.startswith(b'OggS'):return 'audio/ogg'
            if raw.startswith(b'ID3') or (len(raw)>3 and raw[0]==255 and raw[1]&224==224 and raw[1]&6):return 'audio/mpeg'
        raise Problem(400,'Unsupported media format')
    def alert_media_upload(self,aid,tid,kind,slot,raw):
        self._media_slot(kind,slot)
        if not isinstance(raw,bytes) or not 12<=len(raw)<=(15*1024*1024 if slot=='visual' else 5*1024*1024):raise Problem(400,'Invalid media size (15 MB visual / 5 MB audio)')
        mime=self._media_mime(slot,raw);revision=secrets.token_urlsafe(12)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);self._alertbox(c,tid,True)
            if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Community restricted')
            c.execute('INSERT INTO engagement_alert_media VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,kind,slot) DO UPDATE SET mime=excluded.mime,revision=excluded.revision,payload=excluded.payload',(tid,kind,slot,mime,revision,raw));self.audit(c,tid,aid,'alertbox.media.upload')
        return {'ok':True,'mime':mime,'revision':revision,'size':len(raw)}
    def alert_media_read(self,kind,slot,revision,aid=None,tid=None,token=None):
        self._media_slot(kind,slot)
        with self.db() as c:
            if token is not None:
                box=c.execute('SELECT community_id FROM engagement_alertbox WHERE token=? AND enabled=1',(token,)).fetchone()
                if not box:raise Problem(404,'Media not found')
                tid=box['community_id']
                if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(404,'Media not found')
            else:self.require(c,aid,tid,True)
            r=c.execute('SELECT mime,payload FROM engagement_alert_media WHERE community_id=? AND kind=? AND slot=? AND revision=?',(tid,kind,slot,revision)).fetchone()
            if not r:raise Problem(404,'Media not found')
            return r['mime'],r['payload']
    def _alert_media_index(self,c,tid):
        result={}
        for r in c.execute('SELECT kind,slot,mime,revision,length(payload) size FROM engagement_alert_media WHERE community_id=?',(tid,)):
            result.setdefault(r['kind'],{})[r['slot']]={k:r[k] for k in ('mime','revision','size')}
        return result
    def alertbox(self,aid,tid,data=None):
        t=now()
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);b=self._alertbox(c,tid,True)
            if data is not None:
                action=data.get('action')
                if action=='settings':
                    enabled=data.get('enabled');types=data.get('types');duration=data.get('duration');sound=data.get('sound')
                    if type(enabled) is not bool or not isinstance(types,list) or any(not isinstance(x,str) or x not in ALERT_TYPES for x in types) or type(duration) is not int or not 3<=duration<=15 or type(sound) is not bool:raise Problem(400,'Invalid AlertBox settings')
                    c.execute('UPDATE engagement_alertbox SET enabled=?,types=?,duration=?,sound=? WHERE community_id=?',(int(enabled),json.dumps(sorted(set(types))),duration,int(sound),tid))
                    if not enabled:c.execute('UPDATE engagement_alert SET plays=0 WHERE community_id=? AND plays+duration>?',(tid,t))
                elif action=='test':
                    if not b['enabled']:raise Problem(409,'Enable AlertBox first')
                    kind=data.get('kind','member')
                    if not isinstance(kind,str) or kind not in ALERT_TYPES:raise Problem(400,'Unknown alert type')
                    self._alert(c,tid,kind,'talk2me','Test member' if kind=='member' else 'Test viewer','Test alert · no XP', 'test:'+secrets.token_urlsafe(12),t,True)
                elif action=='remove_media':
                    kind=data.get('kind');slot=data.get('slot')
                    if not isinstance(kind,str) or not isinstance(slot,str):raise Problem(400,'Invalid media slot')
                    self._media_slot(kind,slot);c.execute('DELETE FROM engagement_alert_media WHERE community_id=? AND kind=? AND slot=?',(tid,kind,slot))
                elif action=='replay':
                    event=data.get('id');old=c.execute('SELECT * FROM engagement_alert WHERE community_id=? AND id=?',(tid,event)).fetchone()
                    if not b['enabled'] or not old:raise Problem(404,'Alert not available')
                    self._alert(c,tid,old['kind'],old['provider'],old['name'],old['detail'],'replay:'+old['event_key'].removeprefix('replay:').split(':',2)[0]+':'+old['event_key'].removeprefix('replay:').split(':',2)[1]+':'+secrets.token_urlsafe(12) if old['event_key'].startswith(('member:','replay:member:')) else 'replay:'+secrets.token_urlsafe(12),t,True)
                elif action=='clear':c.execute('UPDATE engagement_alert SET plays=0 WHERE community_id=? AND plays+duration>?',(tid,t))
                elif action=='rotate':c.execute('UPDATE engagement_alertbox SET token=? WHERE community_id=?',(secrets.token_urlsafe(32),tid))
                else:raise Problem(400,'Unknown AlertBox action')
                self.audit(c,tid,aid,'alertbox.'+action)
            b=self._alertbox(c,tid);subs=[dict(x) for x in c.execute('''SELECT a.provider,a.event_type,a.status FROM engagement_alert_sub a JOIN studio_connections s ON s.community_id=a.community_id AND s.provider=a.provider AND s.external_id=a.external_id AND s.updated=a.connection_updated WHERE a.community_id=? ORDER BY a.provider,a.event_type''',(tid,))]
            return dict(media=self._alert_media_index(c,tid),enabled=bool(b['enabled']),token=b['token'],types=json.loads(b['types']),duration=b['duration'],sound=bool(b['sound']),history=[dict(x) for x in c.execute('SELECT id,kind,provider,name,detail,created FROM engagement_alert WHERE community_id=? ORDER BY id DESC LIMIT 30',(tid,))],subscriptions=subs,connected=[x[0] for x in c.execute("SELECT provider FROM studio_connections WHERE community_id=? AND provider IN ('kick','twitch')",(tid,))],server_time=t)
    def alert_connect(self,aid,tid,p,origin):
        if p not in ('kick','twitch'):raise Problem(400,'Unknown provider')
        if not self.engagement_lock.acquire(False):raise Problem(409,'Another alert activation is running; retry shortly')
        try:
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);box=self._alertbox(c,tid,True);r=c.execute('SELECT * FROM studio_connections WHERE community_id=? AND provider=?',(tid,p)).fetchone()
                if not r:raise Problem(409,'Connect '+p+' first')
                ext=r['external_id'];updated=r['updated'];secret=box['secret'];types=json.loads(box['types'])
                if not str(ext).isdigit():raise Problem(400,'Invalid channel identity')
            token=self._discovery_token(p);kw={'bearer':token};kw.update({'client_id':self.config['TWITCH_CLIENT_ID']} if p=='twitch' else {});url='https://api.kick.com/public/v1/events/subscriptions' if p=='kick' else 'https://api.twitch.tv/helix/eventsub/subscriptions';cb=origin+'/hooks/twitch-alert/'+tid
            existing=[];cursor='';seen=set()
            for _ in range(50):
                query={'broadcaster_user_id':ext} if p=='kick' else {'user_id':ext}
                if cursor:query['after']=cursor
                v=self.json_api(url+'?'+urlencode(query),**kw);existing.extend(v.get('data',[]));cursor=v.get('pagination',{}).get('cursor','') if p=='twitch' else ''
                if not cursor:break
                if cursor in seen:raise Problem(502,'Provider repeated subscription cursor')
                seen.add(cursor)
            else:raise Problem(502,'Subscription list too large')
            for event,kind in (KICK_EVENTS.items() if p=='kick' else ((x,y[1]) for x,y in TWITCH_EVENTS.items())):
                if kind not in types:continue
                sub='';status='Activation failed; check authorization';cond={'to_broadcaster_user_id':ext} if event=='channel.raid' else {'broadcaster_user_id':ext,'moderator_user_id':ext} if event=='channel.follow' else {'broadcaster_user_id':ext}
                try:
                    if p=='kick':
                        match=next((x for x in existing if str(x.get('broadcaster_user_id'))==ext and x.get('event')==event and str(x.get('version'))=='1'),None)
                        if match:sub=str(match.get('id') or match.get('subscription_id') or '')
                        else:
                            v=self.json_api(url,{'broadcaster_user_id':int(ext),'events':[{'name':event,'version':1}],'method':'webhook'},**kw);match=next((x for x in v.get('data',[]) if x.get('name')==event and not x.get('error')),{});sub=str(match.get('subscription_id') or '')
                    else:
                        match=next((x for x in existing if x.get('type')==event and x.get('condition')==cond and x.get('transport',{}).get('callback')==cb and x.get('status') in ('enabled','webhook_callback_verification_pending')),None)
                        if match:sub=str(match['id'])
                        else:
                            v=self.json_api(url,{'type':event,'version':TWITCH_EVENTS[event][0],'condition':cond,'transport':{'method':'webhook','callback':cb,'secret':secret}},**kw);items=v.get('data',[]);sub=str(items[0].get('id','')) if items else ''
                    if sub:status='Subscribed · waiting for events'
                except Problem as e:status=str(e)[:200]
                with self.db() as c:
                    c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
                    if not c.execute('SELECT 1 FROM studio_connections WHERE community_id=? AND provider=? AND external_id=? AND updated=?',(tid,p,ext,updated)).fetchone():raise Problem(409,'Connection changed; retry')
                    c.execute('INSERT INTO engagement_alert_sub VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,provider,event_type) DO UPDATE SET external_id=excluded.external_id,connection_updated=excluded.connection_updated,subscription=excluded.subscription,status=excluded.status',(tid,p,event,ext,updated,sub,status))
            return self.alertbox(aid,tid)
        finally:self.engagement_lock.release()
    def _provider_alert(self,c,p,ext,event,sub,mid,name,detail,t):
        if not mid or not sub or len(mid)>200:return
        r=c.execute('''SELECT a.* FROM engagement_alert_sub a JOIN studio_connections s ON s.community_id=a.community_id AND s.provider=a.provider AND s.external_id=a.external_id AND s.updated=a.connection_updated WHERE a.provider=? AND a.external_id=? AND a.event_type=? AND a.subscription=? AND a.status NOT LIKE 'Revoked%' ''',(p,str(ext),event,sub)).fetchone()
        if not r:return
        c.execute("UPDATE engagement_alert_sub SET status='Receiving events' WHERE community_id=? AND provider=? AND event_type=?",(r['community_id'],p,event));kind=KICK_EVENTS[event] if p=='kick' else TWITCH_EVENTS[event][1];self._alert(c,r['community_id'],kind,p,name,detail,p+':'+mid,t)
    def kick_alert_verified(self,headers,body):
        event=headers.get('Kick-Event-Type');
        if event not in KICK_EVENTS or headers.get('Kick-Event-Version')!='1':return
        ext=(body.get('broadcaster') or {}).get('user_id');obj=body.get({'follow':'follower','sub':'subscriber','gift':'gifter'}[KICK_EVENTS[event]]) or {};name='Anonymous' if obj.get('is_anonymous') else obj.get('username') or 'Viewer';giftees=body.get('giftees');detail=f'{len(giftees)} gifted subscriptions' if isinstance(giftees,list) and event=='channel.subscription.gifts' else ''
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self._provider_alert(c,'kick',ext,event,headers.get('Kick-Event-Subscription-Id',''),headers.get('Kick-Event-Message-Id',''),name,detail,now())
    def twitch_alert_hook(self,tid,headers,raw,body):
        mid=headers.get('Twitch-Eventsub-Message-Id','');ts=headers.get('Twitch-Eventsub-Message-Timestamp','');kind=headers.get('Twitch-Eventsub-Message-Type','');sig=headers.get('Twitch-Eventsub-Message-Signature','');sub=body.get('subscription') or {};event=sub.get('type');cond=sub.get('condition') or {};e=body.get('event') or {}
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');b=self._alertbox(c,tid);r=c.execute("SELECT external_id,updated FROM studio_connections WHERE community_id=? AND provider='twitch'",(tid,)).fetchone()
            if not b or not r or event not in TWITCH_EVENTS or not mid or not fresh(timestamp(ts)):raise Problem(403,'Invalid alert webhook')
            expected='sha256='+hmac.new(b['secret'].encode(),mid.encode()+ts.encode()+raw,hashlib.sha256).hexdigest()
            ext=r['external_id'];expected_cond={'to_broadcaster_user_id':ext} if event=='channel.raid' else {'broadcaster_user_id':ext,'moderator_user_id':ext} if event=='channel.follow' else {'broadcaster_user_id':ext}
            if not hmac.compare_digest(sig,expected) or cond!=expected_cond or str(sub.get('version'))!=TWITCH_EVENTS[event][0]:raise Problem(403,'Invalid alert signature or channel')
            if kind=='webhook_callback_verification':
                challenge=body.get('challenge');return challenge if isinstance(challenge,str) and len(challenge)<=1024 else ''
            if kind=='revocation':c.execute("UPDATE engagement_alert_sub SET status='Revoked · reconnect' WHERE community_id=? AND provider='twitch' AND event_type=? AND subscription=?",(tid,event,sub.get('id')))
            elif kind=='notification':
                # Gift subscriptions have a separate gift event; avoid duplicate alerts for each recipient.
                if event=='channel.subscribe' and e.get('is_gift'):return None
                name='Anonymous' if e.get('is_anonymous') else e.get('from_broadcaster_user_name' if event=='channel.raid' else 'user_name') or 'Viewer';detail=(str(e.get('viewers',0))+' viewers') if event=='channel.raid' else (str(e.get('total',0))+' gifted subscriptions') if event=='channel.subscription.gift' else ''
                self._provider_alert(c,'twitch',ext,event,sub.get('id'),mid,name,detail,now())
        return None
    def engagement_overlay(self,token):
        t=now()
        if not isinstance(token,str) or not 20<=len(token)<=100:raise Problem(404,'Overlay not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');box=c.execute('SELECT * FROM engagement_alertbox WHERE token=?',(token,)).fetchone()
            if box:
                tid=box['community_id'];held=c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone();row=c.execute('SELECT id,kind,provider,name,detail,plays,duration FROM engagement_alert WHERE community_id=? AND plays>0 AND plays<=? AND plays+duration>? ORDER BY id LIMIT 1',(tid,t,t)).fetchone() if box['enabled'] and not held else None
                media={}
                if row:
                    for asset in c.execute('SELECT slot,mime,revision FROM engagement_alert_media WHERE community_id=? AND kind=?',(tid,row['kind'])):
                        media[asset['slot']]={'mime':asset['mime'],'url':'/public/alert-media/'+token+'/'+row['kind']+'/'+asset['slot']+'/'+asset['revision']}
                return {'kind':'alertbox','alert':dict(row) if row else None,'media':media,'sound':bool(box['sound']),'server_time':t}
            r=c.execute('SELECT * FROM engagement_settings WHERE token=?',(token,)).fetchone()
            if not r:raise Problem(404,'Overlay not found')
            tid=r['community_id'];held=c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone();enabled=bool(r['enabled']) and not held
            if r['kind']=='platform_battle':
                self._battle_tick(c,tid,t);v=self._battle_view(c,tid,None,t);b=v['battle'];return {'kind':'platform_battle','battle':b if enabled and b and (b['phase'] in ('joining','running') or b['phase']=='finished' and t-b['ends']<=30) else None,'server_time':t}
            top=[dict(x) for x in c.execute('''SELECT a.name,SUM(d.seconds) seconds FROM engagement_watch_daily d JOIN accounts a ON a.id=d.account_id JOIN memberships m ON m.community_id=d.community_id AND m.account_id=d.account_id WHERE d.community_id=? AND substr(d.day,1,7)=? AND EXISTS(SELECT 1 FROM engagement_watch_consent z WHERE z.community_id=d.community_id AND z.account_id=d.account_id) AND NOT EXISTS(SELECT 1 FROM admin_account_blocks WHERE account_id=a.id) GROUP BY a.id ORDER BY seconds DESC,a.id LIMIT 10''',(tid,utc_day(t)[:7]))] if enabled else []
            return {'kind':'watchtime','enabled':enabled,'top':top,'server_time':t}

    def trust_export(self,aid,password):
        out=super().trust_export(aid,password)
        with self.db() as c:
            for k,q in {'platform_battles':'SELECT b.community_id,e.battle_id,e.team,e.score,e.paid FROM engagement_entry e JOIN engagement_battle b ON b.id=e.battle_id WHERE e.account_id=?','presence_history':'SELECT community_id,provider,day,seconds,xp FROM engagement_watch_daily WHERE account_id=?','presence_opt_in':'SELECT community_id,accepted FROM engagement_watch_consent WHERE account_id=?'}.items():out[k]=[dict(r) for r in c.execute(q,(aid,))]
        return out

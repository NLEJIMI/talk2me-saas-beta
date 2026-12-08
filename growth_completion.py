"""V2.10: opt-in discovery, public contest permalinks, live cache and referral analytics."""
import re, threading, time
from urllib.parse import urlencode, urlsplit
from platform_db import Problem, now
from activity import utc_day
from live_tools import LivePlatform

CATEGORIES=('gaming','esports','just-chatting','creative','music','sports','technology','education','other')
SCHEMA='''
CREATE TABLE IF NOT EXISTS discovery_category(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, category TEXT NOT NULL DEFAULT 'other');
CREATE TABLE IF NOT EXISTS discovery_stream(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, external_id TEXT NOT NULL, checked INTEGER NOT NULL, online INTEGER NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY(community_id,provider));
CREATE TABLE IF NOT EXISTS discovery_stream_meta(community_id TEXT NOT NULL, provider TEXT NOT NULL, checked INTEGER NOT NULL, thumbnail TEXT NOT NULL DEFAULT '', creator TEXT NOT NULL DEFAULT '', viewer_count INTEGER, PRIMARY KEY(community_id,provider), FOREIGN KEY(community_id,provider) REFERENCES discovery_stream(community_id,provider) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS growth_referral_reward ON growth_referrals(community_id,inviter_id,rewarded);
CREATE INDEX IF NOT EXISTS xp_daily_referral ON xp_daily(community_id,account_id,provider,day);
'''
# Require a currently linked identity on the same platform as the qualifying activity.
QUALIFIED="""r.joined<=? AND EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=r.community_id AND m.account_id=r.invited_id) AND EXISTS(SELECT 1 FROM xp_daily d JOIN xp_identity i ON i.account_id=d.account_id AND i.provider=d.provider WHERE d.community_id=r.community_id AND d.account_id=r.invited_id AND d.provider IN ('kick','discord','telegram','twitch') AND d.day>=date(r.joined,'unixepoch') AND d.last_at>=r.joined GROUP BY d.provider HAVING SUM(d.messages)>=10 AND COUNT(DISTINCT CASE WHEN d.messages>0 THEN d.day END)>=2)"""

class GrowthCompletionPlatform(LivePlatform):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with self.db() as c:c.executescript(SCHEMA)
        self.discovery_tokens={}
        self.discovery_lock=threading.Lock()
    def growth_settings(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:c.execute('BEGIN IMMEDIATE')
            self.require(c,aid,tid,True)
            if data is not None:
                if any(type(data.get(k)) is not bool for k in ('public','referrals')):raise Problem(400,'Invalid settings')
                if 'category' in data and data['category'] not in CATEGORIES:raise Problem(400,'Invalid category')
                if data['public'] and c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Public visibility restricted by platform administrator')
                c.execute('INSERT INTO growth_settings VALUES(?,?,?) ON CONFLICT(community_id) DO UPDATE SET public=excluded.public,referrals=excluded.referrals',(tid,int(data['public']),int(data['referrals'])))
                if not data['public']:c.execute('DELETE FROM discovery_stream WHERE community_id=?',(tid,))
                if 'category' in data:c.execute('INSERT INTO discovery_category VALUES(?,?) ON CONFLICT(community_id) DO UPDATE SET category=excluded.category',(tid,data['category']))
                self.audit(c,tid,aid,'growth.settings')
            r=c.execute('SELECT public,referrals FROM growth_settings WHERE community_id=?',(tid,)).fetchone()
            cat=c.execute('SELECT category FROM discovery_category WHERE community_id=?',(tid,)).fetchone()
            return dict(public=bool(r and r['public']),referrals=bool(r and r['referrals']),category=cat[0] if cat else 'other')
    def hub(self,aid):
        rows=super().hub(aid)
        # Private communities are never added to public discovery. Only reuse fresh, already verified Watchtime status for their members.
        t=now()
        with self.db() as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='engagement_live'").fetchone():
                live={r[0] for r in c.execute("""SELECT DISTINCT l.community_id FROM engagement_live l
                    JOIN memberships m ON m.community_id=l.community_id AND m.account_id=?
                    JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.external_id=l.external_id AND s.updated=l.connection_updated
                    JOIN engagement_settings e ON e.community_id=l.community_id AND e.kind='watchtime' AND e.enabled=1
                    WHERE l.online=1 AND l.checked BETWEEN ? AND ? AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=l.community_id)""",(aid,t-150,t+60))}
                for r in rows:r['is_live']=r['id'] in live
        return rows

    def discover(self,aid):
        t=now()
        with self.db() as c:
            rows=c.execute('''SELECT t.id,t.name,t.slug,s.description,s.color,COALESCE(cat.category,'other') category,
              EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=t.id AND m.account_id=?) joined,
              (SELECT count(*) FROM memberships m WHERE m.community_id=t.id) members,
              EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='logo') has_logo, EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='banner') has_banner,
              (SELECT count(DISTINCT d.account_id) FROM xp_daily d WHERE d.community_id=t.id AND d.day>=date(?,'unixepoch','-6 days') AND d.messages>0) active_members
              FROM growth_settings g JOIN communities t ON t.id=g.community_id JOIN community_settings s ON s.community_id=t.id LEFT JOIN discovery_category cat ON cat.community_id=t.id WHERE g.public=1 ORDER BY t.name LIMIT 1000''',(aid,t)).fetchall()
            live={}
            for r in c.execute('''SELECT l.community_id,l.provider,l.title,l.url,l.checked,meta.thumbnail,meta.creator,meta.viewer_count FROM discovery_stream l LEFT JOIN discovery_stream_meta meta ON meta.community_id=l.community_id AND meta.provider=l.provider AND meta.checked=l.checked JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.external_id=l.external_id JOIN growth_settings g ON g.community_id=l.community_id AND g.public=1 WHERE l.online=1 AND l.checked>=? AND l.checked>=s.updated''',(t-180,)):
                live.setdefault(r['community_id'],[]).append(dict(provider=r['provider'],title=r['title'],url=r['url'],checked=r['checked'],thumbnail=r['thumbnail'] or '',creator=r['creator'] or '',viewer_count=r['viewer_count']))
            categories={r[0] for r in c.execute('SELECT DISTINCT d.category FROM discovery_category d JOIN memberships m ON m.community_id=d.community_id WHERE m.account_id=?',(aid,))}
            out=[]
            for r in rows:
                x=dict(r);x['live']=live.get(x['id'],[]);x['recommended']=not x['joined'] and (x['category'] in categories or x['active_members']>0 or bool(x['live']));x['recommendation_score']=int(x['category'] in categories)*1000+min(x['active_members'],100)+int(bool(x['live']))*20;out.append(x)
            return out
    def public_contest_link(self,cid):
        if not isinstance(cid,str) or not re.fullmatch(r'[0-9a-f]{32}',cid):raise Problem(404,'Competition unavailable')
        with self.db() as c:
            r=c.execute('''SELECT d.id,d.title,d.description,d.prize,d.start_day,d.end_day,t.id community_id,t.name community,COALESCE(g.public,0) joinable FROM contest_defs d JOIN communities t ON t.id=d.community_id LEFT JOIN growth_settings g ON g.community_id=t.id WHERE d.id=? AND d.visibility='public' AND d.archived=0 AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=d.community_id)''',(cid,)).fetchone()
            if not r:raise Problem(404,'Competition unavailable')
            v=dict(r);v['prizes']=self.contest_prizes(c,cid);v.update(self.contest_artwork_view(c,cid));v['joinable']=bool(v['joinable']);v['active']=v['start_day']<=utc_day(now())<=v['end_day'];return v
    def claim_referrals(self,aid,tid):
        t=now()
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            setting=c.execute('SELECT referrals FROM growth_settings WHERE community_id=?',(tid,)).fetchone()
            if not setting or not setting[0]:raise Problem(403,'Referral rewards disabled')
            if not c.execute('SELECT 1 FROM xp_identity WHERE account_id=?',(aid,)).fetchone():raise Problem(400,'Link a social account first')
            count=c.execute("SELECT count(*) FROM growth_referrals WHERE community_id=? AND inviter_id=? AND date(rewarded,'unixepoch')=?",(tid,aid,utc_day(t))).fetchone()[0]
            rows=c.execute('SELECT r.invited_id FROM growth_referrals r WHERE r.community_id=? AND r.inviter_id=? AND r.rewarded=0 AND '+QUALIFIED+' ORDER BY r.joined,r.invited_id LIMIT ?',(tid,aid,t-86400,max(0,5-count))).fetchall()
            for r in rows:c.execute('UPDATE growth_referrals SET rewarded=? WHERE community_id=? AND invited_id=? AND rewarded=0',(t,tid,r['invited_id']))
            xp=len(rows)*100
            if xp:self.add_xp(c,tid,aid,'referrals',xp,t)
            return {'xp':xp,'count':len(rows)}
    def referral_analytics(self,aid,tid):
        t=now()
        with self.db() as c:
            self.require(c,aid,tid,True)
            summary=dict(c.execute('''SELECT count(*) invited,COALESCE(SUM(rewarded>0),0) rewarded,COALESCE(SUM(rewarded=0),0) pending,COUNT(DISTINCT inviter_id) inviters FROM growth_referrals WHERE community_id=?''',(tid,)).fetchone())
            summary['qualified']=c.execute('SELECT count(*) FROM growth_referrals r WHERE r.community_id=? AND r.rewarded=0 AND '+QUALIFIED,(tid,t-86400)).fetchone()[0]
            summary['xp']=summary['rewarded']*100
            top=[dict(r) for r in c.execute('''SELECT a.name,COUNT(*) invited,COALESCE(SUM(r.rewarded>0),0) rewarded FROM growth_referrals r JOIN accounts a ON a.id=r.inviter_id WHERE r.community_id=? GROUP BY r.inviter_id ORDER BY rewarded DESC,invited DESC,a.name LIMIT 25''',(tid,))]
            daily={}
            for r in c.execute("SELECT date(joined,'unixepoch') day,count(*) n FROM growth_referrals WHERE community_id=? AND joined>=? GROUP BY day",(tid,t-29*86400)):daily.setdefault(r['day'],{'day':r['day'],'invited':0,'rewarded':0})['invited']=r['n']
            for r in c.execute("SELECT date(rewarded,'unixepoch') day,count(*) n FROM growth_referrals WHERE community_id=? AND rewarded>=? GROUP BY day",(tid,t-29*86400)):daily.setdefault(r['day'],{'day':r['day'],'invited':0,'rewarded':0})['rewarded']=r['n']
            return {'summary':summary,'top':top,'daily':sorted(daily.values(),key=lambda x:x['day'])}
    def _discovery_token(self,p):
        t=now();old=self.discovery_tokens.get(p)
        if old and old[1]>t:return old[0]
        prefix=p.upper();cid=self.config.get(prefix+'_CLIENT_ID');secret=self.config.get(prefix+'_CLIENT_SECRET')
        if not cid or not secret:raise Problem(503,'Provider not configured')
        url='https://id.kick.com/oauth/token' if p=='kick' else 'https://id.twitch.tv/oauth2/token'
        response=self.request(url,form={'client_id':cid,'client_secret':secret,'grant_type':'client_credentials'})
        token=response['access_token'];self.discovery_tokens[p]=(token,t+max(0,int(response.get('expires_in',3600))-60));return token
    def refresh_discovery_streams(self):
        # Single background writer; never make provider requests in a user-facing handler.
        if not self.discovery_lock.acquire(False):return
        try:
            with self.db() as c:
                connections=[dict(r) for r in c.execute("SELECT s.community_id,s.provider,s.external_id,s.updated FROM studio_connections s JOIN growth_settings g ON g.community_id=s.community_id AND g.public=1 WHERE s.provider IN ('kick','twitch') ORDER BY s.community_id")]
            for p,size in [('kick',50),('twitch',100)]:
                rows=[r for r in connections if r['provider']==p and str(r['external_id']).isdigit()]
                if not rows:continue
                try:token=self._discovery_token(p)
                except Exception:continue
                for i in range(0,len(rows),size):
                    batch=rows[i:i+size];ids=[str(r['external_id']) for r in batch]
                    url=('https://api.kick.com/public/v1/channels?'+urlencode([('broadcaster_user_id',x) for x in ids])) if p=='kick' else ('https://api.twitch.tv/helix/streams?'+urlencode([('user_id',x) for x in ids]+[('first',100)]))
                    try:
                        kw={'bearer':token}
                        if p=='twitch':kw['client_id']=self.config['TWITCH_CLIENT_ID']
                        response=self.json_api(url,**kw);items=response['data']
                        if not isinstance(items,list):raise ValueError('Invalid stream response')
                        found={str(x.get('broadcaster_user_id' if p=='kick' else 'user_id')):x for x in items if isinstance(x,dict)}
                    except Exception:
                        self.discovery_tokens.pop(p,None);continue
                    t=now()
                    with self.db() as c:
                        c.execute('BEGIN IMMEDIATE')
                        for r in batch:
                            # Do not publish a stale result after disconnect/reconnect or privacy change.
                            if not c.execute('SELECT 1 FROM studio_connections s JOIN growth_settings g ON g.community_id=s.community_id AND g.public=1 WHERE s.community_id=? AND s.provider=? AND s.external_id=? AND s.updated=?',(r['community_id'],p,r['external_id'],r['updated'])).fetchone():continue
                            x=found.get(str(r['external_id']),{});stream=x.get('stream') or {};online=(stream.get('is_live') is True if p=='kick' else x.get('type')=='live');slug=x.get('slug' if p=='kick' else 'user_login','');title=x.get('stream_title' if p=='kick' else 'title','')
                            if not isinstance(slug,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',slug):online=False;slug=''
                            link=('https://kick.com/' if p=='kick' else 'https://www.twitch.tv/')+slug if online else ''
                            c.execute('INSERT INTO discovery_stream VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET external_id=excluded.external_id,checked=excluded.checked,online=excluded.online,title=excluded.title,url=excluded.url',(r['community_id'],p,r['external_id'],t,int(online),str(title)[:200] if online else '',link))
                            info=stream if p=='kick' else x
                            thumb=info.get('thumbnail' if p=='kick' else 'thumbnail_url') or ''
                            if not isinstance(thumb,str):thumb=''
                            thumb=thumb.replace('{width}','640').replace('{height}','360')
                            try:
                                u=urlsplit(thumb)
                                if u.scheme!='https' or u.hostname not in ('images.kick.com','static-cdn.jtvnw.net') or u.username or u.password or len(thumb)>2048:thumb=''
                            except ValueError:thumb=''
                            viewers=info.get('viewer_count')
                            if type(viewers) is not int or viewers<0 or viewers>1000000000:viewers=None
                            # Kick's viewer visibility is not guaranteed by the existing cache API.
                            if p=='kick':viewers=None
                            creator=x.get('user_name') or slug
                            c.execute('INSERT INTO discovery_stream_meta VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET checked=excluded.checked,thumbnail=excluded.thumbnail,creator=excluded.creator,viewer_count=excluded.viewer_count',(r['community_id'],p,t,thumb if online else '',str(creator)[:100] if online else '',viewers if online else None))
        finally:self.discovery_lock.release()
    def start_discovery_worker(self):
        def work():
            while True:
                try:self.refresh_discovery_streams()
                except Exception as e:print('Discovery refresh failed:',type(e).__name__,flush=True)
                time.sleep(60)
        threading.Thread(target=work,daemon=True,name='discovery-worker').start()

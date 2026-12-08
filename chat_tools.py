"""Tenant-scoped live chat overlay and OAuth-backed command bot. No provider credentials exposed to OBS."""
import base64, hashlib, json, re, secrets, threading, time
from urllib.parse import urlencode
from platform_db import Problem, now, digest, clean
from studio import PROVIDERS
from activity import fresh
from engagement import EngagementPlatform

PLATFORMS=('kick','twitch')
FONTS=('Arial','Verdana','Tahoma','Trebuchet MS','Georgia','Impact','Courier New','Nunito','system-ui')
DEFAULT=dict(font='Nunito',size=26,weight=700,text_color='#FFFFFF',name_color='#018DFF',background='#101B28',opacity=75,radius=12,padding=10,gap=8,max_messages=8,lifetime=45,show_platform=True,show_time=False,hide_commands=False,animation='slide',direction='bottom',kick=True,twitch=True)
SCHEMA='''
CREATE TABLE IF NOT EXISTS chat_overlay_settings(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, token TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chat_feed(id INTEGER PRIMARY KEY AUTOINCREMENT, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, event TEXT NOT NULL, name TEXT NOT NULL, message TEXT NOT NULL, created INTEGER NOT NULL, color TEXT NOT NULL, UNIQUE(community_id,provider,event));
CREATE INDEX IF NOT EXISTS chat_feed_tenant ON chat_feed(community_id,id DESC);
CREATE TABLE IF NOT EXISTS chatbot_settings(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, enabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS chatbot_identity(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, channel TEXT NOT NULL, uid TEXT NOT NULL, label TEXT NOT NULL, mode TEXT NOT NULL, secret BLOB NOT NULL, revision TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(community_id,provider));
CREATE TABLE IF NOT EXISTS chatbot_oauth(state_hash TEXT PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, session_hash TEXT NOT NULL, provider TEXT NOT NULL, verifier TEXT NOT NULL, mode TEXT NOT NULL, channel TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chatbot_commands(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, trigger TEXT NOT NULL, response TEXT NOT NULL, enabled INTEGER NOT NULL, permission TEXT NOT NULL, cooldown INTEGER NOT NULL, kick INTEGER NOT NULL, twitch INTEGER NOT NULL, PRIMARY KEY(community_id,trigger));
CREATE TABLE IF NOT EXISTS chatbot_seen(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL,event TEXT NOT NULL,created INTEGER NOT NULL,PRIMARY KEY(community_id,provider,event));
CREATE TABLE IF NOT EXISTS chatbot_cooldown(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, trigger TEXT NOT NULL, last INTEGER NOT NULL,PRIMARY KEY(community_id,provider,trigger));
CREATE TABLE IF NOT EXISTS chatbot_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,provider TEXT NOT NULL,channel TEXT NOT NULL,revision TEXT NOT NULL,message TEXT NOT NULL,created INTEGER NOT NULL,status TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS chatbot_timers(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,id TEXT NOT NULL,name TEXT NOT NULL,message TEXT NOT NULL,interval_seconds INTEGER NOT NULL,enabled INTEGER NOT NULL,kick INTEGER NOT NULL,twitch INTEGER NOT NULL,next_kick INTEGER NOT NULL,next_twitch INTEGER NOT NULL,PRIMARY KEY(community_id,id));
CREATE TABLE IF NOT EXISTS chatbot_live_status(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,provider TEXT NOT NULL,channel TEXT NOT NULL,revision INTEGER NOT NULL,checked INTEGER NOT NULL,online INTEGER NOT NULL,PRIMARY KEY(community_id,provider));
CREATE INDEX IF NOT EXISTS chatbot_pending ON chatbot_jobs(status,id);
'''

def color(v):return isinstance(v,str) and bool(re.fullmatch(r'#[0-9a-fA-F]{6}',v))
def overlay_config(v):
    if not isinstance(v,dict) or set(v)!=set(DEFAULT):raise Problem(400,'Invalid chat appearance')
    for k in ('text_color','name_color','background'):
        if not color(v[k]):raise Problem(400,'Invalid color')
    for k,lo,hi in [('size',12,72),('weight',400,900),('opacity',0,100),('radius',0,40),('padding',0,30),('gap',0,30),('max_messages',1,30),('lifetime',5,300)]:
        if type(v[k]) is not int or not lo<=v[k]<=hi:raise Problem(400,'Invalid '+k)
    for k in ('show_platform','show_time','hide_commands','kick','twitch'):
        if type(v[k]) is not bool:raise Problem(400,'Invalid '+k)
    if v['font'] not in FONTS or v['animation'] not in ('none','fade','slide') or v['direction'] not in ('top','bottom') or not(v['kick'] or v['twitch']):raise Problem(400,'Invalid appearance option')
    return v

def trigger(v):
    if not isinstance(v,str) or not re.fullmatch(r'![a-z0-9_]{1,30}',v.lower()):raise Problem(400,'Command must be ! followed by letters, numbers or underscores')
    if v.lower() in ('!bj','!hit','!stand','!double','!horse'):raise Problem(400,'Reserved TALK2ME game command')
    return v.lower()
def response(v):
    v=clean(v,1,400,'response')
    if v.startswith(('!','/')) or '\n' in v or '\r' in v:raise Problem(400,'Replies must be one line and cannot start with a command')
    return v

class ChatPlatform(EngagementPlatform):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        with self.db() as c:
            c.executescript(SCHEMA)
            if 'live_only' not in {r[1] for r in c.execute('PRAGMA table_info(chatbot_timers)')}:c.execute('ALTER TABLE chatbot_timers ADD COLUMN live_only INTEGER NOT NULL DEFAULT 1')
            if 'timer_id' not in {r[1] for r in c.execute('PRAGMA table_info(chatbot_jobs)')}:c.execute("ALTER TABLE chatbot_jobs ADD COLUMN timer_id TEXT NOT NULL DEFAULT ''")
        self.chat_worker_lock=threading.Lock()
    def _chat_owner(self,c,aid,tid):
        self.require(c,aid,tid,True)
        if c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(tid,)).fetchone():raise Problem(403,'Community suspended')
    def _chat_source(self,c,tid,p):
        return c.execute('SELECT s.external_id,s.label,x.enabled,x.subscription,x.status FROM studio_connections s LEFT JOIN xp_sources x ON s.community_id=x.community_id AND s.provider=x.provider AND s.external_id=x.external_id WHERE s.community_id=? AND s.provider=?',(tid,p)).fetchone()
    def _chat_settings(self,c,tid):
        c.execute('INSERT OR IGNORE INTO chat_overlay_settings VALUES(?,?,0,?)',(tid,secrets.token_urlsafe(32),json.dumps(DEFAULT)))
        c.execute('INSERT OR IGNORE INTO chatbot_settings VALUES(?,0)',(tid,))
    def chat_tools(self,aid,tid,data=None):
        if data is not None:self.check_creator_write(aid)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self._chat_owner(c,aid,tid);self._chat_settings(c,tid)
            if data is not None:
                a=data.get('action')
                if a=='overlay':
                    if type(data.get('enabled')) is not bool:raise Problem(400,'Invalid enabled status')
                    cfg=overlay_config(data.get('config'));c.execute('UPDATE chat_overlay_settings SET enabled=?,config=? WHERE community_id=?',(data['enabled'],json.dumps(cfg),tid))
                    if not data['enabled']:c.execute('DELETE FROM chat_feed WHERE community_id=?',(tid,))
                elif a=='rotate':c.execute('UPDATE chat_overlay_settings SET token=? WHERE community_id=?',(secrets.token_urlsafe(32),tid))
                elif a=='clear':c.execute('DELETE FROM chat_feed WHERE community_id=?',(tid,))
                elif a=='bot':
                    if type(data.get('enabled')) is not bool:raise Problem(400,'Invalid enabled status')
                    c.execute('UPDATE chatbot_settings SET enabled=? WHERE community_id=?',(data['enabled'],tid))
                    if not data['enabled']:c.execute("UPDATE chatbot_jobs SET status='cancelled',message='' WHERE community_id=? AND status='pending'",(tid,))
                    else:c.execute('UPDATE chatbot_timers SET next_kick=?+interval_seconds,next_twitch=?+interval_seconds WHERE community_id=?',(now(),now(),tid))
                elif a=='save_command':
                    k=trigger(data.get('trigger'));r=response(data.get('response'));perm=data.get('permission');cd=data.get('cooldown');flags=[data.get(x) for x in ('enabled','kick','twitch')];old=trigger(data.get('original',k))
                    if perm not in ('everyone','moderator','owner') or type(cd) is not int or not 5<=cd<=3600 or any(type(x) is not bool for x in flags) or not any(flags[1:]):raise Problem(400,'Invalid command options')
                    exists=c.execute('SELECT 1 FROM chatbot_commands WHERE community_id=? AND trigger=?',(tid,k)).fetchone()
                    if old!=k and exists:raise Problem(409,'Command already exists')
                    if not exists and old==k and c.execute('SELECT count(*) FROM chatbot_commands WHERE community_id=?',(tid,)).fetchone()[0]>=100:raise Problem(409,'Maximum 100 commands')
                    if old!=k:c.execute('DELETE FROM chatbot_commands WHERE community_id=? AND trigger=?',(tid,old))
                    c.execute('INSERT INTO chatbot_commands VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(community_id,trigger) DO UPDATE SET response=excluded.response,enabled=excluded.enabled,permission=excluded.permission,cooldown=excluded.cooldown,kick=excluded.kick,twitch=excluded.twitch',(tid,k,r,flags[0],perm,cd,flags[1],flags[2]))
                elif a=='save_timer':
                    key=data.get('id') or secrets.token_hex(12);name=clean(data.get('name'),1,60,'name');message=response(data.get('message'));minutes=data.get('minutes');flags=[data.get(k) for k in ('enabled','kick','twitch')];live_only=data.get('live_only',True)
                    if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{24}',key) or type(minutes) is not int or not 1<=minutes<=1440 or any(type(f) is not bool for f in flags) or not any(flags[1:]) or type(live_only) is not bool:raise Problem(400,'Invalid timer settings')
                    old=c.execute('SELECT 1 FROM chatbot_timers WHERE community_id=? AND id=?',(tid,key)).fetchone()
                    if data.get('id') and not old:raise Problem(404,'Timer not found')
                    if not old and c.execute('SELECT count(*) FROM chatbot_timers WHERE community_id=?',(tid,)).fetchone()[0]>=30:raise Problem(409,'Maximum 30 timers')
                    due=now()+minutes*60
                    c.execute('INSERT INTO chatbot_timers(community_id,id,name,message,interval_seconds,enabled,kick,twitch,next_kick,next_twitch,live_only) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(community_id,id) DO UPDATE SET name=excluded.name,message=excluded.message,interval_seconds=excluded.interval_seconds,enabled=excluded.enabled,kick=excluded.kick,twitch=excluded.twitch,next_kick=excluded.next_kick,next_twitch=excluded.next_twitch,live_only=excluded.live_only',(tid,key,name,message,minutes*60,*flags,due,due,live_only))
                    c.execute("UPDATE chatbot_jobs SET status='cancelled',message='' WHERE community_id=? AND timer_id=? AND status='pending'",(tid,key))
                elif a=='delete_timer':
                    key=data.get('id')
                    if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{24}',key):raise Problem(400,'Invalid timer ID')
                    c.execute('DELETE FROM chatbot_timers WHERE community_id=? AND id=?',(tid,key));c.execute("UPDATE chatbot_jobs SET status='cancelled',message='' WHERE community_id=? AND timer_id=? AND status='pending'",(tid,key))
                elif a=='delete_command':c.execute('DELETE FROM chatbot_commands WHERE community_id=? AND trigger=?',(tid,trigger(data.get('trigger'))))
                elif a=='disconnect':
                    p=data.get('provider')
                    if p not in PLATFORMS:raise Problem(400,'Invalid provider')
                    c.execute('DELETE FROM chatbot_identity WHERE community_id=? AND provider=?',(tid,p));c.execute('DELETE FROM chatbot_oauth WHERE community_id=? AND provider=?',(tid,p));c.execute("UPDATE chatbot_jobs SET status='cancelled' WHERE community_id=? AND provider=? AND status='pending'",(tid,p))
                elif a=='send':
                    p=data.get('provider');message=response(data.get('message'))
                    if p not in PLATFORMS:raise Problem(400,'Invalid provider')
                    if not c.execute('SELECT enabled FROM chatbot_settings WHERE community_id=?',(tid,)).fetchone()[0]:raise Problem(409,'Enable chatbot first')
                    identity=c.execute('SELECT * FROM chatbot_identity WHERE community_id=? AND provider=?',(tid,p)).fetchone();src=self._chat_source(c,tid,p)
                    if not identity or not src or identity['channel']!=src['external_id']:raise Problem(409,'Authorize a sending account first')
                    if not self._queue_chat(c,tid,p,identity,message,now()):raise Problem(429,'Chatbot busy; try again shortly')
                else:raise Problem(400,'Unknown chat tool action')
                self.audit(c,tid,aid,'chat_tools.'+a)
            overlay=c.execute('SELECT * FROM chat_overlay_settings WHERE community_id=?',(tid,)).fetchone();bot=c.execute('SELECT enabled FROM chatbot_settings WHERE community_id=?',(tid,)).fetchone()[0]
            sources=[]
            for p in PLATFORMS:
                s=self._chat_source(c,tid,p);i=c.execute('SELECT uid,label,mode,status,channel FROM chatbot_identity WHERE community_id=? AND provider=?',(tid,p)).fetchone()
                sources.append(dict(provider=p,channel=s['label'] if s else '',connected=bool(s),receiving=bool(s and s['enabled']),status=s['status'] if s and s['status'] else 'Activate chat in Connections',identity=dict(i) if i and s and i['channel']==s['external_id'] else None))
            return dict(overlay=dict(enabled=bool(overlay['enabled']),token=overlay['token'],config=json.loads(overlay['config'])),bot_enabled=bool(bot),sources=sources,timers=[dict(x) for x in c.execute('SELECT id,name,message,interval_seconds/60 AS minutes,enabled,kick,twitch,next_kick,next_twitch,live_only FROM chatbot_timers WHERE community_id=? ORDER BY name,id',(tid,))],commands=[dict(x) for x in c.execute('SELECT trigger,response,enabled,permission,cooldown,kick,twitch FROM chatbot_commands WHERE community_id=? ORDER BY trigger',(tid,))],history=[dict(x) for x in c.execute('SELECT provider,status,detail,created FROM chatbot_jobs WHERE community_id=? ORDER BY id DESC LIMIT 15',(tid,))])
    def chat_oauth_start(self,aid,tid,session,p,mode,origin):
        if p not in PLATFORMS or mode not in ('self','custom') or not self.configured(p):raise Problem(400,'Provider or account mode unavailable')
        state='b_'+secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48);challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self._chat_owner(c,aid,tid);s=self._chat_source(c,tid,p)
            if not s:raise Problem(409,'Connect the stream channel first')
            c.execute('DELETE FROM chatbot_oauth WHERE expires<=? OR (community_id=? AND provider=?)',(now(),tid,p));c.execute('INSERT INTO chatbot_oauth VALUES(?,?,?,?,?,?,?,?,?)',(digest(state),tid,aid,digest(session),p,verifier,mode,s['external_id'],now()+600))
        params=dict(client_id=self.config[p.upper()+'_CLIENT_ID'],redirect_uri=origin+'/oauth/'+p+'/callback',response_type='code',scope='user:read chat:write' if p=='kick' else 'user:write:chat',state=state,code_challenge=challenge,code_challenge_method='S256')
        if p=='twitch':params['force_verify']='true'
        return {'url':PROVIDERS[p][0]+'?'+urlencode(params)}
    def chat_oauth_finish(self,aid,session,p,state,code,origin):
        if p not in PLATFORMS or not self.configured(p):raise Problem(400,'Provider unavailable')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM chatbot_oauth WHERE state_hash=? AND account_id=? AND session_hash=? AND provider=? AND expires>?',(digest(state),aid,digest(session),p,now())).fetchone()
            if not r:raise Problem(403,'Authorization expired or session mismatch')
            tid=r['community_id'];self._chat_owner(c,aid,tid);c.execute('DELETE FROM chatbot_oauth WHERE state_hash=?',(digest(state),))
        cid=self.config[p.upper()+'_CLIENT_ID'];tokens=self.request(PROVIDERS[p][1],form=dict(client_id=cid,client_secret=self.config[p.upper()+'_CLIENT_SECRET'],grant_type='authorization_code',redirect_uri=origin+'/oauth/'+p+'/callback',code=clean(code,1,4096,'code'),code_verifier=r['verifier']));bearer=tokens.get('access_token')
        if not isinstance(bearer,str) or not bearer:raise Problem(502,'Provider authorization failed')
        if p=='kick':
            users=self.request('https://api.kick.com/public/v1/users',bearer=bearer).get('data',[])
            if len(users)!=1:raise Problem(400,'Kick account not found')
            uid=str(users[0].get('user_id'));label=users[0].get('name') or users[0].get('username')
        else:
            v=self.request('https://id.twitch.tv/oauth2/validate',bearer=bearer);users=self.request('https://api.twitch.tv/helix/users',bearer=bearer,client_id=cid).get('data',[])
            if len(users)!=1 or v.get('client_id')!=cid or 'user:write:chat' not in v.get('scopes',[]) or str(users[0].get('id'))!=str(v.get('user_id')):raise Problem(400,'Twitch identity or write scope mismatch')
            uid=str(users[0].get('id'));label=users[0].get('login')
        if not re.fullmatch(r'[0-9]+',uid) or not isinstance(label,str) or not label.strip():raise Problem(400,'Provider account not verified')
        if (r['mode']=='self')!=(uid==r['channel']):raise Problem(400,'Sign in with the channel owner for Own account, or a different real account for Custom bot')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self._chat_owner(c,aid,tid);s=self._chat_source(c,tid,p)
            if not s or s['external_id']!=r['channel']:raise Problem(409,'Channel changed; start again')
            c.execute('INSERT INTO chatbot_identity VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET channel=excluded.channel,uid=excluded.uid,label=excluded.label,mode=excluded.mode,secret=excluded.secret,revision=excluded.revision,status=excluded.status',(tid,p,r['channel'],uid,label[:80],r['mode'],self.seal(tid,'chatbot-'+p,tokens),secrets.token_urlsafe(18),'Authorized'));self.audit(c,tid,aid,'chatbot.authorize.'+p)
        return tid
    def disconnect(self,aid,tid,provider):
        result=super().disconnect(aid,tid,provider)
        if provider in PLATFORMS:
            with self.db() as c:
                c.execute('DELETE FROM chatbot_identity WHERE community_id=? AND provider=?',(tid,provider));c.execute('DELETE FROM chatbot_oauth WHERE community_id=? AND provider=?',(tid,provider));c.execute('DELETE FROM chat_feed WHERE community_id=? AND provider=?',(tid,provider));c.execute("UPDATE chatbot_jobs SET status='cancelled',message='' WHERE community_id=? AND provider=? AND status='pending'",(tid,provider))
        return result
    def chat_overlay(self,token):
        with self.db() as c:
            r=c.execute('SELECT * FROM chat_overlay_settings WHERE token=?',(token,)).fetchone()
            if not r or c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(r['community_id'],)).fetchone():raise Problem(404,'Overlay unavailable')
            cfg=json.loads(r['config']);t=now();rows=[]
            if r['enabled']:
                rows=[dict(x) for x in c.execute('SELECT id,provider,name,message,created,color FROM chat_feed WHERE community_id=? AND created>? ORDER BY id DESC LIMIT 100',(r['community_id'],t-cfg['lifetime'])) if cfg[x['provider']] and (not cfg['hide_commands'] or not x['message'].startswith(('!','/')))][:cfg['max_messages']]
            return dict(enabled=bool(r['enabled']),config=cfg,messages=list(reversed(rows)),server_time=t)
    def _queue_chat(self,c,tid,p,identity,message,t):
        if c.execute('SELECT 1 FROM chatbot_jobs WHERE community_id=? AND provider=? AND created>?',(tid,p,t-3)).fetchone() or c.execute("SELECT count(*) FROM chatbot_jobs WHERE community_id=? AND status='pending'",(tid,)).fetchone()[0]>=15:return False
        c.execute('INSERT INTO chatbot_jobs(community_id,provider,channel,revision,message,created,status) VALUES(?,?,?,?,?,?,?)',(tid,p,identity['channel'],identity['revision'],message[:400],t,'pending'));return True
    def capture_stream_chat(self,p,channel,uid,event,at,text,subscription,name,roles=(),name_color='',is_bot=False):
        if p not in PLATFORMS or not fresh(at) or not isinstance(text,str) or not text.strip() or not isinstance(event,str) or not 1<=len(event)<=200:return False
        t=now();name=str(name or 'Viewer')[:80];text=text.strip()[:500];uid=str(uid);channel=str(channel)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT x.community_id FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.provider=? AND x.external_id=? AND x.subscription=? AND x.enabled=1 AND s.external_id=x.external_id AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=x.community_id)',(p,channel,subscription)).fetchone()
            if not r:return False
            tid=r[0];o=c.execute('SELECT enabled,config FROM chat_overlay_settings WHERE community_id=?',(tid,)).fetchone();bot=c.execute('SELECT enabled FROM chatbot_settings WHERE community_id=?',(tid,)).fetchone();i=c.execute('SELECT * FROM chatbot_identity WHERE community_id=? AND provider=? AND channel=?',(tid,p,channel)).fetchone()
            ownbot=bool(i and i['mode']=='custom' and i['uid']==uid);self_sender=bool(i and i['uid']==uid)
            if o and o['enabled'] and json.loads(o['config'])[p]:
                c.execute('INSERT OR IGNORE INTO chat_feed(community_id,provider,event,name,message,created,color) VALUES(?,?,?,?,?,?,?)',(tid,p,event,name,text,t,name_color if color(name_color) else ''));c.execute('DELETE FROM chat_feed WHERE community_id=? AND id NOT IN(SELECT id FROM chat_feed WHERE community_id=? ORDER BY id DESC LIMIT 100)',(tid,tid))
            if not bot or not bot['enabled'] or not i or ownbot or is_bot or not text.startswith('!'):return ownbot
            if not c.execute('INSERT OR IGNORE INTO chatbot_seen VALUES(?,?,?,?)',(tid,p,event,t)).rowcount:return ownbot
            k=text.split()[0].lower();cmd=c.execute('SELECT * FROM chatbot_commands WHERE community_id=? AND trigger=? AND enabled=1',(tid,k)).fetchone()
            if not cmd or not cmd[p]:return ownbot
            owner=uid==channel or 'broadcaster' in roles;mod=owner or 'moderator' in roles
            if cmd['permission']=='owner' and not owner or cmd['permission']=='moderator' and not mod:return ownbot
            last=c.execute('SELECT last FROM chatbot_cooldown WHERE community_id=? AND provider=? AND trigger=?',(tid,p,k)).fetchone()
            if last and t-last[0]<cmd['cooldown']:return ownbot
            msg=cmd['response'].replace('{user}',name).replace('{channel}',self._chat_source(c,tid,p)['label']).replace('{platform}',p.title()).replace('{args}',text[len(k):].strip()).replace('\n',' ').replace('\r',' ')[:400]
            if msg and not msg.startswith(('!','/')) and self._queue_chat(c,tid,p,i,msg,t):c.execute('INSERT INTO chatbot_cooldown VALUES(?,?,?,?) ON CONFLICT(community_id,provider,trigger) DO UPDATE SET last=excluded.last',(tid,p,k,t))
            return ownbot
    def _send_chatbot(self,job,i):
        p=job['provider'];tid=job['community_id'];tokens=self.unseal(tid,'chatbot-'+p,i['secret']);cid=self.config[p.upper()+'_CLIENT_ID']
        def send(tok):
            if p=='kick':
                v=self.json_api('https://api.kick.com/public/v1/chat',{'content':job['message'],'type':'user','broadcaster_user_id':int(job['channel'])},bearer=tok);result=v.get('data',{})
                if not isinstance(result,dict) or result.get('is_sent') is not True:raise Problem(502,'Kick rejected message')
            else:
                v=self.json_api('https://api.twitch.tv/helix/chat/messages',{'broadcaster_id':job['channel'],'sender_id':i['uid'],'message':job['message']},bearer=tok,client_id=cid);rows=v.get('data',[])
                if not rows or rows[0].get('is_sent') is not True:raise Problem(502,'Twitch rejected message')
        try:send(tokens['access_token'])
        except Problem as e:
            if 'HTTP 401' not in str(e) or not tokens.get('refresh_token'):raise
            new=self.request(PROVIDERS[p][1],form=dict(client_id=cid,client_secret=self.config[p.upper()+'_CLIENT_SECRET'],grant_type='refresh_token',refresh_token=tokens['refresh_token']));merged={**tokens,**new}
            if not new.get('access_token'):raise Problem(502,'Reauthorize sending account')
            with self.db() as c:
                if not c.execute('UPDATE chatbot_identity SET secret=? WHERE community_id=? AND provider=? AND revision=? AND secret=?',(self.seal(tid,'chatbot-'+p,merged),tid,p,i['revision'],i['secret'])).rowcount:raise Problem(409,'Sending account changed')
            send(merged['access_token'])
    def _schedule_chat_timers(self,c,t):
        rows=c.execute("SELECT a.* FROM chatbot_timers a JOIN chatbot_settings b USING(community_id) WHERE a.enabled=1 AND b.enabled=1 AND ((a.kick=1 AND a.next_kick<=?) OR (a.twitch=1 AND a.next_twitch<=?)) AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=a.community_id) AND NOT EXISTS(SELECT 1 FROM memberships m JOIN admin_account_blocks b ON b.account_id=m.account_id WHERE m.community_id=a.community_id AND m.role='owner') ORDER BY min(a.next_kick,a.next_twitch) LIMIT 100",(t,t)).fetchall()
        for r in rows:
            tid=r['community_id']
            for p in PLATFORMS:
                col='next_'+p
                if not r[p] or r[col]>t:continue
                identity=c.execute('SELECT * FROM chatbot_identity WHERE community_id=? AND provider=?',(tid,p)).fetchone();src=self._chat_source(c,tid,p)
                due=t+r['interval_seconds']
                if identity and src and identity['channel']==src['external_id']:
                    if r['live_only'] and not c.execute('SELECT 1 FROM chatbot_live_status l JOIN studio_connections s ON s.community_id=l.community_id AND s.provider=l.provider AND s.external_id=l.channel AND s.updated=l.revision WHERE l.community_id=? AND l.provider=? AND l.online=1 AND l.checked>=?',(tid,p,t-100)).fetchone():
                        c.execute('UPDATE chatbot_timers SET '+col+'=? WHERE community_id=? AND id=?',(t+30,tid,r['id']));continue
                    msg=r['message'].replace('{channel}',src['label']).replace('{platform}',p.title()).replace('\r',' ').replace('\n',' ')[:400]
                    if msg and not msg.startswith(('!','/')) and self._queue_chat(c,tid,p,identity,msg,t):
                        c.execute('UPDATE chatbot_jobs SET timer_id=? WHERE id=last_insert_rowid()',(r['id'],))
                    else:due=t+10
                c.execute('UPDATE chatbot_timers SET '+col+'=? WHERE community_id=? AND id=?',(due,tid,r['id']))
    def chatbot_tick(self):
        with self.chat_worker_lock:
            t=now()
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');c.execute('DELETE FROM chat_feed WHERE created<?',(t-300,));c.execute('DELETE FROM chatbot_seen WHERE created<?',(t-900,));c.execute('DELETE FROM chatbot_jobs WHERE created<?',(t-3600,));c.execute("UPDATE chatbot_jobs SET status='expired',message='' WHERE status='pending' AND created<?",(t-30,));c.execute("UPDATE chatbot_jobs SET status='unknown',message='' WHERE status='sending' AND created<?",(t-60,));self._schedule_chat_timers(c,t);j=c.execute("SELECT * FROM chatbot_jobs WHERE status='pending' ORDER BY id LIMIT 1").fetchone()
                if not j:return
                i=c.execute('SELECT * FROM chatbot_identity WHERE community_id=? AND provider=? AND revision=? AND channel=?',(j['community_id'],j['provider'],j['revision'],j['channel'])).fetchone();s=self._chat_source(c,j['community_id'],j['provider']);b=c.execute('SELECT enabled FROM chatbot_settings WHERE community_id=?',(j['community_id'],)).fetchone();owner=c.execute("SELECT account_id FROM memberships WHERE community_id=? AND role='owner'",(j['community_id'],)).fetchone();held=c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(j['community_id'],)).fetchone();blocked=owner and c.execute('SELECT 1 FROM admin_account_blocks WHERE account_id=?',(owner[0],)).fetchone()
                if not i or not s or s['external_id']!=j['channel'] or not b or not b[0] or not owner or held or blocked:c.execute("UPDATE chatbot_jobs SET status='cancelled' WHERE id=?",(j['id'],));return
                c.execute("UPDATE chatbot_jobs SET status='sending' WHERE id=?",(j['id'],))
            status='sent';detail='Delivered by provider'
            try:self.check_creator_write(owner[0]);self._send_chatbot(j,i)
            except Exception as e:status='failed';detail=str(e)[:150] if isinstance(e,Problem) else 'Delivery failed; check account authorization'
            with self.db() as c:
                c.execute('UPDATE chatbot_jobs SET status=?,detail=?,message=\'\' WHERE id=?',(status,detail,j['id']));c.execute('UPDATE chatbot_identity SET status=? WHERE community_id=? AND provider=? AND revision=?',('Ready' if status=='sent' else 'Send failed – check authorization and channel permissions',j['community_id'],j['provider'],j['revision']))
    def start_chatbot_worker(self):
        def loop():
            while True:
                try:self.chatbot_tick()
                except Exception as e:print('Chatbot worker:',type(e).__name__,flush=True)
                time.sleep(2)
        threading.Thread(target=loop,daemon=True,name='chatbot-worker').start()

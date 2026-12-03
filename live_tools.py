"""Tenant-scoped live giveaways, independent of legacy manual overlay."""
import json, re, secrets, time, threading
from urllib.request import Request, build_opener
from urllib.error import HTTPError
from platform_db import Problem, now
from activity import fresh
from studio import NoRedirect
from widgets import WidgetPlatform

TOOLS={'cases':('Mystery Cases',1920,1080),'cards':('Lucky Cards',1920,1080),'slots':('Slot Machine Draw',960,540)}
SCHEMA='''
CREATE TABLE IF NOT EXISTS live_tool(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, kind TEXT, token TEXT UNIQUE NOT NULL, keyword TEXT NOT NULL, duration INTEGER NOT NULL DEFAULT 45, sound INTEGER NOT NULL DEFAULT 1, volume INTEGER NOT NULL DEFAULT 42, collecting INTEGER NOT NULL DEFAULT 0, visible INTEGER NOT NULL DEFAULT 0, round INTEGER NOT NULL DEFAULT 0, phase TEXT NOT NULL DEFAULT 'collecting', started INTEGER, ends INTEGER, claimed INTEGER, winner_id TEXT, winner TEXT, slots TEXT NOT NULL DEFAULT '[]', pool TEXT NOT NULL DEFAULT '[]', PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS live_entry(community_id TEXT, kind TEXT, identity TEXT, name TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(community_id,kind,identity), FOREIGN KEY(community_id,kind) REFERENCES live_tool(community_id,kind) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS live_history(community_id TEXT, kind TEXT, round INTEGER, winner_id TEXT, winner TEXT, entries INTEGER, status TEXT, created INTEGER, PRIMARY KEY(community_id,kind,round), FOREIGN KEY(community_id,kind) REFERENCES live_tool(community_id,kind) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS live_chat_event(community_id TEXT, event TEXT, created INTEGER, PRIMARY KEY(community_id,event));
CREATE TABLE IF NOT EXISTS live_outbox(community_id TEXT, kind TEXT, round INTEGER, content TEXT, status TEXT NOT NULL DEFAULT 'pending', PRIMARY KEY(community_id,kind,round), FOREIGN KEY(community_id,kind,round) REFERENCES live_history(community_id,kind,round) ON DELETE CASCADE);
'''

def valid_name(v):
    return isinstance(v,str) and 1<=len(v)<=60 and not any(ord(ch)<32 for ch in v)

class LivePlatform(WidgetPlatform):
    unified_giveaway=False
    def _live_animation(self,r):
        return r['animation'] if self.unified_giveaway else r['kind']
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        with self.db() as c:
            c.executescript(SCHEMA)
            # A send interrupted by a restart is ambiguous; never send twice automatically.
            c.execute("UPDATE live_outbox SET status='unknown' WHERE status='sending'")
    def _live_ensure(self,c,tid,k):
        c.execute('INSERT OR IGNORE INTO live_tool(community_id,kind,token,keyword) VALUES(?,?,?,?)',(tid,k,secrets.token_urlsafe(32),'!join' if self.unified_giveaway else '!'+k))
    def _live_row(self,c,tid,k):
        return c.execute('SELECT * FROM live_tool WHERE community_id=? AND kind=?',(tid,k)).fetchone()
    def _live_phase(self,c,r,phase,t):
        tid,k,n=r['community_id'],r['kind'],r['round']
        c.execute('UPDATE live_tool SET phase=?,collecting=0,claimed=?,visible=? WHERE community_id=? AND kind=?',(phase,t if phase=='claimed' else None,int(bool(r['visible']) and phase in ('claim_window','claimed')),tid,k))
        c.execute('UPDATE live_history SET status=? WHERE community_id=? AND kind=? AND round=?',(phase,tid,k,n))
        if phase=='claim_window' and (r['winner_id'] or '').startswith('kick:'):
            c.execute('INSERT OR IGNORE INTO live_outbox(community_id,kind,round,content) VALUES(?,?,?,?)',(tid,k,n,('@'+r['winner']+' won! Respond in chat within 30 seconds to claim.')[:250]))
        if phase in ('unclaimed','claimed','cancelled'):
            c.execute("UPDATE live_outbox SET status='expired' WHERE community_id=? AND kind=? AND round=? AND status='pending'",(tid,k,n))
    def _live_tick(self,c,r,t):
        if r['phase']=='running' and t>=r['ends']:
            self._live_phase(c,r,'claim_window' if t<r['ends']+30 else 'unclaimed',t)
        elif r['phase']=='claim_window' and t>=r['ends']+30:self._live_phase(c,r,'unclaimed',t)
        elif r['phase']=='claimed' and r['visible'] and t>=r['claimed']+3:c.execute('UPDATE live_tool SET visible=0 WHERE community_id=? AND kind=?',(r['community_id'],r['kind']))
        return self._live_row(c,r['community_id'],r['kind'])
    def _live_view(self,c,r,t):
        tid,k=r['community_id'],r['kind'];r=self._live_tick(c,r,t)
        v=dict(r);v.pop('slots');v.pop('pool');v.pop('winner_id');v['winner']=r['winner'] if r['phase'] not in ('running','collecting') else None
        v['participants']=[dict(x) for x in c.execute('SELECT identity,name FROM live_entry WHERE community_id=? AND kind=? ORDER BY created,identity',(tid,k))]
        v['history']=[dict(x) for x in c.execute("SELECT h.round,CASE WHEN h.status='running' THEN NULL ELSE h.winner END winner,h.entries,h.status,h.created,o.status chat_status FROM live_history h LEFT JOIN live_outbox o USING(community_id,kind,round) WHERE h.community_id=? AND h.kind=? ORDER BY h.round DESC LIMIT 50",(tid,k))]
        v['title'],v['width'],v['height']=('Giveaway Studio',1920,1080) if self.unified_giveaway else TOOLS[k];v['animation']=self._live_animation(r);v['server_time']=t
        return v
    def live_tools(self,aid,tid,k=None,data=None):
        if self.unified_giveaway:
            if k in ('cards','slots'):raise Problem(410,'This tool was merged into Giveaway Studio')
            if k=='giveaway':k='cases'
        if k is not None and k not in TOOLS:raise Problem(404,'Tool not found')
        kinds=('cases',) if self.unified_giveaway else tuple(TOOLS)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);t=now()
            for name in kinds:self._live_ensure(c,tid,name)
            if k is None:return [self._live_view(c,self._live_row(c,tid,name),t) for name in kinds]
            r=self._live_tick(c,self._live_row(c,tid,k),t)
            if data is None:return self._live_view(c,r,t)
            action=data.get('action');busy=r['phase'] in ('running','claim_window')
            if action=='settings':
                keyword=data.get('keyword');duration=data.get('duration');sound=data.get('sound');volume=data.get('volume')
                if busy:raise Problem(409,'Finish the current draw first')
                if not isinstance(keyword,str) or not re.fullmatch(r'!?[A-Za-z0-9_]{2,30}',keyword) or type(duration) is not int or not 25<=duration<=90 or type(sound) is not bool or type(volume) is not int or not 0<=volume<=100:raise Problem(400,'Invalid settings')
                if c.execute('SELECT 1 FROM live_tool WHERE community_id=? AND kind<>? AND lower(keyword)=?',(tid,k,keyword.lower())).fetchone():raise Problem(409,'Use a unique hotkey')
                if keyword.lower() in ('!bj','!hit','!stand','!double','!horse'):raise Problem(400,'Hotkey reserved for mini-games')
                c.execute('UPDATE live_tool SET keyword=?,duration=?,sound=?,volume=? WHERE community_id=? AND kind=?',(keyword.lower(),duration,int(sound),volume,tid,k))
                if self.unified_giveaway:
                    animation=data.get('animation',r['animation'])
                    if not isinstance(animation,str) or animation not in TOOLS:raise Problem(400,'Unknown animation')
                    c.execute('UPDATE live_tool SET animation=? WHERE community_id=? AND kind=?',(animation,tid,k))
            elif action in ('open','close','add','remove','reset','draw'):
                if busy:raise Problem(409,'Finish the current draw first')
                if action=='open':c.execute('UPDATE live_tool SET collecting=1 WHERE community_id=? AND kind=?',(tid,k))
                elif action=='close':c.execute('UPDATE live_tool SET collecting=0 WHERE community_id=? AND kind=?',(tid,k))
                elif action=='add':
                    name=data.get('name');name=name.strip() if isinstance(name,str) else None
                    if not valid_name(name):raise Problem(400,'Enter a participant name (1–60 characters)')
                    if c.execute('SELECT count(*) FROM live_entry WHERE community_id=? AND kind=?',(tid,k)).fetchone()[0]>=200:raise Problem(409,'Maximum 200 entries')
                    if c.execute('SELECT 1 FROM live_entry WHERE community_id=? AND kind=? AND lower(name)=?',(tid,k,name.lower())).fetchone():raise Problem(409,'Already entered')
                    c.execute('INSERT OR IGNORE INTO live_entry VALUES(?,?,?,?,?)',(tid,k,'manual:'+secrets.token_urlsafe(12),name,t))
                elif action=='remove':
                    identity=data.get('identity');
                    if not isinstance(identity,str):raise Problem(400,'Invalid participant')
                    c.execute('DELETE FROM live_entry WHERE community_id=? AND kind=? AND identity=?',(tid,k,identity))
                elif action=='reset':c.execute('DELETE FROM live_entry WHERE community_id=? AND kind=?',(tid,k));c.execute("UPDATE live_tool SET collecting=0,visible=0,phase='collecting',started=NULL,ends=NULL,winner=NULL,winner_id=NULL,slots='[]',pool='[]' WHERE community_id=? AND kind=?",(tid,k))
                elif action=='draw':
                    if self.unified_giveaway and 'animation' in data:
                        animation=data['animation']
                        if not isinstance(animation,str) or animation not in TOOLS:raise Problem(400,'Unknown animation')
                        c.execute('UPDATE live_tool SET animation=? WHERE community_id=? AND kind=?',(animation,tid,k))
                    for other in c.execute('SELECT * FROM live_tool WHERE community_id=? AND kind<>?',(tid,k)).fetchall():
                        if self._live_tick(c,other,t)['phase'] in ('running','claim_window'):raise Problem(409,'Finish the other live draw first')
                    entries=[dict(x) for x in c.execute('SELECT identity,name FROM live_entry WHERE community_id=? AND kind=?',(tid,k))]
                    if not entries:raise Problem(409,'Add participants first')
                    winner=secrets.choice(entries);gold=secrets.randbelow(8);others=[x for x in entries if x['identity']!=winner['identity']];secrets.SystemRandom().shuffle(others);order=list(range(7));secrets.SystemRandom().shuffle(order);slots=[]
                    for i in range(8):
                        if i==gold:slots.append(dict(slot=i,order=7,gold=True,name=winner['name']))
                        else:slots.append(dict(slot=i,order=order.pop(),gold=False,name=others.pop()['name'] if others else None))
                    n=r['round']+1;c.execute("UPDATE live_tool SET round=?,phase='running',started=?,ends=?,claimed=NULL,winner_id=?,winner=?,slots=?,pool=?,collecting=0,visible=1 WHERE community_id=? AND kind=?",(n,t,t+r['duration'],winner['identity'],winner['name'],json.dumps(slots),json.dumps([x['name'] for x in entries]),tid,k));c.execute('INSERT INTO live_history VALUES(?,?,?,?,?,?,?,?)',(tid,k,n,winner['identity'],winner['name'],len(entries),'running',t))
            elif action=='claimed':
                if r['phase']!='claim_window':raise Problem(409,'No active response window')
                self._live_phase(c,r,'claimed',t)
            elif action=='unclaimed':
                if r['phase'] not in ('claim_window','unclaimed'):raise Problem(409,'No completed draw awaiting response')
                self._live_phase(c,r,'unclaimed',t);c.execute('DELETE FROM live_entry WHERE community_id=? AND kind=? AND identity=?',(tid,k,r['winner_id']))
            elif action=='cancel':
                if not busy:raise Problem(409,'No running draw')
                self._live_phase(c,r,'cancelled',t)
            elif action=='hide':c.execute('UPDATE live_tool SET visible=0 WHERE community_id=? AND kind=?',(tid,k))
            elif action=='rotate':
                if busy:raise Problem(409,'Finish the current draw first')
                c.execute('UPDATE live_tool SET token=? WHERE community_id=? AND kind=?',(secrets.token_urlsafe(32),tid,k))
            else:raise Problem(400,'Unknown live action')
            self.audit(c,tid,aid,'live.'+k+'.'+action)
            return self._live_view(c,self._live_row(c,tid,k),t)
    def live_overlay(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Overlay not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM live_tool WHERE token=?',(token,)).fetchone()
            if not r:raise Problem(404,'Overlay not found')
            t=time.time();r=self._live_tick(c,r,int(t));revealed=r['ends'] is not None and t>=r['ends'];slots=json.loads(r['slots']);
            for slot in slots:
                if slot['gold'] and not revealed:slot['name']=None
            color=c.execute('SELECT color FROM community_settings WHERE community_id=?',(r['community_id'],)).fetchone()[0]
            return dict(visible=bool(r['visible']),reveal_style=self._live_animation(r),round_number=r['round'],phase=r['phase'],duration=r['duration'],started_at=r['started'],ends_at=r['ends'],claimed_at=r['claimed'],server_time=t,reveal_build='1.9.1',claim_seconds=30,slots=slots,reel_names=json.loads(r['pool']),reel_stop_name=r['winner'] if self._live_animation(r)=='slots' and r['ends'] and t>=r['ends']-6 else None,winner=r['winner'] if revealed else None,sfx_enabled=bool(r['sound']),sfx_volume=r['volume'],color=color,has_logo=bool(c.execute("SELECT 1 FROM studio_images WHERE community_id=? AND kind='logo'",(r['community_id'],)).fetchone()))
    def live_logo(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Overlay not found')
        with self.db() as c:
            r=c.execute("SELECT i.image FROM live_tool l JOIN studio_images i ON i.community_id=l.community_id AND i.kind='logo' WHERE l.token=?",(token,)).fetchone()
            if not r:raise Problem(404,'Logo not found')
            return r[0]
    def live_chat(self,channel,uid,event,at,text,subscription,name):
        if not fresh(at) or not isinstance(text,str) or not isinstance(event,str) or not 1<=len(event)<=200 or not valid_name(name) or not re.fullmatch(r'[0-9]+',str(uid)):return
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute("SELECT x.community_id FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.provider='kick' AND x.external_id=? AND s.external_id=x.external_id AND x.enabled=1 AND x.subscription=?",(str(channel),subscription)).fetchone()
            if not r:return
            tid=r[0];t=now();identity='kick:'+str(uid)
            if not c.execute('INSERT OR IGNORE INTO live_chat_event VALUES(?,?,?)',(tid,event,t)).rowcount:return
            c.execute('DELETE FROM live_chat_event WHERE created<?',(t-86400,))
            for row in c.execute('SELECT * FROM live_tool WHERE community_id=?',(tid,)).fetchall():
                r=self._live_tick(c,row,t);k=r['kind']
                if r['phase']=='claim_window' and r['winner_id']==identity and r['ends']<=at<r['ends']+30:self._live_phase(c,r,'claimed',t)
                elif r['collecting'] and text.strip().lower()==r['keyword'] and c.execute('SELECT count(*) FROM live_entry WHERE community_id=? AND kind=?',(tid,k)).fetchone()[0]<200:
                    c.execute("DELETE FROM live_entry WHERE community_id=? AND kind=? AND identity LIKE 'manual:%' AND lower(name)=?",(tid,k,name.lower()));c.execute('INSERT OR IGNORE INTO live_entry VALUES(?,?,?,?,?)',(tid,k,identity,name,t))
    def _send_live_kick(self,tid,content):
        with self.db() as c:
            r=c.execute("SELECT * FROM studio_connections WHERE community_id=? AND provider='kick'",(tid,)).fetchone()
            if not r:raise Problem(409,'Reconnect Kick')
            tokens=self.unseal(tid,'kick',r['secret']);channel=r['external_id']
        def send(tok):
            payload=json.dumps(dict(content=content,type='user',broadcaster_user_id=int(channel))).encode();req=Request('https://api.kick.com/public/v1/chat',data=payload,headers={'Authorization':'Bearer '+tok,'Content-Type':'application/json'})
            with build_opener(NoRedirect()).open(req,timeout=8) as resp:
                if not 200<=resp.status<300:raise Problem(502,'Kick chat send failed')
                result=json.loads(resp.read(65536));
                if result.get('data',{}).get('is_sent') is False:raise Problem(502,'Kick rejected message')
        try:send(tokens['access_token'])
        except HTTPError as e:
            if e.code!=401 or not tokens.get('refresh_token'):raise
            new=self.request('https://id.kick.com/oauth/token',form={'client_id':self.config['KICK_CLIENT_ID'],'client_secret':self.config['KICK_CLIENT_SECRET'],'grant_type':'refresh_token','refresh_token':tokens['refresh_token']})
            merged={**tokens,**new};
            with self.db() as c:
                if not c.execute("UPDATE studio_connections SET secret=? WHERE community_id=? AND provider='kick' AND secret=?",(self.seal(tid,'kick',merged),tid,r['secret'])).rowcount:raise Problem(409,'Connection changed')
            send(merged['access_token'])
    def start_live_worker(self):
        def loop():
            while True:
                try:
                    job=None
                    with self.db() as c:
                        c.execute('BEGIN IMMEDIATE');t=now()
                        for r in c.execute("SELECT * FROM live_tool WHERE phase IN ('running','claim_window') OR (phase='claimed' AND visible=1)").fetchall():self._live_tick(c,r,t)
                        job=c.execute("SELECT o.* FROM live_outbox o JOIN live_tool l USING(community_id,kind) WHERE o.status='pending' AND o.round=l.round AND l.phase='claim_window' AND l.ends+30>? LIMIT 1",(t,)).fetchone()
                        if job:c.execute("UPDATE live_outbox SET status='sending' WHERE community_id=? AND kind=? AND round=?",(job['community_id'],job['kind'],job['round']))
                    if job:
                        try:self._send_live_kick(job['community_id'],job['content']);status='sent'
                        except Exception:status='failed; check Kick chat permission'
                        with self.db() as c:c.execute('UPDATE live_outbox SET status=? WHERE community_id=? AND kind=? AND round=?',(status,job['community_id'],job['kind'],job['round']))
                except Exception as e:print('Live tools worker:',type(e).__name__,flush=True)
                time.sleep(1)
        threading.Thread(target=loop,daemon=True,name='live-tools').start()

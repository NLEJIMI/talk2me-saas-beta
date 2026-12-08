"""Independent, tenant-scoped stream widgets. OBS URLs are read-only capabilities."""
import json, re, secrets, threading, time
from urllib.parse import urlencode
from platform_db import Problem, now
from activity import fresh
from chat_tools import ChatPlatform, FONTS

TOOLS={'donation':'Donation Goal','poll':'Polls','subscriber':'Subscriber Goal','viewers':'Viewer Counter','tts':'TTS','wheel':'Wheel of Fortune'}
SCHEMA='''
CREATE TABLE IF NOT EXISTS stream_widget(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, token TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, config TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS stream_widget_seen(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, provider TEXT NOT NULL, event TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(community_id,kind,provider,event));
CREATE TABLE IF NOT EXISTS stream_widget_vote(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, uid TEXT NOT NULL, choice INTEGER NOT NULL, PRIMARY KEY(community_id,provider,uid));
CREATE TABLE IF NOT EXISTS stream_widget_tts(id INTEGER PRIMARY KEY AUTOINCREMENT, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, name TEXT NOT NULL, message TEXT NOT NULL, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS stream_widget_tts_tenant ON stream_widget_tts(community_id,id);
'''
BASE=dict(title='',font='Arial',size=30,text_color='#FFFFFF',accent='#018DFF',background='#101B28',opacity=85,kick=True,twitch=True)
def defaults(k):
    cfg={**BASE,'title':TOOLS[k]}
    cfg.update({'donation':dict(target=10000,currency='EUR'),'subscriber':dict(target=50,auto=True),'poll':dict(question='What should we play next?',options=['Option A','Option B'],command='!vote',duration=60),'viewers':dict(show_platforms=True),'tts':dict(command='!tts',mode='command',language='en-US',rate=100,volume=80,cooldown=5,max_chars=180),'wheel':dict(command='!spin',options=['Challenge','Choose a game','Tell a joke','Free choice'],cooldown=10)}[k]);return cfg

def initial(k):
    return {'donation':{'current':0},'subscriber':{'current':0},'poll':{'phase':'idle','ends':0,'counts':[]},'viewers':{'sources':{}},'tts':{'last':0},'wheel':{'last':0,'spin':None}}[k]
def fail(msg):raise Problem(400,msg)
def validate(k,raw):
    if not isinstance(raw,dict):fail('Invalid settings')
    d=defaults(k)
    if set(raw)-set(d):fail('Unknown settings')
    d.update(raw)
    for key in ('title','question'):
        if key in d and (not isinstance(d[key],str) or not 1<=len(d[key].strip())<=120):fail('Invalid '+key)
    if d['font'] not in FONTS:fail('Invalid font')
    for key in ('text_color','accent','background'):
        if not isinstance(d[key],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',d[key]):fail('Invalid color')
    for key,lo,hi in [('size',14,72),('opacity',0,100),('duration',10,3600),('cooldown',3,300),('rate',50,200),('volume',0,100),('max_chars',20,250),('target',1,100000000)]:
        if key in d and (type(d[key]) is not int or not lo<=d[key]<=hi):fail('Invalid '+key)
    for key in ('kick','twitch','auto','show_platforms'):
        if key in d and type(d[key]) is not bool:fail('Invalid '+key)
    if not (d['kick'] or d['twitch']):fail('Choose at least one platform')
    if 'command' in d and (not isinstance(d['command'],str) or not re.fullmatch(r'![a-z0-9_]{1,24}',d['command'])):fail('Invalid command')
    if 'options' in d:
        v=d['options'];limit=8 if k=='poll' else 12
        if not isinstance(v,list) or not 2<=len(v)<=limit or any(not isinstance(x,str) or not 1<=len(x.strip())<=60 for x in v):fail('Enter 2–'+str(limit)+' options, max 60 characters each')
        d['options']=[x.strip() for x in v]
    if k=='donation' and d['currency'] not in ('EUR','USD','GBP','CAD','AUD'):fail('Invalid currency')
    if k=='tts' and (d['mode'] not in ('command','all') or d['language'] not in ('en-US','en-GB','fi-FI','sv-SE','de-DE','es-ES','fr-FR')):fail('Invalid speech settings')
    return d

class StreamPlatform(ChatPlatform):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        with self.db() as c:c.executescript(SCHEMA)
        self.stream_widget_lock=threading.Lock()
    def _sw_row(self,c,tid,k):
        return c.execute('SELECT * FROM stream_widget WHERE community_id=? AND kind=?',(tid,k)).fetchone()
    def _sw_save(self,c,tid,k,state):
        c.execute('UPDATE stream_widget SET state=? WHERE community_id=? AND kind=?',(json.dumps(state),tid,k))
    def _sw_seen(self,c,tid,k,p,event,t):
        return c.execute('INSERT OR IGNORE INTO stream_widget_seen VALUES(?,?,?,?,?)',(tid,k,p,event,t)).rowcount
    def _sw_spin(self,c,tid,cfg,state,name,t):
        if t-state.get('last',0)<max(5,cfg['cooldown']):return False
        choice=secrets.randbelow(len(cfg['options']))
        state.update(last=t,spin={'id':secrets.token_hex(8),'index':choice,'options':cfg['options'][:],'name':name[:80],'at':t});self._sw_save(c,tid,'wheel',state);return True
    def _sw_view(self,c,r,public=False):
        k=r['kind'];cfg=json.loads(r['config']);s=json.loads(r['state']);t=now();tid=r['community_id']
        if k=='poll' and s['phase']=='open' and t>=s['ends']:
            s['phase']='closed';self._sw_save(c,tid,k,s)
        if k=='viewers':
            selected=[p for p in ('kick','twitch') if cfg[p]];sources={}
            for p in selected:
                x=s.get('sources',{}).get(p);conn=c.execute('SELECT external_id,updated FROM studio_connections WHERE community_id=? AND provider=?',(tid,p)).fetchone()
                if not conn:sources[p]={'status':'disconnected','count':None}
                elif not x or x.get('external_id')!=conn['external_id'] or x.get('revision')!=conn['updated'] or t-x.get('at',0)>100:sources[p]={'status':'unavailable','count':None}
                else:sources[p]={'status':x['status'],'count':x['count']}
            s={'sources':sources}
        if k=='tts':
            s={'cursor':c.execute('SELECT COALESCE(MAX(id),0) FROM stream_widget_tts WHERE community_id=?',(tid,)).fetchone()[0],'messages':[]}
            if public and r['enabled']:s['messages']=[dict(x) for x in c.execute('SELECT id,provider,name,message,created FROM stream_widget_tts WHERE community_id=? AND created>=? ORDER BY id DESC LIMIT 20',(tid,t-30))][::-1]
        if k=='subscriber' and not public:
            s['subscriptions']=[dict(x) for x in c.execute("SELECT provider,event_type,status FROM engagement_alert_sub WHERE community_id=? AND event_type IN ('channel.subscribe','channel.subscription.gift','channel.subscription.gifts','channel.subscription.new')",(tid,))]
        v={'kind':k,'title':TOOLS[k],'enabled':bool(r['enabled']),'config':cfg,'state':s,'server_time':t}
        if not public:v['token']=r['token']
        return v
    def stream_widget(self,aid,tid,k,data=None):
        if k not in TOOLS:raise Problem(404,'Widget not found')
        if data is not None:self.check_creator_write(aid)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self._chat_owner(c,aid,tid)
            c.execute('INSERT OR IGNORE INTO stream_widget VALUES(?,?,?,0,?,?)',(tid,k,secrets.token_urlsafe(32),json.dumps(defaults(k)),json.dumps(initial(k))))
            r=self._sw_row(c,tid,k);cfg=json.loads(r['config']);s=json.loads(r['state']);t=now()
            if data is not None:
                a=data.get('action')
                if a=='save':
                    new=validate(k,data.get('config'));enabled=data.get('enabled')
                    if type(enabled) is not bool:fail('Invalid enabled state')
                    if k=='poll' and s['phase']=='open' and t<s['ends'] and any(new[x]!=cfg[x] for x in ('question','options','command','kick','twitch','duration')):raise Problem(409,'Close the poll before changing voting settings')
                    if k=='poll' and (new['options']!=cfg['options'] or new['question']!=cfg['question']):s=initial(k);c.execute('DELETE FROM stream_widget_vote WHERE community_id=?',(tid,))
                    if k=='poll' and not enabled and s['phase']=='open':s['phase']='closed'
                    if k=='donation' and new['currency']!=cfg['currency'] and s['current']:raise Problem(409,'Reset amount before changing currency')
                    if k=='tts' and (not enabled or new!=cfg):s=initial(k);c.execute('DELETE FROM stream_widget_tts WHERE community_id=?',(tid,))
                    if k=='wheel' and (not enabled or new['options']!=cfg['options']):s=initial(k)
                    c.execute('UPDATE stream_widget SET enabled=?,config=? WHERE community_id=? AND kind=?',(int(enabled),json.dumps(new),tid,k))
                elif a=='rotate':c.execute('UPDATE stream_widget SET token=? WHERE community_id=? AND kind=?',(secrets.token_urlsafe(32),tid,k))
                elif a=='amount' and k in ('donation','subscriber'):
                    n=data.get('value')
                    if type(n) is not int or not 0<=n<=100000000:fail('Invalid amount')
                    s['current']=n
                elif a=='reset' and k in ('donation','subscriber'):s['current']=0
                elif a=='start' and k=='poll':
                    if not r['enabled']:fail('Enable widget first')
                    if s['phase']=='open' and t<s['ends']:raise Problem(409,'Poll already open')
                    s={'phase':'open','ends':t+cfg['duration'],'counts':[0]*len(cfg['options'])};c.execute('DELETE FROM stream_widget_vote WHERE community_id=?',(tid,))
                elif a=='close' and k=='poll':s['phase']='closed' if s['counts'] else 'idle'
                elif a=='spin' and k=='wheel':
                    if not r['enabled']:fail('Enable widget first')
                    if not self._sw_spin(c,tid,cfg,s,'Creator',t):raise Problem(409,'Wheel cooldown active')
                elif a=='test' and k=='tts':
                    if not r['enabled']:fail('Enable widget first')
                    if t-s.get('last',0)<cfg['cooldown']:raise Problem(409,'TTS cooldown active')
                    c.execute('INSERT INTO stream_widget_tts(community_id,provider,name,message,created) VALUES(?,?,?,?,?)',(tid,'test','TALK2ME','This is a text to speech test.',t));s['last']=t
                else:fail('Unsupported action')
                self._sw_save(c,tid,k,s);self.audit(c,tid,aid,'stream_widget.'+k+'.'+a)
            return self._sw_view(c,self._sw_row(c,tid,k))
    def stream_widget_overlay(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Widget not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT w.* FROM stream_widget w WHERE token=? AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=w.community_id) AND NOT EXISTS(SELECT 1 FROM memberships m JOIN admin_account_blocks b ON b.account_id=m.account_id WHERE m.community_id=w.community_id AND m.role=\'owner\')',(token,)).fetchone()
            if not r:raise Problem(404,'Widget not found')
            if not r['enabled']:return {'kind':r['kind'],'enabled':False}
            return self._sw_view(c,r,True)
    def capture_stream_chat(self,p,channel,uid,event,at,text,subscription,name,roles=(),name_color='',is_bot=False):
        own=super().capture_stream_chat(p,channel,uid,event,at,text,subscription,name,roles,name_color,is_bot)
        if own or is_bot or p not in ('kick','twitch') or not isinstance(text,str) or not isinstance(event,str) or not 1<=len(event)<=200 or not fresh(at) or now()-at>60:return own
        t=now();text=text.strip()[:500];uid=str(uid);name=str(name or 'Viewer')[:80]
        if not text or not uid:return own
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT x.community_id FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.provider=? AND x.external_id=? AND x.subscription=? AND x.enabled=1 AND s.external_id=x.external_id AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=x.community_id)',(p,str(channel),subscription)).fetchone()
            if not r:return own
            tid=r[0];words=text.split(maxsplit=1);cmd=words[0].lower();arg=words[1].strip() if len(words)>1 else ''
            for r in c.execute("SELECT * FROM stream_widget WHERE community_id=? AND enabled=1 AND kind IN ('poll','wheel','tts')",(tid,)).fetchall():
                k=r['kind'];cfg=json.loads(r['config']);s=json.loads(r['state'])
                if not cfg[p]:continue
                if k=='poll' and cmd==cfg['command'] and s['phase']=='open' and t<s['ends'] and at>=s['ends']-cfg['duration'] and arg.isdigit() and len(arg)<=2 and 1<=int(arg)<=len(cfg['options']):
                    if not self._sw_seen(c,tid,k,p,event,t):continue
                    idx=int(arg)-1
                    if c.execute('INSERT OR IGNORE INTO stream_widget_vote VALUES(?,?,?,?)',(tid,p,uid,idx)).rowcount:s['counts'][idx]+=1;self._sw_save(c,tid,k,s)
                elif k=='wheel' and cmd==cfg['command'] and not arg:
                    if self._sw_seen(c,tid,k,p,event,t):self._sw_spin(c,tid,cfg,s,name,t)
                elif k=='tts' and (cmd==cfg['command'] and arg or cfg['mode']=='all' and not text.startswith(('!','/'))):
                    if not self._sw_seen(c,tid,k,p,event,t) or t-s.get('last',0)<cfg['cooldown']:continue
                    msg=(arg if cmd==cfg['command'] else text)[:cfg['max_chars']];msg=re.sub(r'https?://\S+','[link]',msg)
                    c.execute('INSERT INTO stream_widget_tts(community_id,provider,name,message,created) VALUES(?,?,?,?,?)',(tid,p,name,msg,t));s['last']=t;self._sw_save(c,tid,k,s)
        return own
    def _provider_alert(self,c,p,ext,event,sub,mid,name,detail,t):
        super()._provider_alert(c,p,ext,event,sub,mid,name,detail,t)
        if event not in ('channel.subscription.new','channel.subscribe','channel.subscription.gift','channel.subscription.gifts') or not mid or not sub or len(mid)>200:return
        r=c.execute('SELECT a.community_id FROM engagement_alert_sub a JOIN studio_connections s ON s.community_id=a.community_id AND s.provider=a.provider AND s.external_id=a.external_id AND s.updated=a.connection_updated WHERE a.provider=? AND a.external_id=? AND a.event_type=? AND a.subscription=? AND a.status NOT LIKE \'Revoked%\' AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=a.community_id)',(p,str(ext),event,sub)).fetchone()
        if not r:return
        tid=r[0];w=self._sw_row(c,tid,'subscriber')
        if not w or not w['enabled']:return
        cfg=json.loads(w['config']);s=json.loads(w['state'])
        if not cfg['auto'] or not cfg.get(p) or not self._sw_seen(c,tid,'subscriber',p,mid,t):return
        amount=1
        if event in ('channel.subscription.gift','channel.subscription.gifts'):
            m=re.fullmatch(r'(\d+) gifted subscriptions',detail);amount=min(1000,int(m[1])) if m else 0
        s['current']=min(100000000,s['current']+amount);self._sw_save(c,tid,'subscriber',s)
    def refresh_widget_viewers(self):
        with self.db() as c:
            rows=[dict(x) for x in c.execute("""SELECT s.community_id,s.provider,s.external_id,s.updated,w.config,EXISTS(SELECT 1 FROM chatbot_timers a JOIN chatbot_settings b USING(community_id) JOIN chatbot_identity i ON i.community_id=a.community_id AND i.provider=s.provider AND i.channel=s.external_id WHERE a.community_id=s.community_id AND a.enabled=1 AND a.live_only=1 AND b.enabled=1 AND ((s.provider='kick' AND a.kick=1) OR (s.provider='twitch' AND a.twitch=1))) AS timer FROM studio_connections s LEFT JOIN stream_widget w ON w.community_id=s.community_id AND w.kind='viewers' AND w.enabled=1 WHERE s.provider IN ('kick','twitch') AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=s.community_id)""")]
            c.execute('DELETE FROM stream_widget_tts WHERE created<?',(now()-60,));c.execute("DELETE FROM stream_widget_seen WHERE created<?",(now()-86400*7,))
        for p,limit in [('kick',50),('twitch',100)]:
            active=[r for r in rows if r['provider']==p and (r['timer'] or (r['config'] and json.loads(r['config'])[p])) and str(r['external_id']).isdigit()]
            for i in range(0,len(active),limit):
                batch=active[i:i+limit];ids=[str(r['external_id']) for r in batch]
                try:
                    token=self._discovery_token(p);kw={'bearer':token}
                    if p=='twitch':kw['client_id']=self.config['TWITCH_CLIENT_ID']
                    url=('https://api.kick.com/public/v1/channels?'+urlencode([('broadcaster_user_id',x) for x in ids])) if p=='kick' else ('https://api.twitch.tv/helix/streams?'+urlencode([('user_id',x) for x in ids]+[('first',100)]))
                    items=self.json_api(url,**kw)['data']
                    if not isinstance(items,list):raise ValueError('Invalid data')
                    found={str(x.get('broadcaster_user_id' if p=='kick' else 'user_id')):x for x in items if isinstance(x,dict)}
                except Exception:continue
                with self.db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    for r in batch:
                        tid=r['community_id'];w=self._sw_row(c,tid,'viewers')
                        if not c.execute('SELECT 1 FROM studio_connections WHERE community_id=? AND provider=? AND external_id=? AND updated=?',(tid,p,r['external_id'],r['updated'])).fetchone():continue
                        info=found.get(str(r['external_id']),{});stream=info.get('stream') or {} if p=='kick' else info
                        if p=='kick' and (not info or 'is_live' not in stream):count=None;status='unavailable'
                        else:
                            live=stream.get('is_live') is True if p=='kick' else info.get('type')=='live';count=stream.get('viewer_count') if live else 0;status='live' if live else 'offline'
                            if type(count) is not int or not 0<=count<=1000000000:count=None;status='unavailable'
                        if r['timer']:
                            c.execute('INSERT INTO chatbot_live_status VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET channel=excluded.channel,revision=excluded.revision,checked=excluded.checked,online=excluded.online',(tid,p,r['external_id'],r['updated'],now(),int(status=='live')))
                        if not w or not w['enabled']:continue
                        s=json.loads(w['state']);s.setdefault('sources',{})[p]={'external_id':r['external_id'],'revision':r['updated'],'at':now(),'count':count,'status':status};self._sw_save(c,tid,'viewers',s)
    def start_stream_widget_worker(self):
        def loop():
            while True:
                try:self.refresh_widget_viewers()
                except Exception as e:print('Stream widget refresh failed:',type(e).__name__,flush=True)
                time.sleep(20)
        threading.Thread(target=loop,daemon=True,name='stream-widget-worker').start()

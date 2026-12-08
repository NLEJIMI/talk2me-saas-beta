"""Tenant-scoped widget registry and server-authoritative free-play games.
Game stakes and payouts use the same tenant monthly XP ledger.
All game mutations serialize in SQLite.
"""
import json, re, secrets, threading
from platform_db import Problem, now
from activity import utc_day, fresh
from core import CorePlatform
from missions import CHECKIN_DEFAULT_XP
from emoji_missions import EmojiMixin

CATALOG={
 'checkin':('Daily Check-in','mission',True,0,0),
 'quiz':('Daily Quiz','mission',True,0,0),
 'poll':('Weekly Poll','mission',True,0,0),
 'hotkey':('Stream Hotkey','mission',True,0,0),
 'last':('Last Button','last',False,640,360),
 'blackjack':('Blackjack','game',False,960,540),
 'horse':('Horse Racing','game',False,1280,720),
}
SCHEMA='''
CREATE TABLE IF NOT EXISTS widget_registry(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, enabled INTEGER NOT NULL, config TEXT NOT NULL DEFAULT '{}', token TEXT UNIQUE, PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS widget_games(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, round INTEGER NOT NULL, phase TEXT NOT NULL, deadline INTEGER NOT NULL, state TEXT NOT NULL, PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS widget_race_entries(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, round INTEGER NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, horse INTEGER NOT NULL CHECK(horse BETWEEN 1 AND 6), PRIMARY KEY(community_id,round,account_id));
CREATE TABLE IF NOT EXISTS widget_chat_events(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, event_id TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(community_id,provider,event_id));
CREATE TABLE IF NOT EXISTS widget_xp_stakes(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, round INTEGER NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, day TEXT NOT NULL, stake INTEGER NOT NULL CHECK(stake>0), payout INTEGER, PRIMARY KEY(community_id,kind,round,account_id));
CREATE TABLE IF NOT EXISTS widget_game_stats(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, kind TEXT NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, played INTEGER NOT NULL DEFAULT 0, wins INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,kind,account_id));
'''

def hand(cards):
    n=sum(11 if x[0]=='A' else 10 if x[0] in ('J','Q','K') else int(x[0]) for x in cards)
    for _ in range(sum(x[0]=='A' for x in cards)):
        if n>21:n-=10
    return n

def deck():
    d=[[r,s] for s in 'SHDC' for r in ('A','2','3','4','5','6','7','8','9','10','J','Q','K')];secrets.SystemRandom().shuffle(d);return d

def defaults(k):return {'reward':CHECKIN_DEFAULT_XP} if k=='checkin' else {'decision_seconds':30,'min_bet':10,'max_bet':100,'daily_limit':10} if k=='blackjack' else {'entry_seconds':30,'race_seconds':15,'min_bet':10,'max_bet':100,'daily_limit':10} if k=='horse' else {}

class WidgetPlatform(EmojiMixin,CorePlatform):
    def __init__(self,*args,**kw):
        super().__init__(*args,**kw)
        with self.db() as c:
            c.executescript(SCHEMA)
            self.init_emoji(c)
    def mission_list(self,aid,tid,owner=False):
        rows=super().mission_list(aid,tid,owner)
        if not owner:
            item=self.emoji(aid,tid)
            if item:rows.append(item)
        return rows
    def mission_widget_enabled(self,c,tid,kind):
        if kind=='emoji':return self._emoji_setting(c,tid)[0]
        r=c.execute('SELECT enabled FROM widget_registry WHERE community_id=? AND kind=?',(tid,kind)).fetchone()
        return not r or bool(r[0])
    def checkin_reward(self,c,tid):
        return json.loads(self._registry(c,tid,'checkin')['config'])['reward']
    def _registry(self,c,tid,k):
        r=c.execute('SELECT * FROM widget_registry WHERE community_id=? AND kind=?',(tid,k)).fetchone()
        if not r:return dict(enabled=int(CATALOG[k][2]),config=json.dumps(defaults(k)),token=None)
        result=dict(r)
        if k=='checkin':result['config']=json.dumps({**defaults(k),**json.loads(result['config'])})
        return result
    def _ensure(self,c,tid,k):
        c.execute('INSERT OR IGNORE INTO widget_registry VALUES(?,?,?,?,?)',(tid,k,int(CATALOG[k][2]),json.dumps(defaults(k)),secrets.token_urlsafe(32) if CATALOG[k][1]=='game' else None))
        return self._registry(c,tid,k)
    def widgets(self,aid,tid,data=None):
        if data is not None and data.get('kind')=='emoji':
            self.emoji_settings(aid,tid,data);data=None
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');owner=self.require(c,aid,tid)=='owner'
            if data is not None:
                self.require(c,aid,tid,True);k=data.get('kind');enabled=data.get('enabled')
                if k not in CATALOG or k=='last':raise Problem(400,'Invalid widget settings')
                old=self._ensure(c,tid,k)
                if 'enabled' not in data:enabled=bool(old['enabled'])
                if type(enabled) is not bool:raise Problem(400,'Invalid widget settings')
                cfg=json.loads(old['config']);raw=data.get('config',cfg)
                if not isinstance(raw,dict) or set(raw)!=set(cfg):raise Problem(400,'Invalid configuration')
                for key,val in raw.items():
                    lo,hi={'decision_seconds':(10,60),'entry_seconds':(10,120),'race_seconds':(5,30),'min_bet':(2,10000),'max_bet':(2,10000),'daily_limit':(1,50),'reward':(0,500)}[key]
                    if type(val) is not int or not lo<=val<=hi:raise Problem(400,'Invalid duration')
                if k in ('blackjack','horse') and (raw['min_bet']>raw['max_bet'] or (k=='blackjack' and (raw['min_bet']%2 or raw['max_bet']%2))):raise Problem(400,'Invalid XP stake range; Blackjack uses even XP amounts')
                active=c.execute('SELECT phase FROM widget_games WHERE community_id=? AND kind=?',(tid,k)).fetchone()
                if enabled and active and active[0] in ('playing','entry','racing') and raw!=cfg:raise Problem(409,'Finish or cancel the round before changing settings')
                c.execute('UPDATE widget_registry SET enabled=?,config=? WHERE community_id=? AND kind=?',(int(enabled),json.dumps(raw),tid,k))
                if not enabled:self._cancel_game(c,tid,k)
                self.audit(c,tid,aid,'widget.settings.'+k)
            out=[]
            for k,(title,category,default,w,h) in CATALOG.items():
                if k=='last':
                    r=c.execute('SELECT enabled,token,reward FROM widget_last WHERE community_id=?',(tid,)).fetchone();enabled=bool(r and r['enabled']);cfg={'reward':r['reward']} if owner and r else {};token=r['token'] if owner and r else None
                else:
                    r=self._ensure(c,tid,k) if owner else self._registry(c,tid,k);enabled=bool(r['enabled']);cfg=json.loads(r['config']) if owner or CATALOG[k][1]=='game' else {};token=r['token'] if owner else None
                if owner or enabled:out.append(dict(kind=k,title=title,category=category,enabled=enabled,config=cfg,width=w,height=h,**({'token':token} if owner and token else {})))
            enabled,cfg=self._emoji_setting(c,tid)
            if owner or enabled:out.append(dict(kind='emoji',title='Daily Emoji',category='mission',enabled=enabled,config=cfg if owner else {},width=0,height=0))
            return out
    @staticmethod
    def _save(c,tid,k,n,phase,deadline,state):
        c.execute('INSERT INTO widget_games VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,kind) DO UPDATE SET round=excluded.round,phase=excluded.phase,deadline=excluded.deadline,state=excluded.state',(tid,k,n,phase,deadline,json.dumps(state)))
    @staticmethod
    def _stats(c,tid,k,aid,won):
        c.execute('INSERT INTO widget_game_stats VALUES(?,?,?,?,?) ON CONFLICT(community_id,kind,account_id) DO UPDATE SET played=played+1,wins=wins+excluded.wins',(tid,k,aid,1,int(won)))
    @staticmethod
    def _balance(c,tid,aid,day):
        return c.execute("SELECT COALESCE(SUM(xp),0) FROM xp_daily WHERE community_id=? AND account_id=? AND substr(day,1,7)=?",(tid,aid,day[:7])).fetchone()[0]
    @staticmethod
    def _game_delta(c,tid,k,aid,day,delta,t):
        c.execute("INSERT INTO xp_daily VALUES(?,?,?,?,?,0,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET xp=xp+excluded.xp,last_at=excluded.last_at",(tid,aid,k,day,delta,t))
    def _reserve(self,c,tid,k,n,aid,bet,cfg,t):
        day=utc_day(t)
        if type(bet) is not int or not cfg['min_bet']<=bet<=cfg['max_bet'] or (k=='blackjack' and bet%2):raise Problem(400,'Invalid XP amount')
        if self._balance(c,tid,aid,day)<bet:raise Problem(409,'Not enough monthly XP')
        count=c.execute('SELECT COUNT(*) FROM widget_xp_stakes WHERE community_id=? AND kind=? AND account_id=? AND day=?',(tid,k,aid,day)).fetchone()[0]
        if count>=cfg['daily_limit']:raise Problem(409,'Daily game limit reached')
        if not c.execute('INSERT OR IGNORE INTO widget_xp_stakes VALUES(?,?,?,?,?,?,NULL)',(tid,k,n,aid,day,bet)).rowcount:raise Problem(409,'Already entered')
        self._game_delta(c,tid,k,aid,day,-bet,t)
    def _payout(self,c,tid,k,n,aid,payout,t):
        r=c.execute('SELECT * FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? AND account_id=? AND payout IS NULL',(tid,k,n,aid)).fetchone()
        if not r:return
        if c.execute('SELECT 1 FROM core_months WHERE community_id=? AND month=?',(tid,r['day'][:7])).fetchone():raise Problem(409,'XP month already archived')
        c.execute('UPDATE widget_xp_stakes SET payout=? WHERE community_id=? AND kind=? AND round=? AND account_id=? AND payout IS NULL',(payout,tid,k,n,aid))
        self._game_delta(c,tid,k,aid,r['day'],payout,t)
    def _cancel_game(self,c,tid,k):
        for r in c.execute('SELECT round,account_id,stake FROM widget_xp_stakes WHERE community_id=? AND kind=? AND payout IS NULL',(tid,k)).fetchall():self._payout(c,tid,k,r['round'],r['account_id'],r['stake'],now())
        c.execute("UPDATE widget_games SET phase='idle',deadline=0,state='{}' WHERE community_id=? AND kind=?",(tid,k))
    def _archive(self,c,tid,m):
        # Never leave unsettled old-month stakes behind a frozen leaderboard.
        for r in c.execute('SELECT DISTINCT kind FROM widget_xp_stakes WHERE community_id=? AND substr(day,1,7)=? AND payout IS NULL',(tid,m)).fetchall():self._cancel_game(c,tid,r['kind'])
        return super()._archive(c,tid,m)
    def _bj_finish(self,c,tid,n,s,t):
        p,d,shoe=s['player'],s['dealer'],s['deck'];pv=hand(p);dv=hand(d)
        pn=len(p)==2 and pv==21;dn=len(d)==2 and dv==21
        if pv>21:outcome='BUST'
        elif pn or dn:outcome='PUSH' if pn and dn else 'BLACKJACK' if pn else 'DEALER BLACKJACK'
        else:
            while hand(d)<17:d.append(shoe.pop())
            dv=hand(d);outcome='WIN' if dv>21 or pv>dv else 'PUSH' if pv==dv else 'LOSS'
        s['outcome']=outcome;s.pop('deck',None)
        bet=s['bet'];payout=bet*5//2 if outcome=='BLACKJACK' else bet*2 if outcome=='WIN' else bet if outcome=='PUSH' else 0
        self._payout(c,tid,'blackjack',n,s['account_id'],payout,t);s['net']=payout-bet
        self._stats(c,tid,'blackjack',s['account_id'],outcome in ('WIN','BLACKJACK'))
        self._save(c,tid,'blackjack',n,'finished',t+7,s)
    def _tick(self,c,tid,k,t):
        r=c.execute('SELECT * FROM widget_games WHERE community_id=? AND kind=?',(tid,k)).fetchone()
        if not r:return r
        if c.execute('SELECT 1 FROM widget_xp_stakes WHERE community_id=? AND kind=? AND payout IS NULL AND substr(day,1,7)<>?',(tid,k,utc_day(t)[:7])).fetchone():
            self._cancel_game(c,tid,k);return c.execute('SELECT * FROM widget_games WHERE community_id=? AND kind=?',(tid,k)).fetchone()
        if r['deadline']>t:return r
        n,phase,s=r['round'],r['phase'],json.loads(r['state'])
        if phase=='playing':self._bj_finish(c,tid,n,s,t)
        elif phase=='entry':
            count=c.execute('SELECT count(*) FROM widget_race_entries WHERE community_id=? AND round=?',(tid,n)).fetchone()[0]
            if count:
                # Random ordering, sampled once and stored before the race begins.
                order=list(range(1,7));secrets.SystemRandom().shuffle(order)
                duration=json.loads(self._registry(c,tid,k)['config'])['race_seconds']
                self._save(c,tid,k,n,'racing',t+duration,{'order':order,'started':t,'duration':duration})
            else:self._save(c,tid,k,n,'idle',0,{})
        elif phase=='racing':
            winner=s['order'][0];s['winner']=winner
            for e in c.execute('SELECT e.account_id,e.horse,x.stake FROM widget_race_entries e JOIN widget_xp_stakes x ON x.community_id=e.community_id AND x.round=e.round AND x.account_id=e.account_id AND x.kind=? WHERE e.community_id=? AND e.round=?',(k,tid,n)).fetchall():
                self._payout(c,tid,k,n,e['account_id'],e['stake']*6 if e['horse']==winner else 0,t);self._stats(c,tid,k,e['account_id'],e['horse']==winner)
            self._save(c,tid,k,n,'finished',t+8,s)
        elif phase=='finished':self._save(c,tid,k,n,'idle',0,{})
        return c.execute('SELECT * FROM widget_games WHERE community_id=? AND kind=?',(tid,k)).fetchone()
    def _view(self,c,tid,k,r,t,aid=None,owner=False):
        reg=self._registry(c,tid,k);enabled=bool(reg['enabled']);phase=r['phase'] if r else 'idle';n=r['round'] if r else 0;s=json.loads(r['state']) if r else {};v=dict(kind=k,enabled=enabled,phase=phase,round=n,deadline=r['deadline'] if r else 0,server_time=t,visible=enabled and phase!='idle')
        if not enabled:return dict(kind=k,enabled=False,phase='idle',visible=False,server_time=t)
        if k=='blackjack' and phase!='idle':
            v.update(name=s['name'],player=s['player'],dealer=s['dealer'] if phase=='finished' else [s['dealer'][0],None],player_total=hand(s['player']),bet=s['bet'],mine=aid==s['account_id'])
            if phase=='finished':v.update(outcome=s['outcome'],dealer_total=hand(s['dealer']),net=s['net'])
        if k=='horse' and phase!='idle':
            v['entries']=[dict(horse=x['horse'],count=x['n']) for x in c.execute('SELECT horse,count(*) n FROM widget_race_entries WHERE community_id=? AND round=? GROUP BY horse',(tid,n))]
            stake=c.execute('SELECT stake FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? LIMIT 1',(tid,k,n)).fetchone();v['bet']=stake[0] if stake else None
            if aid:
                e=c.execute('SELECT horse FROM widget_race_entries WHERE community_id=? AND round=? AND account_id=?',(tid,n,aid)).fetchone();v['choice']=e[0] if e else None
            if phase=='racing':
                # Do not publish the finishing order or winner until settlement.
                progress=max(0,min(.94,(t-s['started'])/s['duration']*.94));v['progress']=[round(max(0,min(.96,progress+(i-2.5)*.012*progress)),3) for i in range(6)]
            elif phase=='finished':v['winner']=s['winner'];v['progress']=[1 if i==s['winner'] else .94 for i in range(1,7)]
        if aid:
            v['balance']=self._balance(c,tid,aid,utc_day(t));v['config']=json.loads(reg['config'])
            result=c.execute('SELECT stake,payout FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? AND account_id=?',(tid,k,n,aid)).fetchone()
            if result and result['payout'] is not None:v['my_net']=result['payout']-result['stake']
            stat=c.execute('SELECT played,wins FROM widget_game_stats WHERE community_id=? AND kind=? AND account_id=?',(tid,k,aid)).fetchone();v['stats']=dict(stat) if stat else {'played':0,'wins':0}
        return v
    def game(self,aid,tid,k,data=None):
        if k not in ('blackjack','horse'):raise Problem(404,'Widget not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            return self._game_tx(c,aid,tid,k,data,now())
    def _game_tx(self,c,aid,tid,k,data,t):
        owner=self.require(c,aid,tid)=='owner';reg=self._registry(c,tid,k)
        if not reg['enabled']:
            if data is not None:raise Problem(409,'Widget disabled')
            return self._view(c,tid,k,None,t,aid,owner)
        r=self._tick(c,tid,k,t);phase=r['phase'] if r else 'idle';n=r['round'] if r else 0;s=json.loads(r['state']) if r else {};cfg=json.loads(reg['config'])
        if data is not None:
            action=data.get('action')
            if action=='cancel':
                if not owner:raise Problem(403,'Community owner required')
                self._cancel_game(c,tid,k)
            elif k=='blackjack' and action=='start':
                if phase!='idle':raise Problem(409,'Table busy')
                bet=data.get('bet');self._reserve(c,tid,k,n+1,aid,bet,cfg,t)
                shoe=deck();p=[shoe.pop(),shoe.pop()];d=[shoe.pop(),shoe.pop()];s={'bet':bet,'account_id':aid,'name':c.execute('SELECT name FROM accounts WHERE id=?',(aid,)).fetchone()[0],'player':p,'dealer':d,'deck':shoe}
                if hand(p)==21 or hand(d)==21:self._bj_finish(c,tid,n+1,s,t)
                else:self._save(c,tid,k,n+1,'playing',t+cfg['decision_seconds'],s)
            elif k=='blackjack' and action in ('hit','stand','double'):
                if phase!='playing' or s.get('account_id')!=aid:raise Problem(409,'Not your active hand')
                if type(data.get('round')) is not int or data['round']!=n or type(data.get('cards')) is not int or data['cards']!=len(s['player']):raise Problem(409,'Round changed; refresh')
                if action=='double':
                    bet=s['bet']
                    if len(s['player'])!=2 or bet*2>cfg['max_bet'] or self._balance(c,tid,aid,utc_day(t))<bet:raise Problem(409,'Double unavailable')
                    day=c.execute('SELECT day FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? AND account_id=?',(tid,k,n,aid)).fetchone()[0]
                    c.execute('UPDATE widget_xp_stakes SET stake=stake+? WHERE community_id=? AND kind=? AND round=? AND account_id=?',(bet,tid,k,n,aid));self._game_delta(c,tid,k,aid,day,-bet,t);s['bet']*=2
                if action in ('hit','double'):s['player'].append(s['deck'].pop())
                if action in ('stand','double') or hand(s['player'])>=21:self._bj_finish(c,tid,n,s,t)
                else:self._save(c,tid,k,n,'playing',t+cfg['decision_seconds'],s)
            elif k=='horse' and action=='start':
                if not owner:raise Problem(403,'Community owner required')
                if phase!='idle':raise Problem(409,'Round already active')
                self._save(c,tid,k,n+1,'entry',t+cfg['entry_seconds'],{})
            elif k=='horse' and action=='choose':
                h=data.get('horse')
                if phase!='entry' or type(data.get('round')) is not int or data['round']!=n:raise Problem(409,'Entries closed or round changed')
                if type(h) is not int or not 1<=h<=6:raise Problem(400,'Choose horse 1–6')
                bet=data.get('bet');locked=c.execute('SELECT stake FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? LIMIT 1',(tid,k,n)).fetchone()
                if locked and bet!=locked[0]:raise Problem(409,'Race XP amount already fixed')
                self._reserve(c,tid,k,n,aid,bet,cfg,t)
                if not c.execute('INSERT OR IGNORE INTO widget_race_entries VALUES(?,?,?,?)',(tid,n,aid,h)).rowcount:raise Problem(409,'Already entered')
            else:raise Problem(400,'Unknown game action')
            r=c.execute('SELECT * FROM widget_games WHERE community_id=? AND kind=?',(tid,k)).fetchone()
        return self._view(c,tid,k,r,t,aid,owner)
    def widget_chat(self,provider,channel,uid,event,at,text,subscription):
        # Called only by verified provider webhooks. No chat text is stored.
        if provider not in ('kick','twitch') or not fresh(at) or not isinstance(text,str) or len(text)>80 or not isinstance(event,str) or not 1<=len(event)<=200:return
        args=text.strip().lower().split()
        if not args:return
        cmd=args[0]
        if cmd not in ('!bj','!hit','!stand','!double','!horse'):return
        try:
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');t=now()
                r=c.execute("SELECT x.community_id,i.account_id FROM xp_sources x JOIN studio_connections s USING(community_id,provider) JOIN xp_identity i ON i.provider=x.provider AND i.external_id=? JOIN memberships m ON m.community_id=x.community_id AND m.account_id=i.account_id WHERE x.provider=? AND x.external_id=? AND s.external_id=x.external_id AND x.enabled=1 AND x.subscription=?",(str(uid),provider,str(channel),subscription)).fetchone()
                if not r:return
                tid,aid=r['community_id'],r['account_id'];k='horse' if cmd=='!horse' else 'blackjack';reg=self._registry(c,tid,k)
                if not reg['enabled']:return
                if not c.execute('INSERT OR IGNORE INTO widget_chat_events VALUES(?,?,?,?)',(tid,provider,event,t)).rowcount:return
                c.execute('DELETE FROM widget_chat_events WHERE created<?',(t-86400,))
                g=self._tick(c,tid,k,t);state=json.loads(g['state']) if g else {};cfg=json.loads(reg['config'])
                if cmd=='!bj' and len(args)==2 and re.fullmatch(r'[0-9]{1,5}',args[1]):data={'action':'start','bet':int(args[1])}
                elif cmd=='!horse' and g and len(args) in (2,3) and re.fullmatch(r'[1-6]',args[1]) and (len(args)==2 or re.fullmatch(r'[0-9]{1,5}',args[2])):
                    locked=c.execute('SELECT stake FROM widget_xp_stakes WHERE community_id=? AND kind=? AND round=? LIMIT 1',(tid,k,g['round'])).fetchone();data={'action':'choose','horse':int(args[1]),'round':g['round'],'bet':int(args[2]) if len(args)==3 else locked[0] if locked else cfg['min_bet']}
                elif cmd in ('!hit','!stand','!double') and len(args)==1 and g and g['phase']=='playing' and state.get('account_id')==aid:data={'action':cmd[1:],'round':g['round'],'cards':len(state['player'])}
                else:return
                c.execute('SAVEPOINT game_command')
                try:self._game_tx(c,aid,tid,k,data,t)
                except Problem:c.execute('ROLLBACK TO game_command')
                finally:c.execute('RELEASE game_command')
        except Problem:return
    def game_overlay(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Overlay not found')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute("SELECT community_id,kind,enabled FROM widget_registry WHERE token=? AND kind IN ('blackjack','horse')",(token,)).fetchone()
            if not r:raise Problem(404,'Overlay not found')
            t=now();g=self._tick(c,r['community_id'],r['kind'],t) if r['enabled'] else None
            return self._view(c,r['community_id'],r['kind'],g,t)
    def start_widget_worker(self):
        def loop():
            import time
            while True:
                try:
                    with self.db() as c:
                        c.execute('BEGIN IMMEDIATE');t=now()
                        self._emoji_expire_all(c,t)
                        for r in c.execute("SELECT g.community_id,g.kind FROM widget_games g JOIN widget_registry w ON w.community_id=g.community_id AND w.kind=g.kind WHERE w.enabled=1 AND g.phase!='idle' AND g.deadline<=?",(t,)).fetchall():self._tick(c,r['community_id'],r['kind'],t)
                except Exception as e:print('Widget worker:',type(e).__name__,flush=True)
                time.sleep(1)
        threading.Thread(target=loop,daemon=True,name='widget-worker').start()

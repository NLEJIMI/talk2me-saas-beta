"""Tenant-scoped activity beta. Provider IDs, authenticated transport, UTC XP ledger.
No message text retained. Discord uses message metadata only."""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, threading, time
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from urllib.error import HTTPError
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from studio import StudioPlatform, PROVIDERS, NoRedirect, month_value
from platform_db import Problem, clean, digest, now

PLATFORMS=('kick','twitch','discord','telegram')
SCHEMA='''
CREATE TABLE IF NOT EXISTS xp_identity(account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, provider TEXT NOT NULL, external_id TEXT NOT NULL, label TEXT NOT NULL, PRIMARY KEY(account_id,provider), UNIQUE(provider,external_id));
CREATE TABLE IF NOT EXISTS xp_identity_reservation(provider TEXT NOT NULL, external_id TEXT NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, PRIMARY KEY(provider,external_id));
CREATE TABLE IF NOT EXISTS xp_oauth(state_hash TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,session_hash TEXT NOT NULL,provider TEXT NOT NULL,verifier TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS xp_tg_codes(code_hash TEXT PRIMARY KEY,account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS xp_rules(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,provider TEXT NOT NULL,points INTEGER NOT NULL DEFAULT 1,cap INTEGER NOT NULL DEFAULT 100,cooldown INTEGER NOT NULL DEFAULT 5,PRIMARY KEY(community_id,provider));
CREATE TABLE IF NOT EXISTS xp_sources(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,provider TEXT NOT NULL,external_id TEXT NOT NULL,secret BLOB NOT NULL,enabled INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'Disabled',subscription TEXT NOT NULL DEFAULT '',last_event INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(community_id,provider));
CREATE TABLE IF NOT EXISTS xp_events(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,provider TEXT NOT NULL,event_id TEXT NOT NULL,created INTEGER NOT NULL,PRIMARY KEY(community_id,provider,event_id));
CREATE TABLE IF NOT EXISTS xp_daily(community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,provider TEXT NOT NULL,day TEXT NOT NULL,xp INTEGER NOT NULL,messages INTEGER NOT NULL,last_at INTEGER NOT NULL,PRIMARY KEY(community_id,account_id,provider,day));
CREATE TABLE IF NOT EXISTS tg_group_pending(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, session_hash TEXT NOT NULL, code_hash TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL, bot_id TEXT NOT NULL, chat_id TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', telegram_user TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS xp_daily_month ON xp_daily(community_id,day,account_id);
CREATE INDEX IF NOT EXISTS xp_events_time ON xp_events(created);
'''

def json_request(url,body=None,bearer=None,client_id=None,method=None):
    headers={'Accept':'application/json','User-Agent':'TALK2ME/2.2'}
    if bearer:headers['Authorization']='Bearer '+bearer
    if client_id:headers['Client-Id']=client_id
    if body is not None:headers['Content-Type']='application/json'
    try:
        with build_opener(NoRedirect()).open(Request(url,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method),timeout=10) as r:
            raw=r.read(1024*1024+1)
            if len(raw)>1024*1024:raise ValueError()
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        provider='Twitch' if url.startswith('https://api.twitch.tv/') else 'Kick' if url.startswith('https://api.kick.com/') else 'Provider'
        operation='create subscription' if body is not None else 'list subscriptions'
        hint={400:'Invalid request parameters.',401:'Check app credentials.',403:'Reconnect and grant chat permissions; check channel restrictions.',409:'A conflicting subscription exists.',429:'Rate limited; retry later.'}.get(e.code,'Retry or check provider status.')
        raise Problem(502,f'{provider}: {operation} failed (HTTP {e.code}). {hint}') from None
    except Exception:raise Problem(502,'Provider subscription request failed; check app, permissions and webhook settings.') from None

def timestamp(v):
    try:
        if isinstance(v,(int,float)):return int(v)
        d=datetime.fromisoformat(v.replace('Z','+00:00'))
        if d.tzinfo is None:raise ValueError()
        return int(d.timestamp())
    except Exception:return 0

def fresh(t):return now()-600<=t<=now()+60

def utc_day(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d')

def external_id(v):
    s=str(v or '')
    if not re.fullmatch(r'-?[0-9]{1,30}',s):raise Problem(400,'Invalid platform identity')
    return s

class ActivityPlatform(StudioPlatform):
    def __init__(self,path,config=None,request=None,json_api=None):
        super().__init__(path,config,request);self.json_api=json_api or json_request;self.key_lock=threading.Lock();self.kick_key=None;self.kick_key_time=0;self.last_prune=now();self.discord_state='Not configured';self.discord_guild_ids=set();self.discord_identity=None;self.discord_details={};self.discord_checks={};self.discord_check_lock=threading.Lock();self.source_lock=threading.RLock()
        with self.db() as c:
            c.executescript(SCHEMA);c.execute('INSERT OR IGNORE INTO xp_identity_reservation SELECT provider,external_id,account_id FROM xp_identity');c.execute('DELETE FROM xp_oauth WHERE expires<=?',(now(),));c.execute('DELETE FROM xp_tg_codes WHERE expires<=?',(now(),));c.execute('DELETE FROM xp_events WHERE created<?',(now()-86400*2,))
    def discord_rest_get(self,path):
        # Only fixed Discord API paths constructed from validated IDs are used.
        token=self.config.get('DISCORD_BOT_TOKEN','')
        if not token:return 0,{}
        try:
            request=Request('https://discord.com/api/v10/'+path,headers={'Authorization':'Bot '+token,'Accept':'application/json','User-Agent':'TALK2ME (https://talk2me-saas-beta-production.up.railway.app, 2.2.5)'})
            with build_opener(NoRedirect()).open(request,timeout=5) as response:
                data=json.loads(response.read(1048576));return response.status,data if isinstance(data,dict) else {}
        except HTTPError as exc:
            try:data=json.loads(exc.read(65536))
            except Exception:data={}
            return exc.code,data if isinstance(data,dict) else {}
        except Exception:return 0,{}
    def discord_verify(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid,True)
            row=c.execute("SELECT external_id FROM studio_connections WHERE community_id=? AND provider='discord'",(tid,)).fetchone()
        if not row:raise Problem(409,'Link a Discord server first')
        guild=external_id(row['external_id']); expected=str(self.config.get('DISCORD_CLIENT_ID',''))
        result={'checked_at':now(),'guild_id':guild,'status':'unavailable','installed':None,'identity':None}
        def finish(status,installed=None):
            result.update(status=status,installed=installed,checked_at=now())
            with self.discord_check_lock:
                self.discord_checks={k:v for k,v in self.discord_checks.items() if now()-v['checked_at']<=300}
                self.discord_checks[(tid,guild)]=dict(result)
            return result
        if not self.config.get('DISCORD_BOT_TOKEN'):return finish('Bot token missing')
        code,user=self.discord_rest_get('users/@me')
        if code!=200:return finish('Bot token rejected' if code==401 else 'Discord identity check unavailable (HTTP '+str(code)+')')
        try:bot_id=external_id(user.get('id'))
        except Problem:return finish('Discord returned an invalid bot identity')
        result['identity']={'id':bot_id,'name':str(user.get('username',''))[:100]}
        code,app=self.discord_rest_get('oauth2/applications/@me')
        if code!=200:return finish('Discord application check unavailable (HTTP '+str(code)+')')
        result['identity']['application_id']=str(app.get('id',''))
        if not expected or str(app.get('id',''))!=expected or user.get('bot') is not True:return finish('Bot token / Client ID mismatch',False)
        code,member=self.discord_rest_get('guilds/'+guild+'/members/'+bot_id)
        if code==200 and str((member.get('user') or {}).get('id'))==bot_id:
            result['identity']['nickname']=str(member.get('nick') or '')[:100]
            return finish('Bot membership verified by Discord REST',True)
        if code==404 and member.get('code') in (10004,10007):return finish('Discord reports bot or server not found',False)
        if code==403:return finish('Discord denied access to the selected server; membership not verified')
        return finish('Discord membership check unavailable (HTTP '+str(code)+')')
    def connections(self,aid,tid,session=''):
        result=super().connections(aid,tid,session)
        telegram=next(p for p in result['providers'] if p['provider']=='telegram')
        telegram['configured']=bool(self.vault and self.config.get('TELEGRAM_BOT_TOKEN'))
        with self.db() as c:
            r=c.execute("SELECT secret FROM studio_connections WHERE community_id=? AND provider='telegram'",(tid,)).fetchone()
            if r:telegram['legacy']=not self.unseal(tid,'telegram',r['secret']).get('shared') if self.vault else True
            pending=c.execute('SELECT chat_id,title,expires FROM tg_group_pending WHERE community_id=? AND account_id=? AND session_hash=? AND expires>?',(tid,aid,digest(session),now())).fetchone()
            if pending:telegram['pending']={'selected':bool(pending['chat_id']),'title':pending['title'],'expires':pending['expires']}
        with self.db() as c:
            sources={r['provider']:dict(r) for r in c.execute('SELECT provider,enabled,status,last_event FROM xp_sources WHERE community_id=?',(tid,))}
        for p in result['providers']:p['activity']=sources.get(p['provider'],{'enabled':0,'status':'Not activated','last_event':0})
        discord=next(p for p in result['providers'] if p['provider']=='discord')
        if discord.get('external_id'):
            with self.db() as c:
                self.require(c,aid,tid,True)
                r=c.execute("SELECT enabled,external_id,last_event FROM xp_sources WHERE community_id=? AND provider='discord'",(tid,)).fetchone()
            state=self.discord_state
            ready=state=='Gateway connected'
            installed=(discord['external_id'] in self.discord_guild_ids) if ready else None
            with self.discord_check_lock:direct=self.discord_checks.get((tid,discord['external_id']))
            if direct and now()-direct['checked_at']>300:direct=None
            if direct and direct['installed'] is False:installed=False
            discord['bot']={'gateway':state,'installed':installed,'tracking':bool(r and r['enabled'] and r['external_id']==discord['external_id']),'last_event':r['last_event'] if r and r['external_id']==discord['external_id'] else 0, 'identity':self.discord_identity if ready else None, 'guild':self.discord_details.get(discord['external_id']) if installed else None,'direct':direct}
        return result
    def save_connection(self,c,aid,tid,provider,ext,label,secret):
        super().save_connection(c,aid,tid,provider,ext,label,secret)
        if provider=='discord':
            with self.discord_check_lock:self.discord_checks={k:v for k,v in self.discord_checks.items() if k[0]!=tid}
        if provider=='telegram':
            c.execute('DELETE FROM xp_tg_codes WHERE community_id=?',(tid,))
            # Reconnecting a bot invalidates previous webhook secrets, even if the group ID stays the same.
            c.execute("UPDATE xp_sources SET secret=? WHERE community_id=? AND provider='telegram'",(self.seal(tid,'xp-telegram',{'key':secrets.token_urlsafe(32)}),tid))
        c.execute("UPDATE xp_sources SET enabled=0,status='Reconnect: activate tracking again' WHERE community_id=? AND provider=?",(tid,provider))
    def disconnect(self,aid,tid,provider):
        # Missing connection is also checked in the ingest transaction.
        result=super().disconnect(aid,tid,provider)
        if provider=='discord':
            with self.discord_check_lock:self.discord_checks={k:v for k,v in self.discord_checks.items() if k[0]!=tid}
        with self.db() as c:
            c.execute("UPDATE xp_sources SET enabled=0,status='Disconnected' WHERE community_id=? AND provider=?",(tid,provider))
            if provider=='telegram':
                c.execute('DELETE FROM xp_tg_codes WHERE community_id=?',(tid,));c.execute('DELETE FROM tg_group_pending WHERE community_id=?',(tid,))
        return result
    def identities(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid)
            rows={r['provider']:dict(r) for r in c.execute('SELECT provider,label FROM xp_identity WHERE account_id=?',(aid,))}
            active=c.execute("SELECT 1 FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.community_id=? AND x.provider='telegram' AND x.enabled=1 AND x.external_id=s.external_id",(tid,)).fetchone()
        return [dict(rows.get(p,{}),provider=p,configured=bool(active) if p=='telegram' else self.configured(p)) for p in PLATFORMS]
    def save_identity(self,c,aid,provider,uid,label):
        uid=external_id(uid);label=clean(str(label),1,100,'platform name')
        reserved=c.execute('SELECT account_id FROM xp_identity_reservation WHERE provider=? AND external_id=?',(provider,uid)).fetchone()
        if reserved and reserved['account_id']!=aid:raise Problem(409,'This platform account is already linked or reserved to another TALK2ME account')
        old=c.execute('SELECT external_id FROM xp_identity WHERE account_id=? AND provider=?',(aid,provider)).fetchone()
        if old and old['external_id']!=uid:raise Problem(409,'Unlink the current platform account before linking a different one')
        try:c.execute('INSERT INTO xp_identity VALUES(?,?,?,?) ON CONFLICT(account_id,provider) DO UPDATE SET label=excluded.label',(aid,provider,uid,label))
        except sqlite3.IntegrityError:raise Problem(409,'This platform account is already linked to another TALK2ME account') from None
        c.execute('INSERT OR IGNORE INTO xp_identity_reservation VALUES(?,?,?)',(provider,uid,aid))
    def unlink_identity(self,aid,tid,provider):
        if provider not in PLATFORMS:raise Problem(400,'Invalid provider')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);c.execute('DELETE FROM xp_identity WHERE account_id=? AND provider=?',(aid,provider));c.execute('DELETE FROM xp_oauth WHERE account_id=? AND provider=?',(aid,provider))
            if provider=='telegram':c.execute('DELETE FROM xp_tg_codes WHERE account_id=?',(aid,))
        return {'ok':True}
    def member_oauth_start(self,aid,tid,session,p,origin):
        if p not in PROVIDERS or not self.configured(p):raise Problem(503,'Provider not configured')
        state='m_'+secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48);challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);c.execute('DELETE FROM xp_oauth WHERE expires<=? OR (account_id=? AND provider=?)',(now(),aid,p));c.execute('INSERT INTO xp_oauth VALUES(?,?,?,?,?,?,?)',(digest(state),aid,tid,digest(session),p,verifier,now()+600))
        params={'client_id':self.config[p.upper()+'_CLIENT_ID'],'redirect_uri':origin+'/oauth/'+p+'/callback','response_type':'code','scope':{'kick':'user:read','discord':'identify','twitch':''}[p],'state':state,'code_challenge':challenge,'code_challenge_method':'S256'}
        if p=='twitch':params['force_verify']='true'
        return {'url':PROVIDERS[p][0]+'?'+urlencode(params)}
    def member_oauth_finish(self,aid,session,p,state,code,origin):
        if p not in PROVIDERS or not self.configured(p):raise Problem(503,'Provider unavailable')
        state=clean(state,20,128,'state');code=clean(code,1,4096,'code')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM xp_oauth WHERE state_hash=? AND account_id=? AND session_hash=? AND provider=? AND expires>?',(digest(state),aid,digest(session),p,now())).fetchone()
            if not r:raise Problem(403,'Authorization expired or session mismatch')
            tid=r['community_id'];self.require(c,aid,tid);c.execute('DELETE FROM xp_oauth WHERE state_hash=?',(digest(state),))
        cid=self.config[p.upper()+'_CLIENT_ID'];tokens=self.request(PROVIDERS[p][1],form={'client_id':cid,'client_secret':self.config[p.upper()+'_CLIENT_SECRET'],'grant_type':'authorization_code','redirect_uri':origin+'/oauth/'+p+'/callback','code':code,'code_verifier':r['verifier']});bearer=tokens.get('access_token')
        if not isinstance(bearer,str) or not bearer:raise Problem(502,'Provider authorization failed')
        if p=='discord':
            u=self.request('https://discord.com/api/v10/users/@me',bearer=bearer);uid=u.get('id');label=u.get('username')
        elif p=='kick':
            a=self.request('https://api.kick.com/public/v1/users',bearer=bearer).get('data',[])
            if len(a)!=1:raise Problem(400,'Authenticated Kick user not found')
            uid=a[0].get('user_id');label=a[0].get('name') or a[0].get('username')
        else:
            v=self.request('https://id.twitch.tv/oauth2/validate',bearer=bearer);a=self.request('https://api.twitch.tv/helix/users',bearer=bearer,client_id=cid).get('data',[])
            if len(a)!=1 or v.get('client_id')!=cid or str(a[0].get('id'))!=str(v.get('user_id')):raise Problem(400,'Twitch identity mismatch')
            uid=a[0].get('id');label=a[0].get('login')
        if not label:raise Problem(400,'Provider identity unavailable')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);self.save_identity(c,aid,p,uid,label)
        return tid
    def shared_tg(self,method,form=None):
        token=self.config.get('TELEGRAM_BOT_TOKEN','')
        if not self.vault or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token):raise Problem(503,'Telegram is not configured by TALK2ME yet')
        v=self.request('https://api.telegram.org/bot'+token+'/'+method,form=form or {})
        if not v.get('ok') or 'result' not in v:raise Problem(502,'Telegram could not verify the connection. Please retry.')
        return v['result']
    def shared_tg_key(self):
        token=self.config.get('TELEGRAM_BOT_TOKEN','')
        if not token:raise Problem(503,'Telegram unavailable')
        return hmac.new(token.encode(),b'TALK2ME shared Telegram webhook v1',hashlib.sha256).hexdigest()
    def shared_tg_setup(self,origin):
        bot=self.shared_tg('getMe');uid=external_id(bot.get('id'));username=bot.get('username','')
        if not bot.get('is_bot') or not re.fullmatch(r'[A-Za-z0-9_]{5,64}',username):raise Problem(502,'Telegram bot identity unavailable')
        with self.source_lock:
            with self.db() as c:
                for r in c.execute("SELECT community_id,secret FROM studio_connections WHERE provider='telegram'"):
                    old=self.unseal(r['community_id'],'telegram',r['secret'])
                    if not old.get('shared') and old.get('bot_id')==uid and old.get('token')==self.config.get('TELEGRAM_BOT_TOKEN'):raise Problem(409,'Use a separate TALK2ME platform bot, not an existing community bot')
            cb=origin+'/hooks/telegram/shared';info=self.shared_tg('getWebhookInfo')
            if info.get('url') not in ('',None,cb):raise Problem(409,'The platform bot already has a different webhook. No changes were made.')
            if self.shared_tg('setWebhook',{'url':cb,'secret_token':self.shared_tg_key(),'allowed_updates':'["message"]','drop_pending_updates':'false'}) is not True:raise Problem(502,'Telegram webhook setup failed')
        return uid,username
    def shared_tg_check_read_access(self,chat_id,bot_id):
        member=self.shared_tg('getChatMember',{'chat_id':chat_id,'user_id':bot_id})
        if member.get('status')=='administrator':return
        if member.get('status')!='member' and not (member.get('status')=='restricted' and member.get('is_member') is True):
            raise Problem(409,'Add the TALK2ME bot to your group first.')
        bot=self.shared_tg('getMe')
        if str(bot.get('id'))!=str(bot_id) or bot.get('can_read_all_group_messages') is not True:
            raise Problem(409,'TALK2ME bot privacy mode must be disabled by the platform operator for non-admin groups.')
    def shared_tg_is_admin(self,chat_id,uid):
        # getChatMember for other users is only guaranteed when the bot is an admin.
        admins=self.shared_tg('getChatAdministrators',{'chat_id':chat_id})
        return isinstance(admins,list) and any(str(a.get('user',{}).get('id'))==str(uid) and a.get('status') in ('administrator','creator') for a in admins if isinstance(a,dict))
    def telegram_group_start(self,aid,tid,session,origin):
        with self.db() as c:self.require(c,aid,tid,True)
        bot,username=self.shared_tg_setup(origin);code='g_'+secrets.token_urlsafe(24)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            c.execute('DELETE FROM tg_group_pending WHERE expires<=? OR community_id=?',(now(),tid))
            c.execute('INSERT INTO tg_group_pending(community_id,account_id,session_hash,code_hash,expires,bot_id) VALUES(?,?,?,?,?,?)',(tid,aid,digest(session),digest(code),now()+600,bot))
        return {'url':'https://t.me/'+username+'?'+urlencode({'startgroup':code}),'command':'/start@'+username+' '+code,'expires_in':600}
    def telegram_group_cancel(self,aid,tid,session):
        with self.db() as c:
            self.require(c,aid,tid,True);c.execute('DELETE FROM tg_group_pending WHERE community_id=? AND account_id=? AND session_hash=?',(tid,aid,digest(session)))
        return {'ok':True}
    def telegram_group_confirm(self,aid,tid,session,origin):
        with self.db() as c:
            self.require(c,aid,tid,True);r=c.execute('SELECT * FROM tg_group_pending WHERE community_id=? AND account_id=? AND session_hash=? AND expires>?',(tid,aid,digest(session),now())).fetchone()
            if not r or not r['chat_id']:raise Problem(409,'Choose your group or send the connection command in your group first. If expired, start again.')
        bot,_=self.shared_tg_setup(origin)
        if bot!=r['bot_id']:raise Problem(409,'Telegram bot changed. Connect again.')
        group=self.shared_tg('getChat',{'chat_id':r['chat_id']})
        if group.get('type') not in ('group','supergroup') or str(group.get('id'))!=r['chat_id']:raise Problem(409,'Telegram group not found')
        self.shared_tg_check_read_access(r['chat_id'],bot)
        if not self.shared_tg_is_admin(r['chat_id'],r['telegram_user']):raise Problem(403,'Send the connection command as a group owner or administrator, using your own profile.')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if not c.execute('SELECT 1 FROM tg_group_pending WHERE code_hash=? AND community_id=? AND account_id=? AND session_hash=? AND chat_id=? AND expires>?',(r['code_hash'],tid,aid,digest(session),r['chat_id'],now())).fetchone():raise Problem(409,'Connection expired. Connect again.')
            self.save_connection(c,aid,tid,'telegram',r['chat_id'],str(group.get('title') or 'Telegram group')[:100],{'shared':True,'bot_id':bot})
            c.execute('DELETE FROM tg_group_pending WHERE community_id=?',(tid,))
            # Enable tracking in the same transaction; separate Pause is still available.
            sec=self.seal(tid,'xp-telegram',{'key':secrets.token_urlsafe(32)})
            c.execute("INSERT INTO xp_sources VALUES(?,?,?,?,1,'Waiting for first event','shared',0) ON CONFLICT(community_id,provider) DO UPDATE SET external_id=excluded.external_id,secret=excluded.secret,enabled=1,status=excluded.status,subscription='shared',last_event=0",(tid,'telegram',r['chat_id'],sec))
        return {'ok':True}
    def shared_telegram_hook(self,headers,body):
        if not hmac.compare_digest(headers.get('X-Telegram-Bot-Api-Secret-Token',''),self.shared_tg_key()):raise Problem(403,'Invalid webhook signature')
        m=body.get('message') or {};u=m.get('from') or {};chat=m.get('chat') or {};at=timestamp(m.get('date'));text=m.get('text') or ''
        if u.get('is_bot') or not u.get('id') or not fresh(at) or m.get('sender_chat') or not isinstance(text,str):return
        uid=external_id(u['id']);chat_id=external_id(chat.get('id'));kind=chat.get('type')
        match=re.fullmatch(r'/start(?:@[A-Za-z0-9_]+)? (g_[A-Za-z0-9_-]{20,60})',text)
        if match and kind in ('group','supergroup'):
            code_hash=digest(match[1])
            with self.db() as c:
                pending=c.execute("SELECT 1 FROM tg_group_pending WHERE code_hash=? AND expires>? AND chat_id=''",(code_hash,now())).fetchone()
            if not pending or not self.shared_tg_is_admin(chat_id,uid):return
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');c.execute("UPDATE tg_group_pending SET chat_id=?,title=?,telegram_user=? WHERE code_hash=? AND expires>? AND chat_id=''",(chat_id,str(chat.get('title') or 'Telegram group')[:100],uid,code_hash,now()))
            return
        if kind=='private' and uid==chat_id and re.fullmatch(r'/start [A-Za-z0-9_-]{20,100}',text):
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');code=c.execute('SELECT * FROM xp_tg_codes WHERE code_hash=? AND expires>?',(digest(text.split()[1]),now())).fetchone()
                if not code:return
                tid=code['community_id'];r=c.execute("SELECT s.secret FROM studio_connections s JOIN xp_sources x USING(community_id,provider) WHERE s.community_id=? AND s.provider='telegram' AND x.enabled=1 AND x.external_id=s.external_id AND x.subscription='shared'",(tid,)).fetchone()
                if not r or not self.unseal(tid,'telegram',r['secret']).get('shared'):return
                self.require(c,code['account_id'],tid);self.save_identity(c,code['account_id'],'telegram',uid,u.get('username') or u.get('first_name') or 'Telegram user');c.execute('DELETE FROM xp_tg_codes WHERE code_hash=?',(code['code_hash'],))
            try:self.shared_tg('sendMessage',{'chat_id':uid,'text':'TALK2ME connected. Return to the app.'})
            except Problem:pass
            return
        if kind not in ('group','supergroup') or not text.strip() or text.startswith('/') or m.get('message_id') is None:return
        with self.db() as c:
            r=c.execute("SELECT s.community_id,s.secret AS connection_secret,x.secret FROM studio_connections s JOIN xp_sources x USING(community_id,provider) WHERE s.provider='telegram' AND s.external_id=? AND x.external_id=s.external_id AND x.enabled=1 AND x.subscription='shared'",(chat_id,)).fetchone()
            if not r or not self.unseal(r['community_id'],'telegram',r['connection_secret']).get('shared'):return
        self.award('telegram',chat_id,uid,str(m['message_id']),at,r['community_id'],subscription='shared',source_secret=r['secret'])
    def telegram_code(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid);r=c.execute("SELECT s.secret FROM studio_connections s JOIN xp_sources x USING(community_id,provider) WHERE s.community_id=? AND s.provider='telegram' AND x.enabled=1 AND x.external_id=s.external_id",(tid,)).fetchone()
            if not r:raise Problem(409,'Creator must enable Telegram tracking first')
            bot=self.unseal(tid,'telegram',r['secret'])
        v={'ok':True,'result':self.shared_tg('getMe')} if bot.get('shared') else self.request('https://api.telegram.org/bot'+bot['token']+'/getMe',form={});u=v.get('result',{}).get('username','')
        if not v.get('ok') or not re.fullmatch(r'[A-Za-z0-9_]{5,64}',u):raise Problem(502,'Telegram bot unavailable')
        code=secrets.token_urlsafe(24)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);c.execute('DELETE FROM xp_tg_codes WHERE expires<=? OR account_id=?',(now(),aid));c.execute('INSERT INTO xp_tg_codes VALUES(?,?,?,?)',(digest(code),aid,tid,now()+300))
        return {'url':'https://t.me/'+u+'?start='+code,'expires_in':300}
    def rules(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);items=data.get('items')
                if not isinstance(items,list) or len(items)!=4:raise Problem(400,'Provide all four platform rules')
                seen=set()
                for x in items:
                    if not isinstance(x,dict):raise Problem(400,'Invalid XP rule')
                    p=x.get('provider');v=[x.get(k) for k in ('points','cap','cooldown')]
                    if p not in PLATFORMS or p in seen or any(type(a) is not int for a in v) or not (0<=v[0]<=100 and 0<=v[1]<=10000 and 3<=v[2]<=120):raise Problem(400,'Invalid XP rule (points 0–100, cap 0–10000, cooldown 3–120 s)')
                    seen.add(p);c.execute('INSERT INTO xp_rules VALUES(?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET points=excluded.points,cap=excluded.cap,cooldown=excluded.cooldown',(tid,p,*v))
                self.audit(c,tid,aid,'xp.rules')
            else:self.require(c,aid,tid)
            rows={r['provider']:dict(r) for r in c.execute('SELECT provider,points,cap,cooldown FROM xp_rules WHERE community_id=?',(tid,))}
            return [rows.get(p,{'provider':p,'points':1,'cap':100,'cooldown':5}) for p in PLATFORMS]
    def leaderboard(self,aid,tid,m):
        m=month_value(m)
        with self.db() as c:
            self.require(c,aid,tid);rows=c.execute('''SELECT a.id,a.name,COALESCE(SUM(d.xp),0) xp FROM memberships m JOIN accounts a ON a.id=m.account_id LEFT JOIN xp_daily d ON d.community_id=m.community_id AND d.account_id=a.id AND substr(d.day,1,7)=? WHERE m.community_id=? GROUP BY a.id ORDER BY xp DESC,m.joined,a.id''',(m,tid)).fetchall();rewards={r['rank']:r['reward'] for r in c.execute('SELECT rank,reward FROM studio_rewards WHERE community_id=? AND month=?',(tid,m))}
            ranked=[dict(rank=i+1,name=r['name'],xp=r['xp'],me=r['id']==aid,reward=rewards.get(i+1,'') if r['xp']>0 else '') for i,r in enumerate(rows) if r['xp']>0];mine=next((x for x in ranked if x['me']),None)
            today=utc_day(now());progress={r['provider']:dict(r) for r in c.execute('SELECT provider,xp,messages FROM xp_daily WHERE community_id=? AND account_id=? AND day=?',(tid,aid,today))}
            return {'month':m,'top':ranked[:100],'me':mine,'today':progress}
    def analytics(self,aid,tid,m):
        m=month_value(m)
        with self.db() as c:
            self.require(c,aid,tid,True);rows={r['provider']:dict(r) for r in c.execute('SELECT provider,SUM(xp) xp,SUM(messages) messages,COUNT(DISTINCT account_id) members FROM xp_daily WHERE community_id=? AND substr(day,1,7)=? GROUP BY provider',(tid,m))}
        return [rows.get(p,dict(provider=p,xp=0,messages=0,members=0)) for p in PLATFORMS]
    def award(self,p,channel,uid,event,at,tid_hint=None,subscription=None,source_secret=None):
        # Only transport handlers call this method. No browser endpoint can award XP.
        if p not in PLATFORMS or not fresh(at) or not isinstance(event,str) or not 1<=len(event)<=200:return 0
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            s=c.execute('''SELECT x.* FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.provider=? AND x.external_id=? AND s.external_id=x.external_id AND x.enabled=1''',(p,str(channel))).fetchone()
            if not s or (tid_hint is not None and s['community_id']!=tid_hint) or (subscription is not None and s['subscription']!=subscription) or (source_secret is not None and s['secret']!=source_secret):return 0
            tid=s['community_id'];
            if now()-self.last_prune>3600:
                c.execute('DELETE FROM xp_events WHERE created<?',(now()-86400*2,));self.last_prune=now()
            c.execute('UPDATE xp_sources SET last_event=?,status=? WHERE community_id=? AND provider=?',(now(),'Receiving events',tid,p))
            r=c.execute('SELECT i.account_id FROM xp_identity i JOIN memberships m ON m.account_id=i.account_id WHERE i.provider=? AND i.external_id=? AND m.community_id=? AND NOT EXISTS(SELECT 1 FROM admin_account_blocks b WHERE b.account_id=i.account_id)',(p,str(uid),tid)).fetchone()
            if not r:return 0
            aid=r['account_id']
            if not c.execute('INSERT OR IGNORE INTO xp_events VALUES(?,?,?,?)',(tid,p,event,now())).rowcount:return 0
            rule=c.execute('SELECT points,cap,cooldown FROM xp_rules WHERE community_id=? AND provider=?',(tid,p)).fetchone();points,cap,cool=tuple(rule) if rule else (1,100,5)
            day=utc_day(at);old=c.execute('SELECT xp,messages,last_at FROM xp_daily WHERE community_id=? AND account_id=? AND provider=? AND day=?',(tid,aid,p,day)).fetchone();xp,count,last=tuple(old) if old else (0,0,0)
            if at-last<cool or points<=0 or xp>=cap:
                if hasattr(self,'engagement_activity'):self.engagement_activity(c,tid,aid,p,at,0)
                return 0
            grant=min(points,cap-xp)
            c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET xp=excluded.xp,messages=excluded.messages,last_at=excluded.last_at',(tid,aid,p,day,xp+grant,count+1,at))
            if hasattr(self,'engagement_activity'):self.engagement_activity(c,tid,aid,p,at,grant)
            return grant
    def sources(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid,True);rows={r['provider']:dict(r) for r in c.execute('SELECT provider,enabled,status,last_event FROM xp_sources WHERE community_id=?',(tid,))};linked={r['provider']:r['label'] for r in c.execute('SELECT provider,label FROM studio_connections WHERE community_id=?',(tid,))}
        return [dict(rows.get(p,dict(provider=p,enabled=0,status='Not activated',last_event=0)),linked=linked.get(p,''),gateway=self.discord_state if p=='discord' else '') for p in PLATFORMS]
    def source(self,aid,tid,p,enable,origin):
        if p not in PLATFORMS or type(enable) is not bool:raise Problem(400,'Invalid tracking setting')
        with self.source_lock:
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
                if not enable:
                    c.execute("UPDATE xp_sources SET enabled=0,status='Paused locally' WHERE community_id=? AND provider=?",(tid,p));return {'ok':True}
                r=c.execute('SELECT * FROM studio_connections WHERE community_id=? AND provider=?',(tid,p)).fetchone()
                if not r:raise Problem(409,'Connect the community platform first')
                ext=r['external_id'];old=c.execute('SELECT * FROM xp_sources WHERE community_id=? AND provider=?',(tid,p)).fetchone();sec=self.unseal(tid,'xp-'+p,old['secret'])['key'] if old and old['external_id']==ext else secrets.token_urlsafe(32)
                c.execute('INSERT INTO xp_sources VALUES(?,?,?,?,0,?,\'\',0) ON CONFLICT(community_id,provider) DO UPDATE SET external_id=excluded.external_id,secret=excluded.secret,enabled=0,status=excluded.status,subscription=CASE WHEN xp_sources.external_id=excluded.external_id THEN xp_sources.subscription ELSE \'\' END',(tid,p,ext,self.seal(tid,'xp-'+p,{'key':sec}),'Activating'))
            try:
                sub=''
                if p=='telegram':
                    bot=self.unseal(tid,p,r['secret'])
                    if bot.get('shared'):
                        bot_id,_=self.shared_tg_setup(origin)
                        if bot_id!=bot.get('bot_id'):raise Problem(409,'Reconnect Telegram: platform bot changed')
                        self.shared_tg_check_read_access(ext,bot_id)
                        sub='shared'
                    else:
                        base='https://api.telegram.org/bot'+bot['token']+'/';cb=origin+'/hooks/telegram/'+tid
                        info=self.request(base+'getWebhookInfo',form={})
                        if not info.get('ok'):raise Problem(502,'Telegram webhook check failed')
                        if info.get('result',{}).get('url') not in ('',None,cb):raise Problem(409,'Bot already has another webhook. Use a dedicated beta bot; no webhook changed.')
                        v=self.request(base+'setWebhook',form={'url':cb,'secret_token':sec,'allowed_updates':'["message"]','drop_pending_updates':'false'})
                        if not v.get('ok') or v.get('result') is not True:raise Problem(502,'Telegram webhook setup failed')
                elif p=='discord':
                    if not self.config.get('DISCORD_BOT_TOKEN'):raise Problem(503,'Set the dedicated DISCORD_BOT_TOKEN and install the bot in the server')
                    if self.discord_state!='Gateway connected' or ext not in self.discord_guild_ids:raise Problem(409,'Discord gateway not ready or bot not installed in this server. Install bot and retry.')
                elif p=='kick':
                    if self.config.get('KICK_ACTIVITY_ENABLED')!='1':raise Problem(503,'Configure the dedicated SaaS Kick webhook, then set KICK_ACTIVITY_ENABLED=1')
                    tokens=self.request('https://id.kick.com/oauth/token',form={'client_id':self.config['KICK_CLIENT_ID'],'client_secret':self.config['KICK_CLIENT_SECRET'],'grant_type':'client_credentials'});bearer=tokens['access_token'];url='https://api.kick.com/public/v1/events/subscriptions'
                    existing=self.json_api(url+'?'+urlencode({'broadcaster_user_id':ext}),bearer=bearer).get('data',[])
                    match=next((x for x in existing if str(x.get('broadcaster_user_id'))==ext and x.get('event')=='chat.message.sent' and str(x.get('version'))=='1'),None)
                    if match:sub=str(match.get('id') or match.get('subscription_id') or '')
                    else:
                        v=self.json_api(url,{'broadcaster_user_id':int(ext),'events':[{'name':'chat.message.sent','version':1}],'method':'webhook'},bearer=bearer)
                        items=v.get('data',[]);match=next((x for x in items if x.get('name')=='chat.message.sent' and not x.get('error')),None);sub=str((match or {}).get('subscription_id') or '')
                    if not sub:raise Problem(502,'Kick did not return a chat subscription ID')
                else:
                    cid=self.config['TWITCH_CLIENT_ID'];tokens=self.request('https://id.twitch.tv/oauth2/token',form={'client_id':cid,'client_secret':self.config['TWITCH_CLIENT_SECRET'],'grant_type':'client_credentials'});bearer=tokens['access_token'];url='https://api.twitch.tv/helix/eventsub/subscriptions';cb=origin+'/hooks/twitch/'+tid
                    # Reuse only a matching callback + unchanged secret previously created by this installation.
                    existing=[];cursor='';seen=set()
                    for _ in range(50):
                        query={'user_id':ext}
                        if cursor:query['after']=cursor
                        v=self.json_api(url+'?'+urlencode(query),bearer=bearer,client_id=cid);existing.extend(v.get('data',[]))
                        cursor=v.get('pagination',{}).get('cursor','')
                        if not cursor:break
                        if cursor in seen:raise Problem(502,'Twitch returned a repeated subscription cursor')
                        seen.add(cursor)
                    else:raise Problem(502,'Twitch subscription list too large; contact support')
                    match=next((x for x in existing if x.get('type')=='channel.chat.message' and x.get('condition')=={'broadcaster_user_id':ext,'user_id':ext} and x.get('transport',{}).get('callback')==cb and x.get('status') in ('enabled','webhook_callback_verification_pending') and old and old['external_id']==ext and x.get('id')==old['subscription']),None)
                    if match:sub=match['id']
                    else:
                        v=self.json_api(url,{'type':'channel.chat.message','version':'1','condition':{'broadcaster_user_id':ext,'user_id':ext},'transport':{'method':'webhook','callback':cb,'secret':sec}},bearer=bearer,client_id=cid);items=v.get('data',[]);sub=str(items[0].get('id','')) if items else ''
                    if not sub:raise Problem(502,'Twitch subscription missing; reconnect to grant chat access')
                with self.db() as c:
                    c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
                    if not c.execute('SELECT 1 FROM studio_connections WHERE community_id=? AND provider=? AND external_id=? AND secret=?',(tid,p,ext,r['secret'])).fetchone():raise Problem(409,'Connection changed during activation; retry')
                    c.execute('UPDATE xp_sources SET enabled=1,status=?,subscription=? WHERE community_id=? AND provider=?',('Waiting for first event',sub,tid,p));self.audit(c,tid,aid,'xp.enable.'+p)
                return {'ok':True}
            except Exception as e:
                with self.db() as c:c.execute('UPDATE xp_sources SET enabled=0,status=? WHERE community_id=? AND provider=?',(str(e) if isinstance(e,Problem) else 'Activation failed; check app credentials',tid,p))
                if isinstance(e,Problem):raise
                raise Problem(502,'Activation failed; check app credentials') from None
    def hook_source(self,tid,p):
        with self.db() as c:
            r=c.execute('SELECT x.*,s.secret AS connection_secret FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.community_id=? AND x.provider=? AND x.external_id=s.external_id',(tid,p)).fetchone()
            if not r:raise Problem(404,'Source not found')
            return dict(r),self.unseal(tid,'xp-'+p,r['secret'])['key']
    def telegram_hook(self,tid,headers,body):
        r,key=self.hook_source(tid,'telegram')
        if self.unseal(tid,'telegram',r['connection_secret']).get('shared'):raise Problem(404,'Source not found')
        if not hmac.compare_digest(headers.get('X-Telegram-Bot-Api-Secret-Token',''),key):raise Problem(403,'Invalid webhook signature')
        if not r['enabled']:return
        m=body.get('message') or {};u=m.get('from') or {};chat=m.get('chat') or {};at=timestamp(m.get('date'));text=m.get('text') or ''
        if u.get('is_bot') or not u.get('id') or not fresh(at):return
        if chat.get('type')=='private' and str(chat.get('id'))==str(u['id']) and re.fullmatch(r'/start [A-Za-z0-9_-]{20,100}',text):
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');active=c.execute("SELECT 1 FROM xp_sources x JOIN studio_connections s USING(community_id,provider) WHERE x.community_id=? AND x.provider='telegram' AND x.enabled=1 AND x.secret=? AND s.secret=? AND x.external_id=s.external_id",(tid,r['secret'],r['connection_secret'])).fetchone()
                if not active:return
                code=c.execute('SELECT * FROM xp_tg_codes WHERE code_hash=? AND community_id=? AND expires>?',(digest(text.split()[1]),tid,now())).fetchone()
                if not code:return
                self.require(c,code['account_id'],tid);self.save_identity(c,code['account_id'],'telegram',u['id'],u.get('username') or u.get('first_name') or 'Telegram user');c.execute('DELETE FROM xp_tg_codes WHERE code_hash=?',(code['code_hash'],))
            # Best-effort private acknowledgement; link was already committed.
            try:
                bot=self.unseal(tid,'telegram',r['connection_secret']);self.request('https://api.telegram.org/bot'+bot['token']+'/sendMessage',form={'chat_id':u['id'],'text':'TALK2ME linked. Return to the app and refresh activity.'})
            except Exception:pass
            return
        if str(chat.get('id'))!=r['external_id'] or chat.get('type') not in ('group','supergroup') or m.get('sender_chat') or not isinstance(text,str) or not text.strip() or text.startswith('/'):return
        if m.get('message_id') is not None:self.award('telegram',r['external_id'],u['id'],str(m['message_id']),at,tid,source_secret=r['secret'])
    def twitch_hook(self,tid,headers,raw,body):
        r,key=self.hook_source(tid,'twitch');mid=headers.get('Twitch-Eventsub-Message-Id','');ts=headers.get('Twitch-Eventsub-Message-Timestamp','');kind=headers.get('Twitch-Eventsub-Message-Type','');sig=headers.get('Twitch-Eventsub-Message-Signature','')
        expected='sha256='+hmac.new(key.encode(),mid.encode()+ts.encode()+raw,hashlib.sha256).hexdigest()
        if not mid or not fresh(timestamp(ts)) or not hmac.compare_digest(sig,expected):raise Problem(403,'Invalid webhook signature')
        sub=body.get('subscription') or {};cond=sub.get('condition') or {};ext=r['external_id']
        if sub.get('type')!='channel.chat.message' or cond.get('broadcaster_user_id')!=ext or cond.get('user_id')!=ext:raise Problem(403,'Subscription mismatch')
        if kind=='webhook_callback_verification':
            ch=body.get('challenge');return ch if isinstance(ch,str) and len(ch)<=1024 else ''
        if not r['enabled'] or sub.get('id')!=r['subscription']:return None
        if kind=='revocation':
            with self.db() as c:c.execute("UPDATE xp_sources SET enabled=0,status='Twitch authorization revoked; reconnect' WHERE community_id=? AND provider='twitch' AND subscription=?",(tid,r['subscription']))
        elif kind=='notification':
            e=body.get('event') or {};text=(e.get('message') or {}).get('text','')
            if e.get('broadcaster_user_id')==ext and e.get('chatter_user_id') and e.get('message_id') and isinstance(text,str) and text.strip() and not e.get('source_broadcaster_user_id'):
                if hasattr(self,'capture_stream_chat'):
                    try:
                        if self.capture_stream_chat('twitch',ext,e['chatter_user_id'],e['message_id'],timestamp(ts),text,r['subscription'],e.get('chatter_user_name') or e.get('chatter_user_login'),[b.get('set_id','') for b in e.get('badges',[]) if isinstance(b,dict)],e.get('color','')):return None
                    except Exception as exc:print('Chat capture:',type(exc).__name__,flush=True)
                if text.startswith('!') and hasattr(self,'widget_chat'):self.widget_chat('twitch',ext,e['chatter_user_id'],e['message_id'],timestamp(ts),text,r['subscription'])
                elif not text.startswith(('!','/')):self.award('twitch',ext,e['chatter_user_id'],e['message_id'],timestamp(ts),tid,r['subscription'],r['secret'])
        return None
    def kick_hook(self,headers,raw,body):
        mid=headers.get('Kick-Event-Message-Id','');ts=headers.get('Kick-Event-Message-Timestamp','');sig=headers.get('Kick-Event-Signature','');sub=headers.get('Kick-Event-Subscription-Id','')
        if not mid or not sub or not fresh(timestamp(ts)) or not sig:raise Problem(403,'Invalid webhook signature')
        try:
            with self.key_lock:
                if self.kick_key is None or now()-self.kick_key_time>3600:
                    v=self.request('https://api.kick.com/public/v1/public-key');pem=v.get('data',{}).get('public_key');self.kick_key=serialization.load_pem_public_key(pem.encode());self.kick_key_time=now()
                key=self.kick_key
            key.verify(base64.b64decode(sig,validate=True),mid.encode()+b'.'+ts.encode()+b'.'+raw,padding.PKCS1v15(),hashes.SHA256())
        except Exception:raise Problem(403,'Invalid Kick signature') from None
        if headers.get('Kick-Event-Type')!='chat.message.sent' or headers.get('Kick-Event-Version')!='1':
            if hasattr(self,'kick_alert_verified'):self.kick_alert_verified(headers,body)
            return
        sender=body.get('sender') or {};ch=body.get('broadcaster') or {};text=body.get('content','')
        if sender.get('user_id') and ch.get('user_id') and body.get('message_id') and not sender.get('is_anonymous') and isinstance(text,str) and text.strip():
            at=timestamp(body.get('created_at')) or timestamp(ts)
            if hasattr(self,'capture_stream_chat'):
                try:
                    identity=sender.get('identity') or {}
                    if self.capture_stream_chat('kick',ch['user_id'],sender['user_id'],str(body['message_id']),at,text,sub,sender.get('username') or sender.get('name'),[b.get('type','') for b in identity.get('badges',[]) if isinstance(b,dict)],identity.get('username_color',''),bool(sender.get('is_bot'))):return
                except Exception as exc:print('Chat capture:',type(exc).__name__,flush=True)
            if not sender.get('is_bot') and hasattr(self,'live_chat'):self.live_chat(ch['user_id'],sender['user_id'],str(body['message_id']),at,text,sub,sender.get('username') or sender.get('name') or '')
            if text.startswith('!') and not sender.get('is_bot') and hasattr(self,'widget_chat'):self.widget_chat('kick',ch['user_id'],sender['user_id'],str(body['message_id']),at,text,sub)
            elif not sender.get('is_bot') and not text.startswith(('!','/')):self.award('kick',ch['user_id'],sender['user_id'],str(body['message_id']),at,subscription=sub)
    def discord_snapshot(self,client):
        # Called on the Discord event loop; publish only a complete snapshot.
        identity={'id':str(client.user.id),'name':str(client.user.name),'application_id':str(client.application_id)}
        details={}
        for g in client.guilds:
            channels=list(g.text_channels)
            member=g.me
            visible=sum(1 for ch in channels if ch.permissions_for(member).view_channel) if member is not None else None
            details[str(g.id)]={'id':str(g.id),'name':g.name,'text_channels':len(channels),'visible_text_channels':visible if not g.unavailable else None}
        self.discord_identity=identity;self.discord_details=details;self.discord_guild_ids=set(details)

    def start_discord(self):
        token=self.config.get('DISCORD_BOT_TOKEN')
        if not token:return
        self.discord_state='Connecting'
        def worker():
            try:
                import discord
                intents=discord.Intents.none();intents.guilds=True;intents.guild_messages=True
                client=discord.Client(intents=intents)
                import asyncio
                refresh_task=None
                async def refresh_details():
                    while not client.is_closed():
                        await asyncio.sleep(10)
                        if client.is_ready() and self.discord_state=='Gateway connected':
                            try:self.discord_snapshot(client)
                            except Exception as exc:print('Discord diagnostics refresh: '+type(exc).__name__,flush=True)
                @client.event
                async def on_ready():
                    nonlocal refresh_task
                    # Bot token must belong to the same application used by OAuth/install.
                    expected=str(self.config.get('DISCORD_CLIENT_ID',''))
                    if not expected or str(client.application_id)!=expected:
                        self.discord_guild_ids=set();self.discord_state='Bot token / Client ID mismatch'
                        print('Discord bot application does not match configured Client ID',flush=True)
                        await client.close();return
                    self.discord_snapshot(client);self.discord_state='Gateway connected'
                    if refresh_task is None or refresh_task.done():refresh_task=asyncio.create_task(refresh_details())
                    print('Discord activity gateway connected: bot '+self.discord_identity['id'],flush=True)
                @client.event
                async def on_guild_join(g):self.discord_snapshot(client)
                @client.event
                async def on_guild_remove(g):self.discord_snapshot(client)
                @client.event
                async def on_resumed():
                    if str(client.application_id)==str(self.config.get('DISCORD_CLIENT_ID','')):
                        self.discord_snapshot(client);self.discord_state='Gateway connected'
                @client.event
                async def on_disconnect():
                    if self.discord_state!='Bot token / Client ID mismatch':self.discord_state='Gateway disconnected'
                @client.event
                async def on_message(m):
                    if self.discord_state!='Gateway connected' or not m.guild or str(m.guild.id) not in self.discord_guild_ids or m.author.bot or m.webhook_id or m.type not in (discord.MessageType.default,discord.MessageType.reply):return
                    import asyncio
                    await asyncio.to_thread(self.award,'discord',str(m.guild.id),str(m.author.id),str(m.id),int(m.created_at.timestamp()))
                self.discord_state='Connecting';client.run(token,log_handler=None)
            except Exception as exc:
                self.discord_guild_ids=set();self.discord_state='Gateway failed; verify dedicated bot token and permissions';print('Discord activity gateway stopped: '+type(exc).__name__,flush=True)
        threading.Thread(target=worker,daemon=True,name='discord-activity').start()

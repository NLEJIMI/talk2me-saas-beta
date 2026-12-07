"""Additive, tenant-scoped studio storage. No legacy Mybet database access."""
import base64, io, json, os, re, secrets, sqlite3, hashlib
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from cryptography.fernet import Fernet, InvalidToken
from PIL import Image, ImageOps
from platform_db import Platform, Problem, clean, now, digest

SCHEMA='''
CREATE TABLE IF NOT EXISTS studio_brand(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, tagline TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS studio_images(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, kind TEXT CHECK(kind IN ('logo','banner')), image BLOB NOT NULL, PRIMARY KEY(community_id,kind));
CREATE TABLE IF NOT EXISTS studio_rewards(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, month TEXT NOT NULL, rank INTEGER CHECK(rank BETWEEN 1 AND 100), reward TEXT NOT NULL, PRIMARY KEY(community_id,month,rank));
CREATE TABLE IF NOT EXISTS studio_live(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, token TEXT NOT NULL UNIQUE, title TEXT NOT NULL DEFAULT 'Live giveaway', message TEXT NOT NULL DEFAULT '', visible INTEGER NOT NULL DEFAULT 0, winner TEXT NOT NULL DEFAULT '', participants TEXT NOT NULL DEFAULT '[]', draw_id INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS studio_draws(id INTEGER PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, winner TEXT NOT NULL, entries INTEGER NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS studio_connections(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, provider TEXT NOT NULL, external_id TEXT NOT NULL, label TEXT NOT NULL, secret BLOB NOT NULL, updated INTEGER NOT NULL, PRIMARY KEY(community_id,provider), UNIQUE(provider,external_id));
CREATE TABLE IF NOT EXISTS studio_oauth(state_hash TEXT PRIMARY KEY, community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL, session_hash TEXT NOT NULL, provider TEXT NOT NULL, verifier TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS studio_discord_pending(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT NOT NULL, session_hash TEXT NOT NULL, secret BLOB NOT NULL, expires INTEGER NOT NULL);
'''
PROVIDERS={
 'kick':('https://id.kick.com/oauth/authorize','https://id.kick.com/oauth/token','user:read channel:read chat:write'),
 'discord':('https://discord.com/oauth2/authorize','https://discord.com/api/oauth2/token','identify guilds'),
 'twitch':('https://id.twitch.tv/oauth2/authorize','https://id.twitch.tv/oauth2/token','user:read:chat user:bot channel:bot')}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def external(url,form=None,bearer=None,client_id=None):
    headers={'Accept':'application/json','User-Agent':'TALK2ME-Studio/2.1'}
    if bearer:headers['Authorization']='Bearer '+bearer
    if client_id:headers['Client-Id']=client_id
    body=None
    if form is not None:body=urlencode(form).encode();headers['Content-Type']='application/x-www-form-urlencoded'
    try:
        with build_opener(NoRedirect()).open(Request(url,data=body,headers=headers),timeout=10) as r:
            raw=r.read(1024*1024+1)
            if len(raw)>1024*1024:raise ValueError()
            return json.loads(raw)
    except Exception:raise Problem(502,'Provider request failed. Check permissions and credentials, then retry.') from None

def month_value(m):
    if not isinstance(m,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',m):raise Problem(400,'Use month YYYY-MM')
    return m

def names(v):
    if not isinstance(v,str) or len(v)>12000:raise Problem(400,'Invalid participant list')
    out=[]; seen=set()
    for line in v.splitlines():
        n=line.strip()
        if not n:continue
        if len(n)>60 or any(ord(x)<32 for x in n):raise Problem(400,'Participant names must be 1–60 characters')
        if n.casefold() not in seen:out.append(n);seen.add(n.casefold())
    if len(out)>200:raise Problem(400,'Maximum 200 participants')
    return out

class StudioPlatform(Platform):
    def __init__(self,path,config=None,request=None):
        super().__init__(path);self.config=os.environ if config is None else config;self.request=request or external
        self.vault=None
        if self.config.get('STUDIO_ENCRYPTION_KEY'):
            try:self.vault=Fernet(self.config['STUDIO_ENCRYPTION_KEY'].encode())
            except Exception:print('Studio integration encryption key invalid; connections disabled',flush=True)
        with self.db() as c:
            c.executescript(SCHEMA);c.execute('DELETE FROM studio_oauth WHERE expires<=?',(now(),));c.execute('DELETE FROM studio_discord_pending WHERE expires<=?',(now(),))
    def community(self,aid,tid):
        result=super().community(aid,tid)
        with self.db() as c:
            self.require(c,aid,tid)
            r=c.execute('SELECT tagline FROM studio_brand WHERE community_id=?',(tid,)).fetchone()
            result['tagline']=r['tagline'] if r else ''
            result['images']=[r['kind'] for r in c.execute('SELECT kind FROM studio_images WHERE community_id=?',(tid,))]
        return result
    def brand(self,aid,tid,data):
        description=clean(data.get('description'),0,500,'description'); color=clean(data.get('color'),7,7,'color');tagline=clean(data.get('tagline',''),0,120,'tagline');name=clean(data.get('name'),2,80,'name')
        if not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise Problem(400,'Invalid color')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            c.execute('UPDATE communities SET name=? WHERE id=?',(name,tid));c.execute('UPDATE community_settings SET description=?,color=? WHERE community_id=?',(description,color,tid));c.execute('INSERT INTO studio_brand VALUES(?,?) ON CONFLICT(community_id) DO UPDATE SET tagline=excluded.tagline',(tid,tagline));self.audit(c,tid,aid,'brand.update')
        return self.community(aid,tid)
    def image(self,aid,tid,kind,data=None):
        if kind not in ('logo','banner'):raise Problem(404,'Image not found')
        if data is None:
            with self.db() as c:
                self.require(c,aid,tid);r=c.execute('SELECT image FROM studio_images WHERE community_id=? AND kind=?',(tid,kind)).fetchone()
                if not r:raise Problem(404,'Image not found')
                return r['image']
        with self.db() as c:self.require(c,aid,tid,True)
        raw=data.get('image');img=None
        if raw is not None:
            try:
                if not isinstance(raw,str) or len(raw)>1_400_000:raise ValueError()
                b=base64.b64decode(raw,validate=True)
                with Image.open(io.BytesIO(b)) as im:
                    if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>12_000_000:raise ValueError()
                    im=ImageOps.exif_transpose(im).convert('RGBA' if kind=='logo' else 'RGB');im.thumbnail((512,512) if kind=='logo' else (1600,600));out=io.BytesIO();im.save(out,format='PNG' if kind=='logo' else 'JPEG',quality=86);img=out.getvalue()
            except Exception:raise Problem(400,'Upload a valid PNG, JPEG or WebP under 1 MB / 12 MP') from None
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if img is None:c.execute('DELETE FROM studio_images WHERE community_id=? AND kind=?',(tid,kind))
            else:c.execute('INSERT INTO studio_images VALUES(?,?,?) ON CONFLICT(community_id,kind) DO UPDATE SET image=excluded.image',(tid,kind,img))
            self.audit(c,tid,aid,'image.'+kind)
        return {'ok':True}
    def rewards(self,aid,tid,month,data=None):
        month=month_value(month)
        with self.db() as c:
            if data is not None:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);items=data.get('items')
                if not isinstance(items,list) or len(items)>100:raise Problem(400,'Invalid rewards')
                rows=[];seen=set()
                for item in items:
                    if not isinstance(item,dict) or type(item.get('rank')) is not int or not 1<=item['rank']<=100 or item['rank'] in seen:raise Problem(400,'Invalid or duplicate rank')
                    seen.add(item['rank']);rows.append((tid,month,item['rank'],clean(item.get('reward'),1,180,'reward')))
                c.execute('DELETE FROM studio_rewards WHERE community_id=? AND month=?',(tid,month));c.executemany('INSERT INTO studio_rewards VALUES(?,?,?,?)',rows);self.audit(c,tid,aid,'rewards.update')
            else:self.require(c,aid,tid)
            return [dict(r) for r in c.execute('SELECT rank,reward FROM studio_rewards WHERE community_id=? AND month=? ORDER BY rank',(tid,month))]
    def reward_plans(self,aid,tid):
        """Owner-only index of configured current/future manual ranking prizes."""
        from datetime import datetime, timezone
        current=datetime.now(timezone.utc).strftime('%Y-%m')
        with self.db() as c:
            self.require(c,aid,tid,True)
            rows=c.execute('SELECT month,rank,reward FROM studio_rewards WHERE community_id=? AND month>=? ORDER BY month,rank',(tid,current))
            plans={}
            for r in rows:plans.setdefault(r['month'],[]).append(dict(rank=r['rank'],reward=r['reward']))
            return dict(month=current,plans=[dict(month=m,items=items) for m,items in plans.items()])
    def overview(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid,True)
            return {k:c.execute(sql,(tid,)).fetchone()[0] for k,sql in {'members':'SELECT COUNT(*) FROM memberships WHERE community_id=?','connections':'SELECT COUNT(*) FROM studio_connections WHERE community_id=?','draws':'SELECT COUNT(*) FROM studio_draws WHERE community_id=?','rewards':'SELECT COUNT(*) FROM studio_rewards WHERE community_id=?'}.items()}
    def live(self,aid,tid,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            c.execute('INSERT OR IGNORE INTO studio_live(community_id,token) VALUES(?,?)',(tid,secrets.token_urlsafe(32)))
            r=c.execute('SELECT * FROM studio_live WHERE community_id=?',(tid,)).fetchone()
            if data is not None:
                action=data.get('action')
                if action=='save':
                    title=clean(data.get('title'),1,100,'title');message=clean(data.get('message'),0,180,'message');p=names(data.get('participants'))
                    c.execute('UPDATE studio_live SET title=?,message=?,participants=?,winner=?,visible=0 WHERE community_id=?',(title,message,json.dumps(p,ensure_ascii=False),'',tid))
                elif action=='draw':
                    p=json.loads(r['participants'])
                    if not p:raise Problem(400,'Add participants first')
                    winner=secrets.choice(p);c.execute('INSERT INTO studio_draws(community_id,winner,entries,created) VALUES(?,?,?,?)',(tid,winner,len(p),now()));c.execute('UPDATE studio_live SET winner=?,visible=1,draw_id=draw_id+1 WHERE community_id=?',(winner,tid))
                elif action in ('show','hide','reset','rotate'):
                    if action=='show':c.execute('UPDATE studio_live SET visible=1 WHERE community_id=?',(tid,))
                    if action=='hide':c.execute('UPDATE studio_live SET visible=0 WHERE community_id=?',(tid,))
                    if action=='reset':c.execute("UPDATE studio_live SET visible=0,winner='',participants='[]' WHERE community_id=?",(tid,))
                    if action=='rotate':c.execute('UPDATE studio_live SET token=?,visible=0 WHERE community_id=?',(secrets.token_urlsafe(32),tid))
                else:raise Problem(400,'Unknown live action')
                self.audit(c,tid,aid,'live.'+action)
            r=dict(c.execute('SELECT * FROM studio_live WHERE community_id=?',(tid,)).fetchone());r['participants']=json.loads(r['participants']);r['history']=[dict(x) for x in c.execute('SELECT winner,entries,created FROM studio_draws WHERE community_id=? ORDER BY id DESC LIMIT 20',(tid,))];return r
    def overlay(self,token):
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(404,'Overlay not found')
        with self.db() as c:
            r=c.execute('SELECT l.visible,l.title,l.message,l.winner,l.draw_id,t.name,s.color FROM studio_live l JOIN communities t ON t.id=l.community_id JOIN community_settings s ON s.community_id=t.id WHERE l.token=?',(token,)).fetchone()
            if not r:raise Problem(404,'Overlay not found')
            return dict(r) if r['visible'] else {'visible':0}
    def configured(self,provider):return bool(self.vault and (provider=='telegram' or (self.config.get(provider.upper()+'_CLIENT_ID') and self.config.get(provider.upper()+'_CLIENT_SECRET'))))
    def seal(self,tid,provider,data):
        if not self.vault:raise Problem(503,'Platform encryption key not configured')
        return self.vault.encrypt(json.dumps([tid,provider,data]).encode())
    def unseal(self,tid,provider,data):
        try:
            t,p,v=json.loads(self.vault.decrypt(data))
            if t!=tid or p!=provider:raise ValueError('Credential context mismatch')
            return v
        except Exception:raise Problem(503,'Stored authorization cannot be decrypted; reconnect') from None
    def connections(self,aid,tid,session=''):
        with self.db() as c:
            self.require(c,aid,tid,True)
            rows={r['provider']:dict(r) for r in c.execute('SELECT provider,external_id,label,updated FROM studio_connections WHERE community_id=?',(tid,))}
            pending=c.execute('SELECT secret FROM studio_discord_pending WHERE community_id=? AND account_id=? AND session_hash=? AND expires>?',(tid,aid,digest(session),now())).fetchone(); choices=[]
            if pending and self.vault:
                try:choices=self.unseal(tid,'discord-pending',pending['secret'])['guilds']
                except Problem:pass
            return {'providers':[dict(rows.get(p,{}),provider=p,configured=self.configured(p)) for p in ('kick','discord','telegram','twitch')],'discord_guilds':choices,'discord_client_id':self.config.get('DISCORD_CLIENT_ID','') if self.configured('discord') else ''}
    def save_connection(self,c,aid,tid,provider,ext,label,secret):
        self.require(c,aid,tid,True)
        try:c.execute('INSERT INTO studio_connections VALUES(?,?,?,?,?,?) ON CONFLICT(community_id,provider) DO UPDATE SET external_id=excluded.external_id,label=excluded.label,secret=excluded.secret,updated=excluded.updated',(tid,provider,ext,label,self.seal(tid,provider,secret),now()))
        except sqlite3.IntegrityError:raise Problem(409,'This channel or server is already linked to another community') from None
        self.audit(c,tid,aid,'connection.'+provider)
    def creator_oauth_scope(self,provider):return PROVIDERS[provider][2]
    def oauth_start(self,aid,tid,session,provider,origin):
        if provider not in PROVIDERS or not self.configured(provider):raise Problem(503,'Provider not configured by platform owner')
        state='c_'+secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48);challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);c.execute('DELETE FROM studio_oauth WHERE expires<=? OR (community_id=? AND provider=?)',(now(),tid,provider));c.execute('DELETE FROM studio_discord_pending WHERE expires<=?',(now(),));c.execute('INSERT INTO studio_oauth VALUES(?,?,?,?,?,?,?)',(digest(state),tid,aid,digest(session),provider,verifier,now()+600))
        params={'client_id':self.config[provider.upper()+'_CLIENT_ID'],'redirect_uri':origin+'/oauth/'+provider+'/callback','response_type':'code','scope':self.creator_oauth_scope(provider),'state':state,'code_challenge':challenge,'code_challenge_method':'S256'}
        if provider=='twitch':params['force_verify']='true'
        return {'url':PROVIDERS[provider][0]+'?'+urlencode(params)}
    def oauth_finish(self,aid,session,provider,state,code,origin):
        if provider not in PROVIDERS or not self.configured(provider):raise Problem(503,'Provider unavailable')
        state=clean(state,20,128,'state');code=clean(code,1,4096,'code')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM studio_oauth WHERE state_hash=? AND provider=? AND account_id=? AND session_hash=? AND expires>?',(digest(state),provider,aid,digest(session),now())).fetchone()
            if not r:raise Problem(403,'Authorization expired or session mismatch. Start again.')
            tid=r['community_id'];self.require(c,aid,tid,True);c.execute('DELETE FROM studio_oauth WHERE state_hash=?',(digest(state),))
        tokens=self.request(PROVIDERS[provider][1],form={'client_id':self.config[provider.upper()+'_CLIENT_ID'],'client_secret':self.config[provider.upper()+'_CLIENT_SECRET'],'grant_type':'authorization_code','redirect_uri':origin+'/oauth/'+provider+'/callback','code':code,'code_verifier':r['verifier']})
        if not isinstance(tokens,dict) or not isinstance(tokens.get('access_token'),str) or not tokens['access_token']:raise Problem(502,'Provider did not return authorization')
        bearer=tokens['access_token']
        if provider=='kick':
            channels=self.request('https://api.kick.com/public/v1/channels',bearer=bearer).get('data',[])
            if len(channels)!=1 or not channels[0].get('broadcaster_user_id') or not channels[0].get('slug'):raise Problem(400,'No authenticated Kick channel found')
            ch=channels[0]
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.save_connection(c,aid,tid,provider,str(ch['broadcaster_user_id']),str(ch['slug']),tokens)
        elif provider=='twitch':
            # Creator grants chat access; app access token is used by EventSub; no persistent user token.
            client_id=self.config['TWITCH_CLIENT_ID']
            verified=self.request('https://id.twitch.tv/oauth2/validate',bearer=bearer)
            if not isinstance(verified,dict) or verified.get('client_id')!=client_id or not verified.get('user_id'):
                raise Problem(400,'Twitch authorization could not be verified')
            payload=self.request('https://api.twitch.tv/helix/users',bearer=bearer,client_id=client_id)
            users=payload.get('data',[]) if isinstance(payload,dict) else []
            if not isinstance(users,list) or len(users)!=1 or not isinstance(users[0],dict):raise Problem(400,'No authenticated Twitch channel found')
            ch=users[0]; ext=str(ch.get('id','')); login=ch.get('login')
            if not re.fullmatch(r'[0-9]+',ext) or ext!=str(verified['user_id']) or not isinstance(login,str) or not re.fullmatch(r'[A-Za-z0-9_]{1,25}',login):raise Problem(400,'Twitch channel identity mismatch')
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.save_connection(c,aid,tid,provider,ext,login,{'identity_verified':True,'verified_at':now()})
        else:
            guilds=self.discord_guilds(bearer)
            with self.db() as c:
                c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);c.execute('INSERT INTO studio_discord_pending VALUES(?,?,?,?,?) ON CONFLICT(community_id) DO UPDATE SET account_id=excluded.account_id,session_hash=excluded.session_hash,secret=excluded.secret,expires=excluded.expires',(tid,aid,digest(session),self.seal(tid,'discord-pending',{'tokens':tokens,'guilds':guilds}),now()+600))
        return tid
    def discord_guilds(self,bearer):
        rows=self.request('https://discord.com/api/v10/users/@me/guilds',bearer=bearer)
        if not isinstance(rows,list):raise Problem(502,'Discord did not return servers')
        return [{'id':str(g['id']),'name':str(g['name'])} for g in rows if g.get('owner') or int(g.get('permissions','0')) & (8|32)]
    def discord_select(self,aid,tid,session,guild):
        guild=clean(guild,1,32,'server ID')
        with self.db() as c:
            self.require(c,aid,tid,True);r=c.execute('SELECT * FROM studio_discord_pending WHERE community_id=? AND account_id=? AND session_hash=? AND expires>?',(tid,aid,digest(session),now())).fetchone()
            if not r:raise Problem(400,'Authorize Discord again')
            payload=self.unseal(tid,'discord-pending',r['secret'])
        rows=self.discord_guilds(payload['tokens']['access_token']);match=next((x for x in rows if x['id']==guild),None)
        if not match:raise Problem(403,'Manage Server permission required')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if not c.execute('DELETE FROM studio_discord_pending WHERE community_id=? AND secret=? AND expires>?',(tid,r['secret'],now())).rowcount:raise Problem(409,'Authorization changed; retry')
            self.save_connection(c,aid,tid,'discord',guild,match['name'],payload['tokens'])
        return {'ok':True}
    def telegram(self,aid,tid,data):
        with self.db() as c:self.require(c,aid,tid,True)
        if not self.configured('telegram'):raise Problem(503,'Platform encryption key not configured')
        token=clean(data.get('token'),20,150,'bot token');chat=clean(data.get('chat'),2,80,'chat ID')
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token) or not re.fullmatch(r'(?:-?[0-9]+|@[A-Za-z0-9_]+)',chat):raise Problem(400,'Invalid bot token or chat ID')
        def tg(method,form):
            hints={'getMe':'Telegram bot verification failed. Check the BotFather token and retry.','getChat':'Telegram group lookup failed. Check the group @username or numeric chat ID and that the bot has been added.','getChatMember':'Telegram bot membership lookup failed. Check that the bot is an administrator in this group.'}
            try:
                v=self.request('https://api.telegram.org/bot'+token+'/'+method,form=form)
                if not v.get('ok') or 'result' not in v:raise Problem(400,'Telegram rejected the request')
                return v['result']
            except Problem as e:raise Problem(e.status,hints[method]) from None
        bot=tg('getMe',{});group=tg('getChat',{'chat_id':chat});member=tg('getChatMember',{'chat_id':group['id'],'user_id':bot['id']})
        if not bot.get('is_bot') or group.get('type') not in ('group','supergroup') or member.get('status')!='administrator':raise Problem(400,'Add the dedicated bot as an administrator in your Telegram group')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            for r in c.execute("SELECT community_id,secret FROM studio_connections WHERE provider='telegram' AND community_id<>?",(tid,)):
                if self.unseal(r['community_id'],'telegram',r['secret']).get('bot_id')==str(bot['id']):raise Problem(409,'Use a dedicated bot for each community')
            self.save_connection(c,aid,tid,'telegram',str(group['id']),str(group.get('title','Telegram group')),{'token':token,'bot_id':str(bot['id'])})
        return {'ok':True}
    def disconnect(self,aid,tid,provider):
        if provider not in ('kick','discord','telegram','twitch'):raise Problem(400,'Invalid provider')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);c.execute('DELETE FROM studio_connections WHERE community_id=? AND provider=?',(tid,provider));c.execute('DELETE FROM studio_oauth WHERE community_id=? AND provider=?',(tid,provider))
            if provider=='discord':c.execute('DELETE FROM studio_discord_pending WHERE community_id=?',(tid,))
            self.audit(c,tid,aid,'connection.remove.'+provider)
        return {'ok':True}

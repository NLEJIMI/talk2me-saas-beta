"""Tenant-scoped missions and contests. No external provider calls."""
import json, hashlib, hmac, secrets, uuid, re, base64, io
from PIL import Image, ImageOps
from urllib.parse import urlsplit
from datetime import datetime, timezone, timedelta
from platform_db import Problem, clean, now
from activity import ActivityPlatform, utc_day

SCHEMA='''
CREATE TABLE IF NOT EXISTS mission_defs (
 id TEXT PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, xp INTEGER NOT NULL,
 start_day TEXT NOT NULL, end_day TEXT NOT NULL, options TEXT NOT NULL, answer INTEGER,
 code_hash TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS mission_tenant ON mission_defs(community_id,archived,start_day,end_day);
CREATE TABLE IF NOT EXISTS mission_claims (
 mission_id TEXT NOT NULL REFERENCES mission_defs(id) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 period TEXT NOT NULL, choice INTEGER, xp INTEGER NOT NULL, created INTEGER NOT NULL,
 PRIMARY KEY(mission_id,account_id,period));
CREATE TABLE IF NOT EXISTS contest_defs (
 id TEXT PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
 title TEXT NOT NULL, description TEXT NOT NULL, prize TEXT NOT NULL, visibility TEXT NOT NULL,
 start_day TEXT NOT NULL, end_day TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS contest_tenant ON contest_defs(community_id,archived,start_day,end_day);
CREATE TABLE IF NOT EXISTS contest_artwork (
 contest_id TEXT PRIMARY KEY REFERENCES contest_defs(id) ON DELETE CASCADE,
 desktop BLOB, mobile BLOB, enabled INTEGER NOT NULL DEFAULT 1,
 featured INTEGER NOT NULL DEFAULT 1, carousel INTEGER NOT NULL DEFAULT 0,
 focal TEXT NOT NULL DEFAULT 'center');
CREATE TABLE IF NOT EXISTS contest_destinations (
 contest_id TEXT PRIMARY KEY REFERENCES contest_defs(id) ON DELETE CASCADE,
 url TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contest_prizes (
 contest_id TEXT NOT NULL REFERENCES contest_defs(id) ON DELETE CASCADE,
 rank INTEGER NOT NULL CHECK(rank BETWEEN 1 AND 100), reward TEXT NOT NULL, PRIMARY KEY(contest_id,rank));
CREATE TABLE IF NOT EXISTS contest_entries (
 contest_id TEXT NOT NULL REFERENCES contest_defs(id) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 submission TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(contest_id,account_id));
CREATE TABLE IF NOT EXISTS contest_winners (
 contest_id TEXT NOT NULL, account_id TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0,
 created INTEGER NOT NULL, delivered_at INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(contest_id,account_id), FOREIGN KEY(contest_id,account_id) REFERENCES contest_entries(contest_id,account_id) ON DELETE CASCADE);
'''
KINDS=('checkin','poll','quiz','hotkey','custom')
CHECKIN_DEFAULT_XP=10

def checkin_id(tid,today):
    return hashlib.sha256(('automatic-checkin:'+tid+':'+today).encode()).hexdigest()[:32]

def day(v):
    if not isinstance(v,str):raise Problem(400,'Use a UTC date (YYYY-MM-DD)')
    try:d=datetime.strptime(v,'%Y-%m-%d').date()
    except ValueError:raise Problem(400,'Invalid date')
    if d.isoformat()!=v:raise Problem(400,'Invalid date')
    return d

def dates(data,kind=None):
    start,end=day(data.get('start_day')),day(data.get('end_day'))
    if end<start or (end-start).days>366:raise Problem(400,'Date range must be 1–367 days')
    if kind in ('quiz','hotkey') and start!=end:raise Problem(400,'Daily quiz and stream hotkey must use one date')
    if kind=='poll' and (start.weekday()!=0 or end!=start+timedelta(days=6)):raise Problem(400,'Weekly poll must run Monday through Sunday (UTC)')
    return start.isoformat(),end.isoformat()

def period(r,today):
    if r['kind']=='poll':
        iso=day(today).isocalendar();return f'{iso.year}-W{iso.week:02d}'
    return today

def code_digest(mid,code):return hashlib.sha256((mid+'\0'+code).encode()).hexdigest()

def active(r,today):return not r['archived'] and r['start_day']<=today<=r['end_day']

class MissionsPlatform(ActivityPlatform):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with self.db() as c:
            c.executescript(SCHEMA)
            c.execute('BEGIN IMMEDIATE')
            if 'rank' not in {r['name'] for r in c.execute('PRAGMA table_info(contest_winners)')}:
                c.execute('ALTER TABLE contest_winners ADD COLUMN rank INTEGER')
            c.execute('CREATE UNIQUE INDEX IF NOT EXISTS contest_winner_rank ON contest_winners(contest_id,rank) WHERE rank IS NOT NULL')

    def analytics(self,aid,tid,m):
        from studio import month_value
        m=month_value(m);out=super().analytics(aid,tid,m)
        with self.db() as c:
            self.require(c,aid,tid,True)
            row=c.execute("SELECT COALESCE(SUM(xp),0) xp,COUNT(DISTINCT account_id) members FROM xp_daily WHERE community_id=? AND provider='missions' AND substr(day,1,7)=?",(tid,m)).fetchone()
            count=c.execute("SELECT count(*) FROM mission_claims a JOIN mission_defs d ON d.id=a.mission_id WHERE d.community_id=? AND strftime('%Y-%m',a.created,'unixepoch')=?",(tid,m)).fetchone()[0]
        return out+[dict(provider='missions',xp=row['xp'],members=row['members'],messages=0,completions=count)]

    def mission_widget_enabled(self,c,tid,kind):return True

    def checkin_reward(self,c,tid):
        return CHECKIN_DEFAULT_XP

    def _auto_checkin(self,c,tid,today):
        return dict(id=checkin_id(tid,today),community_id=tid,kind='checkin',title='Daily Check-in',description='Check in once each UTC day to earn XP.',xp=self.checkin_reward(c,tid),start_day=today,end_day=today,options='[]',answer=None,code_hash='',archived=0)

    def mission_list(self,aid,tid,owner=False):
        today=utc_day(now())
        with self.db() as c:
            self.require(c,aid,tid,owner)
            rows=c.execute("SELECT * FROM mission_defs WHERE community_id=? AND kind<>'emoji' "+('' if owner else 'AND archived=0 AND start_day<=? AND end_day>=?')+(' ORDER BY CASE WHEN archived=0 AND end_day>=? THEN 0 ELSE 1 END,start_day DESC,created DESC,id LIMIT 300' if owner else ' ORDER BY created DESC,id LIMIT 200'),(tid,today) if owner else (tid,today,today)).fetchall()
            if not owner:
                rows=[r for r in rows if r['kind']!='checkin']
                if self.mission_widget_enabled(c,tid,'checkin'):
                    rows.insert(0,self._auto_checkin(c,tid,today))
            out=[]
            for r in rows:
                if not owner and not self.mission_widget_enabled(c,tid,r['kind']):continue
                p=period(r,today);claim=c.execute('SELECT mission_id,choice,xp FROM mission_claims WHERE mission_id=? AND account_id=? AND period=?',(r['id'],aid,p)).fetchone()
                if not claim and not owner and r['kind']!='custom':
                    claim=c.execute('SELECT a.mission_id,a.choice,a.xp FROM mission_claims a JOIN mission_defs m ON m.id=a.mission_id WHERE m.community_id=? AND m.kind=? AND a.account_id=? AND a.period=?',(tid,r['kind'],aid,p)).fetchone()
                v={k:r[k] for k in ('id','kind','title','description','xp','start_day','end_day','archived')};v.update(options=json.loads(r['options']),active=active(r,today),completed=claim is not None,earned=claim['xp'] if claim else 0)
                if claim and not owner and r['kind'] in ('quiz','poll'):
                    same=claim['mission_id']==r['id']
                    v['previous_version']=not same
                    if same:
                        v['selected_choice']=claim['choice']
                        if r['kind']=='quiz':v['correct']=claim['choice']==r['answer']
                if owner:
                    v['enabled']=self.mission_widget_enabled(c,tid,r['kind']);v['answer']=r['answer'];v['has_code']=bool(r['code_hash']);v['completions']=c.execute('SELECT count(*) FROM mission_claims WHERE mission_id=?',(r['id'],)).fetchone()[0]
                if r['kind']=='poll' and (owner or (claim and claim['mission_id']==r['id'])):
                    counts={x['choice']:x['n'] for x in c.execute('SELECT choice,count(*) n FROM mission_claims WHERE mission_id=? GROUP BY choice',(r['id'],))};v['votes']=[counts.get(i,0) for i in range(len(v['options']))]
                out.append(v)
            return out

    def poll_history(self,aid,tid,offset=0):
        today=utc_day(now())
        try:offset=int(offset)
        except (TypeError,ValueError):raise Problem(400,'Invalid history offset')
        if not 0<=offset<=100000:raise Problem(400,'Invalid history offset')
        with self.db() as c:
            self.require(c,aid,tid)
            rows=c.execute("SELECT id,title,description,start_day,end_day,options FROM mission_defs WHERE community_id=? AND kind='poll' AND start_day<=? AND (archived=1 OR end_day<?) ORDER BY end_day DESC,created DESC,id LIMIT 21 OFFSET ?",(tid,today,today,offset)).fetchall()
            out=[]
            for r in rows[:20]:
                opts=json.loads(r['options']);counts={x['choice']:x['n'] for x in c.execute('SELECT choice,count(*) n FROM mission_claims WHERE mission_id=? GROUP BY choice',(r['id'],))}
                v=dict(r);v['options']=opts;v['votes']=[counts.get(i,0) for i in range(len(opts))];out.append(v)
            return {'items':out,'next_offset':offset+20 if len(rows)>20 else None}

    def mission_create(self,aid,tid,data):
        return self._mission_save(aid,tid,data)

    def mission_update(self,aid,tid,data):
        mid=data.get('id')
        if not isinstance(mid,str) or len(mid)!=32:raise Problem(400,'Invalid mission ID')
        return self._mission_save(aid,tid,data,mid)

    def _mission_save(self,aid,tid,data,edit_id=None):
        kind=data.get('kind');xp=data.get('xp');request_id=data.get('request_id') if not edit_id else None
        if request_id is not None and (not isinstance(request_id,str) or not re.fullmatch(r'[0-9a-f]{32}',request_id)):raise Problem(400,'Invalid mission save request')
        mid=edit_id or request_id or uuid.uuid4().hex
        if kind not in KINDS or type(xp) is not int or not 0<=xp<=500:raise Problem(400,'Invalid mission type or XP (0–500)')
        if kind=='checkin':raise Problem(400,'Daily Check-in is automatic; configure its reward in XP Widgets')
        title=clean(data.get('title'),1,100,'title');desc=clean(data.get('description',''),0,1000,'description');start,end=dates(data,kind)
        options=[];answer=None;ch=''
        if kind in ('poll','quiz'):
            raw=data.get('options')
            if not isinstance(raw,list) or not 2<=len(raw)<=8:raise Problem(400,'Provide 2–8 choices')
            options=[clean(x,1,160,'choice') for x in raw]
            if len(set(x.casefold() for x in options))!=len(options):raise Problem(400,'Choices must be different')
            if kind=='quiz':
                answer=data.get('answer')
                if type(answer) is not int or not 0<=answer<len(options):raise Problem(400,'Select the correct answer')
        if kind=='hotkey' and (not edit_id or data.get('code')):ch=code_digest(mid,clean(data.get('code'),4,64,'hotkey').casefold())
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            today=utc_day(now())
            if request_id:
                existing=c.execute('SELECT * FROM mission_defs WHERE id=?',(mid,)).fetchone()
                if existing:
                    if existing['community_id']!=tid:raise Problem(409,'Save request conflict; reopen the editor')
                    if existing['archived'] or (existing['kind'],existing['title'],existing['description'],existing['xp'],existing['start_day'],existing['end_day'],json.loads(existing['options']),existing['answer'],existing['code_hash'])!=(kind,title,desc,xp,start,end,options,answer,ch):raise Problem(409,'This save request already created content. Reopen the planner to edit it.')
                    return {'id':mid,'mission':self._saved_mission_view(c,existing,today)}
            if edit_id:
                old=c.execute('SELECT * FROM mission_defs WHERE community_id=? AND id=?',(tid,edit_id)).fetchone()
                if not old:raise Problem(404,'Mission not found')
                if old['archived'] or old['start_day']<=today or start<=today or c.execute('SELECT 1 FROM mission_claims WHERE mission_id=?',(mid,)).fetchone():raise Problem(409,'Only future, unclaimed missions can be edited')
                if old['kind']!=kind:raise Problem(400,'Mission type cannot be changed')
                if kind=='hotkey' and not ch:ch=old['code_hash']
            elif c.execute('SELECT count(*) FROM mission_defs WHERE community_id=? AND archived=0 AND kind NOT IN (\'checkin\',\'emoji\') AND end_day>=?',(tid,today)).fetchone()[0]>=100:raise Problem(409,'Maximum 100 current or scheduled missions; archive unused missions first')
            if kind!='custom' and c.execute('SELECT 1 FROM mission_defs WHERE community_id=? AND kind=? AND archived=0 AND start_day<=? AND end_day>=? AND id<>?',(tid,kind,end,start,mid)).fetchone():raise Problem(409,'This mission type already exists for the selected dates')
            if edit_id:
                c.execute('UPDATE mission_defs SET title=?,description=?,xp=?,start_day=?,end_day=?,options=?,answer=?,code_hash=? WHERE id=? AND community_id=?',(title,desc,xp,start,end,json.dumps(options),answer,ch,mid,tid));self.audit(c,tid,aid,'mission.update')
            else:
                c.execute('INSERT INTO mission_defs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,tid,kind,title,desc,xp,start,end,json.dumps(options),answer,ch,0,now()));self.audit(c,tid,aid,'mission.create')
            saved=c.execute('SELECT * FROM mission_defs WHERE id=? AND community_id=?',(mid,tid)).fetchone()
            result={'id':mid,'mission':self._saved_mission_view(c,saved,today)}
        return result

    def _saved_mission_view(self,c,r,today):
        v={k:r[k] for k in ('id','kind','title','description','xp','start_day','end_day','archived')}
        v.update(options=json.loads(r['options']),active=active(r,today),completed=False,earned=0,enabled=self.mission_widget_enabled(c,r['community_id'],r['kind']),answer=r['answer'],has_code=bool(r['code_hash']),completions=c.execute('SELECT count(*) FROM mission_claims WHERE mission_id=?',(r['id'],)).fetchone()[0])
        if r['kind']=='poll':
            counts={x['choice']:x['n'] for x in c.execute('SELECT choice,count(*) n FROM mission_claims WHERE mission_id=? GROUP BY choice',(r['id'],))};v['votes']=[counts.get(i,0) for i in range(len(v['options']))]
        return v

    def mission_archive(self,aid,tid,mid):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if not c.execute('UPDATE mission_defs SET archived=1 WHERE community_id=? AND id=? AND kind<>\'emoji\'',(tid,mid)).rowcount:raise Problem(404,'Mission not found')
            self.audit(c,tid,aid,'mission.archive')
        return {'ok':True}

    def mission_claim(self,aid,tid,data):
        t=now();today=utc_day(t);mid=data.get('id');choice=None
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            automatic=mid==checkin_id(tid,today)
            r=self._auto_checkin(c,tid,today) if automatic else c.execute('SELECT * FROM mission_defs WHERE id=? AND community_id=?',(mid,tid)).fetchone()
            if not r or r['kind']=='emoji' or (r['kind']=='checkin' and not automatic) or not active(r,today):raise Problem(404,'Mission not available')
            p=period(r,today);kind=r['kind']
            if not self.mission_widget_enabled(c,tid,kind):raise Problem(409,'Mission widget disabled')
            if c.execute('SELECT 1 FROM mission_claims WHERE mission_id=? AND account_id=? AND period=?',(mid,aid,p)).fetchone():raise Problem(409,'Already completed')
            # Replacing/archiving a standard mission cannot create a second claim in the same period.
            if kind!='custom' and c.execute('SELECT 1 FROM mission_claims a JOIN mission_defs m ON m.id=a.mission_id WHERE m.community_id=? AND m.kind=? AND a.account_id=? AND a.period=?',(tid,kind,aid,p)).fetchone():raise Problem(409,'Already completed this mission type for the period')
            xp=r['xp'];correct=None
            if kind in ('poll','quiz'):
                choice=data.get('choice');opts=json.loads(r['options'])
                if type(choice) is not int or not 0<=choice<len(opts):raise Problem(400,'Choose an answer')
                if kind=='quiz':correct=choice==r['answer'];xp=xp if correct else 0
            elif kind=='hotkey':
                code=clean(data.get('code'),4,64,'hotkey').casefold()
                if not hmac.compare_digest(code_digest(mid,code),r['code_hash']):raise Problem(400,'Incorrect stream code')
            if automatic:
                c.execute('INSERT OR IGNORE INTO mission_defs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,tid,'checkin',r['title'],r['description'],xp,today,today,'[]',None,'',0,t))
            c.execute('INSERT INTO mission_claims VALUES(?,?,?,?,?,?)',(mid,aid,p,choice,xp,t))
            if xp:
                c.execute('''INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET xp=xp+excluded.xp,last_at=excluded.last_at''',(tid,aid,'missions',today,xp,0,t))
            result={'earned':xp,'correct':correct}
            if kind=='poll':
                counts={x['choice']:x['n'] for x in c.execute('SELECT choice,count(*) n FROM mission_claims WHERE mission_id=? GROUP BY choice',(mid,))};result['votes']=[counts.get(i,0) for i in range(len(opts))]
        return result

    def _contest_prize_input(self,data):
        if 'prizes' not in data:
            return clean(data.get('prize'),1,300,'prize'),[]
        items=data['prizes']
        if not isinstance(items,list) or not 1<=len(items)<=100:raise Problem(400,'Enter 1–100 prizes')
        out=[];seen=set()
        for item in items:
            if not isinstance(item,dict):raise Problem(400,'Invalid prize')
            rank=item.get('rank')
            if type(rank) is not int or not 1<=rank<=100 or rank in seen:raise Problem(400,'Use unique ranks 1–100')
            seen.add(rank);out.append(dict(rank=rank,reward=clean(item.get('reward'),1,180,'reward')))
        out.sort(key=lambda x:x['rank'])
        return '\n'.join('#'+str(x['rank'])+' · '+x['reward'] for x in out),out

    def contest_prizes(self,c,cid):
        return [dict(r) for r in c.execute('SELECT rank,reward FROM contest_prizes WHERE contest_id=? ORDER BY rank',(cid,))]

    def _save_contest_prizes(self,c,cid,items):
        c.execute('DELETE FROM contest_prizes WHERE contest_id=?',(cid,))
        c.executemany('INSERT INTO contest_prizes VALUES(?,?,?)',[(cid,x['rank'],x['reward']) for x in items])

    def _contest_artwork_input(self,data):
        if 'artwork' not in data:return None
        a=data['artwork']
        if not isinstance(a,dict):raise Problem(400,'Invalid banner settings')
        out={}
        for k in ('enabled','featured','carousel'):
            if k in a:
                if type(a[k]) is not bool:raise Problem(400,'Invalid banner setting')
                out[k]=int(a[k])
        if 'focal' in a:
            if a['focal'] not in ('left','center','right'):raise Problem(400,'Invalid banner position')
            out['focal']=a['focal']
        for k in ('desktop','mobile'):
            if k not in a:continue
            raw=a[k]
            if raw is None:out[k]=None;continue
            try:
                if not isinstance(raw,str) or len(raw)>1_398_104:raise ValueError()
                b=base64.b64decode(raw,validate=True)
                if len(b)>1048576:raise ValueError()
                with Image.open(io.BytesIO(b)) as im:
                    if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>12_000_000:raise ValueError()
                    im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1600,1000));buf=io.BytesIO();im.save(buf,format='JPEG',quality=86);out[k]=buf.getvalue()
            except Exception:raise Problem(400,'Upload a valid PNG, JPEG or WebP under 1 MB / 12 MP') from None
        return out
    def _save_contest_artwork(self,c,cid,a):
        if a is None:return
        c.execute('INSERT OR IGNORE INTO contest_artwork(contest_id) VALUES(?)',(cid,))
        for k,v in a.items():
            if k not in ('desktop','mobile','enabled','featured','carousel','focal'):raise Problem(400,'Invalid artwork field')
            c.execute('UPDATE contest_artwork SET '+k+'=? WHERE contest_id=?',(v,cid))
    def contest_artwork_view(self,c,cid):
        r=c.execute('SELECT desktop IS NOT NULL has_banner,mobile IS NOT NULL has_mobile_banner,enabled,featured,carousel,focal FROM contest_artwork WHERE contest_id=?',(cid,)).fetchone()
        if not r:return dict(has_banner=False,has_mobile_banner=False,banner_enabled=True,featured=True,mobile_carousel=False,banner_focal='center')
        return dict(has_banner=bool(r['has_banner']),has_mobile_banner=bool(r['has_mobile_banner']),banner_enabled=bool(r['enabled']),featured=bool(r['featured']),mobile_carousel=bool(r['carousel']),banner_focal=r['focal'])
    def contest_artwork_image(self,cid,kind,aid=None):
        if kind not in ('desktop','mobile') or not isinstance(cid,str) or not re.fullmatch(r'[0-9a-f]{32}',cid):raise Problem(404,'Banner not found')
        with self.db() as c:
            r=c.execute('SELECT d.community_id,d.visibility,d.archived,a.enabled,a.desktop,a.mobile FROM contest_defs d JOIN contest_artwork a ON a.contest_id=d.id WHERE d.id=?',(cid,)).fetchone()
            if not r:raise Problem(404,'Banner not found')
            public=r['visibility']=='public' and not r['archived'] and not c.execute('SELECT 1 FROM admin_community_holds WHERE community_id=?',(r['community_id'],)).fetchone()
            if not public or not r['enabled']:
                if not aid:raise Problem(404,'Banner not found')
                try:role=self.require(c,aid,r['community_id'])
                except Problem:raise Problem(404,'Banner not found') from None
                if not r['enabled'] and role!='owner':raise Problem(404,'Banner not found')
            image=r[kind] or (r['desktop'] if kind=='mobile' else None)
            if not image:raise Problem(404,'Banner not found')
            return image

    def _save_contest_destination(self,c,cid,data):
        if 'destination_url' not in data:return
        url=clean(data['destination_url'],0,2048,'participation link')
        if not url:
            c.execute('DELETE FROM contest_destinations WHERE contest_id=?',(cid,));return
        try:
            parsed=urlsplit(url)
            if (parsed.scheme!='https' or not parsed.hostname or parsed.username is not None or parsed.password is not None or any(ch.isspace() or ord(ch)<32 or ord(ch)==127 for ch in url) or '\\' in url or '%' in parsed.netloc):raise ValueError()
            _=parsed.port
        except ValueError:raise Problem(400,'Enter a valid HTTPS participation link') from None
        c.execute('INSERT INTO contest_destinations(contest_id,url) VALUES(?,?) ON CONFLICT(contest_id) DO UPDATE SET url=excluded.url',(cid,url))

    def contest_destination(self,c,cid,tid,aid):
        # External invitation links may be private even for public competitions.
        try:self.require(c,aid,tid)
        except Problem:return ''
        r=c.execute('SELECT url FROM contest_destinations WHERE contest_id=?',(cid,)).fetchone()
        return r['url'] if r else ''

    def contest_create(self,aid,tid,data):
        title=clean(data.get('title'),1,100,'title');desc=clean(data.get('description'),1,1800,'rules');prize,prizes=self._contest_prize_input(data);vis=data.get('visibility');start,end=dates(data)
        if vis not in ('public','private'):raise Problem(400,'Invalid visibility')
        cid=uuid.uuid4().hex;artwork=self._contest_artwork_input(data)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if c.execute('SELECT count(*) FROM contest_defs WHERE community_id=? AND archived=0',(tid,)).fetchone()[0]>=100:raise Problem(409,'Archive old contests first')
            c.execute('INSERT INTO contest_defs VALUES(?,?,?,?,?,?,?,?,?,?)',(cid,tid,title,desc,prize,vis,start,end,0,now()));self._save_contest_prizes(c,cid,prizes);self._save_contest_artwork(c,cid,artwork);self._save_contest_destination(c,cid,data);self.audit(c,tid,aid,'contest.create')
        return {'id':cid}

    def contest_view(self,c,r,aid,owner=False):
        v={k:r[k] for k in ('id','community_id','title','description','prize','visibility','start_day','end_day','archived')};v['active']=active(r,utc_day(now()));v['community']=c.execute('SELECT name FROM communities WHERE id=?',(r['community_id'],)).fetchone()[0]
        e=c.execute('SELECT submission FROM contest_entries WHERE contest_id=? AND account_id=?',(r['id'],aid)).fetchone();w=c.execute('SELECT w.delivered,w.rank,p.reward FROM contest_winners w LEFT JOIN contest_prizes p ON p.contest_id=w.contest_id AND p.rank=w.rank WHERE w.contest_id=? AND w.account_id=?',(r['id'],aid)).fetchone();v.update(entered=e is not None,submission=e['submission'] if e else '',won=w is not None,delivered=bool(w and w['delivered']))
        v['prizes']=self.contest_prizes(c,r['id']);v['winner_rank']=w['rank'] if w else None;v['winner_reward']=(w['reward'] or r['prize']) if w else None
        v.update(self.contest_artwork_view(c,r['id']));v['destination_url']=self.contest_destination(c,r['id'],r['community_id'],aid)
        if owner:v['entries']=c.execute('SELECT count(*) FROM contest_entries WHERE contest_id=?',(r['id'],)).fetchone()[0]
        return v

    def contest_list(self,aid,tid,owner=False):
        with self.db() as c:
            self.require(c,aid,tid,owner)
            return [self.contest_view(c,r,aid,owner) for r in c.execute('SELECT * FROM contest_defs WHERE community_id=? '+('' if owner else 'AND (archived=0 OR id IN (SELECT contest_id FROM contest_winners WHERE account_id=?))')+(' ORDER BY CASE WHEN archived=0 AND end_day>=? THEN 0 ELSE 1 END,start_day DESC,created DESC,id LIMIT 300' if owner else ' ORDER BY created DESC,id LIMIT 200'),(tid,utc_day(now())) if owner else (tid,aid))]

    def public_contests(self,aid):
        today=utc_day(now())
        with self.db() as c:
            return [self.contest_view(c,r,aid) for r in c.execute('SELECT * FROM contest_defs WHERE visibility=\'public\' AND archived=0 AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=contest_defs.community_id) AND start_day<=? AND end_day>=? ORDER BY created DESC,id LIMIT 100',(today,today))]

    def member_feed_competitions(self,aid):
        """Active public competitions and active contests in the caller's memberships."""
        today=utc_day(now())
        with self.db() as c:
            if c.execute('SELECT 1 FROM admin_account_blocks WHERE account_id=?',(aid,)).fetchone():raise Problem(403,'Account access suspended')
            rows=c.execute("""SELECT d.* FROM contest_defs d WHERE d.archived=0 AND d.start_day<=? AND d.end_day>=?
              AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=d.community_id)
              AND (d.visibility='public' OR EXISTS(SELECT 1 FROM memberships m WHERE m.community_id=d.community_id AND m.account_id=?))
              ORDER BY d.end_day,d.created DESC,d.id LIMIT 300""",(today,today,aid)).fetchall()
            return [self.contest_view(c,r,aid) for r in rows]

    def contest_enter(self,aid,tid,data):
        cid=data.get('id')
        try:submission=clean(data.get('submission',''),1,500,'submission')
        except Problem:raise Problem(400,'Enter a submission link or description (1–500 characters).') from None
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid)
            r=c.execute('SELECT * FROM contest_defs WHERE community_id=? AND id=?',(tid,cid)).fetchone()
            if not r or not active(r,utc_day(now())):raise Problem(404,'Contest not open')
            if not c.execute('INSERT OR IGNORE INTO contest_entries VALUES(?,?,?,?)',(cid,aid,submission,now())).rowcount:raise Problem(409,'Already entered')
        return {'ok':True}

    def contest_entries(self,aid,tid,cid):
        with self.db() as c:
            self.require(c,aid,tid,True)
            if not c.execute('SELECT 1 FROM contest_defs WHERE community_id=? AND id=?',(tid,cid)).fetchone():raise Problem(404,'Contest not found')
            return [dict(r) for r in c.execute('''SELECT a.id,a.name,e.submission,e.created,w.created won_at,COALESCE(w.delivered,0) delivered,w.rank,p.reward FROM contest_entries e JOIN accounts a ON a.id=e.account_id LEFT JOIN contest_winners w ON w.contest_id=e.contest_id AND w.account_id=e.account_id LEFT JOIN contest_prizes p ON p.contest_id=w.contest_id AND p.rank=w.rank WHERE e.contest_id=? ORDER BY e.created,a.id LIMIT 1000''',(cid,))]

    def contest_manage(self,aid,tid,data):
        cid=data.get('id');action=data.get('action');target=data.get('account_id')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            r=c.execute('SELECT * FROM contest_defs WHERE community_id=? AND id=?',(tid,cid)).fetchone()
            if not r:raise Problem(404,'Contest not found')
            if action=='edit':
                if r['archived'] or r['end_day']<utc_day(now()):raise Problem(409,'Closed competitions cannot be edited')
                if c.execute('SELECT 1 FROM contest_entries WHERE contest_id=? LIMIT 1',(cid,)).fetchone():raise Problem(409,'Competition already has entries. Rules, prizes and dates are locked.')
                title=clean(data.get('title'),1,100,'title');desc=clean(data.get('description'),1,1800,'rules');prize,prizes=self._contest_prize_input(data);vis=data.get('visibility');start,end=dates(data)
                if vis not in ('public','private'):raise Problem(400,'Invalid visibility')
                if end<utc_day(now()):raise Problem(400,'End date cannot be in the past')
                c.execute('UPDATE contest_defs SET title=?,description=?,prize=?,visibility=?,start_day=?,end_day=? WHERE community_id=? AND id=?',(title,desc,prize,vis,start,end,tid,cid))
                self._save_contest_prizes(c,cid,prizes);self._save_contest_artwork(c,cid,self._contest_artwork_input(data));self._save_contest_destination(c,cid,data)
            elif action=='artwork':
                if r['archived'] or r['end_day']<utc_day(now()):raise Problem(409,'Closed competitions cannot be edited')
                self._save_contest_artwork(c,cid,self._contest_artwork_input(data));self._save_contest_destination(c,cid,data)
            elif action=='archive':c.execute('UPDATE contest_defs SET archived=1 WHERE id=?',(cid,))
            elif action=='winner':
                if utc_day(now())<=r['end_day'] and not r['archived']:raise Problem(409,'Close entries first (end date or archive)')
                if not c.execute('SELECT 1 FROM contest_entries WHERE contest_id=? AND account_id=?',(cid,target)).fetchone():raise Problem(404,'Entry not found')
                prizes=self.contest_prizes(c,cid);rank=data.get('rank')
                if prizes:
                    if type(rank) is not int or rank not in {p['rank'] for p in prizes}:raise Problem(400,'Choose an available prize rank')
                    if c.execute('SELECT 1 FROM contest_winners WHERE contest_id=? AND rank=?',(cid,rank)).fetchone():raise Problem(409,'This rank is already awarded')
                else:
                    if rank is not None:raise Problem(400,'Legacy competition has no ranked prizes')
                if not c.execute('INSERT OR IGNORE INTO contest_winners(contest_id,account_id,created,rank) VALUES(?,?,?,?)',(cid,target,now(),rank)).rowcount:raise Problem(409,'Winner already recorded')
            elif action=='deliver':
                if not c.execute('UPDATE contest_winners SET delivered=1,delivered_at=? WHERE contest_id=? AND account_id=? AND delivered=0',(now(),cid,target)).rowcount:raise Problem(409,'No pending prize for this winner')
            else:raise Problem(400,'Invalid action')
            self.audit(c,tid,aid,'contest.'+action)
        return {'ok':True}

    def prize_notices(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid)
            return [dict(r) for r in c.execute('''SELECT d.title,COALESCE(p.reward,d.prize) prize,w.rank,w.delivered,w.created,w.delivered_at FROM contest_winners w JOIN contest_defs d ON d.id=w.contest_id LEFT JOIN contest_prizes p ON p.contest_id=w.contest_id AND p.rank=w.rank WHERE d.community_id=? AND w.account_id=? ORDER BY w.created DESC LIMIT 50''',(tid,aid))]

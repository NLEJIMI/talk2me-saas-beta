"""Core completion: immutable monthly snapshots, delivery, community content and account recovery."""
import datetime as dt, json, os, re, secrets, ssl, smtplib, threading, uuid, base64, io
from email.message import EmailMessage
from PIL import Image, ImageOps
from platform_db import Problem, clean, now, digest, password_hash
from studio import month_value
from activity import utc_day
from commercial import CommercialPlatform

SCHEMA='''
CREATE TABLE IF NOT EXISTS core_months(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, month TEXT, closed INTEGER NOT NULL, prizes TEXT NOT NULL, PRIMARY KEY(community_id,month));
CREATE TABLE IF NOT EXISTS core_ranks(community_id TEXT, month TEXT, rank INTEGER, account_id TEXT NOT NULL, name TEXT NOT NULL, xp INTEGER NOT NULL, reward TEXT NOT NULL, delivered_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(community_id,month,rank), FOREIGN KEY(community_id,month) REFERENCES core_months(community_id,month) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS core_rank_account ON core_ranks(account_id,community_id);
CREATE TABLE IF NOT EXISTS core_fields(id TEXT PRIMARY KEY, community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, label TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS core_values(field_id TEXT REFERENCES core_fields(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, value TEXT NOT NULL, PRIMARY KEY(field_id,account_id));
CREATE TABLE IF NOT EXISTS core_banners(id TEXT PRIMARY KEY, community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, title TEXT NOT NULL, body TEXT NOT NULL, image BLOB, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS core_announcements(id TEXT PRIMARY KEY, community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, title TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS core_reads(community_id TEXT REFERENCES communities(id) ON DELETE CASCADE, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, notice_id TEXT, PRIMARY KEY(community_id,account_id,notice_id));
CREATE TABLE IF NOT EXISTS core_verified(account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, verified_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS core_mail_tokens(token_hash TEXT PRIMARY KEY, account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE, purpose TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS core_mail_limits(email_hash TEXT, purpose TEXT, sent INTEGER NOT NULL, PRIMARY KEY(email_hash,purpose));
'''

def current_month():return utc_day(now())[:7]
def close_cutoff():return utc_day(now()-660)[:7]

class CorePlatform(CommercialPlatform):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with self.db() as c:c.executescript(SCHEMA)

    def _archive(self,c,tid,m):
        if m>=close_cutoff():return False
        if c.execute('SELECT 1 FROM core_months WHERE community_id=? AND month=?',(tid,m)).fetchone():return True
        # Settle outstanding widget results before freezing the month's points.
        widget=c.execute('SELECT * FROM widget_last WHERE community_id=?',(tid,)).fetchone()
        if widget:self._last_tick(c,widget,now())
        prizes={r['rank']:r['reward'] for r in c.execute('SELECT rank,reward FROM studio_rewards WHERE community_id=? AND month=?',(tid,m))}
        for r in c.execute("SELECT a.rank,p.sponsor,p.prize FROM commercial_applications a JOIN commercial_campaigns p ON p.id=a.campaign_id WHERE a.community_id=? AND a.status='approved' AND a.rank IS NOT NULL AND p.month=?",(tid,m)):
            prizes[r['rank']]=' + '.join(filter(None,[prizes.get(r['rank']),r['sponsor']+' · '+r['prize']]))
        rows=c.execute('''SELECT a.id,a.name,SUM(d.xp) xp FROM memberships m JOIN accounts a ON a.id=m.account_id JOIN xp_daily d ON d.community_id=m.community_id AND d.account_id=a.id WHERE m.community_id=? AND substr(d.day,1,7)=? GROUP BY a.id HAVING SUM(d.xp)>0 ORDER BY xp DESC,m.joined,a.id''',(tid,m)).fetchall()
        c.execute('INSERT INTO core_months VALUES(?,?,?,?)',(tid,m,now(),json.dumps(prizes)))
        c.executemany('INSERT INTO core_ranks(community_id,month,rank,account_id,name,xp,reward) VALUES(?,?,?,?,?,?,?)',[(tid,m,i,r['id'],r['name'],r['xp'],prizes.get(i,'')) for i,r in enumerate(rows,1)])
        return True
    def _archive_due(self,c,tid):
        months=c.execute('''SELECT DISTINCT m FROM (SELECT substr(day,1,7) m FROM xp_daily WHERE community_id=? UNION SELECT month FROM studio_rewards WHERE community_id=? UNION SELECT p.month FROM commercial_applications a JOIN commercial_campaigns p ON p.id=a.campaign_id WHERE a.community_id=? AND a.status='approved') WHERE m<? AND NOT EXISTS(SELECT 1 FROM core_months WHERE community_id=? AND month=m)''',(tid,tid,tid,close_cutoff(),tid)).fetchall()
        for r in months:self._archive(c,tid,r[0])
    def archive_due(self):
        with self.db() as c:ids=[r[0] for r in c.execute('SELECT id FROM communities')]
        for tid in ids:
            with self.db() as c:c.execute('BEGIN IMMEDIATE');self._archive_due(c,tid)
    def start_archiver(self):
        def loop():
            import time
            while True:
                try:self.archive_due()
                except Exception as e:print('Ranking archive error:',type(e).__name__,flush=True)
                time.sleep(60)
        threading.Thread(target=loop,daemon=True,name='ranking-archive').start()
    def leaderboard(self,aid,tid,m):
        m=month_value(m)
        if m>=close_cutoff():return super().leaderboard(aid,tid,m)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);self._archive(c,tid,m)
            rows=c.execute('SELECT * FROM core_ranks WHERE community_id=? AND month=? AND (rank<=100 OR account_id=?) ORDER BY rank',(tid,m,aid)).fetchall()
            ranked=[dict(rank=r['rank'],name=r['name'],xp=r['xp'],reward=r['reward'],me=r['account_id']==aid) for r in rows]
            today={r['provider']:dict(r) for r in c.execute('SELECT provider,xp,messages FROM xp_daily WHERE community_id=? AND account_id=? AND day=?',(tid,aid,utc_day(now())))}
            return dict(month=m,top=ranked[:100],me=next((x for x in ranked if x['me']),None),today=today,archived=True)
    def rewards(self,aid,tid,month,data=None):
        m=month_value(month)
        if m<current_month() and data is not None:raise Problem(409,'Past ranking rewards are locked')
        if m>=close_cutoff():return super().rewards(aid,tid,m,data)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);self._archive(c,tid,m)
            p=json.loads(c.execute('SELECT prizes FROM core_months WHERE community_id=? AND month=?',(tid,m)).fetchone()[0]);return [dict(rank=int(k),reward=v) for k,v in sorted(p.items(),key=lambda x:int(x[0]))]
    def remove(self,aid,tid,target):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if close_cutoff()!=current_month():raise Problem(409,'Ranking is settling; retry shortly')
            self._archive_due(c,tid)
            if not c.execute("DELETE FROM memberships WHERE community_id=? AND account_id=? AND role='member'",(tid,target)).rowcount:raise Problem(404,'Member not found')
            self.audit(c,tid,aid,'member.remove')
        return {'ok':True}
    def ranking_prizes(self,aid,tid,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');owner=self.require(c,aid,tid)=='owner';self._archive_due(c,tid)
            if data is not None:
                if not owner:raise Problem(403,'Community owner required')
                m=month_value(data.get('month'));rank=data.get('rank')
                if type(rank) is not int or rank<1:raise Problem(400,'Invalid rank')
                if not c.execute("UPDATE core_ranks SET delivered_at=? WHERE community_id=? AND month=? AND rank=? AND reward<>'' AND delivered_at=0",(now(),tid,m,rank)).rowcount:raise Problem(409,'No pending prize')
                self.audit(c,tid,aid,'ranking.deliver')
            rows=c.execute("SELECT month,rank,name,xp,reward,delivered_at FROM core_ranks WHERE community_id=? AND reward<>'' AND (?=1 OR account_id=?) ORDER BY month DESC,rank LIMIT 1000",(tid,int(owner),aid))
            return [dict(r) for r in rows]
    def notices(self,aid,tid,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);self._archive_due(c,tid)
            items=[]
            for r in c.execute('SELECT * FROM core_announcements WHERE community_id=? ORDER BY created DESC LIMIT 100',(tid,)):items.append(dict(id='announcement:'+r['id'],title=r['title'],body=r['body'],created=r['created']))
            for r in c.execute("SELECT r.*,m.closed FROM core_ranks r JOIN core_months m USING(community_id,month) WHERE r.community_id=? AND r.account_id=? AND r.reward<>''",(tid,aid)):
                key='ranking:'+r['month']+':'+str(r['rank']);items.append(dict(id=key,title='Ranking prize won',body=r['month']+' · #'+str(r['rank'])+' · '+r['reward'],created=r['closed']))
                if r['delivered_at']:items.append(dict(id=key+':delivered',title='Ranking prize delivered',body=r['reward'],created=r['delivered_at']))
            for r in c.execute('SELECT d.id,d.title,d.prize,w.created,w.delivered_at FROM contest_winners w JOIN contest_defs d ON d.id=w.contest_id WHERE d.community_id=? AND w.account_id=?',(tid,aid)):
                key='contest:'+r['id'];items.append(dict(id=key,title='Competition prize won',body=r['title']+' · '+r['prize'],created=r['created']))
                if r['delivered_at']:items.append(dict(id=key+':delivered',title='Competition prize delivered',body=r['title']+' · '+r['prize'],created=r['delivered_at']))
            items=sorted(items,key=lambda x:(x['created'],x['id']),reverse=True)[:200]
            if data is not None:
                if data.get('action')!='read_all':raise Problem(400,'Invalid action')
                c.executemany('INSERT OR IGNORE INTO core_reads VALUES(?,?,?)',[(tid,aid,x['id']) for x in items])
            read={r[0] for r in c.execute('SELECT notice_id FROM core_reads WHERE community_id=? AND account_id=?',(tid,aid))}
            return [dict(x,read=x['id'] in read) for x in items]
    def content(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:c.execute('BEGIN IMMEDIATE')
            owner=self.require(c,aid,tid,data is not None)=='owner'
            if data is not None:
                kind=data.get('kind');action=data.get('action');table={'banner':'core_banners','announcement':'core_announcements'}.get(kind)
                if not table:raise Problem(400,'Invalid content type')
                if action=='delete':
                    if not c.execute(f'DELETE FROM {table} WHERE id=? AND community_id=?',(data.get('id'),tid)).rowcount:raise Problem(404,'Content not found')
                elif action=='create':
                    if c.execute(f'SELECT count(*) FROM {table} WHERE community_id=?',(tid,)).fetchone()[0]>=(10 if kind=='banner' else 100):raise Problem(409,'Content limit reached')
                    title=clean(data.get('title'),1,100,'title');body=clean(data.get('body',''),0,500,'body');image=None
                    if kind=='banner' and data.get('image'):
                        try:
                            raw=base64.b64decode(data['image'],validate=True)
                            if len(raw)>1024*1024:raise ValueError()
                            with Image.open(io.BytesIO(raw)) as im:
                                if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>12_000_000:raise ValueError()
                                im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1200,450));out=io.BytesIO();im.save(out,format='JPEG',quality=85);image=out.getvalue()
                        except Exception:raise Problem(400,'Invalid image (max 1 MB / 12 MP)')
                    if kind=='banner':c.execute('INSERT INTO core_banners VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,tid,title,body,image,now()))
                    else:c.execute('INSERT INTO core_announcements VALUES(?,?,?,?,?)',(uuid.uuid4().hex,tid,title,body,now()))
                else:raise Problem(400,'Invalid action')
                self.audit(c,tid,aid,'content.'+kind+'.'+action)
            return dict(banners=[dict(r) for r in c.execute('SELECT id,title,body,image IS NOT NULL has_image,created FROM core_banners WHERE community_id=? ORDER BY created DESC,id',(tid,))],announcements=[dict(r) for r in c.execute('SELECT id,title,body,created FROM core_announcements WHERE community_id=? ORDER BY created DESC',(tid,))] if owner else [])
    def banner_image(self,aid,tid,bid):
        with self.db() as c:
            self.require(c,aid,tid);r=c.execute('SELECT image FROM core_banners WHERE community_id=? AND id=?',(tid,bid)).fetchone()
            if not r or not r[0]:raise Problem(404,'Image not found')
            return r[0]
    def fields(self,aid,tid,data=None):
        with self.db() as c:
            if data is not None:c.execute('BEGIN IMMEDIATE')
            owner=self.require(c,aid,tid)=='owner'
            if data is not None:
                action=data.get('action')
                if action in ('create','disable'):
                    if not owner:raise Problem(403,'Community owner required')
                    if action=='create':
                        if c.execute('SELECT count(*) FROM core_fields WHERE community_id=? AND active=1',(tid,)).fetchone()[0]>=10:raise Problem(409,'Maximum 10 active fields')
                        c.execute('INSERT INTO core_fields VALUES(?,?,?,1)',(uuid.uuid4().hex,tid,clean(data.get('label'),1,60,'field label')))
                    elif not c.execute('UPDATE core_fields SET active=0 WHERE id=? AND community_id=? AND active=1',(data.get('id'),tid)).rowcount:raise Problem(404,'Field not found')
                elif action=='save':
                    vals=data.get('values')
                    if not isinstance(vals,dict) or len(vals)>10:raise Problem(400,'Invalid profile values')
                    for fid,value in vals.items():
                        if not c.execute('SELECT 1 FROM core_fields WHERE id=? AND community_id=? AND active=1',(fid,tid)).fetchone():raise Problem(404,'Field not found')
                        v=clean(value,0,180,'field value');c.execute('INSERT INTO core_values VALUES(?,?,?) ON CONFLICT(field_id,account_id) DO UPDATE SET value=excluded.value',(fid,aid,v))
                else:raise Problem(400,'Invalid action')
            fields=[dict(r) for r in c.execute('SELECT f.id,f.label,COALESCE(v.value,\'\') value FROM core_fields f LEFT JOIN core_values v ON v.field_id=f.id AND v.account_id=? WHERE f.community_id=? AND f.active=1 ORDER BY f.rowid',(aid,tid))]
            vals=[dict(r) for r in c.execute('SELECT f.label,a.name,v.value FROM core_fields f JOIN core_values v ON v.field_id=f.id JOIN memberships m ON m.community_id=f.community_id AND m.account_id=v.account_id JOIN accounts a ON a.id=v.account_id WHERE f.community_id=? AND f.active=1 ORDER BY a.name,f.label LIMIT 2000',(tid,))] if owner else []
            return dict(fields=fields,values=vals)
    def public_community(self,slug):
        with self.db() as c:
            r=c.execute('''SELECT t.id,t.slug,t.name,s.description,s.color,EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='logo') has_logo,EXISTS(SELECT 1 FROM studio_images i WHERE i.community_id=t.id AND i.kind='banner') has_banner FROM communities t JOIN community_settings s ON s.community_id=t.id JOIN growth_settings g ON g.community_id=t.id WHERE t.slug=? AND g.public=1''',(slug,)).fetchone()
            if not r:raise Problem(404,'Community unavailable')
            return dict(r)
    def public_image(self,slug,kind):
        if kind not in ('logo','banner'):raise Problem(404,'Image not found')
        with self.db() as c:
            r=c.execute('SELECT i.image FROM studio_images i JOIN communities t ON t.id=i.community_id JOIN growth_settings g ON g.community_id=t.id WHERE t.slug=? AND g.public=1 AND i.kind=?',(slug,kind)).fetchone()
            if not r:raise Problem(404,'Image not found')
            return r[0]
    def email_status(self,aid):
        with self.db() as c:return dict(verified=bool(c.execute('SELECT 1 FROM core_verified WHERE account_id=?',(aid,)).fetchone()),configured=bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM')))
    def send_mail(self,email,link,purpose):
        msg=EmailMessage();msg['From']=os.environ['SMTP_FROM'];msg['To']=email;msg['Subject']='TALK2ME password reset' if purpose=='reset' else 'Verify your TALK2ME email';msg.set_content('Open this one-time link in your browser:\n'+link+'\n\nIf you did not request this, ignore this message.')
        with smtplib.SMTP_SSL(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','465')),timeout=10,context=ssl.create_default_context()) as client:
            if os.getenv('SMTP_USER'):client.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
            client.send_message(msg)
    def request_mail(self,email,purpose,origin,aid=None):
        if not os.getenv('SMTP_HOST') or not os.getenv('SMTP_FROM'):raise Problem(503,'Email service is not configured')
        email=clean(email,5,254,'email').lower();t=now();token=secrets.token_urlsafe(32)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');c.execute('DELETE FROM core_mail_tokens WHERE expires<=?',(t,));c.execute('DELETE FROM core_mail_limits WHERE sent<?',(t-86400,))
            r=c.execute('SELECT id FROM accounts WHERE email=?',(email,)).fetchone();key=digest(email)
            old=c.execute('SELECT sent FROM core_mail_limits WHERE email_hash=? AND purpose=?',(key,purpose)).fetchone()
            if old and t-old[0]<120:return {'ok':True}
            c.execute('INSERT INTO core_mail_limits VALUES(?,?,?) ON CONFLICT(email_hash,purpose) DO UPDATE SET sent=excluded.sent',(key,purpose,t))
            if not r or (aid is not None and r[0]!=aid):return {'ok':True}
            c.execute('DELETE FROM core_mail_tokens WHERE account_id=? AND purpose=?',(r[0],purpose));c.execute('INSERT INTO core_mail_tokens VALUES(?,?,?,?)',(digest(token),r[0],purpose,t+(1800 if purpose=='reset' else 86400)))
        try:self.send_mail(email,origin+'/#'+purpose+'='+token,purpose)
        except Exception as e:print('Email delivery error:',type(e).__name__,flush=True)
        return {'ok':True}
    def consume_mail(self,token,purpose,password=None):
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise Problem(400,'Invalid or expired link')
        if purpose=='reset' and (not isinstance(password,str) or not 12<=len(password)<=128):raise Problem(400,'Password must be 12–128 characters')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT account_id FROM core_mail_tokens WHERE token_hash=? AND purpose=? AND expires>?',(digest(token),purpose,now())).fetchone()
            if not r:raise Problem(400,'Invalid or expired link')
            aid=r[0];c.execute('DELETE FROM core_mail_tokens WHERE account_id=? AND purpose=?',(aid,purpose))
            if purpose=='reset':
                salt=secrets.token_bytes(16);c.execute('UPDATE accounts SET salt=?,password_hash=? WHERE id=?',(salt,password_hash(password,salt),aid));c.execute('DELETE FROM sessions WHERE account_id=?',(aid,))
            else:c.execute('INSERT OR IGNORE INTO core_verified VALUES(?,?)',(aid,now()))
        return {'ok':True}

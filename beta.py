"""Private beta: a single giveaway source, transactional upgrade and operational checks."""
import json, secrets, sqlite3, os, time, threading, contextlib
from pathlib import Path
from growth_completion import GrowthCompletionPlatform
from platform_db import Problem, now
from live_tools import valid_name

def backup_database(source,destination):
    """Consistent SQLite snapshot, including WAL; atomic rename after integrity check."""
    dest=Path(destination);dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    tmp=dest.with_name(dest.name+'.tmp-'+secrets.token_hex(6))
    try:
        # Set permissions before SQLite writes any account data.
        fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        with contextlib.closing(sqlite3.connect(source,timeout=10)) as src,contextlib.closing(sqlite3.connect(tmp)) as out:
            src.backup(out)
            if out.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup integrity check failed')
        os.replace(tmp,dest)
    finally:
        if tmp.exists():tmp.unlink()
    return dest

def pre_upgrade_backup(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size==0:return None
    with contextlib.closing(sqlite3.connect(path,timeout=10)) as c:
        migrated=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='giveaway_upgrade'").fetchone()
    if migrated:return None
    dest=path.parent/'backups'/('pre-v2110-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+secrets.token_hex(3)+'.sqlite3')
    return backup_database(path,dest)

class BetaPlatform(GrowthCompletionPlatform):
    unified_giveaway=True
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if 'animation' not in {x[1] for x in c.execute('PRAGMA table_info(live_tool)')}:
                c.execute("ALTER TABLE live_tool ADD COLUMN animation TEXT NOT NULL DEFAULT 'cases'")
            c.execute('CREATE TABLE IF NOT EXISTS giveaway_upgrade (community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, upgraded INTEGER NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS retired_giveaway_source (token TEXT PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE)')
            for row in c.execute('SELECT id FROM communities').fetchall():
                self._merge_giveaway(c,row[0])
    def _merge_giveaway(self,c,tid):
        if c.execute('SELECT 1 FROM giveaway_upgrade WHERE community_id=?',(tid,)).fetchone():return
        old=c.execute('SELECT * FROM live_tool WHERE community_id=?',(tid,)).fetchall()
        self._live_ensure(c,tid,'cases')
        canonical=self._live_row(c,tid,'cases')
        # Prefer the tool most recently used, retain the canonical Cases URL.
        choice=max(old,key=lambda x:(x['started'] or 0,x['round'],x['collecting'],x['kind']=='cases')) if old else canonical
        c.execute("UPDATE live_tool SET keyword=?,duration=?,sound=?,volume=?,animation=?,collecting=0,visible=0,phase='collecting',started=NULL,ends=NULL,claimed=NULL,winner_id=NULL,winner=NULL,slots='[]',pool='[]' WHERE community_id=? AND kind='cases'",(choice['keyword'],choice['duration'],choice['sound'],choice['volume'],choice['kind'],tid))
        c.execute("UPDATE live_history SET status='cancelled' WHERE community_id=? AND status IN ('running','claim_window')",(tid,))
        c.execute("UPDATE live_outbox SET status='expired' WHERE community_id=? AND status='pending'",(tid,))
        # Consolidate entries, prioritizing verified Kick identities over manual duplicates.
        entries=[dict(x) for x in c.execute('SELECT identity,name,created FROM live_entry WHERE community_id=? ORDER BY created,identity',(tid,))]
        legacy=c.execute('SELECT * FROM studio_live WHERE community_id=?',(tid,)).fetchone()
        if legacy:
            for name in json.loads(legacy['participants']):
                if valid_name(name):entries.append(dict(identity='manual:'+secrets.token_urlsafe(12),name=name,created=now()))
            c.execute('UPDATE studio_live SET visible=0 WHERE community_id=?',(tid,))
        chosen={};seen=set()
        for e in sorted(entries,key=lambda x:(not x['identity'].startswith('kick:'),x['created'])):
            key=e['name'].casefold();ident=e['identity']
            if ident in chosen:continue
            if not ident.startswith('kick:') and key in seen:continue
            chosen[ident]=e;seen.add(key)
        c.execute('DELETE FROM live_entry WHERE community_id=?',(tid,))
        for e in chosen.values():c.execute('INSERT INTO live_entry VALUES(?,?,?,?,?)',(tid,'cases',e['identity'],e['name'],e['created']))
        # Existing Cases round numbers remain valid. Append other histories and retain chat outcomes.
        n=max(canonical['round'],c.execute("SELECT COALESCE(MAX(round),0) FROM live_history WHERE community_id=? AND kind='cases'",(tid,)).fetchone()[0])
        for h in c.execute("SELECT * FROM live_history WHERE community_id=? AND kind<>'cases' ORDER BY created,kind,round",(tid,)).fetchall():
            n+=1;c.execute('INSERT INTO live_history VALUES(?,?,?,?,?,?,?,?)',(tid,'cases',n,h['winner_id'],h['winner'],h['entries'],h['status'],h['created']))
            o=c.execute('SELECT * FROM live_outbox WHERE community_id=? AND kind=? AND round=?',(tid,h['kind'],h['round'])).fetchone()
            if o:c.execute('INSERT INTO live_outbox VALUES(?,?,?,?,?)',(tid,'cases',n,o['content'],o['status']))
        for h in c.execute('SELECT winner,entries,created FROM studio_draws WHERE community_id=? ORDER BY id',(tid,)).fetchall():
            n+=1;c.execute('INSERT INTO live_history VALUES(?,?,?,?,?,?,?,?)',(tid,'cases',n,'manual:legacy',h['winner'],h['entries'],'legacy',h['created']))
        c.execute("UPDATE live_tool SET round=? WHERE community_id=? AND kind='cases'",(n,tid))
        for r in old:
            if r['kind']!='cases':c.execute('INSERT OR IGNORE INTO retired_giveaway_source VALUES(?,?)',(r['token'],tid))
        c.execute("DELETE FROM live_tool WHERE community_id=? AND kind<>'cases'",(tid,))
        c.execute('INSERT INTO giveaway_upgrade VALUES(?,?)',(tid,now()))
    def live_tools(self,aid,tid,k=None,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);self._merge_giveaway(c,tid)
        return super().live_tools(aid,tid,k,data)
    def live(self,aid,tid,data=None):
        # Old plain draw is an archive, not a second active giveaway.
        if data is not None:
            with self.db() as c:self.require(c,aid,tid,True)
            raise Problem(410,'Use Giveaway Studio for all draws')
        return super().live(aid,tid)
    def live_overlay(self,token):
        with self.db() as c:
            if c.execute('SELECT 1 FROM retired_giveaway_source WHERE token=?',(token,)).fetchone():
                return {'visible':False,'reveal_style':'cases','phase':'collecting','server_time':time.time(),'retired':True,'reveal_build':'1.9.1'}
        return super().live_overlay(token)
    def overlay(self,token):
        # Validate legacy token, but do not show retired manual draws.
        super().overlay(token)
        return {'visible':0}
    def overview(self,aid,tid):
        v=super().overview(aid,tid)
        with self.db() as c:
            v['draws']=c.execute('SELECT count(*) FROM live_history WHERE community_id=?',(tid,)).fetchone()[0]
            from datetime import datetime, timezone, timedelta
            today=datetime.fromtimestamp(now(),timezone.utc).date()
            start=(today-timedelta(days=13)).isoformat()
            month=today.isoformat()[:7]
            # Owner access was already checked by the parent method. Repeat inside this read transaction.
            self.require(c,aid,tid,True)
            daily={r['day']:dict(r) for r in c.execute("SELECT day, SUM(xp) xp, SUM(messages) messages FROM xp_daily WHERE community_id=? AND day>=? AND day<=? AND provider IN ('kick','twitch','discord','telegram','missions') GROUP BY day",(tid,start,today.isoformat()))}
            v['activity_days']=[{'day':d,'xp':int(daily.get(d,{}).get('xp',0) or 0),'messages':int(daily.get(d,{}).get('messages',0) or 0)} for d in [(today-timedelta(days=i)).isoformat() for i in range(13,-1,-1)]]
            v['active_members_14d']=c.execute("SELECT COUNT(DISTINCT account_id) FROM xp_daily WHERE community_id=? AND day>=? AND day<=? AND provider IN ('kick','twitch','discord','telegram','missions') AND (xp>0 OR messages>0)",(tid,start,today.isoformat())).fetchone()[0]
            v['monthly_activity_xp']=c.execute("SELECT COALESCE(SUM(xp),0) FROM xp_daily WHERE community_id=? AND substr(day,1,7)=? AND provider IN ('kick','twitch','discord','telegram','missions')",(tid,month)).fetchone()[0]
            v['monthly_messages']=c.execute("SELECT COALESCE(SUM(messages),0) FROM xp_daily WHERE community_id=? AND substr(day,1,7)=? AND provider IN ('kick','twitch','discord','telegram')",(tid,month)).fetchone()[0]
            # Daily aggregate capacity uses linked, unblocked community accounts,
            # not the monthly distribution of XP among providers.
            from activity import PLATFORMS
            rules={r['provider']:r for r in c.execute('SELECT provider,points,cap FROM xp_rules WHERE community_id=?',(tid,))}
            linked={r['provider']:r['n'] for r in c.execute("""SELECT i.provider,COUNT(*) n FROM xp_identity i JOIN memberships m ON m.account_id=i.account_id WHERE m.community_id=? AND NOT EXISTS(SELECT 1 FROM admin_account_blocks b WHERE b.account_id=i.account_id) GROUP BY i.provider""",(tid,))}
            earned={r['provider']:r['xp'] for r in c.execute('SELECT provider,COALESCE(SUM(xp),0) xp FROM xp_daily WHERE community_id=? AND day=? GROUP BY provider',(tid,today.isoformat()))}
            v['platform_daily']=[]
            for provider in PLATFORMS:
                rule=rules.get(provider,{'points':1,'cap':100})
                cap=rule['cap'] if rule['points']>0 else 0
                n=linked.get(provider,0)
                v['platform_daily'].append(dict(provider=provider,xp=int(earned.get(provider,0)),cap_per_member=cap,linked_members=n,capacity=cap*n))
            v['missions_today_xp']=int(earned.get('missions',0))


        return v
    def upcoming_public_contests(self,aid):
        from datetime import datetime, timezone, timedelta
        today=datetime.fromtimestamp(now(),timezone.utc).date()
        with self.db() as c:
            rows=c.execute("""SELECT d.* FROM contest_defs d JOIN growth_settings g ON g.community_id=d.community_id AND g.public=1
              WHERE d.visibility='public' AND d.archived=0 AND d.start_day>? AND d.start_day<=?
              AND NOT EXISTS(SELECT 1 FROM admin_community_holds h WHERE h.community_id=d.community_id)
              ORDER BY d.start_day,d.id LIMIT 30""",(today.isoformat(),(today+timedelta(days=30)).isoformat())).fetchall()
            return [self.contest_view(c,r,aid) for r in rows]
    def backup(self,destination):
        return backup_database(self.path,destination)
    def start_backup_worker(self):
        directory=self.path.parent/'backups'
        def loop():
            while True:
                try:
                    dest=directory/('talk2me-'+time.strftime('%Y%m%d',time.gmtime())+'.sqlite3')
                    if not dest.exists():self.backup(dest)
                    for old in sorted(directory.glob('talk2me-*.sqlite3'),reverse=True)[7:]:old.unlink()
                except Exception as e:print('Backup worker:',type(e).__name__,flush=True)
                time.sleep(3600)
        threading.Thread(target=loop,daemon=True,name='beta-backup').start()

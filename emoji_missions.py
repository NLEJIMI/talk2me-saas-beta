"""Automatic daily missions. Immutable instance snapshots; shared mission ledger."""
import json, re, secrets, uuid, unicodedata
from datetime import datetime, timezone, timedelta
from platform_db import Problem, now, clean
from activity import utc_day
from emoji_bank import CATEGORIES, QUESTIONS

DEFAULT={'reward':50,'answer_seconds':20,'difficulty':'Mixed','categories':list(CATEGORIES)}
SCHEMA='''
CREATE TABLE IF NOT EXISTS emoji_questions(id TEXT PRIMARY KEY, category TEXT NOT NULL, difficulty TEXT NOT NULL, clue TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, distractors TEXT NOT NULL, language TEXT NOT NULL, active INTEGER NOT NULL, version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS emoji_instances(id TEXT PRIMARY KEY REFERENCES mission_defs(id) ON DELETE CASCADE, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE, day TEXT NOT NULL, question_id TEXT NOT NULL REFERENCES emoji_questions(id), snapshot TEXT NOT NULL, reward INTEGER NOT NULL, answer_seconds INTEGER NOT NULL, UNIQUE(community_id,day));
CREATE INDEX IF NOT EXISTS emoji_usage ON emoji_instances(community_id,question_id,day);
CREATE TABLE IF NOT EXISTS emoji_attempts(instance_id TEXT NOT NULL REFERENCES emoji_instances(id) ON DELETE CASCADE, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, started INTEGER NOT NULL, deadline INTEGER NOT NULL, options TEXT NOT NULL, submitted INTEGER, choice INTEGER, status TEXT NOT NULL DEFAULT 'playing', awarded INTEGER NOT NULL DEFAULT 0, completed INTEGER, PRIMARY KEY(instance_id,account_id));
CREATE INDEX IF NOT EXISTS emoji_attempt_deadlines ON emoji_attempts(deadline) WHERE status='playing';
CREATE TABLE IF NOT EXISTS emoji_seed_meta(version INTEGER PRIMARY KEY);
'''

def normalize(x):return unicodedata.normalize('NFKC',x).casefold().strip()
def clue_key(value):return tuple(sorted(normalize(value).replace('\ufe0f','').replace('\ufe0e','').split()))
def validate_config(raw):
    if not isinstance(raw,dict) or set(raw)!=set(DEFAULT):raise Problem(400,'Invalid Daily Emoji settings')
    if type(raw['reward']) is not int or not 0<=raw['reward']<=500 or type(raw['answer_seconds']) is not int or not 5<=raw['answer_seconds']<=120:raise Problem(400,'Use 0–500 XP and 5–120 seconds')
    if raw['difficulty'] not in ('Easy','Mixed','Hard'):raise Problem(400,'Invalid difficulty')
    cats=raw['categories']
    if not isinstance(cats,list) or not cats or any(not isinstance(x,str) or x not in CATEGORIES for x in cats) or len(set(cats))!=len(cats):raise Problem(400,'Select at least one valid category')
    return {**raw,'categories':[x for x in CATEGORIES if x in cats]}

def validate_question(raw):
    if not isinstance(raw,dict):raise Problem(400,'Invalid question')
    cat=raw.get('category');diff=raw.get('difficulty');language=raw.get('language','en');enabled=raw.get('active',True)
    if cat not in CATEGORIES or diff not in ('Easy','Hard') or language!='en' or type(enabled) is not bool:raise Problem(400,'Invalid category, difficulty, language or active status')
    clue=clean(raw.get('clue'),2,100,'emoji clue');parts=clue.split()
    if not 2<=len(parts)<=6 or any(not any(unicodedata.category(ch)=='So' or 0x1F1E6<=ord(ch)<=0x1F1FF for ch in p) or any(unicodedata.category(ch).startswith(('L','N')) for ch in p) for p in parts):raise Problem(400,'Use 2–6 space-separated emojis')
    question=clean(raw.get('question'),2,160,'question');answer=clean(raw.get('answer'),1,120,'correct answer');wrong=raw.get('distractors')
    if not isinstance(wrong,list) or len(wrong)!=3:raise Problem(400,'Exactly three distractors required')
    wrong=[clean(x,1,120,'distractor') for x in wrong]
    if len(set(map(normalize,[answer,*wrong])))!=4:raise Problem(400,'All four options must be distinct')
    return dict(category=cat,difficulty=diff,clue=' '.join(parts),question=question,answer=answer,distractors=wrong,language=language,active=enabled)

def question_view(r):
    v=dict(r);v['distractors']=json.loads(v['distractors']);v['active']=bool(v['active']);return v

def insert_question(c,q):
    c.execute('INSERT INTO emoji_questions VALUES(?,?,?,?,?,?,?,?,?,?)',(q['id'],q['category'],q['difficulty'],q['clue'],q['question'],q['answer'],json.dumps(q['distractors'],ensure_ascii=False),q['language'],int(q['active']),q['version']))

class EmojiMixin:
    def init_emoji(self,c):
        c.executescript(SCHEMA)
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM emoji_seed_meta WHERE version=1').fetchone():
            for q in QUESTIONS:
                v=validate_question(q);insert_question(c,{**v,'id':q['id'],'version':1})
            c.execute('INSERT INTO emoji_seed_meta VALUES(1)')
    def _emoji_setting(self,c,tid):
        r=c.execute("SELECT enabled,config FROM widget_registry WHERE community_id=? AND kind='emoji'",(tid,)).fetchone()
        return (bool(r['enabled']),json.loads(r['config'])) if r else (False,DEFAULT.copy())
    def emoji_settings(self,aid,tid,data):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True);enabled,cfg=self._emoji_setting(c,tid)
            was_enabled=enabled
            if was_enabled:self._emoji_instance(c,tid,utc_day(now()))
            enabled=data.get('enabled',enabled);cfg=validate_config(data.get('config',cfg))
            if type(enabled) is not bool:raise Problem(400,'Invalid enabled status')
            if enabled:
                categories=cfg['categories'];query='SELECT 1 FROM emoji_questions WHERE active=1 AND category IN ('+','.join('?'*len(categories))+')';params=list(categories)
                if cfg['difficulty']!='Mixed':query+=' AND difficulty=?';params.append(cfg['difficulty'])
                if not c.execute(query+' LIMIT 1',params).fetchone():raise Problem(409,'No active content matches these categories and difficulty')
            c.execute("INSERT INTO widget_registry(community_id,kind,enabled,config,token) VALUES(?,'emoji',?,?,NULL) ON CONFLICT(community_id,kind) DO UPDATE SET enabled=excluded.enabled,config=excluded.config",(tid,int(enabled),json.dumps(cfg)))
            self.audit(c,tid,aid,'widget.settings.emoji')
            # Activation fixes today's content and rules immediately; later changes affect tomorrow.
            if enabled:self._emoji_instance(c,tid,utc_day(now()))
    def _emoji_instance(self,c,tid,today):
        row=c.execute('SELECT * FROM emoji_instances WHERE community_id=? AND day=?',(tid,today)).fetchone()
        if row:return row
        enabled,cfg=self._emoji_setting(c,tid)
        if not enabled:return None
        cats=cfg['categories'];params=[tid,*cats];q="SELECT q.*, (SELECT MAX(i.day) FROM emoji_instances i WHERE i.community_id=? AND i.question_id=q.id) last_used FROM emoji_questions q WHERE q.active=1 AND q.category IN ("+','.join('?'*len(cats))+')'
        if cfg['difficulty']!='Mixed':q+=' AND q.difficulty=?';params.append(cfg['difficulty'])
        q+=' ORDER BY last_used IS NOT NULL,last_used,random() LIMIT 1';r=c.execute(q,params).fetchone()
        if not r:return None
        snap=question_view(r);snap.pop('last_used',None);mid=uuid.uuid4().hex;t=now()
        # Shared mission_defs + mission_claims preserve mission analytics and existing privacy export.
        c.execute('INSERT INTO mission_defs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,tid,'emoji','Daily Emoji','Guess the emojis',cfg['reward'],today,today,'[]',None,'',0,t))
        c.execute('INSERT INTO emoji_instances VALUES(?,?,?,?,?,?,?)',(mid,tid,today,snap['id'],json.dumps(snap,ensure_ascii=False),cfg['reward'],cfg['answer_seconds']))
        return c.execute('SELECT * FROM emoji_instances WHERE id=?',(mid,)).fetchone()
    def _emoji_finish(self,c,i,a,aid,t,choice=None):
        if a['status']!='playing':return a
        opts=json.loads(a['options']);snap=json.loads(i['snapshot']);expired=t>=a['deadline']
        result='timeout' if expired else 'correct' if opts[choice]==snap['answer'] else 'incorrect';xp=i['reward'] if result=='correct' else 0
        picked=None if expired else choice;completed=a['deadline'] if expired else t
        c.execute('UPDATE emoji_attempts SET submitted=?,choice=?,status=?,awarded=?,completed=? WHERE instance_id=? AND account_id=?',(None if expired else t,picked,result,xp,completed,i['id'],aid))
        c.execute('INSERT INTO mission_claims VALUES(?,?,?,?,?,?)',(i['id'],aid,i['day'],picked,xp,completed))
        if xp:c.execute('INSERT INTO xp_daily VALUES(?,?,?,?,?,?,?) ON CONFLICT(community_id,account_id,provider,day) DO UPDATE SET xp=xp+excluded.xp,last_at=excluded.last_at',(i['community_id'],aid,'missions',i['day'],xp,0,t))
        self.audit(c,i['community_id'],aid,'mission.emoji.'+result)
        return c.execute('SELECT * FROM emoji_attempts WHERE instance_id=? AND account_id=?',(i['id'],aid)).fetchone()
    def _emoji_expire(self,c,tid,aid,t):
        rows=c.execute("SELECT i.* FROM emoji_instances i JOIN emoji_attempts a ON a.instance_id=i.id WHERE i.community_id=? AND a.account_id=? AND a.status='playing' AND a.deadline<=?",(tid,aid,t)).fetchall()
        for i in rows:
            a=c.execute('SELECT * FROM emoji_attempts WHERE instance_id=? AND account_id=?',(i['id'],aid)).fetchone();self._emoji_finish(c,i,a,aid,t)
    def _emoji_expire_all(self,c,t,limit=100):
        rows=c.execute("SELECT instance_id,account_id FROM emoji_attempts WHERE status='playing' AND deadline<=? ORDER BY deadline LIMIT ?",(t,limit)).fetchall()
        for r in rows:
            i=c.execute('SELECT * FROM emoji_instances WHERE id=?',(r['instance_id'],)).fetchone();a=c.execute('SELECT * FROM emoji_attempts WHERE instance_id=? AND account_id=?',(r['instance_id'],r['account_id'])).fetchone()
            self._emoji_finish(c,i,a,r['account_id'],t)
    def _emoji_view(self,i,a,t):
        snap=json.loads(i['snapshot']);state=a['status'] if a else 'ready';done=state not in ('ready','playing')
        v=dict(id=i['id'],kind='emoji',title='Daily Emoji',description='Guess the emojis',xp=i['reward'],start_day=i['day'],end_day=i['day'],active=True,archived=0,completed=done,earned=a['awarded'] if a else 0,answer_seconds=i['answer_seconds'],state=state,category=snap['category'],server_time=t,options=[])
        if a:
            v.update(clue=snap['clue'],question=snap['question'],options=json.loads(a['options']),deadline=a['deadline'])
            if done:v.update(correct=state=='correct',correct_choice=v['options'].index(snap['answer']),selected_choice=a['choice'])
        return v
    def emoji(self,aid,tid,data=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid);t=now();today=utc_day(t);self._emoji_expire(c,tid,aid,t)
            action=data.get('action') if data is not None else 'status'
            if action not in ('status','start','answer'):raise Problem(400,'Invalid Daily Emoji action')
            if action=='answer' or (action=='status' and data and data.get('id')):
                i=c.execute('SELECT * FROM emoji_instances WHERE community_id=? AND id=?',(tid,data.get('id'))).fetchone()
            else:i=self._emoji_instance(c,tid,today)
            if not i:
                if action=='status':return None
                raise Problem(404,'Daily Emoji not available')
            if action=='start' and data.get('id')!=i['id']:raise Problem(409,'Daily mission changed. Refresh to continue.')
            a=c.execute('SELECT * FROM emoji_attempts WHERE instance_id=? AND account_id=?',(i['id'],aid)).fetchone()
            if action=='start' and not a:
                snap=json.loads(i['snapshot']);opts=[snap['answer'],*snap['distractors']];secrets.SystemRandom().shuffle(opts)
                deadline=min(t+i['answer_seconds'],int((datetime.fromisoformat(today).replace(tzinfo=timezone.utc)+timedelta(days=1)).timestamp()))
                c.execute('INSERT INTO emoji_attempts(instance_id,account_id,started,deadline,options) VALUES(?,?,?,?,?)',(i['id'],aid,t,deadline,json.dumps(opts,ensure_ascii=False)))
                self.audit(c,tid,aid,'mission.emoji.start');a=c.execute('SELECT * FROM emoji_attempts WHERE instance_id=? AND account_id=?',(i['id'],aid)).fetchone()
            if action=='answer':
                if not a:raise Problem(409,'Start the mission first')
                if a['status']=='playing':
                    choice=data.get('choice')
                    if type(choice) is not int or not 0<=choice<4:raise Problem(400,'Choose an answer')
                    a=self._emoji_finish(c,i,a,aid,t,choice)
            return self._emoji_view(i,a,t)
    def emoji_admin(self,aid,data=None,filters=None):
        self.require_admin(aid);filters=filters or {}
        with self.db() as c:
            if data is not None:
                c.execute('BEGIN IMMEDIATE');action=data.get('action')
                if action=='export':return {'items':[question_view(r) for r in c.execute('SELECT * FROM emoji_questions ORDER BY id')]}
                if action=='save':raws=[data.get('question')]
                elif action=='import':raws=data.get('items')
                elif action=='toggle':
                    if type(data.get('active')) is not bool:raise Problem(400,'Invalid status')
                    if not c.execute('UPDATE emoji_questions SET active=? WHERE id=?',(int(data['active']),data.get('id'))).rowcount:raise Problem(404,'Question not found')
                    self.commercial_log(c,aid,'emoji.toggle',data['id']);return {'ok':True}
                else:raise Problem(400,'Invalid library action')
                if not isinstance(raws,list) or not 1<=len(raws)<=1000:raise Problem(400,'Import 1–1000 questions')
                saved=[]
                for raw in raws:
                    v=validate_question(raw);qid=raw.get('id') or 'emoji-'+uuid.uuid4().hex
                    if not isinstance(qid,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',qid):raise Problem(400,'Invalid question ID')
                    old=c.execute('SELECT * FROM emoji_questions WHERE id=?',(qid,)).fetchone()
                    if action=='import' and old:raise Problem(409,'Question ID already exists: '+qid)
                    for row in c.execute('SELECT id,clue,category,answer FROM emoji_questions WHERE id<>?',(qid,)):
                        if clue_key(row['clue'])==clue_key(v['clue']) or (row['category']==v['category'] and normalize(row['answer'])==normalize(v['answer'])):raise Problem(409,'Duplicate clue or answer: '+v['answer'])
                    version=old['version']+1 if old else 1
                    if old:c.execute('UPDATE emoji_questions SET category=?,difficulty=?,clue=?,question=?,answer=?,distractors=?,language=?,active=?,version=? WHERE id=?',(v['category'],v['difficulty'],v['clue'],v['question'],v['answer'],json.dumps(v['distractors'],ensure_ascii=False),v['language'],int(v['active']),version,qid))
                    else:insert_question(c,{**v,'id':qid,'version':version})
                    saved.append(qid)
                self.commercial_log(c,aid,'emoji.'+action,str(len(saved)));return {'ok':True,'saved':saved}
            rows=[question_view(r) for r in c.execute('SELECT * FROM emoji_questions ORDER BY category,id')];q=normalize(str(filters.get('q',''))[:160]);cat=filters.get('category');difficulty=filters.get('difficulty');items=[r for r in rows if (not cat or r['category']==cat) and (not difficulty or r['difficulty']==difficulty) and (not q or q in normalize(r['answer']+' '+r['clue']+' '+r['question']+' '+r['id']))]
            usage={r['question_id']:dict(count=r['n'],last=r['last']) for r in c.execute('SELECT question_id,count(*) n,max(day) last FROM emoji_instances GROUP BY question_id')}
            for r in items:r['usage']=usage.get(r['id'],dict(count=0,last=None))
            history=[]
            if filters.get('history'):history=[dict(r) for r in c.execute('SELECT day,community_id,id, json_extract(snapshot,\'$.version\') version FROM emoji_instances WHERE question_id=? ORDER BY day DESC LIMIT 200',(filters['history'],))]
            return {'items':items,'total':len(rows),'active':sum(r['active'] for r in rows),'categories':{k:sum(r['category']==k for r in rows) for k in CATEGORIES},'history':history}

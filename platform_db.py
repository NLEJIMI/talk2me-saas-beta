"""TALK2ME SaaS foundation: platform identities and tenant-scoped permissions.
No legacy engine or production database access in this module.
"""
import contextlib, hashlib, hmac, re, secrets, sqlite3, time, uuid
from pathlib import Path

class Problem(Exception):
    def __init__(self,status,message): super().__init__(message); self.status=status

SCHEMA='''
CREATE TABLE IF NOT EXISTS accounts (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('creator','member')), salt BLOB NOT NULL, password_hash BLOB NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS communities (
 id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS memberships (
 community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 role TEXT NOT NULL CHECK(role IN ('owner','member')), joined INTEGER NOT NULL,
 PRIMARY KEY(community_id, account_id));
CREATE UNIQUE INDEX IF NOT EXISTS one_owner ON memberships(community_id) WHERE role='owner';
CREATE TABLE IF NOT EXISTS community_settings (
 community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE,
 description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#018DFF');
CREATE TABLE IF NOT EXISTS invites (
 token_hash TEXT PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL, uses_left INTEGER NOT NULL CHECK(uses_left>=0));
CREATE TABLE IF NOT EXISTS admin_account_blocks(account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, reason TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS admin_community_holds(community_id TEXT PRIMARY KEY REFERENCES communities(id) ON DELETE CASCADE, reason TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS admin_beta_settings(kind TEXT PRIMARY KEY CHECK(kind IN ('creator','member')), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)));
CREATE INDEX IF NOT EXISTS membership_account ON memberships(account_id);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
 actor_id TEXT NOT NULL, action TEXT NOT NULL, created INTEGER NOT NULL);
'''

def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def password_hash(password,salt): return hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600_000)
def clean(value,minimum,maximum,label):
    if not isinstance(value,str) or not minimum<=len(value.strip())<=maximum: raise Problem(400,'Invalid '+label)
    return value.strip()
def now(): return int(time.time())

class Platform:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as c:
            c.execute('PRAGMA journal_mode=WAL'); c.executescript(SCHEMA)
    @contextlib.contextmanager
    def db(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            with c: yield c
        finally: c.close()
    def register(self,email,name,password,kind,community_name=None,terms_version=None):
        email=clean(email,5,254,'email').lower(); name=clean(name,2,60,'name')
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise Problem(400,'Invalid email')
        if kind not in ('creator','member'): raise Problem(400,'Invalid account type')
        if not isinstance(password,str) or not 12<=len(password)<=128: raise Problem(400,'Password must be 12–128 characters')
        community_name=clean(community_name,2,80,'community name') if community_name else None
        if community_name and kind!='creator':raise Problem(400,'Creator account required')
        salt=secrets.token_bytes(16); hashed=password_hash(password,salt); aid=uuid.uuid4().hex
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            gate=c.execute('SELECT enabled FROM admin_beta_settings WHERE kind=?',(kind,)).fetchone()
            if gate is not None and not gate[0]:raise Problem(403,'Beta registration is currently closed for this account type')
            try: c.execute('INSERT INTO accounts VALUES(?,?,?,?,?,?,?)',(aid,email,name,kind,salt,hashed,now()))
            except sqlite3.IntegrityError: raise Problem(409,'Registration unavailable')
            if terms_version is not None:c.execute("INSERT INTO trust_acceptance VALUES(?,?,?)",(aid,terms_version,now()))
            if community_name:
                tid=uuid.uuid4().hex;slug=re.sub(r'[^a-z0-9]+','-',community_name.lower()).strip('-')[:28].strip('-') or 'community'
                slug=slug+'-'+tid[:10]
                c.execute('INSERT INTO communities VALUES(?,?,?,?)',(tid,slug,community_name,now()))
                c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,aid,'owner',now()))
                c.execute('INSERT INTO community_settings(community_id) VALUES(?)',(tid,))
                self.audit(c,tid,aid,'community.create')
        return self.login(email,password)
    def login(self,email,password):
        if not isinstance(email,str) or not isinstance(password,str) or len(email)>254 or len(password)>128: raise Problem(401,'Invalid credentials')
        with self.db() as c:
            r=c.execute('SELECT * FROM accounts WHERE email=?',(email.strip().lower(),)).fetchone()
            check=password_hash(password,r['salt'] if r else b'\0'*16)
            if not r or not hmac.compare_digest(check,r['password_hash']): raise Problem(401,'Invalid credentials')
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM admin_account_blocks WHERE account_id=?',(r['id'],)).fetchone():raise Problem(403,'Account access suspended')
            # Recheck credentials in the write transaction after hashing.
            fresh=c.execute('SELECT password_hash FROM accounts WHERE id=?',(r['id'],)).fetchone()
            if not fresh or not hmac.compare_digest(check,fresh[0]):raise Problem(401,'Invalid credentials')
            token=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<=?',(now(),))
            c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),r['id'],now()+7*86400))
            return token,self.public_account(r)
    @staticmethod
    def public_account(r): return {k:r[k] for k in ('id','email','name','kind')}
    def account(self,token):
        if not token or len(token)>128: raise Problem(401,'Sign in required')
        with self.db() as c:
            r=c.execute('SELECT a.* FROM sessions s JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=? AND s.expires>? AND NOT EXISTS(SELECT 1 FROM admin_account_blocks b WHERE b.account_id=a.id)',(digest(token),now())).fetchone()
            if not r: raise Problem(401,'Sign in required')
            return self.public_account(r)
    def logout(self,token):
        if token:
            with self.db() as c:c.execute('DELETE FROM sessions WHERE token_hash=?',(digest(token),))
    def update_profile(self,aid,name):
        name=clean(name,2,60,'name')
        with self.db() as c:
            c.execute('UPDATE accounts SET name=? WHERE id=?',(name,aid))
            r=c.execute('SELECT * FROM accounts WHERE id=?',(aid,)).fetchone()
            if not r:raise Problem(401,'Sign in required')
            return self.public_account(r)
    def change_password(self,aid,token,current_password,new_password):
        if not isinstance(current_password,str) or not 1<=len(current_password)<=128:raise Problem(400,'Enter current password')
        if not isinstance(new_password,str) or not 12<=len(new_password)<=128:raise Problem(400,'Password must be 12–128 characters')
        if current_password==new_password:raise Problem(400,'Choose a different password')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            r=c.execute('SELECT salt,password_hash FROM accounts WHERE id=?',(aid,)).fetchone()
            session=c.execute('SELECT 1 FROM sessions WHERE token_hash=? AND account_id=? AND expires>?',(digest(token),aid,now())).fetchone()
            if not r or not session:raise Problem(401,'Sign in required')
            if not hmac.compare_digest(password_hash(current_password,r['salt']),r['password_hash']):raise Problem(403,'Current password is incorrect')
            salt=secrets.token_bytes(16)
            c.execute('UPDATE accounts SET salt=?,password_hash=? WHERE id=?',(salt,password_hash(new_password,salt),aid))
            c.execute('DELETE FROM sessions WHERE account_id=? AND token_hash<>?',(aid,digest(token)))
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_mail_tokens'").fetchone():c.execute("DELETE FROM core_mail_tokens WHERE account_id=? AND purpose='reset'",(aid,))
        return {'ok':True}
    def list_communities(self,aid):
        with self.db() as c:return [dict(r) for r in c.execute('SELECT t.id,t.slug,t.name,m.role FROM memberships m JOIN communities t ON t.id=m.community_id WHERE m.account_id=? ORDER BY t.name',(aid,))]
    def create(self,aid,name,slug):
        name=clean(name,2,80,'community name'); slug=clean(slug,3,40,'slug').lower()
        if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',slug): raise Problem(400,'Use letters, numbers and hyphens in slug')
        tid=uuid.uuid4().hex
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT kind FROM accounts WHERE id=?',(aid,)).fetchone()['kind']!='creator': raise Problem(403,'Creator account required')
            if c.execute("SELECT 1 FROM memberships WHERE account_id=? AND role='owner' LIMIT 1",(aid,)).fetchone(): raise Problem(409,'Creator plan includes one community')
            try:c.execute('INSERT INTO communities VALUES(?,?,?,?)',(tid,slug,name,now()))
            except sqlite3.IntegrityError:raise Problem(409,'Community address already taken')
            c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,aid,'owner',now()))
            c.execute('INSERT INTO community_settings(community_id) VALUES(?)',(tid,))
            self.audit(c,tid,aid,'community.create')
        return self.community(aid,tid)
    @staticmethod
    def require(c,aid,tid,owner=False):
        if c.execute('SELECT 1 FROM admin_account_blocks WHERE account_id=?',(aid,)).fetchone():raise Problem(403,'Account access suspended')
        r=c.execute('SELECT role FROM memberships WHERE account_id=? AND community_id=?',(aid,tid)).fetchone()
        if not r:raise Problem(404,'Community not found')
        if owner and r['role']!='owner':raise Problem(403,'Community owner required')
        return r['role']
    @staticmethod
    def audit(c,tid,aid,action):c.execute('INSERT INTO audit(community_id,actor_id,action,created) VALUES(?,?,?,?)',(tid,aid,action,now()))
    def community(self,aid,tid):
        with self.db() as c:
            role=self.require(c,aid,tid)
            r=c.execute('SELECT t.id,t.slug,t.name,s.description,s.color FROM communities t JOIN community_settings s ON s.community_id=t.id WHERE t.id=?',(tid,)).fetchone()
            return dict(r,role=role)
    def settings(self,aid,tid,description,color):
        description=clean(description,0,500,'description'); color=clean(color,7,7,'color')
        if not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise Problem(400,'Invalid color')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            c.execute('UPDATE community_settings SET description=?,color=? WHERE community_id=?',(description,color,tid));self.audit(c,tid,aid,'settings.update')
        return self.community(aid,tid)
    def invite(self,aid,tid):
        token=secrets.token_urlsafe(24)
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            c.execute('INSERT INTO invites VALUES(?,?,?,?)',(digest(token),tid,now()+86400,1)); self.audit(c,tid,aid,'invite.create')
        return {'code':token,'expires_in':86400,'uses':1}
    def join(self,aid,code):
        code=clean(code,10,128,'invite code')
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM invites WHERE token_hash=? AND expires>? AND uses_left>0',(digest(code),now())).fetchone()
            if not r:raise Problem(404,'Invite unavailable')
            tid=r['community_id']
            if not c.execute('SELECT 1 FROM memberships WHERE account_id=? AND community_id=?',(aid,tid)).fetchone():
                c.execute('INSERT INTO memberships VALUES(?,?,?,?)',(tid,aid,'member',now()));c.execute('UPDATE invites SET uses_left=uses_left-1 WHERE token_hash=?',(digest(code),));self.audit(c,tid,aid,'member.join')
        return self.community(aid,tid)
    def members(self,aid,tid):
        with self.db() as c:
            self.require(c,aid,tid,True)
            return [dict(r) for r in c.execute('SELECT a.id,a.name,m.role,m.joined FROM memberships m JOIN accounts a ON a.id=m.account_id WHERE m.community_id=? ORDER BY m.joined',(tid,))]
    def remove(self,aid,tid,target):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE');self.require(c,aid,tid,True)
            if not c.execute("DELETE FROM memberships WHERE community_id=? AND account_id=? AND role='member'",(tid,target)).rowcount:raise Problem(404,'Member not found')
            self.audit(c,tid,aid,'member.remove')
        return {'ok':True}

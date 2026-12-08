import os, json, hmac, time, threading
from collections import defaultdict,deque
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from platform_db import Platform,Problem
from studio import StudioPlatform
from activity import ActivityPlatform
from missions import MissionsPlatform
from growth import GrowthPlatform
from commercial import CommercialPlatform
from core import CorePlatform
from widgets import WidgetPlatform
from live_tools import LivePlatform
from growth_completion import GrowthCompletionPlatform
from beta import BetaPlatform,pre_upgrade_backup
from billing import BillingPlatform
from trust import TrustPlatform, VERSION
from engagement import EngagementPlatform
from chat_tools import ChatPlatform
from stream_widgets import StreamPlatform

HERE=Path(__file__).parent
CALLBACK_HTML=b'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TALK2ME - Authorization</title><link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/athletic.css?v=2135"><script defer src="/oauth/continue.js"></script></head><body><header><a class="wordmark" href="/"><img src="/brand-talk2me.png" alt="TALK2ME" width="172" height="58"></a></header><main><section class="panel"><h2>Complete your connection</h2><p id="status" role="status" aria-live="polite">Continue in the same browser where you started the connection.</p><div class="actions"><button id="continue">Continue authorization</button><a class="button outline" href="/">Back to TALK2ME</a></div></section></main></body></html>'''
CALLBACK_JS=b'''"use strict";
const params=new URLSearchParams(location.search), provider=location.pathname.split("/")[2];
const payload={provider,state:params.get("state")||"",code:params.get("code")||"",cancelled:params.has("error")};
history.replaceState(null,"",location.pathname);
const status=document.getElementById("status"),button=document.getElementById("continue");
button.onclick=async()=>{button.disabled=true;status.textContent="Checking the original TALK2ME session...";try{const r=await fetch("/api/oauth/complete",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),cache:"no-store"});const v=await r.json();if(!r.ok)throw Error(r.status===401?"Your original TALK2ME session is unavailable. Return, sign in and start Connect again in this browser.":v.error||"Authorization failed. Start Connect again.");if(typeof v.location!=="string"||!(v.location.startsWith("/?")||v.location.startsWith("/chat-studio?")))throw Error("Unexpected response");location.replace(v.location);}catch(e){status.textContent=e.message;}};
''' 
class App(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,addr,db,origin,signup_code,secure=True):
        self.platform=db;self.origin=origin.rstrip('/');self.signup_code=signup_code;self.secure=secure
        self.attempts=defaultdict(deque);self.rate_lock=threading.Lock();self.stats_lock=threading.Lock();self.stats=[0,0,0];super().__init__(addr,Handler)
    def record(self,status):
        with self.stats_lock:
            self.stats[0]+=1
            self.stats[1]+=int(status>=500)
            self.stats[2]+=int(status==429)
    def start_monitor(self):
        def loop():
            while True:
                time.sleep(60)
                with self.stats_lock:counts=self.stats[:];self.stats[:]=[0,0,0]
                print(f'Beta health: requests={counts[0]} server_errors={counts[1]} rate_limited={counts[2]}',flush=True)
        threading.Thread(target=loop,daemon=True,name='beta-monitor').start()
    def rate(self,key,limit=20):
        with self.rate_lock:
            t=time.monotonic()
            if len(self.attempts)>5000:
                self.attempts=defaultdict(deque,{k:v for k,v in self.attempts.items() if v and t-v[-1]<60})
            q=self.attempts[key]
            while q and t-q[0]>60:q.popleft()
            if len(q)>=limit:raise Problem(429,'Too many requests; try again shortly')
            q.append(t)
class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(20);super().setup()
    def log_message(self,fmt,*args):pass # no paths, credentials or invitation codes in logs
    def token(self):
        try:c=SimpleCookie(self.headers.get('Cookie',''));return c['t2beta'].value if 't2beta' in c else ''
        except Exception:return ''
    def cookie(self,t):return 't2beta='+t+'; Path=/; HttpOnly; SameSite=Lax; Max-Age='+str(604800 if t else 0)+('; Secure' if self.server.secure else '')
    def output(self,status,data,ctype='application/json; charset=utf-8',cookie=None):
        self.server.record(status)
        raw=json.dumps(data,ensure_ascii=False).encode() if ctype.startswith('application/json') else data
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https://images.kick.com https://static-cdn.jtvnw.net; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie is not None:self.send_header('Set-Cookie',self.cookie(cookie))
        self.end_headers();self.wfile.write(raw)
    def media_output(self,mime,raw):
        # Chromium video needs byte ranges for reliable playback/metadata seeking.
        n=len(raw);start=0;end=n-1;status=200;requested=self.headers.get('Range')
        if requested:
            import re
            match=re.fullmatch(r'bytes=(\d*)-(\d*)',requested)
            try:
                if not match or not any(match.groups()):raise ValueError()
                a,b=match.groups()
                if a:start=int(a);end=min(n-1,int(b)) if b else n-1
                else:start=max(0,n-int(b))
                if not 0<=start<=end<n:raise ValueError()
                status=206
            except (ValueError,OverflowError):
                self.send_response(416);self.send_header('Content-Range','bytes */'+str(n));self.send_header('Content-Length','0');self.end_headers();return
        self.server.record(status);self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Cross-Origin-Resource-Policy','same-origin');self.send_header('Content-Security-Policy',"default-src 'none'; sandbox")
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{n}')
        self.end_headers();self.wfile.write(raw[start:end+1])
    def complete_oauth(self,aid,provider,state,code,cancelled=False):
        db=self.server.platform
        if provider not in ('kick','discord','twitch') or not isinstance(state,str) or not isinstance(code,str):raise Problem(400,'Invalid authorization response')
        if isinstance(db,BillingPlatform):db.check_creator_write(aid)
        if state.startswith('b_') and isinstance(db,ChatPlatform):
            try:
                if cancelled:raise Problem(400,'Authorization cancelled')
                tid=db.chat_oauth_finish(aid,self.token(),provider,state,code,self.server.origin)
                return '/chat-studio?'+urlencode({'community':tid,'tool':'bot','notice':'Sending account authorized'})
            except Problem as e:return '/?'+urlencode({'tab':'live','notice':str(e)})
        member=state.startswith('m_') and isinstance(db,ActivityPlatform)
        tab='profile' if member and isinstance(db,BetaPlatform) else 'activity' if member else 'connections'
        try:
            if cancelled:raise Problem(400,'Authorization cancelled')
            finish=db.member_oauth_finish if member else db.oauth_finish
            tid=finish(aid,self.token(),provider,state,code,self.server.origin)
            return '/?'+urlencode({'community':tid,'tab':tab,'notice':'Authorization received'})
        except Problem as e:return '/?'+urlencode({'tab':tab,'notice':str(e)})
    def do_GET(self):self.handle_route(False)
    def do_POST(self):self.handle_route(True)
    def handle_route(self,post):
        try:
            path=urlsplit(self.path).path; db=self.server.platform; data={}
            # Extension endpoint uses its own revocable high-entropy token, never session cookies.
            if post and path=='/api/watchtime/kick-browser' and isinstance(db,EngagementPlatform):
                self.server.rate(('kick-browser',self.client_address[0]),120)
                if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise Problem(400,'Invalid content type')
                try:n=int(self.headers.get('Content-Length','0'))
                except ValueError:raise Problem(400,'Invalid request')
                if not 0<n<=2048:raise Problem(400,'Invalid sample size')
                try:payload=json.loads(self.rfile.read(n))
                except Exception:raise Problem(400,'Invalid JSON')
                if not isinstance(payload,dict):raise Problem(400,'Invalid JSON')
                return self.output(200,db.kick_browser_sample(payload))
            if post and path=='/hooks/stripe' and isinstance(db,BillingPlatform):
                try:n=int(self.headers.get('Content-Length','0'))
                except ValueError:raise Problem(400,'Invalid request')
                if not 0<n<=262144:raise Problem(400,'Invalid webhook size')
                return self.output(200,db.billing_webhook(self.rfile.read(n),self.headers.get('Stripe-Signature','')))
            if post and path.startswith('/hooks/') and isinstance(db,ActivityPlatform):
                parts=path.strip('/').split('/')
                if path not in ('/hooks/kick','/hooks/telegram/shared') and (len(parts)!=3 or parts[1] not in ('telegram','twitch','twitch-alert') or len(parts[2])!=32):raise Problem(404,'Not found')
                try:n=int(self.headers.get('Content-Length','0'))
                except ValueError:raise Problem(400,'Invalid request')
                if not 0<n<=131072:raise Problem(400,'Invalid webhook size')
                raw=self.rfile.read(n)
                try:payload=json.loads(raw)
                except Exception:raise Problem(400,'Invalid webhook JSON')
                if not isinstance(payload,dict):raise Problem(400,'Invalid webhook JSON')
                if path=='/hooks/kick':db.kick_hook(self.headers,raw,payload)
                elif path=='/hooks/telegram/shared':db.shared_telegram_hook(self.headers,payload)
                elif parts[1]=='telegram':db.telegram_hook(parts[2],self.headers,payload)
                else:
                    if parts[1]=='twitch-alert' and not isinstance(db,EngagementPlatform):raise Problem(404,'Not found')
                    challenge=db.twitch_alert_hook(parts[2],self.headers,raw,payload) if parts[1]=='twitch-alert' else db.twitch_hook(parts[2],self.headers,raw,payload)
                    if challenge is not None:return self.output(200,challenge.encode(),'text/plain; charset=utf-8')
                return self.output(200,{'ok':True})
            if isinstance(db,EngagementPlatform):
                parts=path.strip('/').split('/')
                if not post and len(parts)==6 and parts[:2]==['public','alert-media']:
                    self.server.rate(('alert-media-public',self.client_address[0]),120)
                    return self.media_output(*db.alert_media_read(parts[3],parts[4],parts[5],token=parts[2]))
                if len(parts) in (6,7) and parts[:2]==['api','communities'] and parts[3]=='alert-media':
                    aid=db.account(self.token())['id'];tid=parts[2];kind=parts[4];slot=parts[5]
                    if post and len(parts)==6:
                        if self.headers.get('Origin')!=self.server.origin or self.headers.get('Content-Type','')!='application/octet-stream':raise Problem(403,'Request origin or content type rejected')
                        db._media_slot(kind,slot)
                        with db.db() as c:db.require(c,aid,tid,True)
                        self.server.rate(('alert-media-upload',aid),20)
                        try:n=int(self.headers.get('Content-Length','0'))
                        except ValueError:raise Problem(400,'Invalid request size')
                        if not 12<=n<=(15*1024*1024 if slot=='visual' else 5*1024*1024):raise Problem(400,'Invalid media size')
                        raw=self.rfile.read(n)
                        if len(raw)!=n:raise Problem(400,'Incomplete upload')
                        return self.output(200,db.alert_media_upload(aid,tid,kind,slot,raw))
                    if not post and len(parts)==7:return self.media_output(*db.alert_media_read(kind,slot,parts[6],aid=aid,tid=tid))
                    raise Problem(404,'Not found')
            if post:
                if self.headers.get('Origin')!=self.server.origin or self.headers.get('Content-Type','').split(';')[0]!='application/json':raise Problem(403,'Request origin or content type rejected')
                try:n=int(self.headers.get('Content-Length','0'))
                except ValueError:raise Problem(400,'Invalid request')
                if not 0<n<=(1_500_000 if path=='/api/super-admin/mission-library' else 2_950_000 if path.endswith(('/contests','/contests/manage')) else 1_450_000 if path.endswith(('/image/logo','/image/banner','/content')) else 131072 if path.endswith('/rewards') else 32768):raise Problem(400,'Invalid request size')
                try:data=json.loads(self.rfile.read(n))
                except Exception:raise Problem(400,'Invalid JSON')
                if not isinstance(data,dict):raise Problem(400,'Invalid JSON object')
            if not post and isinstance(db,StreamPlatform):
                if path in ('/stream-studio','/stream-studio.js','/stream-overlay.js','/stream-widgets.css'):
                    name='stream-studio.html' if path=='/stream-studio' else path[1:];ct='text/html' if name.endswith('.html') else 'text/javascript' if name.endswith('.js') else 'text/css'
                    return self.output(200,(HERE/name).read_bytes(),ct+'; charset=utf-8')
                if path.startswith('/public/stream-widget/'):
                    self.server.rate(('stream-widget',self.client_address[0]),600);return self.output(200,db.stream_widget_overlay(path.split('/')[-1]))
                if path.startswith('/stream-overlay/'):
                    db.stream_widget_overlay(path.split('/')[-1]);return self.output(200,(HERE/'stream-overlay.html').read_bytes(),'text/html; charset=utf-8')
            if not post and isinstance(db,ChatPlatform):
                if path in ('/chat-studio','/chat-studio.js','/chat-studio.css','/chat-overlay.js','/chat-overlay.css'):
                    name='chat-studio.html' if path=='/chat-studio' else path[1:];ctype='text/html' if name.endswith('.html') else 'text/javascript' if name.endswith('.js') else 'text/css'
                    return self.output(200,(HERE/name).read_bytes(),ctype+'; charset=utf-8')
                if path.startswith('/chat-overlay/'):
                    db.chat_overlay(path.split('/')[-1]);return self.output(200,(HERE/'chat-overlay.html').read_bytes(),'text/html; charset=utf-8')
                if path.startswith('/public/chat-overlay/'):
                    self.server.rate(('chat-overlay',self.client_address[0]),240);return self.output(200,db.chat_overlay(path.split('/')[-1]))
            if not post and isinstance(db,EngagementPlatform):
                if path in ('/engagement-overlay.js','/engagement-overlay.css'):
                    return self.output(200,(HERE/path[1:]).read_bytes(),'text/javascript' if path.endswith('.js') else 'text/css')
                if path.startswith('/engagement-overlay/'):
                    db.engagement_overlay(path.split('/')[-1]);return self.output(200,(HERE/'engagement-overlay.html').read_bytes(),'text/html; charset=utf-8')
                if path.startswith('/public/engagement-overlay/'):
                    self.server.rate(('engagement-overlay',self.client_address[0]),240);return self.output(200,db.engagement_overlay(path.split('/')[-1]))
            if not post and path in ('/live-reveal.js','/live-reveal.css','/giveaway-crate-blue.webp','/giveaway-crate-gold.webp','/giveaway-card-blue.webp','/giveaway-card-gold.webp'):
                ctype='image/webp' if path.endswith('.webp') else 'text/javascript' if path.endswith('.js') else 'text/css'
                return self.output(200,(HERE/path[1:]).read_bytes(),ctype)
            if not post and path.startswith('/live-reveal/') and isinstance(db,LivePlatform):
                db.live_overlay(path.split('/')[-1]);return self.output(200,(HERE/'live-reveal.html').read_bytes(),'text/html; charset=utf-8')
            if not post and path.startswith('/live-logo/') and isinstance(db,LivePlatform):return self.output(200,db.live_logo(path.split('/')[-1]),'image/jpeg')
            if not post and path.startswith('/public/live-reveal/') and isinstance(db,LivePlatform):return self.output(200,db.live_overlay(path.split('/')[-1]))
            if not post and path in tuple('/widget-horse-'+str(i)+'.png' for i in range(1,7)):
                return self.output(200,(HERE/path[1:]).read_bytes(),'image/png')
            if not post and path in ('/overlay.js','/overlay.css','/last-overlay.js','/last-overlay.css','/game-overlay.js','/game-overlay.css'):
                return self.output(200,(HERE/path[1:]).read_bytes(),('text/javascript' if path.endswith('.js') else 'text/css')+'; charset=utf-8')
            if not post and path.startswith('/game-overlay/') and isinstance(db,WidgetPlatform):
                db.game_overlay(path.split('/')[-1]);return self.output(200,(HERE/'game-overlay.html').read_bytes(),'text/html; charset=utf-8')
            if not post and path.startswith('/public/game-overlay/') and isinstance(db,WidgetPlatform):return self.output(200,db.game_overlay(path.split('/')[-1]))
            if not post and path.startswith('/last-overlay/') and isinstance(db,GrowthPlatform):
                db.last_overlay(path.split('/')[-1]);return self.output(200,(HERE/'last-overlay.html').read_bytes(),'text/html; charset=utf-8')
            if not post and path.startswith('/public/last-overlay/') and isinstance(db,GrowthPlatform):return self.output(200,db.last_overlay(path.split('/')[-1]))
            if not post and path.startswith('/overlay/'):
                token=path.split('/')[-1];db.overlay(token);return self.output(200,(HERE/'overlay.html').read_bytes(),'text/html; charset=utf-8')
            if not post and path.startswith('/public/overlay/'):
                return self.output(200,db.overlay(path.split('/')[-1]))
            if not post and path=='/oauth/continue.js':return self.output(200,CALLBACK_JS,'text/javascript; charset=utf-8')
            if not post and path in ('/oauth/kick/callback','/oauth/discord/callback','/oauth/twitch/callback'):
                q=parse_qs(urlsplit(self.path).query);provider=path.split('/')[2]
                try:a=db.account(self.token())
                except Problem as e:
                    if e.status!=401:raise
                    return self.output(200,CALLBACK_HTML,'text/html; charset=utf-8')
                location=self.complete_oauth(a['id'],provider,q.get('state',[''])[0],q.get('code',[''])[0],bool(q.get('error')))
                self.send_response(303);self.send_header('Location',location);self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers();return
            if not post and path in ('/manifest.webmanifest','/app-icon-192.png','/app-icon-512.png','/brand-talk2me.png'):
                return self.output(200,(HERE/path[1:]).read_bytes(),'application/manifest+json' if path.endswith('.webmanifest') else 'image/png')
            if not post and path=='/sw.js':return self.output(200,(HERE/'sw.js').read_bytes(),'text/javascript; charset=utf-8')
            if not post and path in ('/super-admin','/super-admin/','/super-admin.js','/super-admin.css'):
                name='super-admin.html' if path in ('/super-admin','/super-admin/') else path[1:]
                ct='text/html' if name.endswith('.html') else 'text/javascript' if name.endswith('.js') else 'text/css'
                return self.output(200,(HERE/name).read_bytes(),ct+'; charset=utf-8')
            if not post and path in ({'/nunito-LICENSE.txt'} | {f'/nunito-{subset}-{weight}-normal.woff2' for subset in ('latin','latin-ext','cyrillic') for weight in (700,800,900)}):
                asset=HERE/path[1:]
                if not asset.is_file():raise Problem(404,'Font asset not installed')
                return self.output(200,asset.read_bytes(),'font/woff2' if path.endswith('.woff2') else 'text/plain; charset=utf-8')
            if not post and path in ('/','/ui.js','/style.css','/athletic.css'):
                name={'/':'index.html','/ui.js':'ui.js','/style.css':'style.css','/athletic.css':'athletic.css'}[path];ct={'/':'text/html','/ui.js':'text/javascript','/style.css':'text/css','/athletic.css':'text/css'}[path]
                return self.output(200,(HERE/name).read_bytes(),ct+'; charset=utf-8')
            if not post and path in ('/trust','/trust.js','/trust.css'):
                name='trust.html' if path=='/trust' else path[1:];ct='text/html' if name.endswith('.html') else 'text/javascript' if name.endswith('.js') else 'text/css'
                return self.output(200,(HERE/name).read_bytes(),ct+'; charset=utf-8')
            if not post and path=='/api/trust/contact' and isinstance(db,TrustPlatform):return self.output(200,db.trust_contact)
            if not post and path=='/health':return self.output(200,{'ok':True,'build':'2.15.8-stream-widgets' if isinstance(db,StreamPlatform) else '2.15.7-platform-hud-polish' if isinstance(db,ChatPlatform) else '2.15.3-watchtime-engine' if isinstance(db,EngagementPlatform) else '2.14.1-banner-xp' if isinstance(db,TrustPlatform) else '2.13.7-rounded-type' if isinstance(db,BillingPlatform) else '2.12.0-super-admin' if isinstance(db,BetaPlatform) else '2.10.0-growth'})
            if not post and path=='/ready':
                try:
                    with db.db() as c:c.execute('SELECT 1 FROM communities LIMIT 1').fetchone()
                except Exception:return self.output(503,{'ok':False})
                return self.output(200,{'ok':True})
            if isinstance(db,MissionsPlatform) and not post and path.startswith('/api/competition-image/'):
                parts=path.strip('/').split('/')
                if len(parts)!=4:raise Problem(404,'Banner not found')
                self.server.rate(('competition-image',self.client_address[0]),240)
                try:viewer=db.account(self.token())['id']
                except Problem:viewer=None
                return self.output(200,db.contest_artwork_image(parts[2],parts[3],viewer),'image/jpeg')
            if isinstance(db,GrowthCompletionPlatform) and not post and path.startswith('/api/public-competition/'):
                self.server.rate(('public-competition',self.client_address[0]),60);return self.output(200,db.public_contest_link(path.split('/')[-1]))
            if isinstance(db,CorePlatform):
                if not post and path.startswith('/api/public-community/'):
                    parts=path.strip('/').split('/')
                    if len(parts)==3:return self.output(200,db.public_community(parts[2]))
                    if len(parts)==4:return self.output(200,db.public_image(parts[2],parts[3]),'image/png' if parts[3]=='logo' else 'image/jpeg')
                if post and path in ('/api/auth/reset-request','/api/auth/reset','/api/auth/verify'):
                    self.server.rate(('mail',self.client_address[0]),8)
                    if path.endswith('reset-request'):return self.output(200,db.request_mail(data.get('email'),'reset',self.server.origin))
                    if path.endswith('/reset'):return self.output(200,db.consume_mail(data.get('token'),'reset',data.get('password')),cookie='')
                    return self.output(200,db.consume_mail(data.get('token'),'verify'))
            if post and path in ('/api/register','/api/login'):
                self.server.rate(('auth',self.client_address[0]),30)
                if path.endswith('register'):
                    code=data.get('beta_code');
                    if not isinstance(code,str) or not hmac.compare_digest(code,self.server.signup_code):raise Problem(403,'Beta invitation required')
                    args=(data.get('email'),data.get('name'),data.get('password'),data.get('kind'),data.get('community_name'))
                    if isinstance(db,TrustPlatform):
                        if data.get('terms_version')!=VERSION:raise Problem(400,'Accept the current beta terms and acknowledge the privacy notice')
                        t,a=db.register(*args,terms_version=VERSION)
                    else:t,a=db.register(*args)
                else:t,a=db.login(data.get('email'),data.get('password'))
                return self.output(200,a,cookie=t)
            if post and path=='/api/logout':db.logout(self.token());return self.output(200,{'ok':True},cookie='')
            if not path.startswith('/api/'):raise Problem(404,'Not found')
            a=db.account(self.token());aid=a['id'];self.server.rate(('account',aid),180)
            if isinstance(db,TrustPlatform):
                if path=='/api/trust/status' and not post:return self.output(200,db.trust_status(aid))
                if path=='/api/trust/targets' and not post:return self.output(200,db.trust_targets(aid))
                if path=='/api/trust/accept' and post:return self.output(200,db.trust_accept(aid,data.get('version')))
                if path=='/api/trust/request' and post:
                    self.server.rate(('trust-request',aid),10);return self.output(200,db.trust_case(aid,data))
                if path=='/api/trust/export' and post:
                    self.server.rate(('trust-export',aid),5);return self.output(200,db.trust_export(aid,data.get('password')))
                if path=='/api/trust/mfa' and not post:return self.output(200,db.trust_mfa_state(aid,self.token()))
                if path=='/api/trust/mfa' and post:
                    self.server.rate(('trust-mfa',aid),5);return self.output(200,db.trust_mfa_verify(aid,self.token(),data.get('code')))
                if path.startswith('/api/super-admin/') or path=='/api/commercial/admin':db.trust_admin_gate(aid,self.token())
                if path=='/api/super-admin/trust':
                    try:page=int(parse_qs(urlsplit(self.path).query).get('page',['1'])[0])
                    except ValueError:raise Problem(400,'Invalid page')
                    return self.output(200,db.trust_admin(aid,data if post else None,page))
            if isinstance(db,BillingPlatform):
                if path=='/api/billing/status' and not post:return self.output(200,db.billing_status(aid))
                if post and path in ('/api/billing/checkout','/api/billing/portal','/api/billing/refresh'):
                    self.server.rate(('billing',aid),10)
                    return self.output(200,db.billing_action(aid,path.split('/')[-1],self.server.origin))
                if post and (path=='/api/communities' or path.startswith('/api/communities/')):db.check_creator_write(aid)
            if isinstance(db,CorePlatform) and path=='/api/email-status':
                if post:
                    self.server.rate(('verify',aid),5);db.request_mail(a['email'],'verify',self.server.origin,aid)
                return self.output(200,db.email_status(aid))
            if post and path=='/api/oauth/complete':
                self.server.rate(('provider',aid),20)
                return self.output(200,{'location':self.complete_oauth(aid,data.get('provider'),data.get('state'),data.get('code'),data.get('cancelled') is True)})
            if isinstance(db,CommercialPlatform):
                if not post and path=='/api/commercial/access':return self.output(200,db.commercial_access(aid))
                if path=='/api/super-admin/mission-library' and isinstance(db,WidgetPlatform):
                    if post:self.server.rate(('emoji-admin',aid),20)
                    q={k:v[0] for k,v in parse_qs(urlsplit(self.path).query).items()}
                    return self.output(200,db.emoji_admin(aid,data if post else None,q))
                if path.startswith('/api/super-admin/'):
                    section=path.split('/')[-1];q=parse_qs(urlsplit(self.path).query)
                    try:page=int(q.get('page',['1'])[0])
                    except ValueError:raise Problem(400,'Invalid page')
                    return self.output(200,db.admin_directory(aid,section,q.get('q',[''])[0],page,data if post else None))
                if path=='/api/commercial/admin':return self.output(200,db.commercial_admin(aid,data if post else None))
            if not post and path=='/api/me':return self.output(200,a)
            if post and path=='/api/profile':return self.output(200,db.update_profile(aid,data.get('name')))
            if post and path=='/api/password':
                self.server.rate(('password',aid),8)
                return self.output(200,db.change_password(aid,self.token(),data.get('current_password'),data.get('new_password')))
            if not post and path=='/api/member-feed/competitions' and isinstance(db,MissionsPlatform):return self.output(200,db.member_feed_competitions(aid))
            if not post and path=='/api/public-contests' and isinstance(db,MissionsPlatform):return self.output(200,db.public_contests(aid))
            if not post and path=='/api/public-contests/upcoming' and isinstance(db,BetaPlatform):return self.output(200,db.upcoming_public_contests(aid))
            if isinstance(db,GrowthPlatform):
                if not post and path=='/api/hub':return self.output(200,db.hub(aid))
                if not post and path=='/api/discover':return self.output(200,db.discover(aid))
                if post and path=='/api/join-public':return self.output(200,db.join_public(aid,data.get('id')))
                if post and path=='/api/join-referral':return self.output(200,db.join_referral(aid,data.get('code')))
            if path=='/api/communities':return self.output(200,db.create(aid,data.get('name'),data.get('slug')) if post else db.list_communities(aid))
            if post and path=='/api/join':return self.output(200,db.join(aid,data.get('code')))
            parts=path.strip('/').split('/')
            if len(parts)>=4 and parts[:2]==['api','communities'] and isinstance(db,StudioPlatform):
                tid=parts[2];action='/'.join(parts[3:]);query=parse_qs(urlsplit(self.path).query)
                if isinstance(db,StreamPlatform) and action.startswith('stream-widget/'):
                    if post:self.server.rate(('stream-widget-write',aid),45)
                    return self.output(200,db.stream_widget(aid,tid,action.split('/')[-1],data if post else None))
                if isinstance(db,ChatPlatform):
                    if action=='chat-tools':
                        if post:self.server.rate(('chat-tools',aid),40)
                        return self.output(200,db.chat_tools(aid,tid,data if post else None))
                    if action=='chat-tools/authorize' and post:
                        self.server.rate(('chat-auth',aid),8);return self.output(200,db.chat_oauth_start(aid,tid,self.token(),data.get('provider'),data.get('mode'),self.server.origin))
                if isinstance(db,EngagementPlatform):
                    if action=='battle':return self.output(200,db.battle(aid,tid,data if post else None))
                    if action=='watchtime':return self.output(200,db.watch(aid,tid,data if post else None))
                    if action=='watchtime/kick-pair' and post:
                        self.server.rate(('kick-pair',aid),6);return self.output(200,db.kick_browser_pair(aid,tid,data.get('revoke') is True))
                    if action=='alertbox':return self.output(200,db.alertbox(aid,tid,data if post else None))
                    if action=='alertbox/connect' and post:
                        self.server.rate(('alert-connect',aid),4);return self.output(200,db.alert_connect(aid,tid,data.get('provider'),self.server.origin))
                if isinstance(db,LivePlatform) and (action=='live-tools' or action.startswith('live-tools/')):
                    if post:self.server.rate(('live-tools',aid),60)
                    return self.output(200,db.live_tools(aid,tid,action.split('/')[-1] if '/' in action else None,data if post else None))
                if isinstance(db,WidgetPlatform):
                    if action=='widgets':return self.output(200,db.widgets(aid,tid,data if post else None))
                    if action=='missions/emoji':
                        if post:self.server.rate(('emoji-attempt',aid),30)
                        return self.output(200,db.emoji(aid,tid,data if post else None))
                    if action in ('game/blackjack','game/horse'):
                        if post:self.server.rate(('widget-game',aid),40)
                        return self.output(200,db.game(aid,tid,action.split('/')[1],data if post else None))
                if isinstance(db,CorePlatform):
                    if action=='ranking-prizes':return self.output(200,db.ranking_prizes(aid,tid,data if post else None))
                    if action=='notices':return self.output(200,db.notices(aid,tid,data if post else None))
                    if action=='content':return self.output(200,db.content(aid,tid,data if post else None))
                    if action=='fields':return self.output(200,db.fields(aid,tid,data if post else None))
                    if not post and action.startswith('banner-image/'):return self.output(200,db.banner_image(aid,tid,action.split('/')[-1]),'image/jpeg')
                if isinstance(db,CommercialPlatform) and action=='sponsors':return self.output(200,db.sponsors(aid,tid,data if post else None))
                if isinstance(db,GrowthCompletionPlatform) and not post and action=='referral/analytics':return self.output(200,db.referral_analytics(aid,tid))
                if isinstance(db,GrowthPlatform):
                    if not post and action=='xp/all-time':return self.output(200,db.all_time(aid,tid))
                    if action=='growth':return self.output(200,db.growth_settings(aid,tid,data if post else None))
                    if not post and action=='referral':return self.output(200,db.referral(aid,tid))
                    if post and action=='referral/claim':return self.output(200,db.claim_referrals(aid,tid))
                    if action=='last-button':return self.output(200,db.last_button(aid,tid,data if post else None))
                if isinstance(db,MissionsPlatform):
                    if action=='missions':
                        return self.output(200,db.mission_create(aid,tid,data) if post else db.mission_list(aid,tid,query.get('owner',['0'])[0]=='1'))
                    if not post and action=='missions/poll-history':return self.output(200,db.poll_history(aid,tid,query.get('offset',['0'])[0]))
                    if post and action=='missions/update':return self.output(200,db.mission_update(aid,tid,data))
                    if post and action=='missions/archive':return self.output(200,db.mission_archive(aid,tid,data.get('id')))
                    if post and action=='missions/claim':
                        self.server.rate(('mission-claim',aid),20);return self.output(200,db.mission_claim(aid,tid,data))
                    if action=='contests':return self.output(200,db.contest_create(aid,tid,data) if post else db.contest_list(aid,tid,query.get('owner',['0'])[0]=='1'))
                    if post and action=='contests/enter':return self.output(200,db.contest_enter(aid,tid,data))
                    if not post and action=='contests/entries':return self.output(200,db.contest_entries(aid,tid,query.get('id',[''])[0]))
                    if post and action=='contests/manage':return self.output(200,db.contest_manage(aid,tid,data))
                    if not post and action=='prize-notices':return self.output(200,db.prize_notices(aid,tid))
                if isinstance(db,ActivityPlatform):
                    if post and action=='telegram/start':
                        self.server.rate(('provider',aid),20);return self.output(200,db.telegram_group_start(aid,tid,self.token(),self.server.origin))
                    if post and action=='telegram/confirm':
                        self.server.rate(('provider',aid),20);return self.output(200,db.telegram_group_confirm(aid,tid,self.token(),self.server.origin))
                    if post and action=='telegram/cancel':return self.output(200,db.telegram_group_cancel(aid,tid,self.token()))
                    if post and action=='telegram/connect':raise Problem(410,'Use Connect Telegram instead')
                    if post and action=='discord/verify':
                        self.server.rate(('discord-verify',aid),10);return self.output(200,db.discord_verify(aid,tid))
                    if not post and action=='identities':return self.output(200,db.identities(aid,tid))
                    if post and action.startswith('identity/oauth/'):return self.output(200,db.member_oauth_start(aid,tid,self.token(),action.split('/')[-1],self.server.origin))
                    if post and action=='identity/telegram':return self.output(200,db.telegram_code(aid,tid))
                    if post and action=='identity/unlink':return self.output(200,db.unlink_identity(aid,tid,data.get('provider')))
                    if action=='xp/rules':return self.output(200,db.rules(aid,tid,data if post else None))
                    if not post and action=='xp/leaderboard':return self.output(200,db.leaderboard(aid,tid,query.get('month',[''])[0]))
                    if not post and action=='xp/analytics':return self.output(200,db.analytics(aid,tid,query.get('month',[''])[0]))
                    if action=='xp/sources':return self.output(200,db.source(aid,tid,data.get('provider'),data.get('enabled'),self.server.origin) if post else db.sources(aid,tid))
                if post and action=='brand' :return self.output(200,db.brand(aid,tid,data))
                if action in ('image/logo','image/banner'):
                    v=db.image(aid,tid,action.split('/')[1],data if post else None);return self.output(200,v,'application/json; charset=utf-8' if post else ('image/png' if action.endswith('/logo') else 'image/jpeg'))
                if not post and action=='reward-plans':return self.output(200,db.reward_plans(aid,tid))
                if action=='rewards':return self.output(200,db.rewards(aid,tid,data.get('month') if post else query.get('month',[''])[0],data if post else None))
                if not post and action=='overview':return self.output(200,db.overview(aid,tid))
                if action=='live':return self.output(200,db.live(aid,tid,data if post else None))
                if not post and action=='connections':
                    result=db.connections(aid,tid,self.token())
                    for p in result['providers']:
                        if p['provider'] in ('kick','discord','twitch'):p['redirect_uri']=self.server.origin+'/oauth/'+p['provider']+'/callback'
                    return self.output(200,result)
                if post and action.startswith('oauth/'):
                    self.server.rate(('provider',aid),20);return self.output(200,db.oauth_start(aid,tid,self.token(),action.split('/')[1],self.server.origin))
                if post and action=='discord/select':return self.output(200,db.discord_select(aid,tid,self.token(),data.get('guild')))
                if post and action=='telegram/connect':
                    self.server.rate(('provider',aid),20);return self.output(200,db.telegram(aid,tid,data))
                if post and action=='disconnect':return self.output(200,db.disconnect(aid,tid,data.get('provider')))
            if len(parts) in (3,4) and parts[:2]==['api','communities']:
                tid=parts[2];action=parts[3] if len(parts)==4 else ''
                if not post and not action:return self.output(200,db.community(aid,tid))
                if post and action=='settings':return self.output(200,db.settings(aid,tid,data.get('description'),data.get('color')))
                if post and action=='invite':return self.output(200,db.invite(aid,tid))
                if not post and action=='members':return self.output(200,db.members(aid,tid))
                if post and action=='remove':return self.output(200,db.remove(aid,tid,data.get('account_id')))
            raise Problem(404,'Not found')
        except Problem as e:self.output(e.status,{'error':str(e)})
        except Exception as e:
            print('Request error:',type(e).__name__,flush=True);self.output(500,{'error':'Internal server error'})
def main():
    local=os.getenv('LOCAL_DEV')=='1'; code=os.environ.get('BETA_SIGNUP_CODE',''); origin=os.environ.get('PUBLIC_ORIGIN','')
    if len(code)<20:raise SystemExit('Set a random BETA_SIGNUP_CODE of at least 20 characters')
    if not origin.startswith('http://127.0.0.1:' if local else 'https://'):raise SystemExit('Set PUBLIC_ORIGIN to exact HTTPS beta origin (local: http://127.0.0.1:PORT)')
    root=Path('./local-data' if local else '/beta-data')
    if not local:
        mountinfo=Path('/proc/self/mountinfo')
        mounted=os.path.ismount(root) or (mountinfo.is_file() and any(len(line.split())>4 and line.split()[4]==str(root) for line in mountinfo.read_text().splitlines()))
        if not root.is_dir() or not mounted:raise SystemExit('Attach separate persistent Railway Volume at /beta-data')
    path=root/'talk2me-beta.sqlite3';snapshot=pre_upgrade_backup(path)
    if snapshot:print('Pre-upgrade database snapshot saved',flush=True)
    db=StreamPlatform(path);db.start_stream_widget_worker();db.start_chatbot_worker();db.start_engagement_worker();db.start_billing_worker();db.start_backup_worker();db.start_discovery_worker();db.start_archiver();db.start_widget_worker();db.start_live_worker();db.start_discord();port=int(os.getenv('PORT','8000'))
    print(f'TALK2ME 2.15.4 listening on port {port}',flush=True)
    app=App(('127.0.0.1' if local else '0.0.0.0',port),db,origin,code,not local);app.start_monitor();app.serve_forever()
if __name__=='__main__':main()

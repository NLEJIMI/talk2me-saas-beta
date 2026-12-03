"""Local disposable HTTP load smoke test; never targets production."""
import tempfile,threading,concurrent.futures,time,http.client,statistics,json
from pathlib import Path
from beta import BetaPlatform
from server import App

def main():
 with tempfile.TemporaryDirectory() as td:
  db=BetaPlatform(Path(td)/'test.sqlite',{})
  accounts=[]
  for i in range(4):
   t,a=db.register(f'creator{i}@test.example',f'Creator {i}','load-test-password-123','creator',f'Community {i}');tid=db.list_communities(a['id'])[0]['id'];db.live_tools(a['id'],tid,'giveaway',{'action':'add','name':'Viewer'});accounts.append((t,tid))
  app=App(('127.0.0.1',0),db,'http://127.0.0.1','beta-code-0123456789012345',False);app.origin='http://127.0.0.1:'+str(app.server_port);th=threading.Thread(target=app.serve_forever,daemon=True);th.start()
  def get(i):
   token,tid=accounts[i%4];path=['/health','/ready','/api/communities/'+tid+'/live-tools/giveaway','/api/communities/'+tid+'/overview','/api/communities/'+tid+'/widgets'][i%5];started=time.perf_counter();conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=20)
   try:
    conn.request('GET',path,headers={'Cookie':'t2beta='+token});r=conn.getresponse();data=json.loads(r.read());assert r.status==200,(path,r.status,data)
    if path.endswith('/giveaway'):assert data['community_id']==tid and len(data['participants'])==1
    return time.perf_counter()-started
   finally:conn.close()
  try:
   started=time.perf_counter()
   with concurrent.futures.ThreadPoolExecutor(12) as pool:out=list(pool.map(get,range(240)))
   elapsed=time.perf_counter()-started;p95=statistics.quantiles(out,n=100)[94];print(f'{len(out)} / 240 requests HTTP 200; 12 concurrent clients; 4 communities; {elapsed:.2f} s total; p95 {p95*1000:.0f} ms; local disposable SQLite DB',flush=True)
  finally:app.shutdown();app.server_close();th.join()
if __name__=='__main__':main()

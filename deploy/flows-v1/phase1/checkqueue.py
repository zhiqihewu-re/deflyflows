import sys,json,time,httpx,concurrent.futures,uuid
from pathlib import Path
user,password,job,key,thread=json.loads(sys.stdin.readline())
base="http://127.0.0.1:8001"
a=httpx.Client(base_url=base,trust_env=False,timeout=60,headers={"Origin":base})
assert a.post("/api/v1/auth/login/local",data={"username":user,"password":password}).status_code==200
a.headers["X-CSRF-Token"]=a.cookies["csrf_token"]
def new():
 return "/api/threads/"+a.post("/api/threads",json={}).json()["thread_id"]
def run(url,msg,kind="/wait"):
 return a.post(url+"/runs"+kind,json={"input":{"messages":[{"role":"user","content":msg}]},"context":{"model_name":"fixture"}})

url="/api/v1/flows/exports/"+Path("/export/testqueue").read_text()
for n in range(20):
 if a.get(url).text==key:break
 time.sleep(1)
else:raise AssertionError()
inbox=Path("/export/inbox")
jid=Path("/export/testqueue").read_text()
bad=uuid.uuid4().hex
for id,env in [(jid,"dev"),(bad,"wrong")]:
 tmp=inbox/(id+".tmp")
 tmp.write_text(json.dumps(dict(text="replace",env=env)))
 tmp.rename(inbox/(id+".json"))
for n in range(15):
 if Path("/export/failed",bad+".json").exists() and not (inbox/(jid+".json")).exists():break
 time.sleep(1)
else:raise AssertionError()
assert a.get(url).text==key and not Path("/export/outbox",bad+".md").exists()
print("WORKER PASS backlog + duplicate + wrong env")

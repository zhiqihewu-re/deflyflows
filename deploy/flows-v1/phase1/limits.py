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

urls=[new() for _ in range(3)]
with concurrent.futures.ThreadPoolExecutor(3) as pool:
 codes=sorted(x.status_code for x in pool.map(lambda url:run(url,"slow-test"),urls))
 print("concurrent",codes,flush=True)
 assert codes==[200,200,429]
url=new()
resp=run(url,"budget-test")
row=a.get(url+"/runs").json()[0]
print("budget",resp.status_code,row.get("stop_reason"),row.get("status"),"budget" in resp.text.lower(),flush=True)
assert row.get("stop_reason")=="token_capped"
url=new()
start=time.monotonic()
resp=run(url,"hang-test")
row=a.get(url+"/runs").json()[0]
print("deadline",row["status"],time.monotonic()-start,flush=True)
assert row["status"] in ("interrupted","timeout","error") and 11<time.monotonic()-start<25
assert "flows-test-one" in run(new(),"normal").text

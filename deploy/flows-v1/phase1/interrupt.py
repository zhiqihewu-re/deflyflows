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

url=new()
response=run(url,"hang-test","")
print("async start",response.status_code)
assert response.status_code in (200,201,202)
Path("/export/testinterrupted").write_text(url)
time.sleep(2)
assert a.get(url+"/runs").json()[0]["status"]=="running"

import asyncio,secrets,time,httpx,uuid,json
from create_user import create
base='http://127.0.0.1:8001'
auth='/api/v1/auth/'
export='/api/v1/flows/exports'
def check(label,res,*codes):
    print(label,res.status_code,flush=True)

    assert res.status_code in codes,label
    return res
def client():
    return httpx.Client(base_url=base,trust_env=False,timeout=90,headers={'Origin':base})
def csrf(c):c.headers['X-CSRF-Token']=c.cookies.get('csrf_token','')
def password():return secrets.token_urlsafe(32)+'aA3!'
admin=client()
email='fixture-admin@example.org'
pw=password()
check('init',admin.post(auth+'initialize',json=dict(email=email,password=pw)),201)
check('login',admin.post(auth+'login/local',data=dict(username=email,password=pw)),200)
csrf(admin)
check('closed',admin.post(auth+'register',json=dict(email='x@example.org',password=password())),403)
async def accounts():
    users=[]
    for label in 'ab':
        user=label+'@example.org'
        secret=password() if label=="b" else fixture_secret
        await create(email,pw,user,secret)
        c=client()
        check('login-'+label,c.post(auth+'login/local',data=dict(username=user,password=secret)),200)
        check('model-admin-denied',c.get('/api/managed-models'),403)
        check('csrf-denied',c.post(export,json={'text':'test'}),403)
        csrf(c)
        users.append(c)
        if label=="b":globals()["bp"]=secret
    return users
a,b=asyncio.run(accounts())
key=uuid.uuid4().hex
job=check('submit',a.post(export,json={'text':key}),202).json()['id']
for i in range(15):
    out=a.get(export+'/'+job)
    if out.status_code==200:break
    time.sleep(1)
assert check('download',out,200).text==key
check('foreign-file',b.get(export+'/'+job),404)
thread=check('create-thread',a.post('/api/threads',json={}),200).json()['thread_id']
url='/api/threads/'+thread
check('foreign-thread',b.get(url),403,404)
user_id=b.get(auth+'me').json()['id']
for flag in [True,False]:
    csrf(admin)
    check('disable='+str(flag),admin.patch('/api/v1/admin/users/'+user_id,json=dict(disabled=flag)),200)
    if flag:check('revoked',b.get(auth+'me'),401,403)
check("relogin",b.post(auth+"login/local",data=dict(username="b@example.org",password=bp)),200)
csrf(b)
other=client()
check("second-session",other.post(auth+"login/local",data=dict(username="b@example.org",password=bp)),200)
check("change",b.post(auth+"change-password",json=dict(current_password=bp,new_password=password())),200)
check("revoked-after-change",other.get(auth+"me"),401,403)
check("old-password",other.post(auth+"login/local",data=dict(username="b@example.org",password=bp)),400,401,403)
csrf(b)
check("new-session",b.get(auth+"me"),200)
check("upload",a.post(url+"/uploads",files={"files":("probe.txt",b"CANARY_PHASEONE","text/plain")}),200,201)
check("other-upload",b.get(url+"/uploads/list"),403,404)
check("other-delete",b.delete(url+"/uploads/probe.txt"),403,404)
check("own-upload",a.get(url+"/uploads/list"),200)
import socket,base64,os
for tool in ["browser","computer"]:
 with socket.create_connection(("127.0.0.1",8001),timeout=5) as ws:
  lines=["GET "+url+"/"+tool+"/stream HTTP/1.1","Host: 127.0.0.1:8001","Connection: Upgrade","Upgrade: websocket","Sec-WebSocket-Version: 13","Sec-WebSocket-Key: "+base64.b64encode(os.urandom(16)).decode(),"Origin: "+base,"Cookie: "+ "; ".join(k+"="+v for k,v in b.cookies.items()),"",""]
  ws.sendall(("\r\n".join(lines)).encode())
  status=ws.recv(256).split()[1]
  print("foreign-websocket",tool,status)
  assert status in [b"403",b"404",b"401"]
check("invalid",a.post(export,content=b"CANARY_PHASEONE"),400)
from deerflow.config.managed_models import ManagedModelStore,ManagedModel
ManagedModelStore().save(ManagedModel(name="restore-test",model="fixture-key",provider="qwen-cn",api_key=fixture_secret,enabled=False),expected_revision=None)
for n in ['one','two']:
    result=check('round-'+n,a.post(url+'/runs/wait',json={'input':{'messages':[{'role':'user','content':'probe-'+n}]},'context':{'model_name':'fixture'}}),200)
    print('result-fields',list(result.json())[:10])
    assert 'flows-test-'+n in result.text
run=a.get(url+'/runs').json()[0]['run_id']
check('foreign-events',b.get(url+'/runs/'+run+'/events'),403,404)
check('foreign-state',b.get(url+'/state'),403,404)
check('foreign-runs',b.get(url+'/runs'),401,403,404)
print('QA PASS',job,key,thread)

live=globals().get("live",False)
import httpx,uuid,json,time,secrets,concurrent.futures
from pathlib import Path
base='http://127.0.0.1:8001'
a=httpx.Client(base_url=base,trust_env=False,timeout=130,headers={'Origin':base})
auth='/api/v1/auth/'
cred=Path('/export/qa-account')
if not cred.exists():
    user={'email':'fixture@example.org','password':secrets.token_urlsafe(32)+'aA3!'}
    assert a.post(auth+'initialize',json=user).status_code==201
    cred.write_text(json.dumps(user))
user=json.loads(cred.read_text())
assert a.post(auth+'login/local',data=dict(username=user['email'],password=user['password'])).status_code==200
a.headers['X-CSRF-Token']=a.cookies['csrf_token']
thread=a.post('/api/threads',json={}).json()['thread_id']
url='/api/threads/'+thread
pdf=b'%PDF-1.4\n'
offsets=[]
for n,s in enumerate([b'<</Type/Catalog/Pages 2 0 R>>',b'<</Type/Pages/Count 1/Kids[3 0 R]>>',b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Resources<</Font<</F1<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>>>>>/Contents 4 0 R>>',b'<</Length 40>>\nstream\nBT /F1 12 Tf 20 50 Td (NATIVE_42) Tj ET\nendstream'],1):
    offsets.append(len(pdf))
    pdf+=f'{n} 0 obj\n'.encode()+s+b'\nendobj\n'
start=len(pdf)
pdf+=b'xref\n0 5\n0000000000 65535 f \n'+b''.join(f'{n:010d} 00000 n \n'.encode() for n in offsets)+f'trailer\n<</Root 1 0 R/Size 5>>\nstartxref\n{start}\n%%EOF\n'.encode()
r=a.post(url+'/uploads',files={'files':('probe.pdf',pdf,'application/pdf')})
print('upload',r.status_code,flush=True)
r.raise_for_status()
req=dict(input={'messages':[{'role':'user','content':'reports 沙箱测试 probe.pdf'}]},context={'model_name':'fixture','subagent_enabled':True,'thinking_enabled':False})
with concurrent.futures.ThreadPoolExecutor(1) as pool:
    run=pool.submit(a.post,url+'/runs/wait',json=req)
    for _ in range(55):
        time.sleep(1)
        if run.done():break
        for ask in a.get(url+'/tool-approvals').json()['requests']:
            print('approval',ask['actions'][0]['tool_name'],flush=True)
            assert ('reports_review' if live else 'reports_sandbox') in str(ask)
            answers=[dict(request_id=x['request_id'],tool_call_id=x['tool_call_id'],option_id='approve') for x in ask['actions']]
            response=a.post(url+'/runs/'+ask['run_id']+'/tool-approvals/'+ask['request_id'],json={'responses':answers})
            print('approval-response',response.status_code,response.text[:120],flush=True)
            response.raise_for_status()
    result=run.result()
print('run',result.status_code)
obj=result.json()
print('artifacts',obj.get('artifacts'))
assert len(obj.get('artifacts') or [])==2
for path in obj['artifacts']:
    f=a.get(url+'/artifacts/'+path.lstrip('/')+'?download=true')
    print('download',path,f.status_code,len(f.content))
    f.raise_for_status()
    if path.endswith('.pdf'):assert f.content.startswith(b'%PDF')
    elif live:assert not f.json()["sandbox"] and f.json()["result"]["overall_status"]=="fail"
    else:assert f.json()['sandbox'] and f.json()['simulated_result']['status']=='completed'
assert 'Task Succeeded' in result.text
assert ('reports_review' if live else 'reports_sandbox') in result.text
second=a.post('/api/threads',json={}).json()['thread_id']
for path in obj['artifacts']:
    wrong=a.get('/api/threads/'+second+'/artifacts/'+path.lstrip('/'))
    assert wrong.status_code in (403,404)
print('Other thread denied')
from reports_tool import read_upload,reports_sandbox
from types import SimpleNamespace
import asyncio
owner=a.get(auth+'me').json()['id']
def rt(t):
    return SimpleNamespace(context={'thread_id':t,'user_id':owner},config={})
async def repeat():
    if live:
        from reports_tool import reports_review,native_pdf_text
        child=rt(thread)
        child.context.update(is_subagent=True,agent_id='reports',tool_approval_mode='ask')
        assert 'task_id' not in await reports_review.coroutine(rt(thread),'probe.pdf','submit')
        for action in ('status','submit'):
            out=json.loads(await reports_review.coroutine(child,'probe.pdf',action))
            assert set(out['files'])==set(obj['artifacts'])
        direct=json.loads(await native_pdf_text.coroutine(rt(thread),'probe.pdf'))
        assert 'NATIVE_42' in direct['text'] and direct['source_sha256']==out['source_sha256']
        print('PASS native extraction, SHA256, ownership, status and duplicate protection')
        return
    run=reports_sandbox.coroutine
    denied=await run(rt(second),'probe.pdf')
    assert 'task_id' not in denied
    for name in ('../probe.pdf','/etc/passwd','bad.txt','..\\probe.pdf'):
        assert 'task_id' not in await run(rt(thread),name)
    ticket=json.loads(await run(rt(thread),'probe.pdf'))
    assert set(ticket['files'])==set(obj['artifacts'])
    print('Repeat reused task',ticket['task_id'])
asyncio.run(repeat())
print('PASS')

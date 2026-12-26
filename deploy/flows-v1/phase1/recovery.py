import json,sys,httpx
user,password,job,key,thread=json.loads(sys.stdin.readline())
base='http://127.0.0.1:8001'
a=httpx.Client(base_url=base,trust_env=False,headers={'Origin':base})
assert a.post('/api/v1/auth/login/local',data={'username':user,'password':password}).status_code==200
assert a.get('/api/v1/flows/exports/'+job).text==key
assert a.get('/api/threads/'+thread).status_code==200
assert 'flows-test-two' in a.get('/api/threads/'+thread+'/state').text
print("RESTORE PASS login, thread, state, download")


from deerflow.config.managed_models import ManagedModelStore
assert any(m.model=="fixture-key" and m.api_key.get_secret_value()==password for m in ManagedModelStore().list())
assert "probe.txt" in a.get('/api/threads/'+thread+'/uploads/list').text
print("RESTORE PASS credential + upload")

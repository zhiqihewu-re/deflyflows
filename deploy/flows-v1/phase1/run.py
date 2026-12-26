import sys,json,os,shutil,secrets,subprocess,time,uuid,yaml
from pathlib import Path
root=Path.cwd()
sys.path.insert(0,str(root/'dev/src/deploy/flows-v1'))
import flows as f
rev=f.git(root/'dev/src','rev-parse','HEAD')
manifest=json.loads((root/'data/dev/releases'/(rev+'.json')).read_text())
assert f.tree(root/'data/dev/releases'/rev/'skills')==manifest['skills']
for image,expected in manifest['images'].items():
 assert f.image_id(image+':'+rev)==expected
uid=uuid.uuid4().hex[:10]
name='flows-dev-qa-'+uid
qa=root/'dev/work/tmp'/name
(qa/'dev').mkdir(parents=True)
f.configs(qa,'dev',root/'dev/src')
wd=qa/'dev'
cfg=yaml.safe_load((wd/'config.yaml').read_text())
cfg['models']=[dict(name='fixture',use='langchain_openai:ChatOpenAI',model='fixture',base_url='http://mock:8080/v1',api_key='fixture-only')]
(wd/'config.yaml').write_text(yaml.safe_dump(cfg))
spec=yaml.safe_load((wd/'docker-compose.dev.yml').read_text())
spec['name']=name
services=spec['services']
services['gateway']['depends_on'].pop('reports-bridge')
services['gateway']['volumes']=[v for v in services['gateway']['volumes'] if '/dev-only/' not in v]
services['gateway']['environment']['FLOWS_RUN_SECONDS']='12'
for key in ['nginx','frontend','objects','reports-bridge']:del services[key]
services['mock']={'image':'flows-export:'+rev,'command':['python','-B','/mock.py'],'volumes':['./mock.py:/mock.py:ro']}
services['gateway']['volumes'][0]=str(root/'data/dev/releases'/rev/'skills').replace('\\','/')+':/app/skills:ro'
services['gateway']['volumes']=[v.replace('../data/dev/audit:',(qa/'data/dev/audit').as_posix()+':') for v in services['gateway']['volumes']]
spec['networks']={'default':{'internal':True}}
shutil.copy(Path(__file__).parent/'mock.py',wd/'mock.py')
(wd/'qa.yml').write_text(yaml.safe_dump(spec))
os.environ['RELEASE_SHA']=rev
def call(*args,**kw):
 return subprocess.run(['docker','compose','-p',name,'--env-file','.env.dev','-f','qa.yml',*args],cwd=wd,check=kw.pop('check',True),**kw)
print('STACK',name,rev,flush=True)
def inside(file, args):
 code=(Path(__file__).parent/file).read_text()
 call('exec','-T','-w','/app/backend','gateway','.venv/bin/python','-B','-c',code,input=(json.dumps(args)+'\n').encode())
try:
 call('up','-d','--wait','--wait-timeout','150')
 user='a@example.org'
 secret=secrets.token_urlsafe(32)+'aA3!'
 code=('fixture_secret='+repr(secret)+'\n').encode()+(Path(__file__).parent/'qa.py').read_bytes()
 result=call('exec','-T','-w','/app/backend','gateway','.venv/bin/python','-B','-',input=code,stdout=subprocess.PIPE,check=False)
 print(result.stdout.decode(),flush=True)
 result.check_returncode()
 job,key,thread=result.stdout.decode().split('QA PASS ')[1].split()[:3]
 args=[user,secret,job,key,thread]
 inside("limits.py",args)
 call('stop','worker')
 inside('enqueue.py',args)
 call('start','worker')
 inside('checkqueue.py',args)
 inside('interrupt.py',args)
 call('stop','gateway')
 call('exec','-T','redis','redis-cli','SET','phase1-check','restored')
 call('restart','postgres','redis')
 call('up','-d','--wait','--wait-timeout','150')
 inside('recovery.py',args)
 inside('post.py',args)
 assert call('exec','-T','redis','redis-cli','GET','phase1-check',stdout=subprocess.PIPE).stdout.strip()==b'restored'
 print("REDIS RESTART PASS",flush=True)
 events=[json.loads(row) for row in (qa/'data/dev/audit/gateway.jsonl').read_text().splitlines()]
 raw=call('logs','--no-log-prefix','gateway',stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout
 assert b'CANARY_PHASEONE' not in raw and secret.encode() not in raw
 assert 'CANARY_PHASEONE' not in str(events)
 assert any(e.get('actor') and e.get('status')==429 for e in events)
 assert any(e.get('reason')=='token_capped' and e.get('tokens',0)>=200000 for e in events)
 assert any(e.get('reason')=='deadline' for e in events)
 assert any(e.get('actor') and e.get('status')==404 for e in events)
 assert any(e['event']=='flows_run' and e.get('ms',0)>=1000 and any(a.get('request_id')==e['request_id'] and a['event']=='flows_request' for a in events) for e in events)
 print('AUDIT PASS',len(events),flush=True)
 call('stop','gateway','worker')
 db=call('exec','-T','postgres','pg_dump','-U','postgres','-Fc','flows_dev',stdout=subprocess.PIPE).stdout
 clone=qa/'recovered'
 shutil.copytree(wd,clone)
 source=wd
 wd=clone
 old=name
 name=old+'-restore'
 try:
    call('up','-d','--wait','postgres','redis')
    call('exec','-T','postgres','pg_restore','-U','postgres','-d','flows_dev','-e',input=db)
    call('up','-d','--wait','--wait-timeout','120')
    inside('recovery.py',args)
    for version in ['d75f75c0c44d851007cc6ba9da68473f1a70650a',rev]:
        os.environ['RELEASE_SHA']=version
        spec['services']['gateway']['volumes'][0]=str(root/'data/dev/releases'/version/'skills').replace(chr(92),'/')+':/app/skills:ro'
        (wd/'qa.yml').write_text(yaml.safe_dump(spec))
        call('up','-d','--wait','--wait-timeout','150')
        inside('recovery.py',args)
        print('VERSION PASS',version,flush=True)
    print('PHASE1 PASS',flush=True)
 finally:
    call('down','-v','--timeout','15')
    wd=source
    name=old

finally:
 call('down','-v','--timeout','15')

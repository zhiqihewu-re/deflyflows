import sys,json,os,shutil,secrets,subprocess,time,uuid,yaml
from pathlib import Path
root=Path.cwd()
sys.path.insert(0,str(root/'dev/src/deploy/flows-v1'))
import flows as f
live="--review-fixture" in sys.argv
rev=f.git(root/'dev/src','rev-parse','HEAD')
uid=uuid.uuid4().hex[:10]
name='flows-dev-qa-'+uid
qa=root/'dev/work/tmp'/name
(qa/'dev').mkdir(parents=True)
f.configs(qa,'dev',root/'dev/src')
wd=qa/'dev'
from reports_config import enable, enable_live
cfg=yaml.safe_load((wd/'config.yaml').read_text())
(enable_live if live else enable)(cfg)
cfg['models']=[dict(name='fixture',use='langchain_openai:ChatOpenAI',model='fixture',base_url='http://mock:8080/v1',api_key='fixture-only')]
(wd/'config.yaml').write_text(yaml.safe_dump(cfg))
spec=yaml.safe_load((wd/'docker-compose.dev.yml').read_text())
spec['name']=name
services=spec['services']
for key in ['nginx','frontend','objects']:del services[key]
services['mock']={'image':'flows-export:'+rev,'command':['python','-B','/mock.py'],'volumes':['./mock.py:/mock.py:ro']}
services['gateway']['volumes'][0]=str(root/'data/dev/releases'/rev/'skills').replace('\\','/')+':/app/skills:ro'
spec['networks']={'default':{'internal':True}}
services['reports-bridge']['volumes'][0]['source']=(root.parent/'reports/data/development/secrets/saas-demo.secret').as_posix()
services['reports-bridge']['networks']=['default','egress']
for service in ('gateway','reports-bridge'):
    vols=services[service]['volumes']
    services[service]['volumes']=[v.replace('../data/dev/releases/${RELEASE_SHA:?build-first}',(root/'data/dev/releases'/rev).as_posix()) if isinstance(v,str) else v for v in vols]
spec['networks']['egress']={}
if live:
    # No egress, no service credentials. Only the fixture can receive a submission.
    del spec["networks"]["egress"]
    bridge=services["reports-bridge"]
    bridge["networks"]=["default"]
    (wd/"fixture.key").write_text("isolated-fixture-only")
    bridge["volumes"][0]["source"]="./fixture.key"
    token=secrets.token_hex(32)
    for service in ("gateway","reports-bridge"):
        services[service]["environment"]["FLOWS_REPORTS_TOKEN"]=token
    module=root/"data/dev/releases"/rev/"dev-only/reports_bridge.py"
    (wd/"fixture.py").write_text(module.read_text().replace("host.docker.internal:18561","mock:8080"))
    bridge["volumes"][1]="./fixture.py:/app/backend/reports_bridge.py:ro"
    services["mock"]["environment"]={"REVIEW_FIXTURE":"1"}
shutil.copy(Path(__file__).parent/'mock.py',wd/'mock.py')
(wd/'qa.yml').write_text(yaml.safe_dump(spec))
os.environ['RELEASE_SHA']=rev
def call(*args,**kw):
 return subprocess.run(['docker','compose','-p',name,'--env-file','.env.dev','-f','qa.yml',*args],cwd=wd,check=kw.pop('check',True),**kw)
try:
 call('up','-d','--wait','--wait-timeout','120')
 call('exec','-T','-w','/app/backend','gateway','.venv/bin/python','-Bu','-',input=('live='+str(live)+'\n').encode()+Path(__file__).with_name('check.py').read_bytes())
 call('logs','--no-log-prefix','reports-bridge','mock')
finally:
 call('down','-v','--timeout','5')

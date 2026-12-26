"""Local scaffolding. Run with Python 3.12+ and PyYAML 6. No network until clone/build/up."""
import argparse, base64, hashlib, json, os, re, secrets, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path
import yaml
import datetime

KIT=Path(__file__).resolve().parent
T=KIT/'templates'
OPS='deploy/flows-v1'
FILES=['reports_qa/check.py','reports_qa/mock.py','reports_qa/run.py','reports_config.py','templates/reports_tool.py','templates/reports_bridge.py','ops.py','wheel_cache.py','templates/offline.Dockerfile','templates/web.Dockerfile','templates/api.Dockerfile','templates/flows_gateway.py','templates/create_user.py','flows.py','test_offline.py','templates/docker-compose.yml','templates/docker-compose.dev.yml',
       'templates/init-db.sh','templates/.env','templates/.env.dev','templates/worker.py']
KEYS=['PG_ADMIN_PASSWORD','PG_APP_PASSWORD','REDIS_PASSWORD','BETTER_AUTH_SECRET',
      'AUTH_JWT_SECRET','DEER_FLOW_INTERNAL_AUTH_TOKEN','DEER_FLOW_CREDENTIALS_KEY',
      'S3_LOCAL_USER','S3_LOCAL_PASSWORD']
IMAGES=['flows-web','flows-api','flows-edge','flows-export']
def need(test,msg):
    if not test: raise SystemExit(msg)
def run(args,cwd=None,capture=False,env=None):
    return subprocess.run(list(map(str,args)),cwd=cwd,check=True,env=env,
        encoding='utf-8',stdout=subprocess.PIPE if capture else None).stdout
def git(path,*args):
    return run(['git',*args],cwd=path,capture=True).strip()
def put(p,s):
    with p.open('x',encoding='utf-8',newline='\n') as fp: fp.write(s)
def names(e):
    return ('.env','docker-compose.yml') if e=='prod' else ('.env.dev','docker-compose.dev.yml')
def template(rel):
    path=KIT/rel
    if not path.exists() and rel.startswith('templates/.env'):
        return KIT/(rel+'.example')
    return path
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def identity(root):
    need((root/'.flows-v1').read_text().strip()=='flows-local-v1','Wrong root')
    for e,branch in [('dev','develop'),('prod','main')]:
        q=root/e/'src'
        need(git(q,'branch','--show-current')==branch,'Wrong branch in '+e)
        need(Path(git(q,'rev-parse','--show-toplevel')).resolve()==q.resolve(),'Wrong worktree')
    for q in [root/'prod',root/'dev',root/'data',root/'data/prod',root/'data/dev',root/'dev/work']:
        need(q.resolve()==q,'Unexpected junction/symlink: '+str(q))
def configs(root,e,source):
    home=root/e
    data=root/'data'/e
    for p in ['audit','logs','reviews','diagnostics','cache','backups','releases','artifacts']:
        (data/p).mkdir(parents=True,exist_ok=True)
    work=home/'work' if e=='dev' else data
    for p in (['runtime','export','cache','fixtures','tmp','test-results'] if e=='dev' else ['runtime','export']):
        (work/p).mkdir(parents=True,exist_ok=True)
    envfile,yml=names(e)
    env=template('templates/'+envfile).read_text(encoding='utf8')
    for key in KEYS:
        val=secrets.token_hex(32)
        if key=='DEER_FLOW_CREDENTIALS_KEY': val=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        if key=='S3_LOCAL_USER': val='flows'+e+secrets.token_hex(4)
        env=env.replace('\n'+key+'=\n','\n'+key+'='+val+'\n')
    put(home/envfile,env)
    for f in (yml,'init-db.sh'):
        put(home/f,(T/f).read_text(encoding='utf8'))
    cfg=yaml.safe_load((source/'config.example.yaml').read_text(encoding='utf-8-sig'))
    need(isinstance(cfg,dict),'Check config.example.yaml manually')
    cfg['database']={'backend':'postgres','postgres_url':'$DATABASE_URL'}
    cfg.pop('checkpointer',None)
    cfg['models']=[]
    cfg['tools']=[t for t in cfg.get('tools',[]) if t.get('group') not in ('bash','web','computer','browser')]
    cfg.setdefault('hitl_approval',{}).update(enabled=True,allowed_modes=['ask'],deny_tools=['bash'])
    cfg.setdefault('token_budget',{}).update(enabled=True)
    cfg['auth'] = cfg.get('auth') or {}
    cfg['auth']['local']=cfg['auth'].get('local') or {}
    cfg['auth']['local']['allow_registration']=False
    cfg['stream_bridge']={'type':'redis','redis_url':'$DEER_FLOW_STREAM_BRIDGE_REDIS_URL'}
    put(home/'config.yaml',yaml.safe_dump(cfg,sort_keys=False,allow_unicode=True))
    put(home/'extensions_config.json','{}\n')
def init(root,url):
    need(not root.exists() or (root.is_dir() and not any(root.iterdir())), 'Root must be empty. No changes made.')
    root.mkdir(parents=True,exist_ok=True)
    prod=root/'prod/src'
    dev=root/'dev/src'
    dev.parent.mkdir()
    prod.parent.mkdir()
    run(['git','-c','core.autocrlf=false','clone','--origin','upstream','--branch','main',url,prod])
    for f in ('frontend/Dockerfile','backend/Dockerfile','docker/nginx/nginx.conf','config.example.yaml'):
        need((prod/f).is_file(),'Upstream layout changed: '+f)
    git(prod,'config','--local','core.autocrlf','false')
    git(prod,'remote','set-url','--push','upstream','disabled://upstream')
    git(prod,'worktree','add','-b','develop',str(dev),'main')
    for rel in FILES:
        dst=dev/OPS/(rel+'.example' if rel.startswith('templates/.env') else rel)
        dst.parent.mkdir(parents=True,exist_ok=True)
        put(dst,template(rel).read_text(encoding='utf-8'))
    put(dev/OPS/'.gitattributes','* text eol=lf\n')
    put(dev/OPS/'.gitignore','!templates/.env.example\n!templates/.env.dev.example\n')
    for e in ['dev','prod']: configs(root,e,prod)
    put(root/'.flows-v1','flows-local-v1\n')
    identity(root)
    print('Scaffold created. Review config, commit deploy/flows-v1 on develop. Upstream SHA',git(prod,'rev-parse','HEAD'))
def environment(root,e):
    f=root/e/names(e)[0]
    pairs=[l.split('=',1) for l in f.read_text(encoding='utf8').splitlines() if l and not l.startswith('#')]
    data=dict(pairs)
    need(len(pairs)==len(data) and data.get('FLOWS_ENV')==e,'Invalid env file')
    need(all(data.get(k) for k in KEYS),'Missing secrets')
    need(data['WEB_PORT'].isdigit() and 1024<=int(data['WEB_PORT'])<=65535,'Invalid port')
    return data
def check(root):
    identity(root)
    a,b=[environment(root,e) for e in ('dev','prod')]
    need(a['WEB_PORT']!=b['WEB_PORT'],'Same port')
    need(not {a[k] for k in KEYS}.intersection({b[k] for k in KEYS}),'Shared secret')
    for e in ('prod','dev'):
        f=root/e
        cfg=yaml.safe_load((f/'config.yaml').read_text(encoding='utf8'))
        need(cfg['database']['backend']=='postgres' and cfg['auth']['local']['allow_registration'] is False,'Review DB/auth')
        text=(f/names(e)[1]).read_text(encoding='utf8')
        doc=yaml.safe_load(text)
        need(doc['name']=='flows-'+e,'Wrong project')
        need(all('container_name' not in v and ('ports' not in v or k=='nginx') for k,v in doc['services'].items()),'Unexpected name/port')
        need('/var/run/docker.sock' not in text and '../data/'+('dev' if e=='prod' else 'prod') not in text,'Review mounts')
        need(not any((f/'src'/i).exists() for i in ['.env','.env.dev','backend/.deer-flow']),'Untracked runtime files in source')
    print('Static checks passed. Runtime not tested.')
def image_id(tag):
    return run(['docker','image','inspect','--format','{{.Id}}',tag],capture=True).strip()
def build(root):
    q=root/'dev/src'
    need(git(q,'branch','--show-current')=='develop','Build only on develop')
    need(not git(q,'status','--porcelain'),'Commit or resolve changes first')
    rev=git(q,'rev-parse','HEAD')
    manifest=root/'data/dev/releases'/(rev+'.json')
    need(not manifest.exists(),'Already built. Do not replace tested artifacts.')
    need(git(q,'merge-base','main','HEAD')==git(q,'rev-parse','main'),'Resolve branch divergence first')
    with tempfile.TemporaryDirectory(dir=root/'dev/work/tmp') as tmp:
        stage=Path(tmp)/'src'
        archive=Path(tmp)/'src.tar'
        git(q,'archive','--format=tar','--output='+str(archive),rev)
        with tarfile.open(archive) as tf: tf.extractall(stage,filter='data')
        ng=(stage/'docker/nginx/nginx.conf').read_text(encoding='utf8')
        need(ng.count('server_name _;')==1,'Review changed nginx config')
        ng=ng.replace('server_name _;', 'server_name _;\n        if ($http_host != "${ALLOWED_AUTHORITY}") { return 421; }')
        ng=ng.replace('listen [::]:2026 default_server;','')
        ng=ng.replace('access_log /dev/stdout;', 'access_log off;')
        ng=ng.replace('$proxy_add_x_forwarded_for','$remote_addr').replace('X-Forwarded-Proto $forwarded_proto','X-Forwarded-Proto $scheme')
        ng=ng.replace('server_name _;', 'server_name _;\n        if ($http_origin !~ "^$") { set $origin_check 1; }\n        if ($http_origin = "http://${ALLOWED_AUTHORITY}") { set $origin_check 0; }\n        if ($origin_check = 1) { return 403; }\n        add_header X-Request-ID $request_id always;').replace('proxy_set_header Host', 'proxy_set_header X-Request-ID $request_id;\n            proxy_set_header Host')
        edge=Path(tmp)/'edge'
        edge.mkdir()
        put(edge/'nginx.conf.template',ng)
        put(edge/'Dockerfile','FROM public.ecr.aws/docker/library/nginx@sha256:54f2a904c251d5a34adf545a72d32515a15e08418dae0266e23be2e18c66fefa\nENV NGINX_ENVSUBST_OUTPUT_DIR=/etc/nginx\nCOPY nginx.conf.template /etc/nginx/templates/nginx.conf.template\n')
        wk=Path(tmp)/'worker'
        wk.mkdir()
        shutil.copyfile(stage/OPS/'templates/worker.py',wk/'worker.py')
        put(wk/'Dockerfile','FROM public.ecr.aws/docker/library/python@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76\nCOPY worker.py /worker.py\nCMD ["python","-B","/worker.py"]\n')
        specs={'flows-web':(stage,['-f',OPS+'/templates/web.Dockerfile','--target','prod']),
               'flows-api':(stage,['-f',OPS+'/templates/api.Dockerfile']),
               'flows-edge':(edge,[]),'flows-export':(wk,[])}
        # Optional local dependency reuse. Source is always the new Git archive.
        previous = os.getenv('FLOWS_WEB_DEPS_SHA')
        if previous:
            need(re.fullmatch('[a-f0-9]{40}', previous), 'Invalid web cache SHA')
            old = json.loads((root/'data/dev/releases'/(previous+'.json')).read_text())
            need(old['sha'] == previous and image_id('flows-web:'+previous) == old['images']['flows-web'], 'Web cache image mismatch')
            web = stage/OPS/'templates/web.Dockerfile'
            content = web.read_text()
            marker = 'FROM base AS builder\nRUN cd /app/frontend && pnpm install --frozen-lockfile --network-concurrency=12'
            need(content.count(marker) == 1, 'Review web builder')
            copy = ('FROM flows-web:'+previous+' AS cached_deps\nFROM base AS builder\n'
                    'RUN --network=none --mount=from=cached_deps,source=/app/frontend,target=/prior '
                    'cd frontend && for f in package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc; do cmp "$f" "/prior/$f" || exit 1; done\n'
                    'COPY --from=cached_deps /app/frontend/node_modules /app/frontend/node_modules')
            web.write_text(content.replace(marker, copy))
        wheels=root/'dev/work/cache/wheels'
        if wheels.is_dir():
            specs['flows-api']=(stage,['-f',OPS+'/templates/offline.Dockerfile','--build-context','wheels='+str(wheels)])
        images={}
        for name,(ctx,opts) in specs.items():
            tag=name+':'+rev
            run(['docker','build','--label','org.opencontainers.image.revision='+rev,'-t',tag,*opts,'.'],cwd=ctx)
            images[name]=image_id(tag)
        d=root/'data/dev/releases'/rev
        d.mkdir(exist_ok=True)
        if not (d/'skills').exists(): shutil.copytree(stage/'skills',d/'skills')
        need(tree(d/'skills')==tree(stage/'skills'),'Candidate skills mismatch')
        adapter=d/'dev-only'
        adapter.mkdir()
        for module in ('reports_bridge.py','reports_tool.py'):
            shutil.copyfile(stage/OPS/'templates'/module,adapter/module)
        puts={'sha':rev,'images':images,'skills':tree(stage/'skills'),'dev_adapter':tree(adapter),
              'templates':{x:sha(stage/OPS/'templates'/x) for x in ['docker-compose.yml','docker-compose.dev.yml','init-db.sh']}}
        put(manifest,json.dumps(puts,indent=2))
    print('Candidate built. Test in dev before promotion:',rev)
def tree(folder):
    h=hashlib.sha256()
    for p in sorted(folder.rglob('*')):
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode())
            h.update(sha(p).encode())
    return h.hexdigest()
def approve(root,rev,*,candidate=False):
    need(re.fullmatch('[a-f0-9]{40}',rev or ''),'Need full commit SHA')
    dev=root/'data/dev/releases'
    prod=root/'data/prod/releases'
    record=json.loads((dev/(rev+'.json')).read_text(encoding='utf8'))
    report=json.loads((dev/(rev+'.pass.json')).read_text(encoding='utf8'))
    need(report.get('sha')==rev and report.get('approved') is True and report.get('evidence'),'Missing dev approval')
    evidence=dev.parent/'reviews'/(rev+'.md')
    need(evidence.is_file() and evidence.stat().st_size and Path(report['evidence']).resolve()==evidence.resolve(),'Invalid evidence')
    need((dev/'active-sha.txt').read_text().strip()==rev,'Not tested in dev')
    if candidate:
        need(git(root/'dev/src','rev-parse','HEAD')==rev and not git(root/'dev/src','status','--porcelain'),'Dirty or stale developer build')
        need(git(root/'dev/src','merge-base','main',rev)==git(root/'dev/src','rev-parse','main'),'Divergent main')
        need(not list(prod.glob('*.deployed')) and not (prod/'active-sha.txt').exists(),'Only before first production deployment')
        need(any((root/'data/prod/backups').glob('*/manifest.json')),'First deployment requires backup')
    else:
        need(git(root/'prod/src','rev-parse','HEAD')==rev,'Release main first')
    need(record['sha']==rev and record['skills']==tree(dev/rev/'skills'),'Invalid manifest')
    for name in IMAGES:
        need(image_id(name+':'+rev)==record['images'][name],'Changed image')
    d=prod/rev
    d.mkdir(exist_ok=True)
    if not (d/'skills').exists(): shutil.copytree(dev/rev/'skills',d/'skills')
    need(tree(d/'skills')==record['skills'],'Release skill hash mismatch')
    record.pop('dev_adapter',None)
    target=prod/(rev+'.json')
    if target.exists():
        need(json.loads(target.read_text())==record,'Existing release manifest differs')
    else:
        put(target,json.dumps(record,indent=2))
    print('Staged, not started:',rev)

def compose(root,e,cmd,rev,s3=False):
    history=root/'data'/e/'releases'
    candidate=cmd=='candidate'
    if candidate:
        need(e=='prod' and not s3 and re.fullmatch('[a-f0-9]{40}',rev or ''),'First candidate requires explicit production SHA')
        check(root)
        approve(root,rev,candidate=True)
        cmd='up'
    restore=cmd=='rollback'
    if restore:
        need(e=='prod' and (history/'active-sha.txt').exists(),'Need existing production release')
        cmd='up'
    if s3:
        need('@sha256:' in environment(root,e)['S3_IMAGE'],'Pin S3_IMAGE by digest first')
    ef,cf=names(e)
    wd=root/e
    scope=environment(root,e)
    need(re.fullmatch('[a-f0-9]{40}',rev or ''),'Specify --sha with 40 lowercase hex characters')
    if e=='prod' and cmd=='up':
        need(not git(wd/'src','status','--porcelain'),'Dirty main worktree')
        if candidate:
            need(not git(wd/'src','tag','--list','v1.0.0'),'Already tagged')
        elif restore:
            need(git(wd/'src','merge-base',rev,'main')==rev and (history/(rev+'.deployed')).exists(),'Not previously deployed')
        else:
            need(git(wd/'src','rev-parse','HEAD')==rev,'main must point at approved SHA')
        if not candidate:
            need(git(wd/'src','rev-parse','--verify','refs/tags/'+os.environ.get('FLOWS_TAG','v1.0.0')+'^{commit}')==rev,'Wrong release tag')
    if cmd=='up':
        need(git(wd/'src','branch','--show-current')==('main' if e=='prod' else 'develop'),'Wrong branch')
        record=json.loads((root/'data'/e/'releases'/(rev+'.json')).read_text(encoding='utf8'))
        need(record['sha']==rev,'Manifest mismatch')
        if e=='dev' and 'dev_adapter' in record:
            need(tree(history/rev/'dev-only')==record['dev_adapter'],'Dev adapter mismatch')
        need(tree(root/'data'/e/'releases'/rev/'skills')==record['skills'],'Skills mismatch')
        for f in [cf,'init-db.sh']:
            need(sha(wd/f)==record['templates'][f],'Local deployment file diverged: '+f)
        for n in IMAGES:
            need(image_id(n+':'+rev)==record['images'][n],'Image mismatch: '+n)
    clean={k:v for k,v in os.environ.items() if k not in scope and not k.startswith('COMPOSE_')}
    clean['RELEASE_SHA']=rev
    base=['docker','compose','--project-name','flows-'+e,'--env-file',ef,'-f',cf]
    if s3: base.extend(['--profile','s3'])
    if cmd=='up':
        run(base+['config','--quiet'],cwd=wd,env=clean)
    args={'up':['up','-d','--no-build','--wait','--wait-timeout','300'],'status':['ps'],'stop':['stop'],'config':['config','--quiet']}
    now=datetime.datetime.now(datetime.timezone.utc)
    event={'utc':now.isoformat(),'env':e,'action':'candidate' if candidate else ('rollback' if restore else cmd),'sha':rev,'success':False}
    try:
        run(base+args[cmd],cwd=wd,env=clean)
        if cmd=='up':
            (history/'active-sha.txt').write_text(rev,encoding='utf8')
            (history/(rev+('.candidate' if candidate else '.deployed'))).touch()
        if cmd=='status':
            snapshot=run(base+['ps','--format','{{.Service}} {{.State}} {{.Health}}'],cwd=wd,env=clean,capture=True)
            (root/'data'/e/'logs'/now.strftime('services-%Y%m%d-%H%M%S.txt')).write_text(snapshot,encoding='utf8')
        event['success']=True
    finally:
        with (root/'data'/e/'audit'/'compose.jsonl').open('a',encoding='utf8') as fh:
            fh.write(json.dumps(event)+'\n')
def verify(root,e,rev):
    import http.client, time, uuid
    home=root/'data'/e
    port=int(environment(root,e)['WEB_PORT'])
    authority=('flows.localhost' if e=='prod' else 'flows-dev.localhost')+':'+str(port)
    def get(path,host):
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
        try:
            conn.request('GET',path,headers={'Host':host})
            res=conn.getresponse()
            return res.status,res.read(131072)
        finally: conn.close()
    report={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sha':rev,'env':e}
    code,data=get('/health/ready',authority)
    need(code==200,'Gateway readiness failed')
    report['ready']=code
    status,_=get('/health/ready','wrong.invalid')
    need(status==421,'Unexpected Host allowed or proxy not ready')
    report['wrong_host']=status
    code,data=get('/api/v1/auth/setup-status',authority)
    need(code==200,'Setup status failed')
    info=json.loads(data)
    need(info.get('registration_enabled') is False,'Check registration policy in current source')
    report['registration_enabled']=False
    report['needs_setup']=info.get('needs_setup')
    code,_=get('/workspace',authority)
    need(code in (200,301,302,303,307,308),'Workspace unavailable')
    report['workspace_http']=code
    queue=root/('dev/work/export' if e=='dev' else 'data/prod/export')
    key=uuid.uuid4().hex
    tmp=queue/'inbox'/(key+'.tmp')
    body='Flows self-test '+e+' '+key
    put(tmp,json.dumps({'env':e,'text':body}))
    tmp.rename(tmp.with_suffix('.json'))
    result=queue/'outbox'/(key+'.md')
    for _ in range(20):
        if result.is_file(): break
        time.sleep(1)
    need(result.is_file() and result.read_text(encoding='utf8')==body,'Export smoke failed')
    report['worker']='ok'
    result.unlink()
    put(home/'diagnostics'/('verify-'+key+'.json'),json.dumps(report,indent=2))
    print(json.dumps(report))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['init','check','verify','build','approve','candidate','rollback','up','status','stop','config'])
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--env',choices=['prod','dev'])
    parser.add_argument('--sha')
    parser.add_argument('--s3',action='store_true')
    a=parser.parse_args()
    root=a.root.absolute()
    if a.action=='init':
        init(root,'https://github.com/bytedance/deer-flow.git')
    if a.action in ('init','check','approve'): check(root)
    else: need((root/'.flows-v1').read_text().strip()=='flows-local-v1','Wrong root')
    if a.action=='approve': approve(root,a.sha)
    if a.action=='build':
        build(root)
    if a.action in ['candidate','up','status','stop','config','rollback','verify']:
        need(a.env,'Pass --env')
        rev=a.sha
        if not rev and a.action in ['status','stop','verify']:
            rev=(root/'data'/a.env/'releases'/'active-sha.txt').read_text(encoding='utf8').strip()
        if a.action=='verify':
            need(rev==(root/'data'/a.env/'releases'/'active-sha.txt').read_text().strip(),'Not the active SHA')
            verify(root,a.env,rev)
        else: compose(root,a.env,a.action,rev,a.s3)
if __name__=='__main__': main()

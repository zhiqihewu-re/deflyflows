"""Local maintenance, no command-line secrets. Requires Windows protected project root."""
import argparse,json,datetime,uuid,os,shutil,time,subprocess,tarfile,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
while not (root/'.flows-v1').is_file():
    if root.parent==root: raise SystemExit("Wrong root")
    root=root.parent

def docker(*args,**kwargs):
    return subprocess.run(['docker',*args],check=True,stdout=subprocess.PIPE,**kwargs).stdout
def execute(service,*args,**kwargs):
    return docker("exec","-i",cid(service),*args,**kwargs)
def cid(service):
    ids=docker('ps','-q','--filter','label=com.docker.compose.project=flows-'+env,'--filter','label=com.docker.compose.service='+service).decode().split()
    if len(ids)!=1: raise SystemExit("Need one running "+service)
    return ids[0]
def report(obj):
    obj.update(env=env,utc=stamp)
    print(json.dumps(obj))
    (data/'diagnostics'/(action+'-'+stamp+'.json')).write_text(json.dumps(obj,indent=2))
def safe(line):
    try:
        doc=json.loads(line)
        assert doc['event']=='flows_request'
        assert len(doc['request_id'])==32 and int(doc['request_id'],16)>=0
        return {k:doc[k] for k in ('utc','status','ms','request_id','method','route','actor')}
    except Exception:
        return {"omitted":True,"level":next((x for x in ['ERROR','WARNING','INFO'] if x in line),'other')}
def logs():
    assert 'FAKE_TOKEN' not in str(safe("Authorization: Bearer FAKE_TOKEN"))
    raw=docker('logs','--since',args.since,'--until',args.until,cid(args.service),stderr=subprocess.STDOUT)
    counts={}
    with (data/'logs'/(args.service+'-'+stamp+'.jsonl')).open('x') as out:
        for line in raw.decode(errors='replace').splitlines():
            event=safe(line)
            label=str(event.get('status',event.get('level')))
            counts[label]=counts.get(label,0)+1
            out.write(json.dumps(event)+'\n')
    report(dict(service=args.service,counts=counts))
def backup():
    folder=data/'backups'/stamp
    folder.mkdir()
    db=folder/'db.dump'
    with db.open('xb') as out:
        subprocess.run(['docker','exec',cid('postgres'),'pg_dump','-U','postgres','-Fc','flows_'+env],stdout=out,check=True)
    files=folder/'state.tar'
    with tarfile.open(files,'w') as tf:
        for name in ['runtime','export']:
            tf.add(work/name,arcname=name)
        for name in [('.env.dev' if env=='dev' else '.env'),'config.yaml','extensions_config.json','init-db.sh','docker-compose.dev.yml' if env=='dev' else 'docker-compose.yml']:
            tf.add(root/env/name,arcname=name)
    with tarfile.open(files) as tf:
        for member in tf:
            if member.isfile():
                src=(work if '/' in member.name else root/env)/member.name
                with src.open('rb') as fh:
                    assert hashlib.file_digest(fh,'sha256').digest()==hashlib.file_digest(tf.extractfile(member),'sha256').digest()
    name='flows-'+env+'-restore-'+uuid.uuid4().hex[:10]
    image=docker('inspect','-f','{{.Image}}',cid('postgres')).decode().strip()
    vol=docker('volume','create','--label','flows.restore='+name,name).decode().strip()
    assert vol==name
    try:
        docker('run','-d','--rm','--network','none','--name',name,'-e','POSTGRES_HOST_AUTH_METHOD=trust','-v',vol+':/var/lib/postgresql/data',image,'-c','listen_addresses=')
        try:
            for _ in range(60):
                if b'database system is ready to accept connections' in docker('logs',name,stderr=subprocess.STDOUT) and docker('logs',name,stderr=subprocess.STDOUT).count(b'ready to accept connections')>=2:break
                time.sleep(1)
            with db.open('rb') as inp:
                docker('exec','-i',name,'pg_restore','-U','postgres','-d','postgres','-O','-x','-e',stdin=inp)
            sql="select count(*) from pg_tables where schemaname='public'"
            before=execute('postgres','psql','-U','postgres','-d','flows_'+env,'-Atc',sql)
            after=docker('exec',name,'psql','-U','postgres','-Atc',sql)
            assert before==after
            summary=dict(tables=int(after),restore_volume=name,state_archive_compare=True,files={})
            for file in [db,files]:
                with file.open('rb') as fp:summary['files'][file.name]=hashlib.file_digest(fp,'sha256').hexdigest()
            (folder/'manifest.json').write_text(json.dumps(summary,indent=2))
            report(summary)
        finally:
            docker('stop',name)
    finally:
        docker('volume','rm',vol)
def probe():
    key=uuid.uuid4().hex
    db=execute('postgres','sh','-ec','PGPASSWORD="$FLOWS_APP_PASSWORD" psql -h 127.0.0.1 -U "$FLOWS_DB_ROLE" -d "$POSTGRES_DB" -Atq -v ON_ERROR_STOP=1',
               input=("BEGIN;create temp table flows_probe(v text);insert into flows_probe values ('"+key+"');select current_database(),current_user,v from flows_probe;rollback;").encode()).decode().strip()
    assert db=='flows_'+env+'|flows_'+env+'_app|'+key
    assert execute('redis','redis-cli','set','flows:'+key,key,'EX','60').strip()==b'OK'
    assert execute('redis','redis-cli','get','flows:'+key).decode().strip()==key
    report(dict(marker=key,db=db,redis=True))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['backup','logs','probe'])
    parser.add_argument('env',choices=['dev','prod'])
    parser.add_argument('--service',choices=['gateway','nginx','worker','postgres','frontend','redis'],default='gateway')
    parser.add_argument('--since',default='1h')
    parser.add_argument('--until',default=datetime.datetime.now(datetime.timezone.utc).isoformat())
    args=parser.parse_args()
    action,env=args.action,args.env
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    data=root/'data'/env
    work=root/'dev/work' if env=='dev' else data
    globals()[action]()

"""Use only temporary paths and a mock Docker CLI. No Docker daemon, external APIs or user's repository."""
import importlib.util, tempfile, os, json, subprocess, sys
from unittest.mock import patch
from pathlib import Path
import flows as f
from templates.worker import tick

def rejects(fn):
    try: fn()
    except (SystemExit,FileNotFoundError): return
    raise AssertionError('A guard was expected to reject the operation')

def main():
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder).resolve()
        up=tmp/'fixture'
        up.mkdir()
        f.git(up,'init','-b','main')
        for path,content in {'config.example.yaml':'models: []\n','docker/nginx/nginx.conf':'server_name _;',
                'skills/public/demo.md':'# mock','frontend/Dockerfile':'FROM scratch','backend/Dockerfile':'FROM scratch'}.items():
            p=up/path
            p.parent.mkdir(exist_ok=True,parents=True)
            f.put(p,content)
        f.git(up,'add','.')
        f.git(up,'-c','user.name=Offline','-c','user.email=test@example.invalid','commit','-m','upstream')
        root=tmp/'项目 有空格'/'flows'
        f.init(root,str(up))
        f.check(root)
        rejects(lambda:f.init(root,str(up)))
        dev=root/'dev/src'
        prod=root/'prod/src'
        for e in ['prod','dev']:
            base=root/e
            y=f.yaml.safe_load((base/f.names(e)[1]).read_text(encoding='utf8'))
            assert len(y['services'])==(8 if e=='dev' else 7) and y['services']['worker']['network_mode']=='none'
            assert y['services']['nginx']['ports'][0].startswith('127.0.0.1:')
            assert f.environment(root,e)['DEER_FLOW_CREDENTIALS_KEY'].endswith('=')
            assert f.yaml.safe_load((base/'config.yaml').read_text(encoding='utf8'))['database']['postgres_url']=='$DATABASE_URL'
            work=root/('dev/work/export' if e=='dev' else 'data/prod/export')
            tick(work,e)
            for k,env in [('a',e),('b','dev' if e=='prod' else 'prod')]:
                f.put(work/'inbox'/(k*32+'.json'),json.dumps({'env':env,'text':'中文 Markdown '+e}))
            tick(work,e)
            assert (work/'outbox'/('a'*32+'.md')).read_text(encoding='utf8')=='中文 Markdown '+e
            assert (work/'failed'/('b'*32+'.json')).is_file()
        f.git(dev,'add','--',f.OPS)
        f.git(dev,'-c','user.name=Offline','-c','user.email=test@example.invalid','commit','-m','baseline')
        rev=f.git(dev,'rev-parse','HEAD')
        assert f.git(dev,'rev-parse','main')!=rev
        original=f.run
        calls=[]
        def shim(args,cwd=None,capture=False,env=None):
            if args[0]!='docker': return original(args,cwd,capture,env)
            calls.append(args[:])
            if args[1]=='image': return 'sha256:'+args[-1]
            if args[1]=='compose':
                assert len(env['RELEASE_SHA'])==40 and 'PG_APP_PASSWORD' not in env
                assert args[3]=='flows-'+cwd.name
            return ''
        with patch.object(f,'run',shim):
            f.build(root)
            assert not (root/'data/prod/releases'/rev).exists()
            rejects(lambda:f.approve(root,rev))
            f.compose(root,'dev','up',rev)
            evidence=root/'data/dev/reviews'/(rev+'.md')
            f.put(evidence,'offline fixture')
            f.put(root/'data/dev/releases'/(rev+'.pass.json'),json.dumps({'sha':rev,'approved':True,'evidence':str(evidence)}))
            rejects(lambda:f.approve(root,rev))
            f.git(prod,'merge','--ff-only',rev)
            f.git(prod,'tag','v1.0.0',rev)
            f.approve(root,rev)
            f.compose(root,'prod','up',rev)
            assert sum(a[1]=='build' for a in calls)==4
            f.compose(root,'prod','status',rev)
            assert (root/'data/prod/audit/compose.jsonl').exists()
            f.put(dev/'new-file','test2')
            f.git(dev,'add','new-file')
            f.git(dev,'-c','user.name=Offline','-c','user.email=test@example.invalid','commit','-m','next')
            rev2=f.git(dev,'rev-parse','HEAD')
            f.build(root)
            f.compose(root,'dev','up',rev2)
            evidence=root/'data/dev/reviews'/(rev2+'.md')
            f.put(evidence,'offline fixture')
            f.put(root/'data/dev/releases'/(rev2+'.pass.json'),json.dumps({'sha':rev2,'approved':True,'evidence':str(evidence)}))
            f.git(prod,'merge','--ff-only',rev2)
            f.git(prod,'tag','v1.0.1',rev2)
            f.approve(root,rev2)
            os.environ['FLOWS_TAG']='v1.0.1'
            try:
                f.compose(root,'prod','up',rev2)
            finally: os.environ.pop('FLOWS_TAG')
            f.compose(root,'prod','rollback',rev)
            assert (root/'data/prod/releases/active-sha.txt').read_text()==rev
            (root/'data/prod/releases'/rev/'skills/public/demo.md').write_text('bad')
            rejects(lambda:f.compose(root,'prod','rollback',rev))
            assert not f.git(prod,'status','--porcelain') and not f.git(dev,'status','--porcelain')
        print('PASS: Git worktrees, nonempty guard, env secrets, YAML, worker, mock promotion, rollback and hash rejection. Docker not run.')
if __name__=='__main__': main()

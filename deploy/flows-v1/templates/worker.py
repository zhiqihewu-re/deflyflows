"""Restricted Markdown export by atomic file handoff, no network, no arbitrary code."""
import json, os, re, time, uuid
from pathlib import Path

def write_once(dest, data):
    if dest.exists():
        return
    tmp=dest.with_name('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_bytes(data)
    os.replace(tmp,dest)

def tick(root, env):
    for name in ['inbox','outbox','failed']:
        (root/name).mkdir(parents=True,exist_ok=True)
    (root/'heartbeat').touch()
    for f in list((root/'inbox').glob('*.json'))[:24]:
        if not re.fullmatch('[a-f0-9]{32}', f.stem) or f.is_symlink() or not f.is_file():
            continue
        try:
            if f.stat().st_size>1048576:
                raise ValueError()
            req=json.loads(f.read_text(encoding='utf-8'))
            if type(req)!=dict or set(req)!={'env','text'} or req['env']!=env or type(req['text'])!=str or not req['text'].strip():
                raise ValueError()
            write_once(root/'outbox'/(f.stem+'.md'),req['text'].encode('utf-8'))
        except (ValueError,RecursionError,UnicodeError):
            write_once(root/'failed'/f.name,b'{"error":"invalid_job"}')
        f.unlink()

if __name__=='__main__':
    while True:
        tick(Path('/export'),os.environ['FLOWS_ENV'])
        time.sleep(2)

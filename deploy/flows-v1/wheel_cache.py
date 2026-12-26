import tomllib,hashlib,subprocess,sys,concurrent.futures
from pathlib import Path
from pip._vendor.packaging import tags,utils,requirements
plats=['manylinux_2_%d_x86_64'%n for n in range(36,11,-1)]+['manylinux2014_x86_64','manylinux2010_x86_64','manylinux1_x86_64','linux_x86_64']
ok=list(tags.cpython_tags((3,12),abis=['cp312'],platforms=plats))+list(tags.compatible_tags((3,12),platforms=plats))
pkgs=tomllib.loads(Path('dev/src/backend/uv.lock').read_text())['package']
out=Path('dev/work/cache/wheels')
out.mkdir(exist_ok=True)
files=[]
for line in subprocess.check_output(['uv','export','--directory','dev/src/backend','--frozen','--no-dev','--extra','redis','--extra','postgres','--no-emit-workspace','--no-hashes','--no-annotate','--offline'],text=True).splitlines():
 if not line or line.startswith('#'):continue
 r=requirements.Requirement(line)
 if r.marker and not r.marker.evaluate({'sys_platform':'linux','platform_system':'Linux','os_name':'posix','platform_machine':'x86_64'}):continue
 pkg=next(p for p in pkgs if p['name']==r.name and r.specifier.contains(p['version'],prereleases=True))
 opts=[]
 for f in pkg.get('wheels',[]):
  match=utils.parse_wheel_filename(f['url'].split('/')[-1])[-1].intersection(ok)
  if match:opts.append((min(ok.index(t) for t in match),f))
 if not opts:files.append(pkg['sdist']);continue
 files.append(min(opts,key=lambda x:x[0])[1])
print(len(files),sum(f['size'] for f in files))
def fetch(f):
 u=f['url']
 assert u.startswith('https://files.pythonhosted.org/')
 p=out/u.split('/')[-1]
 def valid():return p.is_file() and 'sha256:'+hashlib.sha256(p.read_bytes()).hexdigest()==f['hash']
 if valid():return
 for retry in range(10):
  if valid():return
  args=['curl.exe','--max-time','35','-fsSL']
  if p.exists() and 0<p.stat().st_size<f['size']:args+=['-C','-']
  result=subprocess.run(args+[u,'-o',p])
  if result.returncode==33:break
 if not valid():raise SystemExit('Failed verification: '+p.name)
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(12) as pool:list(pool.map(fetch,sorted(files,key=lambda x:-x['size'])))

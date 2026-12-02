import http.client
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request
import psutil

HERE = Path(__file__).resolve().parent
BIN = HERE.parents[1] / '.local' / 'phase2'
out = Path(os.environ['HTTP_RESULTS']).resolve()
out.mkdir(parents=True, exist_ok=False)
nginx = os.environ['NGINX']
trials = out / 'trials.jsonl'
env = dict(os.environ, GOMAXPROCS='2')
processes = {}

def append(path, record):
    with path.open('a') as file:
        file.write(json.dumps(record) + '\n')

def start(name, command):
    with (out / f'{name}.log').open('ab') as log:
        proc = subprocess.Popen(command, stdout=log, stderr=log, env=env)
    processes[name] = proc
    return proc

def stop(name):
    proc = processes.pop(name)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

def probe(port):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=.5)
    try:
        conn.request('GET', '/')
        res = conn.getresponse()
        return res.status, res.getheader('X-Bench-Upstream'), len(res.read())
    except OSError as err:
        return 0, str(err), 0
    finally:
        conn.close()

def ready(port):
    for _ in range(100):
        if probe(port)[0] == 200:
            return
        time.sleep(.05)
    raise RuntimeError(f'port {port} did not respond successfully')

def upstream(port, label):
    start(label, [BIN/'http-driver','-mode','upstream','-addr',f'127.0.0.1:{port}','-id',label])
    ready(port)

def sample(roots):
    result = {}
    for name, root in roots.items():
        try:
            parent = psutil.Process(root.pid)
            result[name] = {}
            for proc in [parent, *parent.children(recursive=True)]:
                cpu = proc.cpu_times()
                result[name][proc.pid] = (cpu.user+cpu.system, proc.memory_info().rss)
        except psutil.Error:
            continue
    return result

def load(kind, port, clients, repeat, seconds='1500ms'):
    command = [BIN/'http-driver','-mode','load','-target',f'http://127.0.0.1:{port}',
               '-clients',str(clients),'-warmup','750ms','-duration',seconds]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, env=env, text=True)
    names = {'direct': ['A'], 'goproxy': ['A','goproxy'], 'nginx': ['A','nginx'],
             'routed': ['A','B','C','routed'], 'profile': ['A','profile']}
    roots = {name:processes[name] for name in names[kind]}
    roots['load'] = proc
    begin = time.monotonic()
    deadline = begin + .75
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(.01)
    observations = []
    while proc.poll() is None:
        observations.append((time.monotonic()-begin,sample(roots)))
        time.sleep(.10)
    output, _ = proc.communicate()
    if proc.returncode:
        raise RuntimeError(f'load command failed: {command}')
    record = json.loads(output)
    resources = {}
    if len(observations)>1:
        t0, first = observations[0]
        t1, last = observations[-1]
        for name in roots:
            a, b = first.get(name,{}), last.get(name,{})
            cpu = sum(b[pid][0]-a[pid][0] for pid in a.keys() & b.keys())
            rss = [sum(values[1] for values in snapshot.get(name,{}).values())
                   for _,snapshot in observations if snapshot.get(name)]
            resources[name] = {'cpu_pct_of_one_core':100*cpu/(t1-t0) if a.keys() & b.keys() else None,
                               'peak_sampled_rss_bytes':max(rss,default=None)}
    record.update(kind=kind, clients=clients, repeat=repeat, resource_usage=resources,
                  resource_samples=observations)
    append(trials,record)
    return record

def profile():
    start('profile',[BIN/'http-driver','-mode','profile','-addr','127.0.0.1:18085','-target','http://127.0.0.1:18081'])
    ready(18085)
    from concurrent.futures import ThreadPoolExecutor
    endpoint = 'http://127.0.0.1:18089/debug/pprof/'
    def fetch(name, route):
        (out/name).write_bytes(urllib.request.urlopen(endpoint+route,timeout=20).read())
    fetch('allocs-before.pb.gz','allocs')
    with ThreadPoolExecutor() as executor:
        run = executor.submit(load,'profile',18085,16,1,'12s')
        time.sleep(1.5)
        fetch('cpu.pb.gz','profile?seconds=8')
        run.result()
    fetch('allocs-after.pb.gz','allocs')
    for profile_name, args in (
        ('cpu-top.txt',['-top',str(out/'cpu.pb.gz')]),
        ('cpu-cumulative.txt',['-top','-cum',str(out/'cpu.pb.gz')]),
        ('allocs-top.txt',['-top','-sample_index=alloc_space','-base='+str(out/'allocs-before.pb.gz'),str(out/'allocs-after.pb.gz')]),
    ):
        with (out/profile_name).open('w') as file:
            subprocess.run(['go','tool','pprof',*args],stdout=file,check=True)
    stop('profile')

def recovery(repeat):
    origin = time.monotonic()
    for _ in range(20):
        status, backend, size = probe(18084)
        append(out/'recovery.jsonl',dict(repeat=repeat,event='before',ms=1000*(time.monotonic()-origin),status=status,backend=backend,size=size))
        time.sleep(.01)
    processes['B'].kill()
    processes['B'].wait()
    del processes['B']
    failed = time.monotonic()
    append(out/'recovery.jsonl',dict(repeat=repeat,event='kill_confirmed',ms=1000*(failed-origin)))
    while time.monotonic()-failed<1:
        status, backend, size = probe(18084)
        append(out/'recovery.jsonl',dict(repeat=repeat,event='down',ms=1000*(time.monotonic()-origin),status=status,backend=backend,size=size))
        time.sleep(.01)
    upstream(18082,'B')
    restored = time.monotonic()
    append(out/'recovery.jsonl',dict(repeat=repeat,event='upstream_ready',ms=1000*(restored-origin)))
    while time.monotonic()-restored<.7:
        status, backend, size = probe(18084)
        append(out/'recovery.jsonl',dict(repeat=repeat,event='restored',ms=1000*(time.monotonic()-origin),status=status,backend=backend,size=size))
        time.sleep(.01)

try:
    upstream(18081,'A')
    start('goproxy',[BIN/'goproxy','-listen','127.0.0.1:18080','-upstream','http://127.0.0.1:18081'])
    ready(18080)
    config = out/'nginx.conf'
    config.write_text("""worker_processes 2;
daemon off;
pid nginx.pid;
error_log stderr warn;
events { worker_connections 1024; }
http {
    access_log off;
    client_body_temp_path client_temp;
    proxy_temp_path proxy_temp;
    fastcgi_temp_path fastcgi_temp;
    uwsgi_temp_path uwsgi_temp;
    scgi_temp_path scgi_temp;
    upstream origin { server 127.0.0.1:18081; keepalive 2; }
    server {
        listen 127.0.0.1:18083;
        location / {
            proxy_pass http://origin;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host "127.0.0.1:18081";
            proxy_buffering off;
        }
    }
}
""")
    start('nginx',[nginx,'-p',str(out)+'/', '-c',str(config)])
    ready(18083)
    targets = [('direct',18081),('goproxy',18080),('nginx',18083)]
    for clients in (1,4,16,64,128):
        for repeat in range(1,6):
            order = (repeat-1)%len(targets)
            for kind,port in targets[order:]+targets[:order]:
                load(kind, port, clients, repeat)
        print(f'HTTP matrix completed for {clients} clients',flush=True)
    upstream(18082,'B')
    upstream(18086,'C')
    start('routed',[BIN/'http-driver','-mode','routed','-addr','127.0.0.1:18084',
                    '-target','http://127.0.0.1:18081,http://127.0.0.1:18082,http://127.0.0.1:18086'])
    ready(18084)
    for repeat in range(1,6):
        load('routed',18084,16,repeat)
    for repeat in range(1,6):
        recovery(repeat)
    profile()
finally:
    for name in reversed(list(processes)):
        stop(name)

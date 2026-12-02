from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import time
import urllib.request

root = Path(__file__).resolve().parents[2] / '.local' / 'phase3'
out = Path(os.environ["OUTPUT"]).resolve()
out.mkdir()
env = dict(os.environ,GOMAXPROCS="2")
endpoint = "http://127.0.0.1:18089/debug/pprof/"
origin = subprocess.Popen([root/'baseline','-mode','upstream','-addr','127.0.0.1:18081'],env=env)

def profile(path, route):
    with urllib.request.urlopen(endpoint+route,timeout=15) as response:
        path.write_bytes(response.read())

try:
    for variant in ('baseline','combined'):
        target = out/variant
        target.mkdir()
        server = subprocess.Popen([root/variant,'-mode','profile','-addr','127.0.0.1:18080',
                                   '-target','http://127.0.0.1:18081'],env=env)
        try:
            for _ in range(50):
                try:
                    profile(target/'allocs-before.pb.gz','allocs')
                    break
                except OSError:
                    time.sleep(.05)
            with (target/'load.json').open('w') as log, ThreadPoolExecutor() as work:
                run=work.submit(subprocess.run,[root/'baseline','-mode','load','-target','http://127.0.0.1:18080',
                                                 '-clients','16','-warmup','1s','-duration','10s'],
                                env=env,stdout=log,check=True)
                time.sleep(1.5)
                profile(target/'cpu.pb.gz','profile?seconds=8')
                run.result()
            profile(target/'allocs-after.pb.gz','allocs')
            for name, flags in (
                ('cpu-top.txt',['-top',target/'cpu.pb.gz']),
                ('cpu-cumulative.txt',['-top','-cum',target/'cpu.pb.gz']),
                ('allocation-top.txt',['-top','-sample_index=alloc_space',
                                       '-base='+str(target/'allocs-before.pb.gz'),target/'allocs-after.pb.gz']),
            ):
                with (target/name).open('w') as log:
                    subprocess.run(['go','tool','pprof',*flags],stdout=log,check=True)
        finally:
            server.terminate()
            server.wait()
finally:
    origin.terminate()
    origin.wait()

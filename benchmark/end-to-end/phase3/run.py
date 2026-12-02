import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request
import psutil

ROOT = Path(__file__).resolve().parents[2] / '.local' / 'phase3'
OUT = Path(os.environ['OUTPUT'])
OUT.mkdir()
ENV = dict(os.environ, GOMAXPROCS='2')
HOST = 'http://127.0.0.1:18089'
variants = os.environ.get('VARIANTS','baseline,buffers,transport,combined').split(',')
size = os.environ.get('BODY_SIZE','1024')
repeats = int(os.environ.get('TRIALS','5'))
concurrencies = [int(n) for n in os.environ.get('CLIENTS','16,64').split(',')]

def memory():
    with urllib.request.urlopen(HOST+'/bench/memory',timeout=2) as resp:
        return json.load(resp)

def stop(p):
    p.terminate()
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()

upstream = subprocess.Popen([ROOT/'baseline','-mode','upstream','-addr','127.0.0.1:18081','-size',size],env=ENV)
try:
    for clients in concurrencies:
        for repeat in range(repeats):
            for kind in variants[repeat%len(variants):]+variants[:repeat%len(variants)]:
                proxy = subprocess.Popen([ROOT/kind,'-mode','profile','-addr','127.0.0.1:18080',
                                          '-target','http://127.0.0.1:18081'],env=ENV)
                try:
                    for _ in range(50):
                        try:
                            memory()
                            break
                        except OSError:
                            time.sleep(.05)
                    with open(OUT/'trials.jsonl','a') as file:
                        load = subprocess.Popen([ROOT/'baseline','-mode','load','-target','http://127.0.0.1:18080',
                                                 '-clients',str(clients),'-warmup','1s','-duration','4s','-size',size],
                                                stdout=subprocess.PIPE,env=ENV,text=True)
                        try:
                            time.sleep(1)
                            start = time.monotonic()
                            before = memory()
                            target = psutil.Process(proxy.pid)
                            cpu0 = sum(target.cpu_times()[:2])
                            rss = []
                            while load.poll() is None:
                                rss.append(target.memory_info().rss)
                                time.sleep(.10)
                            elapsed = time.monotonic()-start
                            cpu = sum(target.cpu_times()[:2])-cpu0
                            after = memory()
                            output, _ = load.communicate()
                            if load.returncode:
                                raise RuntimeError(output)
                            raw = json.loads(output)
                            raw.update(clients=clients,payload_bytes=int(size),variant=kind,trial=repeat+1,rss_samples=rss,cpu_s=cpu,
                                       resource_wall_s=elapsed,memory_start=before,memory_end=after)
                            file.write(json.dumps(raw)+'\n')
                        finally:
                            if load.poll() is None:
                                stop(load)
                finally:
                    stop(proxy)
            print(f'{clients} clients, trial {repeat+1}',flush=True)
finally:
    stop(upstream)

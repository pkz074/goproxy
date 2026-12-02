"""Recompute Phase 3 comparison tables and figures from archived JSONL."""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
import csv
import json
import math
import re

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def records(path):
    with path.open() as file:
        return [json.loads(line) for line in file]

def write_csv(path, rows):
    with path.open('w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def table(path, header, rows):
    lines=[header,['---']*len(header),*rows]
    path.write_text(''.join('| '+' | '.join(map(str,r))+' |\n' for r in lines))

def seconds(start,end):
    return (datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds()

def quantile(samples,q):
    if not samples:
        return None
    return sorted(samples)[math.ceil(q*len(samples))-1]

PROXY=Path(__file__).resolve().parent

def proxy():
    trials = records(PROXY/'results/trials.jsonl')
    if (PROXY/'large-body/trials.jsonl').exists():
        trials += records(PROXY/'large-body/trials.jsonl')
    groups=defaultdict(list)
    for x in trials:
        groups[x.get('payload_bytes',1024),x['clients'],x['variant']].append(x)
    summary=[]
    for (size,clients,variant),group in sorted(groups.items()):
        assert len(group)==(5 if size==1024 else 3)
        assert len({x['trial'] for x in group})==len(group)
        def norm(delta,key):
            return (delta['memory_end'][key]-delta['memory_start'][key])/delta['successes']
        rates=[x['successes']/x['duration_s'] for x in group]
        summary.append(dict(payload_bytes=size,clients=clients,variant=variant,trials=len(group),
                            median_rps=median(rates),min_rps=min(rates),max_rps=max(rates),
                            p95_ms=median(x['p95_ms'] for x in group),p99_ms=median(x['p99_ms'] for x in group),
                            bytes_per_ok=median(norm(x,'bytes') for x in group),
                            allocations_per_ok=median(norm(x,'allocations') for x in group),
                            cpu_pct_one_core=median(100*x['cpu_s']/x['resource_wall_s'] for x in group),
                            median_peak_rss_mib=median(max(x['rss_samples'])/1048576 for x in group),
                            errors=sum(x['attempts']-x['successes'] for x in group),attempts=sum(x['attempts'] for x in group)))
    write_csv(PROXY/'comparison.csv',summary)
    table(PROXY/'comparison.md',['Body (B)','Clients','Variant','OK req/s','p95 ms','p99 ms','B/op','allocs/op','CPU %','Peak RSS MiB','Errors / attempts'],
          [[r['payload_bytes'],r['clients'],r['variant'],f"{r['median_rps']:,.0f}",f"{r['p95_ms']:.3f}",f"{r['p99_ms']:.3f}",
            f"{r['bytes_per_ok']:,.0f}",f"{r['allocations_per_ok']:.1f}",f"{r['cpu_pct_one_core']:.1f}",
            f"{r['median_peak_rss_mib']:.2f}",f"{r['errors']} / {r['attempts']:,}"] for r in summary])
    fig,axes=plt.subplots(2,3,figsize=(13,7),layout='constrained')
    variants=['baseline','buffers','transport','combined']
    for ax,metric,title in zip(axes.flat,['median_rps','p95_ms','p99_ms','bytes_per_ok','cpu_pct_one_core','median_peak_rss_mib'],
                              ['Successful requests/s','p95 latency (ms)','p99 latency (ms)','Allocated bytes/request','CPU (% of one logical CPU)','Sampled peak RSS (MiB)']):
        for i,clients in enumerate((16,64)):
            by={r['variant']:r for r in summary if r['payload_bytes']==1024 and r['clients']==clients}
            x=[n+(.22 if i else -.22) for n in range(4)]
            ax.bar(x,[by[k][metric] for k in variants],width=.42,label=f'{clients} clients')
        ax.set(title=title,xticks=range(4),xticklabels=variants)
        ax.grid(axis='y',alpha=.2)
    axes[0,0].legend()
    fig.suptitle('GoProxy optimization experiment · 1 KiB HTTP responses')
    fig.savefig(PROXY/'comparison.png',dpi=160)
    plt.close(fig)

if __name__=='__main__':
    proxy()

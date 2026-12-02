# GoProxy response buffers and upstream transport

The production reverse proxy now shares a pool of reusable 32 KiB response buffers across handlers. It uses a separate shared clone of the default HTTP transport with up to 64 idle connections per host and 256 idle connections in aggregate. The clone retains the default transport's keep-alive timeout, dial and TLS behavior, proxy environment handling and HTTP/2 settings. The pool holds fixed-size arrays and allows the runtime to reclaim cached entries. Existing routing, load balancing, rate limits, health checks and circuit-breaker code paths are unchanged.

Four binaries use the same driver and pinned baseline tree. The baseline uses original proxy code, the buffer-only and transport-only binaries remove one hook each, and the combined binary uses the full change. Each trial starts a fresh proxy process with the same upstream server and independent closed-loop load process. All use GOMAXPROCS=2 and share logical CPUs 0–3. Trials rotate order, warm up for one second and run for four seconds, with five repeats at 16 and 64 clients. The normal response is 1 KiB. The load checks status and body length.

Latency is measured at the load client. CPU is process time in units of one logical CPU. RSS is sampled every 100 ms and each trial's peak is reported. Allocated bytes and allocation counts are process-wide Go runtime deltas divided by successful responses. The telemetry sampling window is approximately aligned with the load window and includes small instrumentation overhead. Changes to alloc/op are distinct from RSS changes.

## Reproduction

From the repository root with Go 1.26.3 and the original baseline commit available in Git history:

```sh
bash benchmark/end-to-end/phase3/build.sh
OUTPUT=benchmark/.local/http-phase3 \
  taskset -c 0-3 python3 benchmark/end-to-end/phase3/run.py
OUTPUT=benchmark/.local/http-large BODY_SIZE=65536 CLIENTS=16 VARIANTS=baseline,combined TRIALS=3 \
  taskset -c 0-3 python3 benchmark/end-to-end/phase3/run.py
OUTPUT=benchmark/.local/http-profiles \
  taskset -c 0-3 python3 benchmark/end-to-end/phase3/pprof.py
```

Adjust the CPU IDs to your machine. Use a fresh output directory.

[Comparison table](comparison.md) · [Comparative plot](comparison.png) · [Raw trials](results/trials.jsonl) · [Large-body trials](large-body/trials.jsonl)

Requires Python 3 with psutil and free loopback ports. The harnesses use ports in the 18080–18089 range.

Regenerate the CSVs and plots from the checked-in data with `python3 benchmark/end-to-end/phase3/analyze.py` and Matplotlib. The script rewrites derived outputs in the same directory.

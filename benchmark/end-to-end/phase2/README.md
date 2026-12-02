# GoProxy Phase 2 end-to-end report

See the [full result table](http-table.md), [throughput and latency plot](http-comparison.png), [CPU and RSS plot](resources.png), and [recovery plot](recovery.png).

## Method and boundaries

The load generator, upstream and proxy were separate processes on the same machine. The single-upstream test used the repository's normal GoProxy executable. The Go upstream served a fixed 1 KiB body and an identity header over HTTP/1.1. The same client and upstream binaries served all comparisons. Each client held at most one request in flight. It fully consumed the response and validated status and length. The direct path omitted the proxy.

Nginx 1.26.3 used two workers with HTTP/1.1 keep-alive upstream, buffering disabled, access logging disabled, and the same upstream target and Host header. Its keep-alive cache was two idle connections per worker. GoProxy used Go's default HTTP transport with a two-connection idle limit per host. Pool management and execution models differ. This is a functional baseline for the same workload, with implementation defaults and the pool configuration disclosed.

The direct, GoProxy, and Nginx workloads ran at 1, 4, 16, 64, and 128 clients with five trials per cell. Each trial used 750 ms of warm-up followed by a 1.5 s request-start window. Requests admitted during that window were drained before calculating throughput, including any request that finished just beyond the window. Median throughput and median per-trial p50/p95/p99 are reported. Percentiles use successful requests and nearest rank. Error rate uses all measured attempts. Target order rotated by trial. Individual HTTP sample durations were reduced to percentiles in memory. The saved JSONL contains complete trial records, response counts and process resource samples.

The group ran on logical CPUs 0–3. Go workloads were configured with GOMAXPROCS=2. Nginx used two workers. The load generator and upstream shared the same four-CPU group with the target. Sampled process CPU is the time delta between first and last available measurement samples, expressed as a fraction of one logical CPU. Memory is the peak observed RSS in each trial and is summarized by its median. Nginx totals include its master and workers and can count shared pages more than once. The CSV and raw output also preserve separate measurements for the load generator and upstreams. Process CPU utilization does not capture all host or hypervisor work.

## Completed results

- GoProxy's highest measured median was **19,777 successful requests/s** at 16 clients, with **0.669 ms p50, 1.740 ms p95, and 2.553 ms p99**. GoProxy had **0 errors across 596,721 attempts** across the five normal single-upstream settings. Nginx and the direct baseline at 16 clients reached **38,590** and **97,248 requests/s** respectively.
- At 128 clients GoProxy reached 18,935 requests/s with an 18.049 ms p99, versus 22,903 requests/s and a 24.824 ms p99 for Nginx. The load generator, upstream and target share CPU and loopback resources, so this is a short-window benchmark of the whole local setup.
- **Load balancing.** A separate driver executable constructed the repository's routed proxy via its existing API with three equal round-robin upstreams. Five 16-client trials yielded **153,428 successful responses**, split **51,140 / 51,144 / 51,144** across A/B/C. Median throughput was **20,520 requests/s** with zero errors. The run used active health checks.
- **Failure and recovery.** Five trials killed B with two healthy peers left. The routed proxy used a 100 ms health-check interval, 50 ms timeout, and two consecutive failures or successes for transitions. Serial probes opened a fresh HTTP connection and waited roughly 10 ms between probes. Across 477 probes during the one-second outage windows there were **24 HTTP failures**, 4–6 per trial. Last errors occurred **105–158 ms** after confirmed termination. The first successful probe after the last error occurred **115–168 ms** after termination, and the first response from B occurred **85–159 ms** after B passed its own readiness probe. These timestamps are probe-based observations and include health-check and round-robin sampling delay. This failure probe was run at low request load. [Trial details](recovery-summary.csv)

## Go pprof and optimization candidates

The profile executable used the same single-upstream production handler with a separate loopback pprof listener. A separate 16-client load ran for 12 seconds, with an 8-second CPU sample after warm-up. Allocation-space results use the difference between before and after profiles and include the load warm-up. Sampled allocation volume is distinct from RSS.

- `ReverseProxy.copyBuffer` accounted for **71.13%** of sampled allocation space. Test adding a bounded reusable `httputil.BufferPool`. Compare allocation volume, GC, RSS, throughput and tail latency across payload sizes.
- `Syscall6` accounted for **32.15%** of flat CPU samples. `Transport.dialConn` accounted for **22.09%** of cumulative CPU samples, with dial and socket paths visible in the profile. Evaluate a dedicated transport and sweep upstream idle pool size while tracking dial rate and file descriptors. Profile these changes independently before combining them.
- At higher concurrency both proxied variants lost throughput and gained tail latency. Longer trials with separate CPU placement, larger payloads, TLS and independent load machines are proposed. No optimization was applied or timed.

## Reproduction

From the repository root with Go 1.26.3 and the original baseline commit available in Git history:

```sh
bash benchmark/end-to-end/phase2/build.sh
HTTP_RESULTS=benchmark/.local/http-phase2 NGINX=/path/to/nginx \
  taskset -c 0-3 python3 benchmark/end-to-end/phase2/run.py
```

Adjust the CPU IDs to your machine. Use a fresh output directory.

Requires Nginx 1.26.3 to match the historical baseline.

Requires Python 3 with psutil and free loopback ports. The harnesses use ports in the 18080–18089 range.

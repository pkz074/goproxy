# GoProxy HTTP benchmark


These archived results pin commit `481b44a887d966f9bbe6c9b965c8f1fb3144a9a3`. Use a separate checkout at that commit and copy `benchmark/component/testdata/*.go` into a new `benchmark/` directory there before running the commands below. The historical Go files stay under `testdata/` here so the current Go test suite targets the current implementation.

From the repository root, run:

```sh
go test ./benchmark -run '^$' -bench . -benchmem -benchtime=750ms -count=5 -cpu=1,4
```

The client sends HTTP GETs over loopback to a Go upstream that returns a 1 KiB response. The direct baseline and single-upstream GoProxy case use the same upstream. Each client goroutine fully reads and checks its response before sending another request. Client, proxy and upstream share the benchmark process and its Go scheduler. HTTP keep-alive is enabled.

| Client goroutines | Direct median | GoProxy median | GoProxy throughput |
| ---: | ---: | ---: | ---: |
| 1 | 12.69 µs/op | 33.45 µs/op | 29,893 req/s |
| 4 | 8.28 µs/op | 31.24 µs/op | 32,012 req/s |

Throughput is the reciprocal of the median wall-clock time per operation. In parallel runs, wall-clock time per operation measures aggregate throughput. Individual request latency percentiles, network deployment, TLS and multiple upstreams were outside this run.

The raw measurements in [results.txt](results.txt) were collected on a Linux x86-64 workspace with an AMD EPYC 9V45 and Go 1.26.3. The first line identifies the application commit.

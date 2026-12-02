# Benchmarks

| Suite | Scope | Evidence and reproduction |
| --- | --- | --- |
| Phase 1 | In-process component microbenchmarks | [Component methods and raw results](component/README.md) |
| Phase 2 | Historical process-level baseline | [Phase 2 methods, scripts, trial data and plots](end-to-end/phase2/README.md) |
| Phase 3 | Process-level comparison after optimization | [Phase 3 methods, scripts, trial data and plots](end-to-end/phase3/README.md) |

Component throughput and end-to-end throughput measure different workloads. Use the suite, workload and version when quoting a result. Historical runners require a checkout with the baseline commit in Git history. Generated tools belong under the ignored `.local/` directory. Pass fresh paths for new results to preserve the checked-in evidence.

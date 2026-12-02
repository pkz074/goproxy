package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	_ "net/http/pprof"
	"os"
	"runtime"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/pkz074/goproxy/internal/proxy"
)

type samples struct {
	times     []int64
	errors    map[string]int
	upstreams map[string]int
}

func main() {
	mode := flag.String("mode", "", "upstream, profile, routed or load")
	addr := flag.String("addr", "", "server listen address")
	target := flag.String("target", "", "target URL or comma-separated upstream URLs")
	id := flag.String("id", "", "upstream label")
	clients := flag.Int("clients", 1, "parallel HTTP clients")
	warmup := flag.Duration("warmup", 750*time.Millisecond, "warm-up period")
	duration := flag.Duration("duration", 1500*time.Millisecond, "measurement period")
	size := flag.Int("size", 1024, "response size in bytes")
	flag.Parse()
	switch *mode {
	case "upstream":
		body := strings.Repeat("a", *size)
		check(http.ListenAndServe(*addr, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("X-Bench-Upstream", *id)
			io.WriteString(w, body)
		})))
	case "profile":
		handler, err := proxy.New(*target)
		check(err)
		http.HandleFunc("/bench/memory", func(w http.ResponseWriter, r *http.Request) {
			var m runtime.MemStats
			runtime.ReadMemStats(&m)
			json.NewEncoder(w).Encode(map[string]uint64{"bytes": m.TotalAlloc, "allocations": m.Mallocs})
		})
		go func() { check(http.ListenAndServe("127.0.0.1:18089", nil)) }()
		check(http.ListenAndServe(*addr, handler))
	case "routed":
		var upstreams []proxy.WeightedUpstream
		for _, url := range strings.Split(*target, ",") {
			upstreams = append(upstreams, proxy.WeightedUpstream{Upstream: proxy.Upstream{URL: url}, Weight: 1})
		}
		handler, err := proxy.NewRoutedWithContext(context.Background(), []proxy.Route{{
			PathPrefix: "/", Upstreams: upstreams,
			HealthCheck: proxy.HealthCheckConfig{Enabled: true, Path: "/health", Interval: 100 * time.Millisecond, Timeout: 50 * time.Millisecond, HealthyThreshold: 2, UnhealthyThreshold: 2},
		}})
		check(err)
		check(http.ListenAndServe(*addr, handler))
	case "load":
		runLoad(*target, *clients, *warmup, *duration, *size)
	default:
		check(fmt.Errorf("invalid mode %q", *mode))
	}
}

func runLoad(target string, clients int, warmup, duration time.Duration, size int) {
	transport := &http.Transport{MaxIdleConns: clients, MaxIdleConnsPerHost: clients}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: 2 * time.Second}
	start := time.Now().Add(warmup)
	deadline := start.Add(duration)
	var group sync.WaitGroup
	parts := make([]samples, clients)
	for i := range parts {
		group.Add(1)
		go func(part *samples) {
			defer group.Done()
			part.errors = make(map[string]int)
			part.upstreams = make(map[string]int)
			for {
				sent := time.Now()
				if !sent.Before(deadline) {
					return
				}
				resp, err := client.Get(target)
				var n int64
				if err == nil {
					n, err = io.Copy(io.Discard, resp.Body)
					resp.Body.Close()
				}
				if sent.Before(start) {
					continue
				}
				switch {
				case err != nil:
					part.errors[err.Error()]++
				case resp.StatusCode != http.StatusOK:
					part.errors[resp.Status]++
				case n != int64(size):
					part.errors[fmt.Sprintf("unexpected length %d", n)]++
				default:
					part.times = append(part.times, time.Since(sent).Nanoseconds())
					part.upstreams[resp.Header.Get("X-Bench-Upstream")]++
				}
			}
		}(&parts[i])
	}
	group.Wait()
	elapsed := time.Since(start).Seconds()
	var times []int64
	failures, upstreams := map[string]int{}, map[string]int{}
	for _, part := range parts {
		times = append(times, part.times...)
		for key, n := range part.errors {
			failures[key] += n
		}
		for key, n := range part.upstreams {
			upstreams[key] += n
		}
	}
	count := len(times)
	for _, n := range failures {
		count += n
	}
	sort.Slice(times, func(i, j int) bool { return times[i] < times[j] })
	percentile := func(p int) *float64 {
		if len(times) == 0 {
			return nil
		}
		rank := (p*len(times) + 99) / 100
		value := float64(times[rank-1]) / 1e6
		return &value
	}
	check(json.NewEncoder(os.Stdout).Encode(map[string]any{
		"duration_s": elapsed, "attempts": count, "successes": len(times),
		"errors": failures, "upstreams": upstreams, "p50_ms": percentile(50), "p95_ms": percentile(95), "p99_ms": percentile(99),
	}))
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

package benchmark

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/pkz074/goproxy/internal/proxy"
)

func BenchmarkHTTP(b *testing.B) {
	body := strings.Repeat("a", 1024)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, body)
	}))
	defer upstream.Close()

	handler, err := proxy.New(upstream.URL)
	if err != nil {
		b.Fatal(err)
	}
	gateway := httptest.NewServer(handler)
	defer gateway.Close()

	for _, target := range []struct{ name, url string }{
		{"Direct", upstream.URL},
		{"Proxy", gateway.URL},
	} {
		b.Run(target.name, func(b *testing.B) {
			transport := &http.Transport{MaxIdleConnsPerHost: 16}
			defer transport.CloseIdleConnections()
			client := &http.Client{Transport: transport, Timeout: 5 * time.Second}
			b.ResetTimer()
			b.RunParallel(func(pb *testing.PB) {
				for pb.Next() {
					resp, err := client.Get(target.url)
					if err != nil {
						b.Error(err)
						return
					}
					n, err := io.Copy(io.Discard, resp.Body)
					resp.Body.Close()
					if err != nil || resp.StatusCode != http.StatusOK || n != int64(len(body)) {
						b.Errorf("HTTP %d, read %d bytes: %v", resp.StatusCode, n, err)
						return
					}
				}
			})
		})
	}
}

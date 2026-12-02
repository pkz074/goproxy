package proxy

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestResponseBufferPool(t *testing.T) {
	var pool responseBufferPool
	pool.Put(make([]byte, 1))
	a := pool.Get()
	b := pool.Get()
	if len(a) != responseBufferSize || len(b) != responseBufferSize || &a[0] == &b[0] {
		t.Fatal("expected two distinct full-size response buffers")
	}
	pool.Put(a[:1])
	pool.Put(b)
	if got := len(pool.Get()); got != responseBufferSize {
		t.Fatalf("reissued buffer length: %d", got)
	}
}

func TestProxyReusesUpstreamConnectionAcrossRoutes(t *testing.T) {
	var connections atomic.Int32
	body := strings.Repeat("example", 12000)
	upstream := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, body)
	}))
	upstream.Config.ConnState = func(_ net.Conn, state http.ConnState) {
		if state == http.StateNew {
			connections.Add(1)
		}
	}
	upstream.Start()
	defer upstream.Close()
	for range 5 {
		handler, err := New(upstream.URL)
		if err != nil {
			t.Fatal(err)
		}
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/", nil))
		if response.Code != http.StatusOK || response.Body.String() != body {
			t.Fatal("unexpected response")
		}
	}
	if got := connections.Load(); got != 1 {
		t.Fatalf("expected one upstream connection, got %d", got)
	}
}

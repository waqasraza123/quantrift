package live

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

func TestTransportSharesSocketAndResubscribesAfterDisconnect(t *testing.T) {
	var connections atomic.Int32
	commands := make(chan map[string]any, 8)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
		if err != nil {
			return
		}
		defer conn.Close()
		connections.Add(1)
		for {
			var command map[string]any
			if err := conn.ReadJSON(&command); err != nil {
				return
			}
			commands <- command
			if command["method"] == "SUBSCRIBE" {
				params := command["params"].([]any)
				stream := params[0].(string)
				parts := strings.Split(stream, "@kline_")
				raw, _ := json.Marshal(map[string]any{"e": "kline", "k": map[string]any{
					"s": strings.ToUpper(parts[0]), "i": parts[1], "x": false,
				}})
				_ = conn.WriteMessage(websocket.TextMessage, raw)
			}
		}
	}))
	defer server.Close()
	hub := newBinanceTransport("ws"+strings.TrimPrefix(server.URL, "http"), time.Second, 4, 60)
	defer hub.shutdown()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	btc, err := hub.attach(ctx, "BTCUSDT", "5m")
	if err != nil {
		t.Fatal(err)
	}
	eth, err := hub.attach(ctx, "ETHUSDT", "1h")
	if err != nil {
		t.Fatal(err)
	}
	for _, consumer := range []*streamConsumer{btc, eth} {
		select {
		case <-consumer.messages:
		case <-ctx.Done():
			t.Fatal("stream message not routed")
		}
	}
	if connections.Load() != 1 {
		t.Fatal("streams opened separate sockets")
	}
	hub.mu.Lock()
	conn := hub.conn
	hub.mu.Unlock()
	hub.fail(conn, context.DeadlineExceeded)
	hub.mu.Lock()
	hub.nextDial = time.Time{}
	hub.mu.Unlock()
	for _, consumer := range []*streamConsumer{btc, eth} {
		select {
		case <-consumer.errors:
		case <-ctx.Done():
			t.Fatal("disconnect did not reach consumers")
		}
	}
	restarted, err := hub.attach(ctx, "BTCUSDT", "5m")
	if err != nil {
		t.Fatal(err)
	}
	btc.close()
	select {
	case <-restarted.messages:
	case <-ctx.Done():
		t.Fatal("replacement stream did not resubscribe")
	}
	restarted.close()
	eth.close()
	if connections.Load() != 2 {
		t.Fatal("expected one replacement socket")
	}
}

func TestTransportBoundedSubscriptionsAndCancelledAttachment(t *testing.T) {
	hub := newBinanceTransport("ws://127.0.0.1:1", time.Second, 1, 1)
	hub.consumers["btcusdt@kline_5m"] = map[*streamConsumer]struct{}{}
	if _, err := hub.attach(context.Background(), "ETHUSDT", "5m"); err == nil {
		t.Fatal("stream limit was not enforced")
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := hub.attach(ctx, "BTCUSDT", "5m"); err == nil {
		t.Fatal("cancelled attachment proceeded")
	}
}

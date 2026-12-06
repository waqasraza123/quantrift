package live

import (
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestBinanceFinalizationAndStreamIdentity(t *testing.T) {
	subscription := Subscription{ID: uuid.New(), WorkspaceID: uuid.New(), SourceID: uuid.New(),
		SymbolID: uuid.New(), Symbol: "BTCUSDT", Timeframe: "5m"}
	stamp := time.Date(2026, 5, 10, 12, 0, 0, 0, time.UTC)
	for _, final := range []bool{false, true} {
		payload := map[string]any{"e": "kline", "k": map[string]any{
			"s": "BTCUSDT", "i": "5m", "t": stamp.UnixMilli(), "o": "100.1234567890",
			"h": "102", "l": "99", "c": "101", "v": "10.0000000001", "x": final,
		}}
		raw, _ := json.Marshal(payload)
		event, err := ParseBinanceMessage(raw, subscription)
		if err != nil || event.Candle == nil || event.Candle.IsFinal != final {
			t.Fatalf("incorrect finalization: %#v %v", event, err)
		}
		if event.Candle.Open.String() != "100.123456789" {
			t.Fatal("decimal price changed")
		}
		payload["k"].(map[string]any)["s"] = "ETHUSDT"
		raw, _ = json.Marshal(payload)
		if _, err := ParseBinanceMessage(raw, subscription); err == nil {
			t.Fatal("wrong symbol accepted")
		}
	}
}

func TestReconnectDelayIsBoundedAndExponential(t *testing.T) {
	service := &Service{}
	service.cfg.LiveStreamReconnectDelay = time.Second
	service.cfg.LiveStreamMaxReconnectDelay = 8 * time.Second
	for attempt, expected := range []time.Duration{time.Second, 2*time.Second, 4*time.Second, 8*time.Second, 8*time.Second} {
		if got := service.liveReconnectDelay(attempt); got != expected {
			t.Fatalf("attempt %d: got %s want %s", attempt, got, expected)
		}
	}
	service.cfg.LiveStreamReconnectJitterPercent = 20
	for attempt := 0; attempt < 100; attempt++ {
		delay := service.liveReconnectDelay(attempt)
		if delay < time.Second || delay > 8*time.Second {
			t.Fatal("reconnect jitter exceeded configured bounds")
		}
	}
}

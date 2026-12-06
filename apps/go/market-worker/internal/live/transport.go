package live

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math/rand"
	"strings"
	"sync"
	"time"

	"github.com/gorilla/websocket"
)

type streamConsumer struct {
	messages chan []byte
	errors   chan error
	stream   string
	hub      *binanceTransport
}

type binanceTransport struct {
	mu          sync.Mutex
	url         string
	readTimeout time.Duration
	buffer      int
	limit       int
	conn        *websocket.Conn
	consumers   map[string]map[*streamConsumer]struct{}
	lastControl time.Time
	nextDial time.Time
	connectedAt time.Time
	dialFailures int
	reconnectDelay time.Duration
	maxReconnectDelay time.Duration
	jitterPercent int
}

func newBinanceTransport(url string, readTimeout time.Duration, buffer, limit int) *binanceTransport {
	return &binanceTransport{
		url: url, readTimeout: readTimeout, buffer: buffer, limit: limit,
		consumers: make(map[string]map[*streamConsumer]struct{}),
		reconnectDelay: time.Second, maxReconnectDelay: 60*time.Second,
	}
}

func (h *binanceTransport) attach(ctx context.Context, symbol, timeframe string) (*streamConsumer, error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	stream := strings.ToLower(symbol) + "@kline_" + timeframe
	if h.consumers[stream] == nil && len(h.consumers) >= h.limit {
		return nil, errors.New("Binance stream limit reached")
	}
	if h.conn == nil {
		if time.Now().Before(h.nextDial) {
			return nil, errors.New("Binance connection cooling down")
		}
		dialer := websocket.Dialer{HandshakeTimeout: 10 * time.Second}
		conn, response, err := dialer.DialContext(ctx, h.url, nil)
		if response != nil && response.Body != nil {
			_ = response.Body.Close()
		}
		if err != nil {
			h.deferDialLocked()
			return nil, err
		}
		h.connectedAt = time.Now()
		conn.SetReadLimit(1024 * 1024)
		h.conn = conn
		go h.read(conn)
	}
	if h.consumers[stream] == nil {
		h.paceLocked()
		_ = h.conn.SetWriteDeadline(time.Now().Add(10 * time.Second))
		if err := h.conn.WriteJSON(map[string]any{
			"method": "SUBSCRIBE", "params": []string{stream}, "id": time.Now().UnixNano(),
		}); err != nil {
			h.failLocked(h.conn, err)
			return nil, err
		}
		h.consumers[stream] = make(map[*streamConsumer]struct{})
	}
	consumer := &streamConsumer{
		messages: make(chan []byte, h.buffer), errors: make(chan error, 1), stream: stream, hub: h,
	}
	h.consumers[stream][consumer] = struct{}{}
	return consumer, nil
}

func (c *streamConsumer) close() {
	h := c.hub
	h.mu.Lock()
	defer h.mu.Unlock()
	listeners := h.consumers[c.stream]
	if listeners == nil {
		return
	}
	if _, exists := listeners[c]; !exists {
		return
	}
	delete(listeners, c)
	if len(listeners) == 0 {
		delete(h.consumers, c.stream)
		if h.conn != nil {
			h.paceLocked()
			_ = h.conn.SetWriteDeadline(time.Now().Add(10 * time.Second))
			if err := h.conn.WriteJSON(map[string]any{
				"method": "UNSUBSCRIBE", "params": []string{c.stream}, "id": time.Now().UnixNano(),
			}); err != nil {
				h.failLocked(h.conn, err)
			}
		}
	}
	if len(h.consumers) == 0 && h.conn != nil {
		_ = h.conn.Close()
		h.conn = nil
	}
}

func (h *binanceTransport) read(conn *websocket.Conn) {
	timeout := h.readTimeout
	if timeout <= 0 {
		timeout = 30 * time.Second
	}
	conn.SetPongHandler(func(string) error { return conn.SetReadDeadline(time.Now().Add(timeout)) })
	done := make(chan struct{})
	defer close(done)
	go func() {
		ticker := time.NewTicker(timeout / 3)
		defer ticker.Stop()
		for {
			select {
			case <-done:
				return
			case <-ticker.C:
				if err := conn.WriteControl(websocket.PingMessage, nil, time.Now().Add(5*time.Second)); err != nil {
					h.fail(conn, err)
					return
				}
			}
		}
	}()
	for {
		_ = conn.SetReadDeadline(time.Now().Add(timeout))
		_, raw, err := conn.ReadMessage()
		if err != nil {
			h.fail(conn, err)
			return
		}
		var envelope struct {
			Code *int `json:"code"`
			Data json.RawMessage `json:"data"`
			Kline struct {
				Symbol   string `json:"s"`
				Interval string `json:"i"`
			} `json:"k"`
		}
		if err := json.Unmarshal(raw, &envelope); err != nil {
			h.fail(conn, errors.New("invalid Binance websocket JSON"))
			return
		}
		if len(envelope.Data) > 0 {
			if err := json.Unmarshal(envelope.Data, &envelope); err != nil {
				h.fail(conn, errors.New("invalid Binance combined stream JSON"))
				return
			}
		}
		if envelope.Code != nil {
			h.fail(conn, fmt.Errorf("Binance subscription error %d", *envelope.Code))
			return
		}
		stream := strings.ToLower(envelope.Kline.Symbol) + "@kline_" + envelope.Kline.Interval
		h.mu.Lock()
		if h.conn != conn {
			h.mu.Unlock()
			return
		}
		for consumer := range h.consumers[stream] {
			select {
			case consumer.messages <- raw:
			default:
				h.failLocked(conn, errors.New("Binance consumer buffer exhausted; resynchronize history"))
				h.mu.Unlock()
				return
			}
		}
		h.mu.Unlock()
	}
}

func (h *binanceTransport) fail(conn *websocket.Conn, err error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.failLocked(conn, err)
}

func (h *binanceTransport) failLocked(conn *websocket.Conn, err error) {
	if h.conn != conn {
		return
	}
	_ = conn.Close()
	h.conn = nil
	if time.Since(h.connectedAt) >= h.readTimeout {
		h.dialFailures = 0
	}
	h.deferDialLocked()
	for _, listeners := range h.consumers {
		for consumer := range listeners {
			select {
			case consumer.errors <- err:
			default:
			}
		}
	}
	h.consumers = make(map[string]map[*streamConsumer]struct{})
}

func (h *binanceTransport) paceLocked() {
	wait := time.Until(h.lastControl.Add(300 * time.Millisecond))
	if wait > 0 {
		time.Sleep(wait)
	}
	h.lastControl = time.Now()
}

func (h *binanceTransport) shutdown() {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.conn != nil {
		h.failLocked(h.conn, context.Canceled)
	}
}

func (h *binanceTransport) deferDialLocked() {
	h.dialFailures++
	delay := h.reconnectDelay
	for attempt := 1; attempt < h.dialFailures && delay < h.maxReconnectDelay; attempt++ {
		delay *= 2
	}
	if h.jitterPercent > 0 {
		window := int64(delay) * int64(h.jitterPercent) / 100
		if window > 0 {
			delay += time.Duration(rand.Int63n(window*2+1)-window)
		}
	}
	if delay > h.maxReconnectDelay {
		delay = h.maxReconnectDelay
	}
	h.nextDial = time.Now().Add(delay)
}

package live

import (
	"context"
	"net/url"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/shopspring/decimal"
	"github.com/waqasraza123/quantrift/apps/go/market-worker/internal/candles"

	workerdb "github.com/waqasraza123/quantrift/apps/go/market-worker/internal/db"
)

func TestExpiredSubscriptionLeaseRecoveryAndMonotonicFinal(t *testing.T) {
	databaseURL := os.Getenv("TEST_DATABASE_URL")
	if databaseURL == "" {
		t.Skip("requires migrated disposable local TEST_DATABASE_URL")
	}
	parsed, err := url.Parse(databaseURL)
	if err != nil || (parsed.Hostname() != "localhost" && parsed.Hostname() != "127.0.0.1" && parsed.Hostname() != "postgres") ||
		!strings.Contains(strings.ToLower(parsed.Path), "test") {
		t.Fatal("requires disposable local PostgreSQL test database")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	pool, err := pgxpool.New(ctx, databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	defer pool.Close()
	schema := "monitoring_" + strings.ReplaceAll(uuid.NewString(), "-", "")
	quoted := pgx.Identifier{schema}.Sanitize()
	if _, err := pool.Exec(ctx, "create schema "+quoted); err != nil {
		t.Fatal(err)
	}
	defer pool.Exec(context.Background(), "drop schema "+quoted+" cascade")
	for _, table := range []string{"symbols", "live_feed_subscriptions", "candles", "candle_ingestion_performance_runs", "candle_ingestion_conflicts"} {
		if _, err := pool.Exec(ctx, "create table "+quoted+"."+table+" (like public."+table+" including defaults including constraints including indexes)"); err != nil {
			t.Fatal(err)
		}
	}
	configuration, err := pgxpool.ParseConfig(databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	configuration.ConnConfig.RuntimeParams["search_path"] = schema
	isolated, err := pgxpool.NewWithConfig(ctx, configuration)
	if err != nil {
		t.Fatal(err)
	}
	defer isolated.Close()
	capabilities := workerdb.Capabilities{Tables: map[string]bool{"live_feed_subscriptions": true},
		Columns: map[string]map[string]bool{"live_feed_subscriptions": {}}}
	for _, table := range []string{"live_feed_subscriptions", "candle_ingestion_performance_runs", "candle_ingestion_conflicts"} {
		capabilities.Tables[table] = true
		capabilities.Columns[table] = map[string]bool{}
		for _, column := range workerdb.OptionalColumns[table] {
			capabilities.Columns[table][column] = true
		}
	}
	symbolID, subscriptionID := uuid.New(), uuid.New()
	if _, err := isolated.Exec(ctx, "insert into symbols (id, symbol, display_name, market_type) values ($1, 'BTCUSDT', 'BTCUSDT', 'crypto')", symbolID); err != nil {
		t.Fatal(err)
	}
	if _, err := isolated.Exec(ctx, `insert into live_feed_subscriptions
		(id, workspace_id, source_id, symbol_id, timeframe, provider, status, worker_id, lease_expires_at, last_message_at)
		values ($1, $2, $3, $4, '5m', 'binance', 'stale', 'crashed-worker', now()-interval '1 minute', now()-interval '1 day')`,
		subscriptionID, uuid.New(), uuid.New(), symbolID); err != nil {
		t.Fatal(err)
	}
	repository := NewRepository(isolated, capabilities, time.Minute)
	candidates, err := repository.RuntimeCandidates(ctx, 10)
	if err != nil || len(candidates) != 1 {
		t.Fatalf("stale subscription not recoverable: %v %#v", err, candidates)
	}
	if !repository.AcquireLease(ctx, subscriptionID, "replacement", time.Now().Add(time.Minute)) {
		t.Fatal("replacement did not acquire expired lease")
	}
	if repository.AcquireLease(ctx, subscriptionID, "duplicate", time.Now().Add(time.Minute)) {
		t.Fatal("duplicate consumer acquired active lease")
	}
	stamp := time.Now().UTC().Truncate(time.Hour)
	if err := repository.RecordFinalCandle(ctx, subscriptionID, stamp); err != nil {
		t.Fatal(err)
	}
	if err := repository.RecordFinalCandle(ctx, subscriptionID, stamp.Add(-time.Hour)); err != nil {
		t.Fatal(err)
	}
	loaded, err := repository.LoadSubscription(ctx, subscriptionID)
	if err != nil || loaded.LastFinalCandle == nil || !loaded.LastFinalCandle.Equal(stamp) {
		t.Fatal("out-of-order final regressed subscription timestamp")
	}
	writer := candles.NewBatchWriter(isolated, capabilities)
	run, err := writer.StartRun(ctx, loaded.WorkspaceID, loaded.SourceID, symbolID, "5m", nil)
	if err != nil {
		t.Fatal(err)
	}
	run.SubscriptionID = &subscriptionID
	run.WorkerID = "replacement"
	incoming := candles.Candle{
		WorkspaceID: loaded.WorkspaceID, SourceID: loaded.SourceID, SymbolID: symbolID,
		Timeframe: "5m", Timestamp: stamp.Add(-5*time.Minute), OriginType: "live_feed",
		Open: decimal.NewFromInt(100), High: decimal.NewFromInt(102),
		Low: decimal.NewFromInt(99), Close: decimal.NewFromInt(101),
	}
	counts, _, err := writer.Write(ctx, run, []candles.Candle{incoming})
	if err != nil || counts.Inserted != 1 {
		t.Fatalf("partial insert: %#v %v", counts, err)
	}
	final := incoming
	final.IsFinal = true
	final.Close = decimal.NewFromInt(102)
	counts, _, err = writer.Write(ctx, run, []candles.Candle{final})
	if err != nil || counts.Updated != 1 {
		t.Fatalf("finalization: %#v %v", counts, err)
	}
	counts, _, err = writer.Write(ctx, run, []candles.Candle{incoming, final})
	if err != nil || counts.DuplicateSkipped != 2 {
		t.Fatalf("late partial and duplicate final: %#v %v", counts, err)
	}
	conflicting := final
	conflicting.Close = decimal.NewFromInt(101)
	counts, _, err = writer.Write(ctx, run, []candles.Candle{conflicting})
	if err != nil || counts.Conflicted != 1 {
		t.Fatalf("conflicting final: %#v %v", counts, err)
	}
	var closeText string
	if err := isolated.QueryRow(ctx, "select close::text from candles where timestamp=$1", incoming.Timestamp).Scan(&closeText); err != nil {
		t.Fatal(err)
	}
	stored, err := decimal.NewFromString(closeText)
	if err != nil || !stored.Equal(final.Close) {
		t.Fatal("final candle was overwritten")
	}
	if _, err := isolated.Exec(ctx, "update live_feed_subscriptions set status='paused' where id=$1", subscriptionID); err != nil {
		t.Fatal(err)
	}
	if _, _, err := writer.Write(ctx, run, []candles.Candle{final}); err != candles.ErrLiveLeaseLost {
		t.Fatalf("paused writer was not fenced: %v", err)
	}
	if repository.RefreshLease(ctx, subscriptionID, "replacement", time.Now().Add(time.Minute)) {
		t.Fatal("paused subscription renewed its lease")
	}
}

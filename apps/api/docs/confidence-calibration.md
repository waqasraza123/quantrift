# Confidence Calibration

Confidence calibration summarizes how stored deterministic confidence aligned with observed outcome
labels across historical samples. It produces calibration runs and bins for reliability review.

This module does not train models, adjust strategy profiles, rewrite confidence scores, mutate final
signals, or provide financial advice.

## Tables

- `confidence_calibration_runs`
- `confidence_calibration_bins`

## Settings

```txt
CONFIDENCE_CALIBRATION_VERSION=v1
CONFIDENCE_CALIBRATION_DEFAULT_BINS=0-0.39,0.40-0.64,0.65-0.79,0.80-1.0
CONFIDENCE_CALIBRATION_MINIMUM_SAMPLE_SIZE=20
CONFIDENCE_CALIBRATION_OVERCONFIDENT_THRESHOLD=0.15
CONFIDENCE_CALIBRATION_UNDERCONFIDENT_THRESHOLD=0.15
```

## APIs

```txt
POST /confidence-calibration/run
GET /confidence-calibration/runs
GET /confidence-calibration/runs/{run_id}
GET /confidence-calibration/runs/{run_id}/bins
```

## Safe Terms

Use calibration alignment, reliability table, historical follow-through rate, continuation rate,
overconfidence review, and underconfidence review. Avoid broker-accounting, certainty, direct order
advice, and auto-tuning language.

## Historical statistical uncertainty

Phase 3 snapshot-based experiments use separate binomial Wilson intervals and descriptive return
distributions. A 95% statistical interval is not a deterministic signal confidence score, an AI
confidence value, or a guaranteed future probability. These results do not adjust existing scores,
calibration bins, profiles, or signals. Applicability denominators, sample thresholds, deduplication,
retained overlap, and concentration warnings remain explicit. See
[historical experiment statistics](backtest-experiments.md#phase-3-snapshot-based-historical-experiments).
Existing signal calibration APIs/calculators remain unchanged. Phase 3 checks remain unexecuted.

Phase 4 AI Research uses separately stored historical statistics and review verdicts. It does not
convert deterministic confidence scores or Wilson intervals into future market probabilities and
does not modify this calibration engine. AI review approval concerns evidence support only. The
[Phase 4 runbook](llm-reasoning.md#phase-4-historical-ai-research-assessments) documents missing/suppressed
bounds, overlap/selection limitations and deterministic numeric-reference checks. This integration
has not undergone automated or live acceptance verification.

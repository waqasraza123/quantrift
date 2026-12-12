from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal, Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class AppEnvironment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class WorkerSupervisorComponent(StrEnum):
    LIVE_FEED = "live_feed"
    STALE_MONITOR = "stale_monitor"
    REASONING_ACTIONS = "reasoning_actions"
    NOTIFICATIONS = "notifications"
    MARKET_SCANS = "market_scans"
    JOB_QUEUE = "job_queue"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnvironment = AppEnvironment.DEVELOPMENT
    api_prefix: str = ""
    log_level: LogLevel = LogLevel.INFO
    database_url: SecretStr | None = None
    direct_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    paper_lab_enabled: bool = False
    paper_lab_max_portfolios: int = Field(default=10, ge=1, le=100)
    paper_lab_max_runs_per_portfolio: int = Field(default=50, ge=1, le=500)
    paper_lab_max_days: int = Field(default=365, ge=1, le=1095)
    paper_lab_max_observations: int = Field(default=10000, ge=10, le=50000)
    paper_lab_max_decisions: int = Field(default=1000, ge=1, le=10000)
    paper_lab_max_symbols: int = Field(default=5, ge=1, le=10)
    paper_lab_batch_size: int = Field(default=50, ge=1, le=250)
    paper_lab_worker_concurrency: int = Field(default=1, ge=1, le=4)
    paper_lab_workspace_concurrency: int = Field(default=2, ge=1, le=10)
    paper_lab_job_deadline_seconds: int = Field(default=600, ge=30, le=3600)
    paper_lab_export_page_size: int = Field(default=100, ge=1, le=100)
    research_copilot_enabled: bool = False
    research_copilot_external_enabled: bool = False
    research_copilot_max_message_chars: int = Field(default=4000, ge=200, le=8000)
    research_copilot_max_tool_calls: int = Field(default=5, ge=1, le=10)
    research_copilot_max_model_calls: int = Field(default=3, ge=2, le=5)
    research_copilot_max_context_tokens: int = Field(default=64000, ge=4000, le=200000)
    research_copilot_max_context_bytes: int = Field(default=96000, ge=8000, le=500000)
    research_copilot_max_total_tokens: int = Field(default=200000, ge=8000, le=1000000)
    research_copilot_max_output_tokens: int = Field(default=4096, ge=512, le=16384)
    research_copilot_deadline_seconds: int = Field(default=180, ge=30, le=900)
    research_copilot_call_timeout_seconds: int = Field(default=60, ge=1, le=180)
    research_copilot_queue_timeout_seconds: int = Field(default=300, ge=30, le=1800)
    research_copilot_recent_messages: int = Field(default=8, ge=2, le=30)
    research_copilot_history_entry_chars: int = Field(default=1000, ge=100, le=1000)
    research_copilot_worker_concurrency: int = Field(default=1, ge=1, le=4)
    research_copilot_workspace_active_limit: int = Field(default=2, ge=1, le=20)
    research_copilot_workspace_hourly_limit: int = Field(default=30, ge=1, le=200)
    research_copilot_retention_days: int = Field(default=30, ge=1, le=365)
    research_copilot_external_per_minute: int = Field(default=10, ge=1, le=120)
    ai_research_enabled: bool = False
    ai_research_context_selection_json: str = "{}"
    ai_research_max_context_bytes: int = Field(default=100000, ge=8000, le=500000)
    ai_research_max_calls: int = Field(default=10, ge=4, le=24)
    ai_research_max_output_tokens: int = Field(default=6144, ge=256, le=16384)
    ai_research_max_total_tokens: int = Field(default=500000, ge=1000, le=1000000)
    ai_research_deadline_seconds: int = Field(default=300, ge=30, le=900)
    ai_research_queue_timeout_seconds: int = Field(default=300, ge=30, le=3600)
    ai_research_call_timeout_seconds: int = Field(default=60, ge=1, le=180)
    ai_research_revision_allowance: int = Field(default=1, ge=0, le=2)
    ai_research_specialist_concurrency: int = Field(default=2, ge=1, le=4)
    ai_research_worker_concurrency: int = Field(default=1, ge=1, le=4)
    ai_research_workspace_active_limit: int = Field(default=2, ge=1, le=20)
    ai_research_workspace_hourly_limit: int = Field(default=10, ge=1, le=100)
    historical_research_enabled: bool = False
    historical_research_max_days: int = Field(default=366, ge=1, le=3660)
    historical_research_max_symbols: int = Field(default=5, ge=1, le=30)
    historical_research_batch_size: int = Field(default=5, ge=1, le=50)
    historical_research_max_observations: int = Field(default=5000, ge=10, le=20000)
    historical_research_max_active_experiments: int = Field(default=2, ge=1, le=20)
    historical_research_worker_concurrency: int = Field(default=1, ge=1, le=4)
    historical_research_max_cohorts: int = Field(default=64, ge=1, le=256)
    historical_research_case_candidates: int = Field(default=300, ge=10, le=1000)
    market_research_enabled: bool = False
    market_research_default_configuration_json: dict[str, object] = Field(default_factory=dict)
    binance_monitoring_enabled: bool = False
    futures_scanner_enabled: bool = False
    scheduled_research_enabled: bool = False
    research_notifications_enabled: bool = False
    research_email_delivery_enabled: bool = False
    scheduled_research_max_datasets: int = Field(default=40, ge=1, le=200)
    scheduled_research_worker_concurrency: int = Field(default=1, ge=1, le=4)
    scheduled_research_batch_size: int = Field(default=1, ge=1, le=4)
    scheduled_research_scheduler_batch: int = Field(default=10, ge=1, le=50)
    scheduled_research_history_limit: int = Field(default=500, ge=150, le=1000)
    scheduled_research_max_observations: int = Field(default=500, ge=10, le=2000)
    scheduled_research_digest_items: int = Field(default=10, ge=1, le=20)
    scheduled_research_job_deadline_seconds: int = Field(default=120, ge=30, le=600)
    scheduled_research_delivery_retry_window_seconds: int = Field(default=3600, ge=300, le=10800)
    scheduled_research_retry_limit: int = Field(default=3, ge=1, le=5)
    scheduled_research_delivery_deferrals: int = Field(default=7, ge=1, le=30)
    scheduled_research_retention_days: int = Field(default=90, ge=7, le=365)
    scheduled_research_requests_per_minute: int = Field(default=4, ge=1, le=30)
    native_indicator_studio_enabled: bool = False
    native_indicator_requests_per_minute: int = Field(default=40, ge=1, le=600)
    native_indicator_history_limit: int = Field(default=3000, ge=300, le=4000)
    native_indicator_max_instances: int = Field(default=24, ge=1, le=24)
    native_indicator_max_panes: int = Field(default=8, ge=1, le=8)
    native_indicator_max_drawings: int = Field(default=200, ge=10, le=1000)
    native_indicator_max_profiles: int = Field(default=50, ge=1, le=100)
    native_indicator_overlay_limit: int = Field(default=150, ge=10, le=200)
    native_indicator_workload_limit: int = Field(default=20000000, ge=100000, le=50000000)
    native_indicator_cache_entries: int = Field(default=128, ge=8, le=2048)
    native_indicator_cache_bytes: int = Field(default=32000000, ge=1000000, le=128000000)
    native_indicator_cache_ttl_seconds: int = Field(default=120, ge=10, le=600)
    native_indicator_concurrency: int = Field(default=2, ge=1, le=4)
    native_indicator_deadline_seconds: int = Field(default=15, ge=1, le=30)
    native_indicator_response_bytes: int = Field(default=8000000, ge=100000, le=16000000)
    binance_futures_rest_base_url: str = "https://fapi.binance.com"
    futures_scanner_policy_json: str = "{}"
    futures_scanner_request_timeout_seconds: float = Field(default=8, ge=1, le=15)
    futures_scanner_request_interval_seconds: float = Field(default=0.1, ge=0.1, le=1)
    futures_scanner_deadline_seconds: int = Field(default=40, ge=10, le=40)
    futures_scanner_storage_timeout_seconds: int = Field(default=15, ge=1, le=15)
    futures_scanner_quote_max_age_seconds: int = Field(default=120, ge=60, le=180)
    futures_scanner_result_ttl_seconds: int = Field(default=60, ge=10, le=120)
    binance_monitoring_batch_size: int = Field(default=60, ge=1, le=400)
    binance_monitoring_rest_interval_seconds: float = Field(default=0.25, ge=0.1, le=60)
    binance_monitoring_retry_seconds: int = Field(default=30, ge=5, le=3600)
    binance_monitoring_retry_max_seconds: int = Field(default=3600, ge=30, le=86400)
    billing_enabled: bool = False
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_pro_price_id: str | None = None
    stripe_team_price_id: str | None = None
    stripe_portal_configuration_id: str | None = None
    stripe_portal_pro_configuration_id: str | None = None
    stripe_portal_team_configuration_id: str | None = None
    stripe_live_mode: bool = False
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    trade_suggestions_enabled: bool = False
    trade_suggestions_model: str = Field(default="gpt-6.1-sol", min_length=1, max_length=120)
    trade_suggestions_reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    trade_suggestions_max_candles: int = Field(default=200, ge=20, le=200)
    trade_suggestions_min_candles: int = Field(default=20, ge=20, le=200)
    trade_suggestions_min_quality: Decimal = Field(default=Decimal("0.80"), ge=0, le=1)
    trade_suggestions_min_reward_risk: Decimal = Field(default=Decimal("2"), ge=2)
    trade_suggestions_hourly_limit: int = Field(default=10, ge=1, le=100)
    trade_suggestions_run_timeout_seconds: int = Field(default=180, ge=10, le=600)
    trade_suggestions_queue_timeout_seconds: int = Field(default=300, ge=10, le=3600)
    trade_suggestions_model_timeout_seconds: int = Field(default=60, ge=1, le=180)
    trade_suggestions_max_output_tokens: int = Field(default=8192, ge=1024, le=16384)
    anthropic_api_key: SecretStr | None = None
    llm_explanations_enabled: bool = False
    llm_provider: str = "mock"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=12.0, gt=0)
    llm_max_input_tokens: int = Field(default=1800, ge=1)
    llm_max_output_tokens: int = Field(default=450, ge=1)
    llm_store_inputs: bool = False
    llm_store_outputs: bool = True
    llm_reasoning_enabled: bool = False
    llm_default_provider: str = "mock"
    llm_default_model: str = "mock-scenario-v1"
    llm_provider_timeout_seconds: float = Field(default=12.0, gt=0)
    llm_temperature: float = Field(default=0.2, ge=0, le=2)
    scenario_ensemble_version: str = "v1"
    scenario_ensemble_default_provider: str = "mock"
    scenario_ensemble_max_providers: int = Field(default=3, ge=1, le=10)
    scenario_ensemble_min_agreement_ratio: Decimal = Field(
        default=Decimal("0.6000"),
        ge=0,
        le=1,
    )
    scenario_outcome_evaluation_version: str = "v1"
    scenario_outcome_default_horizon_minutes: int = Field(default=30, gt=0)
    scenario_outcome_support_threshold: Decimal = Field(default=Decimal("0.6000"), ge=0, le=1)
    explanation_comparison_version: str = "v1"
    explanation_comparison_alignment_threshold: Decimal = Field(
        default=Decimal("0.7500"),
        ge=0,
        le=1,
    )
    explanation_comparison_review_threshold: Decimal = Field(
        default=Decimal("0.5000"),
        ge=0,
        le=1,
    )
    backtest_experiment_version: str = "v1"
    backtest_experiment_default_limit: int = Field(default=100, ge=1, le=5000)
    backtest_experiment_max_limit: int = Field(default=1000, ge=1, le=10000)
    backtest_experiment_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    walk_forward_validation_version: str = "v1"
    walk_forward_default_window_days: int = Field(default=30, ge=1, le=3660)
    walk_forward_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    walk_forward_degradation_threshold: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    walk_forward_improvement_threshold: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    cohort_drift_version: str = "v1"
    cohort_drift_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    cohort_drift_mild_threshold: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)
    cohort_drift_moderate_threshold: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    cohort_drift_severe_threshold: Decimal = Field(default=Decimal("0.35"), ge=0, le=1)
    cohort_drift_default_baseline_days: int = Field(default=90, ge=1, le=3660)
    cohort_drift_default_comparison_days: int = Field(default=30, ge=1, le=3660)
    capability_registry_default_version: str = "v1"
    synthetic_fixtures_api_enabled: bool = False
    synthetic_fixtures_default_seed: int = Field(default=12345, ge=0)
    ai_intelligence_enabled: bool = False
    ai_intelligence_max_output_tokens: int = Field(default=700, ge=1)
    market_session_version: str = "v1"
    market_session_default_timezone: str = "UTC"
    chart_ocr_enabled: bool = False
    chart_ocr_provider: str = "google_vision"
    chart_ocr_timeout_seconds: float = Field(default=10.0, gt=0)
    chart_ocr_min_confidence: Decimal = Field(default=Decimal("0.6500"), ge=0, le=1)
    chart_image_min_extraction_confidence: Decimal = Field(default=Decimal("0.7500"), ge=0, le=1)
    chart_unsupported_rejection_enabled: bool = True
    chart_setup_requests_per_minute: int = Field(default=30, ge=1, le=600)
    chart_setup_global_requests_per_minute: int = Field(default=120, ge=1, le=10000)
    chart_setup_max_image_bytes: int = Field(default=3_000_000, ge=1024, le=10_485_760)
    chart_setup_max_pixels: int = Field(default=12_000_000, ge=10000, le=20_000_000)
    chart_setup_max_concurrency: int = Field(default=2, ge=1, le=8)
    audit_timeline_max_events: int = Field(default=200, ge=1, le=500)
    audit_timeline_max_audit_events: int = Field(default=100, ge=1, le=500)
    audit_timeline_max_artifacts: int = Field(default=200, ge=1, le=500)
    audit_timeline_redaction_enabled: bool = True
    intelligence_quality_gate_version: str = "quality_gates_v1"
    intelligence_quality_shadow_version: str = "shadow_profiles_v1"
    intelligence_quality_strong_threshold: Decimal = Field(default=Decimal("0.9000"), ge=0, le=1)
    intelligence_quality_acceptable_threshold: Decimal = Field(
        default=Decimal("0.7500"),
        ge=0,
        le=1,
    )
    intelligence_quality_review_threshold: Decimal = Field(
        default=Decimal("0.5000"),
        ge=0,
        le=1,
    )
    market_regime_version: str = "market_regime_v1"
    market_regime_min_confidence: Decimal = Field(default=Decimal("0.5000"), ge=0, le=1)
    market_regime_strong_data_quality: Decimal = Field(default=Decimal("0.8500"), ge=0, le=1)
    market_regime_acceptable_data_quality: Decimal = Field(
        default=Decimal("0.6500"),
        ge=0,
        le=1,
    )
    historical_case_vector_version: str = "historical_case_vector_v1"
    historical_case_default_limit: int = Field(default=10, ge=1, le=500)
    historical_case_max_limit: int = Field(default=50, ge=1, le=500)
    historical_case_min_score: Decimal = Field(default=Decimal("0.5000"), ge=0, le=1)
    decision_readiness_assessment_version: str = "decision_readiness_v1"
    decision_readiness_ready_threshold: Decimal = Field(default=Decimal("0.8500"), ge=0, le=1)
    decision_readiness_review_threshold: Decimal = Field(default=Decimal("0.6500"), ge=0, le=1)
    advanced_feature_pack_version: str = "v1"
    advanced_feature_min_candle_count: int = Field(default=20, ge=1)
    advanced_feature_swing_lookback: int = Field(default=3, ge=1, le=20)
    advanced_feature_zone_lookback: int = Field(default=80, ge=5)
    advanced_feature_compression_lookback: int = Field(default=20, ge=4)
    advanced_feature_expansion_multiplier: Decimal = Field(default=Decimal("1.5"), gt=0)
    advanced_feature_wick_pressure_threshold: Decimal = Field(
        default=Decimal("0.55"),
        ge=0,
        le=1,
    )
    advanced_feature_movement_efficiency_threshold: Decimal = Field(
        default=Decimal("0.60"),
        ge=0,
        le=1,
    )
    rule_pack_default_key: str = "default_deterministic_rules"
    rule_pack_default_version: str = "v1"
    reproducibility_manifest_version: str = "v1"
    event_study_version: str = "v1"
    event_study_default_pre_event_minutes: int = Field(default=60, ge=0)
    event_study_default_post_event_minutes: int = Field(default=240, ge=1)
    event_study_min_candles: int = Field(default=5, ge=1)
    event_study_strong_reaction_multiplier: Decimal = Field(default=Decimal("2.0"), gt=0)
    event_study_moderate_reaction_multiplier: Decimal = Field(default=Decimal("1.25"), gt=0)
    webhook_outbox_payload_version: str = "v1"
    webhook_outbox_default_status: str = "held"
    webhook_outbox_max_payload_bytes: int = Field(default=32768, ge=1024)
    context_pack_max_evidence_rows: int = Field(default=50, ge=1, le=500)
    context_pack_max_risk_notes: int = Field(default=50, ge=1, le=500)
    context_pack_max_audit_events: int = Field(default=100, ge=1, le=1000)
    context_pack_max_outcomes: int = Field(default=20, ge=1, le=500)
    context_pack_max_scenarios: int = Field(default=10, ge=1, le=100)
    context_pack_max_action_items: int = Field(default=50, ge=1, le=500)
    context_pack_max_news_correlations: int = Field(default=20, ge=1, le=500)
    context_pack_max_text_length: int = Field(default=4000, ge=100, le=20000)
    context_pack_schema_version: str = "v1"
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    cors_allow_credentials: bool = False
    auth_enabled: bool = False
    admin_api_key: SecretStr | None = None
    auth_mode: str = "dev"
    auth_jwt_enabled: bool = False
    auth_api_keys_enabled: bool = True
    auth_password_enabled: bool = True
    auth_password_signup_enabled: bool = True
    auth_mfa_required: bool = False
    auth_mfa_encryption_key: SecretStr | None = None
    auth_mfa_issuer: str = Field(default="QuantRift", min_length=1, max_length=80)
    auth_mfa_challenge_seconds: int = Field(default=600, ge=60, le=600)
    auth_mfa_failed_attempt_limit: int = Field(default=5, ge=1, le=5)
    auth_mfa_lockout_seconds: int = Field(default=900, ge=60, le=86400)
    auth_session_ttl_minutes: int = Field(default=1440, ge=15, le=43200)
    auth_password_failed_attempt_limit: int = Field(default=8, ge=1, le=100)
    auth_password_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    auth_email_verification_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    auth_email_resend_cooldown_seconds: int = Field(default=60, ge=0, le=3600)
    auth_register_rate_limit_per_minute: int = Field(default=5, ge=1, le=100)
    auth_login_rate_limit_per_minute: int = Field(default=10, ge=1, le=100)
    auth_verification_rate_limit_per_minute: int = Field(default=10, ge=1, le=100)
    auth_resend_rate_limit_per_minute: int = Field(default=3, ge=1, le=100)
    auth_email_provider: str = "disabled"
    auth_public_web_base_url: str = "http://localhost:3000"
    auth_email_from_address: str | None = None
    auth_email_from_name: str = "QuantRift"
    resend_api_key: SecretStr | None = None
    resend_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    auth_smtp_host: str | None = None
    auth_smtp_port: int = Field(default=587, ge=1, le=65535)
    auth_smtp_username: str | None = None
    auth_smtp_password: SecretStr | None = None
    auth_smtp_use_tls: bool = True
    auth_smtp_use_ssl: bool = False
    auth_smtp_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    auth_dev_user_email: str | None = None
    auth_dev_workspace_id: str | None = None
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwt_public_key: SecretStr | None = None
    jwt_algorithm: str = "RS256"
    api_key_header_name: str = "x-api-key"
    user_context_header_name: str = "x-user-id"
    workspace_context_header_name: str = "x-workspace-id"
    rate_limit_enabled: bool = False
    rate_limit_requests_per_minute: int = Field(default=60, ge=1)
    max_request_body_bytes: int = Field(default=1_048_576, ge=1)
    max_upload_file_bytes: int = Field(default=10_485_760, ge=1)
    live_feed_provider: str | None = None
    live_feed_api_key: SecretStr | None = None
    live_feed_reconnect_initial_seconds: float = Field(default=1, gt=0)
    live_feed_reconnect_max_seconds: float = Field(default=60, gt=0)
    live_feed_reconnect_multiplier: float = Field(default=2, gt=1)
    live_feed_stale_message_seconds: int = Field(default=180, ge=1)
    live_feed_stale_final_candle_seconds: int = Field(default=300, ge=1)
    live_feed_worker_poll_seconds: float = Field(default=10, gt=0)
    provider_polling_timeout_seconds: int = Field(default=20, ge=1)
    provider_polling_max_candles_per_request: int = Field(default=1000, ge=1, le=5000)
    provider_polling_user_agent: str = "quantrift-api-provider-polling/0.1"
    binance_public_rest_base_url: str = "https://api.binance.com"
    candle_ingestion_batch_size: int = Field(default=5000, ge=1, le=250000)
    candle_ingestion_max_rows_per_request: int = Field(default=250000, ge=1)
    candle_ingestion_enable_copy_path: bool = False
    candle_ingestion_progress_every_rows: int = Field(default=10000, ge=1)
    provider_credentials_version: str = "v1"
    provider_credential_test_timeout_seconds: int = Field(default=10, ge=1, le=120)
    provider_credential_allow_public_tests: bool = True
    provider_credential_allow_auth_tests: bool = False
    provider_health_version: str = "v1"
    provider_health_fresh_seconds_1m: int = Field(default=180, ge=1)
    provider_health_fresh_seconds_5m: int = Field(default=600, ge=1)
    provider_health_fresh_seconds_15m: int = Field(default=1800, ge=1)
    provider_health_fresh_seconds_1h: int = Field(default=7200, ge=1)
    provider_health_max_failures_degraded: int = Field(default=2, ge=1)
    provider_health_max_failures_failing: int = Field(default=5, ge=1)
    candle_gap_recovery_version: str = "v1"
    candle_gap_recovery_max_gaps: int = Field(default=500, ge=1, le=10000)
    candle_gap_recovery_max_range_days: int = Field(default=30, ge=1, le=366)
    news_correlation_pre_event_minutes: int = Field(default=5, ge=0, le=1440)
    news_correlation_post_event_minutes: int = Field(default=30, ge=1, le=1440)
    news_correlation_max_events_per_signal: int = Field(default=10, ge=1, le=100)
    outcome_default_horizons_minutes: list[int] = Field(default_factory=lambda: [5, 15, 30, 60])
    outcome_min_future_candles: int = Field(default=3, ge=1, le=500)
    outcome_evaluation_version: str = "v1"
    profile_diagnostics_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    profile_diagnostics_strong_follow_through_rate: Decimal = Field(
        default=Decimal("0.65"),
        ge=0,
        le=1,
    )
    profile_diagnostics_high_reversal_rate: Decimal = Field(default=Decimal("0.35"), ge=0, le=1)
    profile_diagnostics_high_no_follow_through_rate: Decimal = Field(
        default=Decimal("0.40"),
        ge=0,
        le=1,
    )
    profile_diagnostics_confidence_misalignment_threshold: Decimal = Field(
        default=Decimal("0.45"),
        ge=0,
        le=1,
    )
    pattern_attribution_version: str = "v1"
    pattern_attribution_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    pattern_attribution_high_rejection_rate: Decimal = Field(
        default=Decimal("0.50"),
        ge=0,
        le=1,
    )
    pattern_attribution_high_reversal_rate: Decimal = Field(
        default=Decimal("0.35"),
        ge=0,
        le=1,
    )
    profile_governance_default_review_required: bool = True
    profile_governance_component_weight_tolerance: Decimal = Field(
        default=Decimal("0.0001"),
        ge=0,
        le=1,
    )
    confidence_calibration_version: str = "v1"
    confidence_calibration_default_bins: str = "0-0.39,0.40-0.64,0.65-0.79,0.80-1.0"
    confidence_calibration_minimum_sample_size: int = Field(default=20, ge=1, le=10000)
    confidence_calibration_overconfident_threshold: Decimal = Field(
        default=Decimal("0.15"),
        ge=0,
        le=1,
    )
    confidence_calibration_underconfident_threshold: Decimal = Field(
        default=Decimal("0.15"),
        ge=0,
        le=1,
    )
    timeframe_aggregation_version: str = "v1"
    timeframe_aggregation_min_completeness: Decimal = Field(default=Decimal("1.0"), ge=0, le=1)
    timeframe_aggregation_allowed_targets: list[str] = Field(
        default_factory=lambda: ["5m", "15m", "30m", "1h", "4h"]
    )
    multi_timeframe_context_version: str = "v1"
    cross_asset_context_version: str = "v1"
    cross_asset_min_candles: int = Field(default=20, ge=1, le=10000)
    cross_asset_max_compared_symbols: int = Field(default=20, ge=1, le=1000)
    cross_asset_lead_lag_max_offset: int = Field(default=5, ge=0, le=100)
    cross_asset_alignment_threshold: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)
    cross_asset_divergence_threshold: Decimal = Field(default=Decimal("0.60"), ge=0, le=1)
    market_memory_state_version: str = "v1"
    market_memory_fresh_seconds_1m: int = Field(default=180, ge=1)
    market_memory_fresh_seconds_5m: int = Field(default=600, ge=1)
    market_memory_fresh_seconds_15m: int = Field(default=1800, ge=1)
    market_memory_fresh_seconds_1h: int = Field(default=7200, ge=1)
    market_memory_max_context_warnings: int = Field(default=50, ge=1, le=500)
    setup_context_version: str = "v1"
    setup_context_strong_threshold: Decimal = Field(default=Decimal("0.7500"), ge=0, le=1)
    setup_context_acceptable_threshold: Decimal = Field(default=Decimal("0.6000"), ge=0, le=1)
    setup_context_review_threshold: Decimal = Field(default=Decimal("0.4500"), ge=0, le=1)
    signal_digest_version: str = "v1"
    signal_digest_default_timezone: str = "UTC"
    signal_digest_max_items: int = Field(default=100, ge=1, le=500)
    signal_digest_high_confidence_threshold: Decimal = Field(
        default=Decimal("0.70"),
        ge=0,
        le=1,
    )
    signal_digest_stale_data_priority: str = "high"
    daily_brief_version: str = "v1"
    daily_brief_default_timezone: str = "UTC"
    daily_brief_max_items: int = Field(default=150, ge=1, le=500)
    daily_brief_review_first_limit: int = Field(default=20, ge=1, le=100)
    daily_brief_outcome_update_limit: int = Field(default=20, ge=1, le=100)
    daily_brief_action_item_limit: int = Field(default=30, ge=1, le=100)
    signal_priority_version: str = "v1"
    signal_priority_high_threshold: Decimal = Field(default=Decimal("0.75"), ge=0, le=1)
    signal_priority_medium_threshold: Decimal = Field(default=Decimal("0.55"), ge=0, le=1)
    signal_priority_stale_penalty: Decimal = Field(default=Decimal("0.30"), ge=0, le=1)
    signal_priority_conflict_penalty: Decimal = Field(default=Decimal("0.25"), ge=0, le=1)
    signal_priority_review_required_threshold: Decimal = Field(
        default=Decimal("0.50"),
        ge=0,
        le=1,
    )
    read_model_version: str = "v1"
    read_model_default_limit: int = Field(default=200, ge=1, le=1000)
    read_model_max_limit: int = Field(default=1000, ge=1, le=10000)
    workspace_overview_version: str = "v1"
    workspace_overview_max_review_items: int = Field(default=10, ge=1, le=100)
    workspace_overview_max_action_items: int = Field(default=20, ge=1, le=100)
    workspace_overview_max_warnings: int = Field(default=25, ge=1, le=200)
    daily_workflow_version: str = "v1"
    daily_workflow_max_symbols: int = Field(default=100, ge=1, le=1000)
    daily_workflow_max_scan_items: int = Field(default=500, ge=1, le=5000)
    daily_workflow_enable_provider_polling: bool = False
    daily_workflow_enable_notifications: bool = False
    daily_routine_version: str = "v1"
    daily_routine_max_steps: int = Field(default=20, ge=1, le=100)
    daily_routine_enable_notifications: bool = False
    preference_profile_default_max_stale_seconds: int = Field(default=7200, ge=1)
    journal_review_version: str = "v1"
    artifact_graph_version: str = "v1"
    artifact_graph_max_traversal_depth: int = Field(default=8, ge=1, le=64)
    artifact_graph_max_paths: int = Field(default=500, ge=1, le=5000)
    reasoning_action_worker_enabled: bool = False
    reasoning_action_worker_poll_seconds: float = Field(default=10, gt=0)
    reasoning_action_worker_batch_size: int = Field(default=25, ge=1, le=500)
    reasoning_action_worker_max_concurrency: int = Field(default=4, ge=1, le=50)
    reasoning_action_worker_lock_seconds: int = Field(default=120, ge=1)
    reasoning_action_worker_max_attempts: int = Field(default=3, ge=1, le=100)
    reasoning_action_worker_jitter_seconds: float = Field(default=2, ge=0)
    notification_worker_enabled: bool = False
    notification_worker_poll_seconds: float = Field(default=10, gt=0)
    notification_worker_batch_size: int = Field(default=100, ge=1, le=500)
    notification_worker_lock_seconds: int = Field(default=120, ge=1)
    notification_worker_max_attempts: int = Field(default=3, ge=1, le=100)
    notification_worker_jitter_seconds: float = Field(default=2, ge=0)
    notifications_enabled: bool = False
    notification_delivery_timeout_seconds: int = Field(default=10, ge=1, le=120)
    notification_max_payload_bytes: int = Field(default=16000, ge=1024, le=262144)
    notification_dedupe_window_seconds: int = Field(default=3600, ge=0, le=2_592_000)
    notification_default_quiet_hours_timezone: str = "UTC"
    notification_webhook_user_agent: str = "quantrift-notifications/0.1"
    market_scan_worker_enabled: bool = False
    market_scan_worker_poll_seconds: float = Field(default=30, gt=0)
    market_scan_worker_batch_size: int = Field(default=10, ge=1, le=500)
    equity_research_version: str = "v1"
    equity_data_version: str = "v1"
    equity_data_default_provider: str = "mock_equity_data"
    equity_data_max_universe_import_rows: int = Field(default=5000, ge=1, le=50000)
    equity_data_sync_import_row_threshold: int = Field(default=250, ge=1, le=5000)
    equity_data_max_queued_import_rows: int = Field(default=5000, ge=1, le=50000)
    equity_data_max_metadata_lookups: int = Field(default=1000, ge=1, le=10000)
    equity_data_provider_timeout_seconds: int = Field(default=20, ge=1, le=120)
    equity_data_provider_retry_attempts: int = Field(default=2, ge=1, le=5)
    equity_data_provider_retry_backoff_seconds: float = Field(default=0.75, ge=0, le=30)
    equity_data_provider_max_pages: int = Field(default=3, ge=1, le=20)
    equity_data_allow_external_requests: bool = False
    equity_data_enable_mock_provider: bool = True
    equity_data_env_secret_resolution_enabled: bool = False
    polygon_rest_base_url: str = "https://api.polygon.io"
    alpaca_trading_base_url: str = "https://paper-api.alpaca.markets"
    equity_swing_scan_max_symbols: int = Field(default=500, ge=1, le=5000)
    equity_swing_min_average_volume: int = Field(default=500000, ge=0)
    equity_swing_min_setup_score: Decimal = Field(default=Decimal("0.6000"), ge=0, le=1)
    equity_swing_strong_setup_score: Decimal = Field(default=Decimal("0.7500"), ge=0, le=1)
    equity_swing_lookback_days: int = Field(default=90, ge=1, le=3660)
    equity_swing_default_timeframes: str = "1d,4h,1h"
    runtime_supervisor_version: str = "v1"
    runtime_worker_stale_seconds: int = Field(default=120, ge=1)
    runtime_worker_heartbeat_enabled: bool = True
    runtime_supervisor_run_requests_enabled: bool = True
    observability_enabled: bool = True
    metrics_endpoint_enabled: bool = True
    tracing_enabled: bool = False
    slo_version: str = "v1"
    request_latency_warning_ms: int = Field(default=1000, ge=1)
    worker_stale_warning_seconds: int = Field(default=300, ge=1)
    provider_failure_warning_count: int = Field(default=3, ge=1)
    stale_data_warning_count: int = Field(default=5, ge=1)
    market_scan_default_lookback_minutes: int = Field(default=60, ge=1, le=43200)
    market_scan_default_interval_seconds: int = Field(default=60, ge=1)
    scanner_preset_version: str = "v1"
    worker_supervisor_components: list[WorkerSupervisorComponent] = Field(default_factory=list)
    worker_supervisor_shutdown_timeout_seconds: float = Field(default=20, gt=0)
    profile_simulation_max_signals: int = Field(default=500, ge=1, le=5000)
    profile_simulation_version: str = "v1"
    data_quality_version: str = "v1"
    data_quality_strong_threshold: Decimal = Field(default=Decimal("0.9500"), ge=0, le=1)
    data_quality_acceptable_threshold: Decimal = Field(default=Decimal("0.8500"), ge=0, le=1)
    data_quality_degraded_threshold: Decimal = Field(default=Decimal("0.7000"), ge=0, le=1)
    data_quality_outlier_range_multiplier: Decimal = Field(default=Decimal("5.0000"), gt=0)
    data_quality_stale_live_seconds: int = Field(default=300, ge=1)
    intelligence_dataset_schema_version: str = "v1"
    intelligence_dataset_default_limit: int = Field(default=500, ge=1, le=5000)
    intelligence_dataset_max_limit: int = Field(default=5000, ge=1, le=50000)
    intelligence_dataset_max_text_length: int = Field(default=2000, ge=100, le=20000)
    operator_playbook_version: str = "v1"
    operator_playbook_seed_enabled: bool = True
    engine_execution_default_max_attempts: int = Field(default=3, ge=1, le=100)
    engine_execution_lock_seconds: int = Field(default=120, ge=1)
    engine_execution_default_priority: str = "normal"
    job_queue_backend: str = "database"
    job_queue_default_max_attempts: int = Field(default=3, ge=1, le=100)
    job_queue_lock_seconds: int = Field(default=300, ge=1)
    job_queue_claim_batch_size: int = Field(default=25, ge=1, le=500)
    job_queue_retry_backoff_seconds: int = Field(default=60, ge=1)
    job_queue_redis_url: SecretStr | None = None
    backfill_plan_version: str = "v1"
    product_readiness_version: str = "v1"
    starter_content_enabled: bool = True
    demo_mode_enabled: bool = False
    demo_mode_default_workspace_name: str = "Demo Workspace"
    demo_mode_default_symbols: str = "BTCUSDT,ETHUSDT,EURUSD"
    demo_mode_default_timeframes: str = "1m,5m"
    workspace_setup_version: str = "v1"
    workspace_setup_demo_data_enabled: bool = True
    workspace_setup_default_market: str = "crypto"
    workspace_setup_default_timeframes: str = "1m,5m,15m"
    backfill_plan_default_limit: int = Field(default=1000, ge=1)
    backfill_plan_max_limit: int = Field(default=10000, ge=1)
    service_name: str = "quantrift-api"
    service_title: str = "QuantRift API"
    service_version: str = "0.1.0"
    seed_default_workspace_name: str | None = None
    seed_default_admin_email: str | None = None
    seed_default_admin_name: str | None = None

    @field_validator("market_research_default_configuration_json")
    @classmethod
    def validate_market_research_configuration(cls, value: dict[str, object]) -> dict[str, object]:
        from app.modules.market_research.configuration import ResearchConfiguration

        ResearchConfiguration.model_validate(value)
        return value

    @field_validator("api_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        normalized_value = value.strip()
        if normalized_value in {"", "/"}:
            return ""
        if not normalized_value.startswith("/"):
            msg = "API_PREFIX must be empty or start with /"
            raise ValueError(msg)
        return normalized_value.rstrip("/")

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_cors_allowed_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("auth_mode")
    @classmethod
    def validate_auth_mode(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"dev", "api_key", "jwt", "session", "mixed"}:
            msg = "AUTH_MODE must be dev, api_key, jwt, session, or mixed"
            raise ValueError(msg)
        return normalized_value

    @field_validator("auth_email_provider")
    @classmethod
    def validate_auth_email_provider(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"disabled", "resend", "smtp"}:
            msg = "AUTH_EMAIL_PROVIDER must be disabled, resend, or smtp"
            raise ValueError(msg)
        return normalized_value

    @field_validator("auth_public_web_base_url")
    @classmethod
    def validate_auth_public_web_base_url(cls, value: str) -> str:
        normalized_value = value.strip().rstrip("/")
        url = urlsplit(normalized_value)
        if url.scheme not in {"http", "https"} or not url.netloc:
            msg = "AUTH_PUBLIC_WEB_BASE_URL must be an absolute HTTP(S) URL"
            raise ValueError(msg)
        return normalized_value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        normalized_value = value.strip().upper()
        if normalized_value != "RS256":
            msg = "JWT_ALGORITHM currently supports RS256"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "api_key_header_name",
        "user_context_header_name",
        "workspace_context_header_name",
    )
    @classmethod
    def validate_header_name(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value == "":
            msg = "Header names must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "auth_dev_user_email",
        "auth_dev_workspace_id",
        "jwt_issuer",
        "jwt_audience",
        "auth_email_from_address",
        "auth_smtp_host",
        "auth_smtp_username",
    )
    @classmethod
    def normalize_optional_auth_setting(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized_value = value.strip()
        return normalized_value or None

    @field_validator("live_feed_provider")
    @classmethod
    def normalize_live_feed_provider(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized_value = value.strip().lower()
        return normalized_value or None

    @field_validator("provider_polling_user_agent")
    @classmethod
    def validate_provider_polling_user_agent(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "PROVIDER_POLLING_USER_AGENT must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("candle_gap_recovery_version")
    @classmethod
    def validate_candle_gap_recovery_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "CANDLE_GAP_RECOVERY_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("futures_scanner_policy_json")
    @classmethod
    def validate_futures_scanner_policy(cls, value: str) -> str:
        from app.modules.futures_scanner.schemas import RankingPolicy

        return RankingPolicy.model_validate_json(value).model_dump_json()

    @field_validator("binance_futures_rest_base_url")
    @classmethod
    def validate_futures_rest_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.hostname == "api.binance.com"
        ):
            raise ValueError("BINANCE_FUTURES_REST_BASE_URL must be an HTTPS Futures origin")
        return value.strip().rstrip("/")

    @field_validator("binance_public_rest_base_url")
    @classmethod
    def validate_binance_public_rest_base_url(cls, value: str) -> str:
        normalized_value = value.strip().rstrip("/")
        if not normalized_value.startswith(("http://", "https://")):
            msg = "BINANCE_PUBLIC_REST_BASE_URL must start with http:// or https://"
            raise ValueError(msg)
        return normalized_value

    @field_validator("ai_research_context_selection_json")
    @classmethod
    def validate_ai_research_context_selection(cls, value: str) -> str:
        from app.modules.ai_research.schemas import ContextSelection

        return ContextSelection.model_validate_json(value).model_dump_json()

    @field_validator("trade_suggestions_model")
    @classmethod
    def normalize_trade_suggestions_model(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("TRADE_SUGGESTIONS_MODEL must not be empty")
        return normalized

    @model_validator(mode="after")
    def validate_trade_suggestions_window(self) -> Self:
        if self.trade_suggestions_min_candles > self.trade_suggestions_max_candles:
            raise ValueError("TRADE_SUGGESTIONS_MIN_CANDLES must not exceed MAX_CANDLES")
        return self

    @field_validator("llm_provider")
    @classmethod
    def normalize_llm_provider(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("llm_default_provider")
    @classmethod
    def normalize_llm_default_provider(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("scenario_ensemble_default_provider")
    @classmethod
    def normalize_scenario_ensemble_default_provider(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if not normalized_value:
            msg = "SCENARIO_ENSEMBLE_DEFAULT_PROVIDER must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("engine_execution_default_priority")
    @classmethod
    def validate_engine_execution_default_priority(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"low", "normal", "high"}:
            msg = "ENGINE_EXECUTION_DEFAULT_PRIORITY must be low, normal, or high"
            raise ValueError(msg)
        return normalized_value

    @field_validator("job_queue_backend")
    @classmethod
    def validate_job_queue_backend(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"database", "redis"}:
            msg = "JOB_QUEUE_BACKEND must be database or redis"
            raise ValueError(msg)
        return normalized_value

    @field_validator("artifact_graph_version")
    @classmethod
    def validate_artifact_graph_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "ARTIFACT_GRAPH_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @model_validator(mode="after")
    def validate_backtest_experiment_limits(self) -> Self:
        if self.backtest_experiment_default_limit > self.backtest_experiment_max_limit:
            msg = "BACKTEST_EXPERIMENT_DEFAULT_LIMIT must be <= BACKTEST_EXPERIMENT_MAX_LIMIT"
            raise ValueError(msg)
        return self

    @field_validator("llm_model")
    @classmethod
    def normalize_llm_model(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "LLM_MODEL must not be empty when LLM explanations are enabled"
            raise ValueError(msg)
        return normalized_value

    @field_validator("llm_default_model")
    @classmethod
    def normalize_llm_default_model(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "LLM_DEFAULT_MODEL must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("openai_base_url")
    @classmethod
    def normalize_openai_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized_value = value.strip().rstrip("/")
        return normalized_value or None

    @field_validator("chart_ocr_provider")
    @classmethod
    def normalize_chart_ocr_provider(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"google_vision", "mock"}:
            msg = "CHART_OCR_PROVIDER must be google_vision or mock"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "intelligence_quality_gate_version",
        "intelligence_quality_shadow_version",
        "market_regime_version",
        "historical_case_vector_version",
        "decision_readiness_assessment_version",
        "scenario_ensemble_version",
        "scenario_outcome_evaluation_version",
        "backtest_experiment_version",
        "walk_forward_validation_version",
        "cohort_drift_version",
        "capability_registry_default_version",
        "market_memory_state_version",
        "setup_context_version",
        "signal_digest_version",
        "daily_brief_version",
        "signal_priority_version",
        "read_model_version",
        "workspace_overview_version",
        "daily_workflow_version",
        "daily_routine_version",
        "runtime_supervisor_version",
        "slo_version",
        "journal_review_version",
        "provider_health_version",
        "provider_credentials_version",
        "scanner_preset_version",
        "product_readiness_version",
        "workspace_setup_version",
        "equity_research_version",
        "equity_data_version",
        "equity_data_default_provider",
    )
    @classmethod
    def validate_non_empty_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Quality gate and shadow versions must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("market_session_version")
    @classmethod
    def validate_market_session_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "MARKET_SESSION_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("market_session_default_timezone")
    @classmethod
    def validate_market_session_default_timezone(cls, value: str) -> str:
        normalized_value = value.strip() or "UTC"
        try:
            ZoneInfo(normalized_value)
        except ZoneInfoNotFoundError as error:
            msg = "MARKET_SESSION_DEFAULT_TIMEZONE must be a valid IANA timezone"
            raise ValueError(msg) from error
        return normalized_value

    @field_validator("signal_digest_default_timezone")
    @classmethod
    def validate_signal_digest_default_timezone(cls, value: str) -> str:
        normalized_value = value.strip() or "UTC"
        try:
            ZoneInfo(normalized_value)
        except ZoneInfoNotFoundError as error:
            msg = "SIGNAL_DIGEST_DEFAULT_TIMEZONE must be a valid IANA timezone"
            raise ValueError(msg) from error
        return normalized_value

    @field_validator("daily_brief_default_timezone")
    @classmethod
    def validate_daily_brief_default_timezone(cls, value: str) -> str:
        normalized_value = value.strip() or "UTC"
        try:
            ZoneInfo(normalized_value)
        except ZoneInfoNotFoundError as error:
            msg = "DAILY_BRIEF_DEFAULT_TIMEZONE must be a valid IANA timezone"
            raise ValueError(msg) from error
        return normalized_value

    @field_validator("signal_digest_stale_data_priority")
    @classmethod
    def validate_signal_digest_stale_data_priority(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"low", "normal", "high", "urgent"}:
            msg = "SIGNAL_DIGEST_STALE_DATA_PRIORITY must be low, normal, high, or urgent"
            raise ValueError(msg)
        return normalized_value

    @field_validator("notification_default_quiet_hours_timezone")
    @classmethod
    def validate_notification_default_quiet_hours_timezone(cls, value: str) -> str:
        normalized_value = value.strip() or "UTC"
        try:
            ZoneInfo(normalized_value)
        except ZoneInfoNotFoundError as error:
            msg = "NOTIFICATION_DEFAULT_QUIET_HOURS_TIMEZONE must be a valid IANA timezone"
            raise ValueError(msg) from error
        return normalized_value

    @field_validator("notification_webhook_user_agent")
    @classmethod
    def validate_notification_webhook_user_agent(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "NOTIFICATION_WEBHOOK_USER_AGENT must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("advanced_feature_pack_version")
    @classmethod
    def validate_advanced_feature_pack_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "ADVANCED_FEATURE_PACK_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "rule_pack_default_key",
        "rule_pack_default_version",
        "reproducibility_manifest_version",
        "event_study_version",
        "confidence_calibration_version",
        "webhook_outbox_payload_version",
    )
    @classmethod
    def validate_non_empty_version_setting(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Version and key settings must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("webhook_outbox_default_status")
    @classmethod
    def validate_webhook_outbox_default_status(cls, value: str) -> str:
        normalized_value = value.strip().lower()
        if normalized_value not in {"held", "pending", "cancelled"}:
            msg = "WEBHOOK_OUTBOX_DEFAULT_STATUS must be held, pending, or cancelled"
            raise ValueError(msg)
        return normalized_value

    @field_validator("outcome_default_horizons_minutes", mode="before")
    @classmethod
    def parse_outcome_default_horizons_minutes(cls, value: object) -> object:
        if isinstance(value, str):
            return [int(item.strip()) for item in value.split(",") if item.strip()]
        return value

    @field_validator("timeframe_aggregation_allowed_targets", mode="before")
    @classmethod
    def parse_timeframe_aggregation_allowed_targets(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("worker_supervisor_components", mode="before")
    @classmethod
    def parse_worker_supervisor_components(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip().lower() for item in value.split(",") if item.strip()]
        return value

    @field_validator("outcome_default_horizons_minutes")
    @classmethod
    def validate_outcome_default_horizons_minutes(cls, value: list[int]) -> list[int]:
        normalized = sorted({horizon for horizon in value if horizon > 0})
        if not normalized:
            msg = "OUTCOME_DEFAULT_HORIZONS_MINUTES must contain at least one positive horizon"
            raise ValueError(msg)
        return normalized

    @field_validator("event_study_version")
    @classmethod
    def validate_event_study_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "EVENT_STUDY_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @model_validator(mode="after")
    def validate_event_study_reaction_multipliers(self) -> Self:
        if (
            self.event_study_strong_reaction_multiplier
            < self.event_study_moderate_reaction_multiplier
        ):
            msg = (
                "EVENT_STUDY_STRONG_REACTION_MULTIPLIER must be greater than or equal to "
                "EVENT_STUDY_MODERATE_REACTION_MULTIPLIER"
            )
            raise ValueError(msg)
        return self

    @field_validator("outcome_evaluation_version")
    @classmethod
    def validate_outcome_evaluation_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "OUTCOME_EVALUATION_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "rule_pack_default_key",
        "rule_pack_default_version",
        "reproducibility_manifest_version",
    )
    @classmethod
    def validate_reproducibility_setting(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Rule pack and reproducibility manifest settings must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "timeframe_aggregation_version",
        "multi_timeframe_context_version",
        "cross_asset_context_version",
        "pattern_attribution_version",
    )
    @classmethod
    def validate_timeframe_aggregation_versions(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Version settings must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("timeframe_aggregation_allowed_targets")
    @classmethod
    def validate_timeframe_aggregation_allowed_targets(cls, value: list[str]) -> list[str]:
        normalized = []
        for item in value:
            normalized_item = item.strip()
            if normalized_item and normalized_item not in normalized:
                normalized.append(normalized_item)
        if not normalized:
            msg = "TIMEFRAME_AGGREGATION_ALLOWED_TARGETS must contain at least one timeframe"
            raise ValueError(msg)
        return normalized

    @field_validator("market_regime_version")
    @classmethod
    def validate_market_regime_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "MARKET_REGIME_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("historical_case_vector_version")
    @classmethod
    def validate_historical_case_vector_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "HISTORICAL_CASE_VECTOR_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("data_quality_version")
    @classmethod
    def validate_data_quality_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "DATA_QUALITY_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "profile_simulation_version",
        "data_quality_version",
        "intelligence_dataset_schema_version",
        "market_session_version",
        "operator_playbook_version",
        "market_session_default_timezone",
    )
    @classmethod
    def validate_non_empty_operations_value(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Operations setting must not be empty"
            raise ValueError(msg)
        return normalized_value

    @model_validator(mode="after")
    def validate_data_quality_thresholds(self) -> Self:
        if not (
            self.data_quality_strong_threshold
            >= self.data_quality_acceptable_threshold
            >= self.data_quality_degraded_threshold
        ):
            msg = "DATA_QUALITY thresholds must be ordered strong >= acceptable >= degraded"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_setup_context_thresholds(self) -> Self:
        if not (
            self.setup_context_strong_threshold
            >= self.setup_context_acceptable_threshold
            >= self.setup_context_review_threshold
        ):
            msg = "SETUP_CONTEXT thresholds must be ordered strong >= acceptable >= review"
            raise ValueError(msg)
        return self

    @field_validator("backfill_plan_version")
    @classmethod
    def validate_backfill_plan_version(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "BACKFILL_PLAN_VERSION must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator(
        "demo_mode_default_workspace_name",
        "demo_mode_default_symbols",
        "demo_mode_default_timeframes",
    )
    @classmethod
    def validate_demo_mode_defaults(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            msg = "Demo mode defaults must not be empty"
            raise ValueError(msg)
        return normalized_value

    @field_validator("auth_mfa_issuer")
    @classmethod
    def validate_mfa_issuer(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or any(ord(char) < 32 for char in normalized):
            raise ValueError("AUTH_MFA_ISSUER must be a nonempty display name")
        return normalized

    @model_validator(mode="after")
    def validate_billing_settings(self) -> Self:
        if self.billing_enabled and self.auth_mode not in {"session", "mixed"}:
            raise ValueError("Billing requires first-party session authentication")
        if (
            self.billing_enabled
            and self.auth_public_web_base_url.startswith("http:")
            and self.app_env
            in {
                AppEnvironment.STAGING,
                AppEnvironment.PRODUCTION,
            }
        ):
            raise ValueError("Billing return URLs require HTTPS outside local development")
        return self

    @model_validator(mode="after")
    def validate_mfa_settings(self) -> Self:
        if self.auth_mfa_required and secret_is_empty(self.auth_mfa_encryption_key):
            raise ValueError("AUTH_MFA_ENCRYPTION_KEY is required when AUTH_MFA_REQUIRED=true")
        encryption_key = self.auth_mfa_encryption_key
        if encryption_key is not None and not secret_is_empty(encryption_key):
            from cryptography.fernet import Fernet

            try:
                Fernet(encryption_key.get_secret_value().encode())
            except (ValueError, TypeError):
                raise ValueError("AUTH_MFA_ENCRYPTION_KEY must be a valid Fernet key") from None
        return self

    @model_validator(mode="after")
    def validate_production_settings(self) -> Self:
        effective_auth_mode = (
            "api_key" if self.auth_enabled and self.auth_mode == "dev" else self.auth_mode
        )
        if effective_auth_mode in {"api_key", "mixed"} and not self.auth_api_keys_enabled:
            msg = "AUTH_API_KEYS_ENABLED must be true when AUTH_MODE uses API keys"
            raise ValueError(msg)
        if effective_auth_mode == "jwt" and not self.auth_jwt_enabled:
            msg = "AUTH_JWT_ENABLED must be true when AUTH_MODE=jwt"
            raise ValueError(msg)
        if effective_auth_mode == "session" and not self.auth_password_enabled:
            msg = "AUTH_PASSWORD_ENABLED must be true when AUTH_MODE=session"
            raise ValueError(msg)
        if effective_auth_mode == "mixed" and not (
            self.auth_password_enabled or self.auth_jwt_enabled or self.auth_api_keys_enabled
        ):
            msg = "AUTH_MODE=mixed requires sessions, JWT, or API keys to be enabled"
            raise ValueError(msg)
        if (
            effective_auth_mode in {"api_key", "mixed"}
            and self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}
            and secret_is_empty(self.admin_api_key)
        ):
            msg = (
                "ADMIN_API_KEY or persisted API keys are required for API-key auth in staging "
                "and production"
            )
            raise ValueError(msg)
        if effective_auth_mode in {"jwt", "mixed"} and self.auth_jwt_enabled:
            if secret_is_empty(self.jwt_public_key):
                msg = "JWT_PUBLIC_KEY is required when JWT auth is enabled"
                raise ValueError(msg)
            if not self.jwt_issuer:
                msg = "JWT_ISSUER is required when JWT auth is enabled"
                raise ValueError(msg)
            if not self.jwt_audience:
                msg = "JWT_AUDIENCE is required when JWT auth is enabled"
                raise ValueError(msg)
        if self.auth_smtp_use_tls and self.auth_smtp_use_ssl:
            msg = "AUTH_SMTP_USE_TLS and AUTH_SMTP_USE_SSL cannot both be true"
            raise ValueError(msg)
        if self.auth_email_provider == "smtp":
            if not self.auth_smtp_host or not self.auth_email_from_address:
                msg = (
                    "AUTH_SMTP_HOST and AUTH_EMAIL_FROM_ADDRESS are required when "
                    "AUTH_EMAIL_PROVIDER=smtp"
                )
                raise ValueError(msg)
            if bool(self.auth_smtp_username) != (not secret_is_empty(self.auth_smtp_password)):
                msg = "AUTH_SMTP_USERNAME and AUTH_SMTP_PASSWORD must be configured together"
                raise ValueError(msg)
        if self.auth_email_provider == "resend":
            if secret_is_empty(self.resend_api_key) or not self.auth_email_from_address:
                msg = (
                    "RESEND_API_KEY and AUTH_EMAIL_FROM_ADDRESS are required when "
                    "AUTH_EMAIL_PROVIDER=resend"
                )
                raise ValueError(msg)
        if (
            self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}
            and effective_auth_mode in {"session", "mixed"}
            and self.auth_password_enabled
            and self.auth_password_signup_enabled
            and self.auth_email_provider == "disabled"
        ):
            msg = "AUTH_EMAIL_PROVIDER must be configured when password sign-up is enabled"
            raise ValueError(msg)
        if self.app_env == AppEnvironment.PRODUCTION and "*" in self.cors_allowed_origins:
            msg = "CORS_ALLOWED_ORIGINS must not include * in production"
            raise ValueError(msg)
        if (
            self.app_env == AppEnvironment.PRODUCTION
            and self.cors_allow_credentials
            and not self.cors_allowed_origins
        ):
            msg = "CORS_ALLOWED_ORIGINS is required in production when credentials are enabled"
            raise ValueError(msg)
        if (
            self.rate_limit_enabled
            and self.app_env in {AppEnvironment.STAGING, AppEnvironment.PRODUCTION}
            and secret_is_empty(self.redis_url)
        ):
            msg = "REDIS_URL is required for rate limiting in staging and production"
            raise ValueError(msg)
        if provider_requires_api_key(self.live_feed_provider) and secret_is_empty(
            self.live_feed_api_key
        ):
            msg = "LIVE_FEED_API_KEY is required for the selected live feed provider"
            raise ValueError(msg)
        if not (
            self.intelligence_quality_strong_threshold
            >= self.intelligence_quality_acceptable_threshold
            >= self.intelligence_quality_review_threshold
        ):
            msg = (
                "INTELLIGENCE_QUALITY_STRONG_THRESHOLD must be >= "
                "INTELLIGENCE_QUALITY_ACCEPTABLE_THRESHOLD >= "
                "INTELLIGENCE_QUALITY_REVIEW_THRESHOLD"
            )
            raise ValueError(msg)
        if self.market_regime_strong_data_quality < self.market_regime_acceptable_data_quality:
            msg = (
                "MARKET_REGIME_STRONG_DATA_QUALITY must be >= MARKET_REGIME_ACCEPTABLE_DATA_QUALITY"
            )
            raise ValueError(msg)
        if self.historical_case_default_limit > self.historical_case_max_limit:
            msg = "HISTORICAL_CASE_DEFAULT_LIMIT must be <= HISTORICAL_CASE_MAX_LIMIT"
            raise ValueError(msg)
        if self.decision_readiness_ready_threshold < self.decision_readiness_review_threshold:
            msg = (
                "DECISION_READINESS_READY_THRESHOLD must be >= DECISION_READINESS_REVIEW_THRESHOLD"
            )
            raise ValueError(msg)
        if self.app_env == AppEnvironment.PRODUCTION and not self.audit_timeline_redaction_enabled:
            msg = "AUDIT_TIMELINE_REDACTION_ENABLED must stay true in production"
            raise ValueError(msg)
        if not self.chart_unsupported_rejection_enabled:
            msg = "CHART_UNSUPPORTED_REJECTION_ENABLED must stay true"
            raise ValueError(msg)
        return self


def secret_is_empty(value: SecretStr | None) -> bool:
    if value is None:
        return True
    return value.get_secret_value().strip() == ""


def provider_requires_api_key(provider: str | None) -> bool:
    if provider is None:
        return False
    return provider in {"alpaca", "polygon", "twelve_data"}


def build_async_database_url(database_url: SecretStr) -> str:
    raw_database_url = database_url.get_secret_value()
    if raw_database_url.startswith("postgresql+asyncpg://"):
        return normalize_asyncpg_query(raw_database_url)
    if raw_database_url.startswith("postgresql://"):
        return normalize_asyncpg_query(
            raw_database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        )
    if raw_database_url.startswith("postgres://"):
        return normalize_asyncpg_query(
            raw_database_url.replace("postgres://", "postgresql+asyncpg://", 1)
        )
    return raw_database_url


def normalize_asyncpg_query(database_url: str) -> str:
    url = urlsplit(database_url)
    query_pairs = parse_qsl(url.query, keep_blank_values=True)
    normalized_pairs: list[tuple[str, str]] = []
    ssl_required = False
    for key, value in query_pairs:
        if key == "sslmode":
            ssl_required = value in {"require", "prefer", "verify-ca", "verify-full"}
            continue
        if key == "channel_binding":
            continue
        normalized_pairs.append((key, value))
    if ssl_required and not any(key == "ssl" for key, _ in normalized_pairs):
        normalized_pairs.append(("ssl", "require"))
    return urlunsplit(
        (
            url.scheme,
            url.netloc,
            url.path,
            urlencode(normalized_pairs),
            url.fragment,
        )
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

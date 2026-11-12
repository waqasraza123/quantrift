export type PriceCalibration = {
  upper: { position: string; price: string };
  lower: { position: string; price: string };
};

export type PaperSetup = {
  decision: "BUY" | "SELL" | "WAIT";
  summary: string;
  entryLower: string | null;
  entryUpper: string | null;
  stopLoss: string | null;
  targets: string[];
  rewardRisk: string | null;
  entryCondition: string | null;
  invalidation: string | null;
  evidence: string[];
};

export type PreviewCandle = {
  open: string;
  high: string;
  low: string;
  close: string;
};

export type ChartSetupPreview = {
  status: "needs_calibration" | "review_required" | "completed" | "unsupported";
  setup: PaperSetup;
  imagePreview: string;
  imageWidth: number;
  imageHeight: number;
  imageDigest: string;
  detectedCandleCount: number;
  candles: PreviewCandle[];
  extractionConfidence: string;
  calibration: PriceCalibration | null;
  calibrationSource: "manual" | "ocr" | null;
  warnings: string[];
  limitations: string[];
  engineVersion: string;
};

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isDecimal(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.trim() !== "" &&
    Number.isFinite(Number(value))
  );
}

function isTextList(value: unknown): value is string[] {
  return (
    Array.isArray(value) && value.every((item) => typeof item === "string")
  );
}

function isAnchor(value: unknown): boolean {
  return (
    isRecord(value) &&
    isDecimal(value.price) &&
    Number(value.price) > 0 &&
    isDecimal(value.position) &&
    Number(value.position) >= 0 &&
    Number(value.position) <= 1
  );
}

export function isChartSetupPreview(
  value: unknown,
): value is ChartSetupPreview {
  if (!isRecord(value) || !isRecord(value.setup)) return false;
  const setup = value.setup;
  return (
    [
      "needs_calibration",
      "review_required",
      "completed",
      "unsupported",
    ].includes(String(value.status)) &&
    ["BUY", "SELL", "WAIT"].includes(String(setup.decision)) &&
    typeof setup.summary === "string" &&
    [
      setup.entryLower,
      setup.entryUpper,
      setup.stopLoss,
      setup.rewardRisk,
    ].every((item) => item === null || isDecimal(item)) &&
    [setup.entryCondition, setup.invalidation].every(
      (item) => item === null || typeof item === "string",
    ) &&
    Array.isArray(setup.targets) &&
    setup.targets.every(isDecimal) &&
    isTextList(setup.evidence) &&
    typeof value.imagePreview === "string" &&
    value.imagePreview.startsWith("data:image/png;base64,") &&
    typeof value.imageWidth === "number" &&
    value.imageWidth > 0 &&
    typeof value.imageHeight === "number" &&
    value.imageHeight > 0 &&
    typeof value.imageDigest === "string" &&
    /^[a-f0-9]{64}$/.test(value.imageDigest) &&
    typeof value.detectedCandleCount === "number" &&
    Number.isInteger(value.detectedCandleCount) &&
    value.detectedCandleCount >= 0 &&
    value.detectedCandleCount <= 240 &&
    Array.isArray(value.candles) &&
    value.candles.length <= 240 &&
    value.candles.every(
      (candle) =>
        isRecord(candle) &&
        [candle.open, candle.high, candle.low, candle.close].every(isDecimal),
    ) &&
    isDecimal(value.extractionConfidence) &&
    Number(value.extractionConfidence) >= 0 &&
    Number(value.extractionConfidence) <= 1 &&
    (value.calibration === null ||
      (isRecord(value.calibration) &&
        isAnchor(value.calibration.upper) &&
        isAnchor(value.calibration.lower))) &&
    (value.calibrationSource === null ||
      ["manual", "ocr"].includes(String(value.calibrationSource))) &&
    isTextList(value.warnings) &&
    isTextList(value.limitations) &&
    typeof value.engineVersion === "string"
  );
}

export function formatChartPrice(value: string): string {
  const price = Number(value);
  return new Intl.NumberFormat("en-US", {
    maximumSignificantDigits: 10,
    useGrouping: true,
  }).format(price);
}

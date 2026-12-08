export type Portfolio = {
  id: string;
  name: string;
  startingBalance: string;
  currency: string;
  archived: boolean;
  simulated: boolean;
};
export type Position = { quantity: string; basis: string; realized: string };
export type Account = {
  cash: string;
  positions: Record<string, Position>;
  costs: string;
  fees: string;
  adjustments: string;
  realized: string;
  transactions: number;
  positive: number;
  negative: number;
  neutral: number;
};
export type Configuration = {
  startAt: string;
  endAt: string;
  timeframe: string;
  startingBalance: string;
  currency: string;
  engineVersion: string;
  costs: { feePercent: string; fixedCost: string; adjustmentBps: string };
  series: { symbolId: string; sourceId: string }[];
  fillConvention: string;
  costBasis: string;
};
export type Valuation = {
  at: string;
  complete: boolean;
  cash: string;
  holdingsValue: string | null;
  equity: string | null;
  unrealized: string | null;
  holdings: Record<string, Record<string, string | null>>;
  warnings: string[];
};
export type CurvePoint = {
  at: string;
  equity: string | null;
  drawdownPercent: string | null;
  complete: boolean;
};
export type Performance = {
  startingEquity: string;
  endingEquity: string | null;
  netReturnPercent: string | null;
  grossReturnPercent: string | null;
  realized: string;
  unrealized: string | null;
  totalCosts: string;
  feesAndFixedCosts: string;
  priceAdjustmentCosts: string;
  transactionCount: number;
  positiveDisposals: number;
  negativeDisposals: number;
  neutralDisposals: number;
  maximumDrawdownPercent: string | null;
  incompleteValuations: number;
  curve: CurvePoint[];
  warnings: string[];
  grossDefinition: string;
  outcomeCountDefinition: string;
};
export type Run = {
  id: string;
  portfolioId: string;
  previousRunId: string | null;
  status: string;
  replayAt: string;
  targetAt: string | null;
  preparedCount: number;
  observationCount: number;
  datasetIdentity: string;
  configuration: Configuration;
  series: { symbolId: string; sourceId: string; symbol: string }[];
  account: Account;
  valuation: Valuation | null;
  performance: Performance | null;
  errorCode: string | null;
  errorMessage: string | null;
  warnings: string[];
  simulated: boolean;
};
export type Decision = {
  id: string;
  runId: string;
  symbolId: string;
  ordinal: number;
  decisionAt: string;
  eligibleAt: string;
  side: string;
  quantity: string;
  reasoning: string;
  status: string;
  snapshotId: string | null;
  assessmentId: string | null;
  experimentId: string | null;
  journalEntryId: string;
  errorCode: string | null;
  evidence: Record<string, unknown>;
};
export type Transaction = {
  id: string;
  decisionId: string;
  accountingAt: string;
  quantity: string;
  simulatedPrice: string;
  grossValue: string;
  fee: string;
  fixedCost: string;
  priceAdjustment: string;
  totalCost: string;
  cashDelta: string;
  realized: string | null;
  details: Record<string, unknown>;
};
export type Ledger = {
  id: string;
  ordinal: number;
  accountingAt: string;
  kind: string;
  cashDelta: string;
  quantityDelta: string;
  balance: string;
};
export type Review = {
  id: string;
  decisionId: string;
  availableAt: string;
  result: Record<string, unknown>;
  journalReviewId: string;
};
export type HistoricalContext = {
  clock: string;
  sourceId: string;
  snapshotIds: string[];
  candles: {
    id: string;
    timestamp: string;
    availableAt: string;
    open: string;
    high: string;
    low: string;
    close: string;
    isFinal: boolean;
  }[];
};
export const paperBase = "/paper-lab";
export const activeRun = (run: Run | null) =>
  !!run && ["preparing", "running"].includes(run.status);
export function validRun(value: Run): boolean {
  return (
    !!value &&
    typeof value.id === "string" &&
    value.simulated === true &&
    Number.isFinite(Date.parse(value.replayAt)) &&
    !!value.configuration &&
    Array.isArray(value.configuration.series) &&
    !!value.account &&
    typeof value.account.cash === "string" &&
    Array.isArray(value.warnings)
  );
}

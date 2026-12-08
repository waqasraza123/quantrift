import type { ResearchNumber } from "./types";

export const researchLabel = (value: string) => value.replaceAll("_", " ");

export function researchNumber(value: ResearchNumber | undefined): string {
  if (value === null || value === undefined) return "Unavailable";
  return Number.isFinite(Number(value))
    ? Number(value).toLocaleString(undefined, { maximumFractionDigits: 6 })
    : String(value);
}

export function researchTimestamp(value: string | null): string {
  return value
    ? new Date(value)
        .toISOString()
        .replace("T", " ")
        .replace(/(?:\.000)?Z$/, " UTC")
    : "Unavailable";
}

export function researchObservationInput(timestamp: string): string {
  const value = Date.parse(timestamp);
  return Number.isFinite(value)
    ? new Date(value).toISOString().slice(0, -1)
    : "";
}

export function researchUtcTimestamp(input: string): string {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?$/.test(input)) {
    throw new Error("Enter a valid observation timestamp in UTC.");
  }
  const value = new Date(`${input}Z`);
  if (!Number.isFinite(value.getTime())) {
    throw new Error("Enter a valid observation timestamp in UTC.");
  }
  const timestamp = value.toISOString();
  if (timestamp.slice(0, 16) !== input.slice(0, 16)) {
    throw new Error("Enter a valid observation timestamp in UTC.");
  }
  return timestamp;
}

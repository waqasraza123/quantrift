"use client";

import type { ResearchEvidence } from "@/lib/market-research/types";
import {
  researchLabel as label,
  researchTimestamp as utc,
} from "@/lib/market-research/presentation";

export function ResearchEvidenceList({
  title,
  items,
}: {
  title: string;
  items: ResearchEvidence[];
}) {
  return (
    <details>
      <summary>
        {title} ({items.length})
      </summary>
      {items.map((item) => (
        <article key={item.id}>
          <strong>
            {label(item.name)} · {item.kind}
          </strong>
          <p>{item.message}</p>
          <small>Available {utc(item.available_at)}</small>
          <details>
            <summary>
              Exact values and source candles ({item.references.length})
            </summary>
            <pre>
              {JSON.stringify(
                { values: item.values, candles: item.references },
                null,
                2,
              )}
            </pre>
          </details>
        </article>
      ))}
      {!items.length && <p>No records in this category.</p>}
    </details>
  );
}

import type {
  NativeCalculation,
  NativeZone,
  StudioConfiguration,
} from "./types";

export function visibleHistoricalZones(
  response: NativeCalculation,
  configuration: StudioConfiguration,
): NativeZone[] {
  const selected: NativeZone[] = [];
  for (const instance of configuration.indicators) {
    if (!instance.visible) continue;
    const group = response.overlay_instances.find(
      (item) => item.instance_id === instance.id,
    );
    for (const zone of group?.zones || []) {
      if (selected.length >= 4) return selected;
      if (
        selected.every(
          (previous) =>
            Number(zone.upper) < Number(previous.lower) ||
            Number(zone.lower) > Number(previous.upper),
        )
      )
        selected.push(zone);
    }
  }
  return selected;
}

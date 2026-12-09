import type { IChartApi, IPaneApi, Time } from "lightweight-charts";
import type { StudioPane } from "./types";

export class NativePaneManager {
  private panes = new Map<string, IPaneApi<Time>>();
  private sizes = new Map<string, number>();
  constructor(private chart: IChartApi) {
    const price = chart.panes()[0];
    price.setPreserveEmptyPane(true);
    this.panes.set("price", price);
  }
  sync(configurations: StudioPane[]) {
    for (const configuration of configurations) {
      if (!this.panes.has(configuration.id))
        this.panes.set(configuration.id, this.chart.addPane(true));
    }
    for (const [id, pane] of [...this.panes]) {
      if (!configurations.some((configuration) => configuration.id === id)) {
        this.chart.removePane(pane.paneIndex());
        this.panes.delete(id);
        this.sizes.delete(id);
      }
    }
    configurations.forEach((configuration, index) => {
      const pane = this.panes.get(configuration.id)!;
      if (pane.paneIndex() !== index) pane.moveTo(index);
      const desired = configuration.collapsed ? 30 : configuration.height;
      if (this.sizes.get(configuration.id) !== desired) pane.setHeight(desired);
      this.sizes.set(configuration.id, desired);
    });
  }
  index(id: string) {
    return this.panes.get(id)?.paneIndex() ?? 0;
  }
  heights() {
    return new Map([...this.panes].map(([id, pane]) => [id, pane.getHeight()]));
  }
  clear() {
    this.panes.clear();
    this.sizes.clear();
  }
}

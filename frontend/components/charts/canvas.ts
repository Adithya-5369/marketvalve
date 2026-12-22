import { ColorType, createChart, CrosshairMode, type ChartOptions, type DeepPartial, type IChartApi, type Time } from "lightweight-charts"

/** Series colours checked for contrast and colour-blind separation on both themes. */
export const SERIES = {
  light: { price: "#115fc5", sma20: "#115fc5", sma50: "#b45309", band: "#7b8794" },
  dark: { price: "#3f8ee8", sma20: "#3f8ee8", sma50: "#c98500", band: "#7b8794" },
}
export type ThemeName = keyof typeof SERIES

/** Reads a colour token as rgb(), which the canvas library can parse. */
export function tokenColor(element: HTMLElement, name: string, alpha = 1): string {
  const probe = document.createElement("span")
  probe.style.color = `hsl(var(--${name}) / ${alpha})`
  element.appendChild(probe)
  const color = getComputedStyle(probe).color
  probe.remove()
  return color
}

export function buildChart(element: HTMLElement, options: DeepPartial<ChartOptions> = {}): IChartApi {
  const grid = { color: tokenColor(element, "border", 0.6) }
  return createChart(element, {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: "transparent" },
      textColor: tokenColor(element, "muted-foreground"),
      fontFamily: getComputedStyle(element).fontFamily,
      fontSize: 11,
      panes: { separatorColor: tokenColor(element, "border"), enableResize: false },
    },
    grid: { vertLines: { visible: false }, horzLines: grid },
    rightPriceScale: { borderVisible: false, entireTextOnly: true },
    timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true },
    crosshair: { mode: CrosshairMode.Magnet },
    localization: { locale: "en-IN", priceFormatter: (p: number) => p.toLocaleString("en-IN", { maximumFractionDigits: 2 }) },
    // Let the page scroll when the pointer is over a chart.
    handleScroll: { mouseWheel: false, vertTouchDrag: false },
    handleScale: { mouseWheel: false },
    ...options,
  })
}

const IST_OFFSET_SECONDS = 5.5 * 3600

/** Chart time for bar `i`. The library has no time zones, so intraday bars are shifted to read as IST. */
export function barTimes(data: { intraday: boolean; dates: string[]; times?: number[] }): Time[] {
  return data.intraday && data.times
    ? data.times.map(t => (t + IST_OFFSET_SECONDS) as Time)
    : data.dates.map(d => d.slice(0, 10) as Time)
}

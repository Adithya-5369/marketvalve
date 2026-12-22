"use client"

import { useEffect, useRef, useState } from "react"
import { useTheme } from "next-themes"
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesType,
} from "lightweight-charts"
import type { ChartData } from "@/lib/market"
import { formatCompact, formatDay, formatNumber } from "@/lib/format"
import { barTimes, buildChart, SERIES, tokenColor, type ThemeName } from "./canvas"

export type Overlay = "sma20" | "sma50" | "bands" | "volume" | "rsi"
type Props = { data: ChartData; style: "candles" | "line"; overlays: Overlay[]; label: string }
type Handles = Partial<Record<"price" | "volume" | "sma20" | "sma50" | "bb_upper" | "bb_lower" | "rsi", ISeriesApi<SeriesType>>>

const THIN = { lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false } as const

/** Price chart with optional indicators. RSI gets its own pane, so no pane ever has two scales. */
export default function PriceChart({ data, style, overlays, label }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const series = useRef<Handles>({})
  const fitted = useRef("")
  const [hover, setHover] = useState<number | null>(null)
  const theme: ThemeName = useTheme().resolvedTheme === "dark" ? "dark" : "light"
  const colors = SERIES[theme]

  const shown = data.intraday ? overlays.filter(o => o === "volume") : overlays
  const layout = [theme, style, data.intraday, ...shown].join()

  // Build the chart again only when its structure changes.
  useEffect(() => {
    const el = box.current!
    const on = (o: Overlay) => shown.includes(o)
    const up = tokenColor(el, "up")
    const down = tokenColor(el, "down")
    const api = buildChart(el, {
      timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true, timeVisible: data.intraday, secondsVisible: false },
    })
    const handles: Handles = {}
    if (on("volume")) {
      handles.volume = api.addSeries(HistogramSeries, {
        priceScaleId: "volume",
        priceFormat: { type: "volume" },
        priceLineVisible: false,
        lastValueVisible: false,
      })
      api.priceScale("volume").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
    }
    if (on("bands")) {
      handles.bb_upper = api.addSeries(LineSeries, { ...THIN, color: colors.band, lineStyle: LineStyle.Dashed })
      handles.bb_lower = api.addSeries(LineSeries, { ...THIN, color: colors.band, lineStyle: LineStyle.Dashed })
    }
    handles.price =
      style === "candles"
        ? api.addSeries(CandlestickSeries, { upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false })
        : api.addSeries(LineSeries, { color: colors.price, lineWidth: 2 })
    api.priceScale("right").applyOptions({ scaleMargins: { top: 0.06, bottom: on("volume") ? 0.22 : 0.06 } })
    if (on("sma20")) handles.sma20 = api.addSeries(LineSeries, { ...THIN, color: colors.sma20, lineWidth: 2 })
    if (on("sma50")) handles.sma50 = api.addSeries(LineSeries, { ...THIN, color: colors.sma50, lineWidth: 2 })
    if (on("rsi")) {
      handles.rsi = api.addSeries(LineSeries, { ...THIN, color: colors.price, lineWidth: 2 }, 1)
      for (const price of [30, 70]) {
        handles.rsi.createPriceLine({ price, color: tokenColor(el, "muted-foreground"), lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: true, title: "" })
      }
      const [main, lower] = api.panes()
      main.setStretchFactor(3)
      lower.setStretchFactor(1)
    }
    api.subscribeCrosshairMove(e => setHover(e.time === undefined || e.logical === undefined ? null : Math.round(e.logical)))
    chart.current = api
    series.current = handles
    fitted.current = ""
    return () => api.remove()
    // `layout` stands for every option read above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layout])

  useEffect(() => {
    const el = box.current!
    const times = barTimes(data)
    const { open, high, low, close } = data.ohlc
    const line = (values?: (number | null)[]) =>
      times.map((time, i) => (values?.[i] == null ? { time } : { time, value: values[i]! }))
    const s = series.current

    s.price?.setData(
      style === "candles"
        ? times.map((time, i) =>
            open[i] == null || high[i] == null || low[i] == null || close[i] == null
              ? { time }
              : { time, open: open[i]!, high: high[i]!, low: low[i]!, close: close[i]! },
          )
        : line(close),
    )
    const up = tokenColor(el, "up", 0.35)
    const down = tokenColor(el, "down", 0.35)
    s.volume?.setData(
      times.map((time, i) =>
        data.volume[i] == null ? { time } : { time, value: data.volume[i]!, color: (close[i] ?? 0) >= (open[i] ?? 0) ? up : down },
      ),
    )
    s.sma20?.setData(line(data.sma20))
    s.sma50?.setData(line(data.sma50))
    s.bb_upper?.setData(line(data.bb_upper))
    s.bb_lower?.setData(line(data.bb_lower))
    s.rsi?.setData(line(data.rsi))

    // Keep the user's zoom when the same chart refreshes.
    const view = `${data.ticker}:${data.intraday}:${data.dates[0]}`
    if (fitted.current !== view) {
      chart.current?.timeScale().fitContent()
      fitted.current = view
    }
  }, [data, style, layout])

  const i = hover !== null && hover >= 0 && hover < data.dates.length ? hover : data.dates.length - 1
  return (
    <div>
      <Readout data={data} index={i} overlays={shown} colors={colors} />
      <div ref={box} role="img" aria-label={label} className="h-[340px] sm:h-[440px]" />
    </div>
  )
}

/** Values of the bar under the pointer, or of the latest bar. Also serves as the legend. */
function Readout({ data, index: i, overlays, colors }: { data: ChartData; index: number; overlays: Overlay[]; colors: (typeof SERIES)["light"] }) {
  const { open, high, low, close } = data.ohlc
  const has = (o: Overlay) => overlays.includes(o)
  const items: { name: string; value: string; color?: string }[] = [
    { name: "O", value: formatNumber(open[i]) },
    { name: "H", value: formatNumber(high[i]) },
    { name: "L", value: formatNumber(low[i]) },
    { name: "C", value: formatNumber(close[i]) },
  ]
  if (has("volume")) items.push({ name: "Vol", value: formatCompact(data.volume[i]) })
  if (has("sma20")) items.push({ name: "20-day avg", value: formatNumber(data.sma20?.[i]), color: colors.sma20 })
  if (has("sma50")) items.push({ name: "50-day avg", value: formatNumber(data.sma50?.[i]), color: colors.sma50 })
  if (has("bands")) {
    items.push({ name: "Bands", value: `${formatNumber(data.bb_lower?.[i])} to ${formatNumber(data.bb_upper?.[i])}`, color: colors.band })
  }
  if (has("rsi")) items.push({ name: "RSI 14", value: formatNumber(data.rsi?.[i]) })
  return (
    <dl className="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-0.5 pb-2 text-xs">
      <dt className="sr-only">Date</dt>
      <dd className="font-medium">{data.intraday ? `${formatDay(data.dates[i])}, ${data.dates[i]?.slice(11)}` : formatDay(data.dates[i])}</dd>
      {items.map(item => (
        <div key={item.name} className="flex items-center gap-1">
          {item.color && <span aria-hidden className="h-0.5 w-3 rounded" style={{ background: item.color }} />}
          <dt className="text-muted-foreground">{item.name}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  )
}

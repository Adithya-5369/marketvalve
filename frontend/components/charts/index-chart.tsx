"use client"

import { useEffect, useRef, useState } from "react"
import { useTheme } from "next-themes"
import { AreaSeries, LineStyle } from "lightweight-charts"
import type { IndexHistory } from "@/lib/market"
import { formatDay, formatNumber } from "@/lib/format"
import { barTimes, buildChart, SERIES, tokenColor } from "./canvas"

type Props = { data: IndexHistory; name: string; previousClose: number | null }

const IST_TIME = new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" })

/** Index level over time. The one-day view adds a dotted line at the previous close. */
export default function IndexChart({ data, name, previousClose }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const { resolvedTheme } = useTheme()

  useEffect(() => {
    const el = box.current!
    const color = SERIES[resolvedTheme === "dark" ? "dark" : "light"].price
    const chart = buildChart(el, {
      timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true, timeVisible: data.intraday, secondsVisible: false },
    })
    const area = chart.addSeries(AreaSeries, {
      lineColor: color,
      lineWidth: 2,
      topColor: `${color}26`,
      bottomColor: `${color}00`,
      priceLineVisible: false,
    })
    const times = barTimes(data)
    area.setData(data.close.map((value, i) => ({ time: times[i], value })))
    if (data.intraday && previousClose != null) {
      area.createPriceLine({
        price: previousClose,
        color: tokenColor(el, "muted-foreground"),
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "Previous close",
      })
      // Keep the previous close in view even after a large gap.
      area.applyOptions({
        autoscaleInfoProvider: (original: () => any) => {
          const info = original()
          if (info?.priceRange) {
            info.priceRange.minValue = Math.min(info.priceRange.minValue, previousClose)
            info.priceRange.maxValue = Math.max(info.priceRange.maxValue, previousClose)
          }
          return info
        },
      })
    }
    chart.timeScale().fitContent()
    chart.subscribeCrosshairMove(e => setHover(e.time === undefined || e.logical === undefined ? null : Math.round(e.logical)))
    return () => chart.remove()
  }, [data, previousClose, resolvedTheme])

  const i = hover !== null && hover >= 0 && hover < data.close.length ? hover : data.close.length - 1
  const when = data.intraday ? `${IST_TIME.format(new Date(data.times[i] * 1000))} IST` : formatDay(data.dates[i])
  return (
    <div>
      <p className="h-6 text-xs text-muted-foreground">
        {when} <span className="ml-1 font-medium text-foreground">{formatNumber(data.close[i])}</span>
      </p>
      <div ref={box} role="img" aria-label={`${name} chart, latest value ${formatNumber(data.close.at(-1))}`} className="h-[260px] sm:h-[300px]" />
    </div>
  )
}

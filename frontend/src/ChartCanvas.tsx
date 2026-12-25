import {
  BarController, BarElement, CategoryScale, Chart, Legend, LinearScale, Tooltip, type ChartConfiguration,
} from 'chart.js'
import { useEffect, useRef } from 'react'

Chart.register(BarController, BarElement, CategoryScale, Legend, LinearScale, Tooltip)
Chart.defaults.font.family = 'inherit'
Chart.defaults.color = '#526078'

/** Graphique Chart.js, redessiné quand sa configuration change. */
function ChartCanvas({ config, label }: { config: ChartConfiguration<'bar'>; label: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    if (!canvasRef.current) return
    const family = getComputedStyle(canvasRef.current).fontFamily
    Chart.defaults.font.family = family
    const chart = new Chart(canvasRef.current, config)
    return () => chart.destroy()
  }, [config])

  return <div className="chart-box"><canvas aria-label={label} ref={canvasRef} role="img" /></div>
}

export default ChartCanvas

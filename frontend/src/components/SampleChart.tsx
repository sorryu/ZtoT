import { LineChart } from 'echarts/charts'
import { GridComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useRef } from 'react'

echarts.use([LineChart, GridComponent, CanvasRenderer])

// ECharts 렌더링 확인용 샘플: 이준위계(ε = 1, k_B = 1)의 열용량 Cv(T).
function twoLevelCv(temperature: number): number {
  const x = 1 / temperature
  return (x * x) / (4 * Math.cosh(x / 2) ** 2)
}

const points: [number, number][] = Array.from({ length: 100 }, (_, i) => {
  const t = 0.1 + (i * 4.9) / 99
  return [t, twoLevelCv(t)]
})

export default function SampleChart() {
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = echarts.init(container)
    chart.setOption({
      xAxis: { type: 'value', name: 'T (에너지 단위)' },
      yAxis: { type: 'value', name: 'Cv (무차원)' },
      series: [{ type: 'line', data: points, showSymbol: false }],
    })

    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(container)

    return () => {
      observer.disconnect()
      chart.dispose()
    }
  }, [])

  return <div ref={containerRef} style={{ width: '100%', height: 320 }} />
}

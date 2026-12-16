import { useEffect, useMemo, useState } from 'react'
import type { AnimationResponse, Frame, LevelEnergy, Recognition } from '../types/api.ts'
import EChart from './EChart.tsx'
import SimulationCanvas from './SimulationCanvas.tsx'

const MAX_LADDER = 10
// 총 에너지 분포: 한 번에 더 받는 표본 수(API의 frame_count 한도)와 모을 수 있는 최대 표본 수
const MORE_BATCH = 200
const MAX_ENERGY_SAMPLES = 10_000
// 더 받은 표본을 분포에 한꺼번에 넣지 않고 이 시간에 걸쳐 조금씩 쌓는다(쌓이는 모습을 보이려고).
const FILL_MS = 3000
const FILL_TICK_MS = 50

/** 표본 수에 맞춘 막대 수: 2√n을 30~100 사이로 둔다. */
function binCount(n: number): number {
  return Math.round(Math.min(100, Math.max(30, 2 * Math.sqrt(n))))
}

function levelsOf(rec: Recognition): LevelEnergy[] | null {
  if (rec.type === 'A') return rec.inferred.levels
  if (rec.type === 'C' && rec.inferred.single_particle.type === 'A')
    return rec.inferred.single_particle.inferred.levels
  return null
}

function fmt(x: number): string {
  return Math.abs(x) >= 1e4 || (x !== 0 && Math.abs(x) < 1e-3) ? x.toExponential(3) : x.toFixed(4)
}

export default function AnimationView({
  data,
  recognition,
  fetchMore,
}: {
  data: AnimationResponse
  recognition: Recognition
  /** 같은 Z를 다른 시드로 다시 뽑아 프레임을 돌려준다. 총 에너지 분포의 표본을 늘릴 때 쓴다. */
  fetchMore?: (seed: number) => Promise<Frame[]>
}) {
  const { animation, verification } = data
  const [frames, setFrames] = useState<Frame[]>(animation.frames)
  const [index, setIndex] = useState(0)
  // 히스토그램에 넣은 마지막 프레임. 재생이 처음으로 돌아가도 쌓인 분포는 지우지 않는다.
  const [seenMax, setSeenMax] = useState(0)
  const [batches, setBatches] = useState(0)
  const [moreLoading, setMoreLoading] = useState(false)
  const [moreError, setMoreError] = useState<string | null>(null)
  // 더 받은 표본 중 분포에 넣은 개수(앞에서부터). target까지 step씩 늘린다.
  const [filled, setFilled] = useState(0)
  const [fill, setFill] = useState<{ target: number; step: number } | null>(null)

  if (index > seenMax) setSeenMax(index)
  const shown = Math.min(frames.length, Math.max(seenMax + 1, filled))
  if (fill && filled >= fill.target) setFill(null)

  useEffect(() => {
    if (!fill) return
    const id = setInterval(() => {
      setFilled((f) => Math.min(fill.target, f + fill.step))
    }, FILL_TICK_MS)
    return () => clearInterval(id)
  }, [fill])

  const loadMore = async (count: number) => {
    if (!fetchMore) return
    setMoreLoading(true)
    setMoreError(null)
    try {
      const room = Math.floor((MAX_ENERGY_SAMPLES - frames.length) / MORE_BATCH)
      const n = Math.min(count / MORE_BATCH, room)
      const seeds = Array.from({ length: n }, (_, i) => 1000 + batches + i)
      const got = await Promise.all(seeds.map((s) => fetchMore(s)))
      const added = got.flat()
      setFrames((fs) => [...fs, ...added])
      setFilled(shown)
      setFill({
        target: frames.length + added.length,
        step: Math.max(
          1,
          Math.ceil((frames.length + added.length - shown) / (FILL_MS / FILL_TICK_MS)),
        ),
      })
      setBatches((b) => b + n)
    } catch {
      setMoreError('표본을 더 받지 못했습니다')
    } finally {
      setMoreLoading(false)
    }
  }
  const [playing, setPlaying] = useState(true)
  const [fps, setFps] = useState(5)

  useEffect(() => {
    if (!playing || frames.length === 0) return
    const id = setInterval(() => setIndex((i) => (i + 1) % frames.length), 1000 / fps)
    return () => clearInterval(id)
  }, [playing, fps, frames.length])

  const frame = frames[index]
  const levels = levelsOf(recognition)

  const option = useMemo(() => {
    if (!frame) return {}
    const base = { grid: { left: 56, right: 16, top: 24, bottom: 40 }, animationDuration: 150 }
    switch (animation.kind) {
      case 'levels': {
        const counts = frame.level_counts ?? []
        const shown = counts.slice(0, MAX_LADDER)
        const rest = counts.slice(MAX_LADDER).reduce((a, b) => a + b, 0)
        const labels = shown.map((_, i) => (levels ? fmt(levels[i].energy) : String(i)))
        if (counts.length > MAX_LADDER) {
          shown.push(rest)
          labels.push('그 위')
        }
        return {
          ...base,
          xAxis: { type: 'category', data: labels, name: '준위 에너지' },
          yAxis: { type: 'value', name: '입자 수', minInterval: 1 },
          series: [{ type: 'bar', data: shown }],
        }
      }
      case 'particles':
      case 'modes': {
        const es =
          (animation.kind === 'modes' ? frame.mode_energies : frame.particle_energies) ?? []
        const yMax = Math.max(
          ...frames.flatMap(
            (f) => (animation.kind === 'modes' ? f.mode_energies : f.particle_energies) ?? [0],
          ),
        )
        return {
          ...base,
          xAxis: {
            type: 'category',
            data: es.map((_, i) => String(i + 1)),
            name: animation.kind === 'modes' ? '모드' : '입자',
          },
          yAxis: { type: 'value', name: '에너지', max: Number(yMax.toPrecision(2)) },
          series: [{ type: 'bar', data: es }],
        }
      }
      case 'spins': {
        const spins = frame.spins ?? []
        const up = spins.filter((x) => x > 0).length
        return {
          ...base,
          xAxis: { type: 'category', data: ['↑', '↓'], name: '스핀' },
          yAxis: { type: 'value', name: '개수', minInterval: 1, max: spins.length },
          series: [{ type: 'bar', data: [up, spins.length - up] }],
        }
      }
      case 'energy': {
        const seen = frames.slice(0, shown).map((f) => f.energy)
        const all = frames.map((f) => f.energy)
        const lo = Math.min(...all)
        const hi = Math.max(...all)
        const bins = binCount(all.length)
        const width = (hi - lo) / bins || 1
        const counts = new Array<number>(bins).fill(0)
        for (const e of seen) counts[Math.min(bins - 1, Math.floor((e - lo) / width))]++
        return {
          ...base,
          xAxis: {
            type: 'category',
            data: counts.map((_, i) => fmt(lo + (i + 0.5) * width)),
            name: '총 에너지',
          },
          yAxis: { type: 'value', name: '표본 수', minInterval: 1 },
          series: [{ type: 'bar', data: counts, barCategoryGap: '8%' }],
        }
      }
      default:
        return {}
    }
  }, [animation.kind, frame, frames, shown, levels])

  if (!animation.available) {
    return <p className="notice">{animation.reason}</p>
  }

  return (
    <div>
      {recognition.notice && <p className="notice">{recognition.notice}</p>}
      {animation.kind && (
        <SimulationCanvas
          kind={animation.kind}
          layout={animation.layout ?? null}
          params={animation.params ?? null}
          frames={frames}
          index={index}
          playing={playing}
          fps={fps}
          levels={levels}
        />
      )}
      <h3 className="sub">이 표본의 분포</h3>
      <EChart option={option} height={220} />
      <div className="controls">
        <button type="button" onClick={() => setPlaying((p) => !p)}>
          {playing ? '일시정지' : '재생'}
        </button>
        <label>
          프레임 {index + 1}/{frames.length}
          <input
            type="range"
            min={0}
            max={frames.length - 1}
            value={index}
            onChange={(e) => {
              setPlaying(false)
              setIndex(Number(e.target.value))
            }}
          />
        </label>
        <label>
          속도 {fps} 프레임/초
          <input
            type="range"
            min={1}
            max={30}
            value={fps}
            onChange={(e) => setFps(Number(e.target.value))}
          />
        </label>
        <span>이 표본의 총 에너지: {fmt(frame.energy)}</span>
      </div>
      {animation.kind === 'energy' && fetchMore && (
        <div className="controls">
          <span>
            분포에 쌓인 표본 {shown.toLocaleString()}/{frames.length.toLocaleString()}개
          </span>
          <button
            type="button"
            disabled={moreLoading || fill !== null || frames.length >= MAX_ENERGY_SAMPLES}
            onClick={() => loadMore(MORE_BATCH)}
          >
            표본 {MORE_BATCH}개 더
          </button>
          <button
            type="button"
            disabled={moreLoading || fill !== null || frames.length >= MAX_ENERGY_SAMPLES}
            onClick={() => loadMore(MORE_BATCH * 10)}
          >
            표본 {(MORE_BATCH * 10).toLocaleString()}개 더
          </button>
          {moreLoading && <span>받는 중…</span>}
          {moreError && <span>{moreError}</span>}
        </div>
      )}
      {!verification && animation.kind === 'energy' && (
        <p className="notice">
          정규분포 근사(평균 U, 분산 T²Cv)라서 평균 에너지 vs U 검증은 하지 않습니다.
        </p>
      )}
      {verification && (
        <p className={verification.passed ? 'verify ok' : 'verify fail'}>
          검증 {verification.passed ? '통과' : '실패'}: 표본 10,000개의 평균 에너지{' '}
          {fmt(verification.mean_energy)} vs U = {fmt(verification.u)} (표준오차{' '}
          {fmt(verification.standard_error)}, 허용 3×표준오차)
        </p>
      )}
    </div>
  )
}

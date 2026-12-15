import { useEffect, useRef } from 'react'
import type { AnimationParams, Frame, LevelEnergy } from '../types/api.ts'

// 대표 시스템을 움직이는 그림으로 보여 준다. 표본(frame)이 바뀔 때마다 그 사이를 보간한다.
// - levels: 준위 사다리 위의 입자가 다음 표본의 준위로 뛰어오르거나 내려간다.
// - particles: 상자 속 입자가 에너지에 맞는 속력(∝ √E)으로 날아다니고 벽에서 튕긴다.
//   collide(배제 부피 기체)면 크기가 있는 입자끼리 탄성 충돌하고, 표본이 바뀔 때마다
//   총 운동에너지만 표본 값에 맞춘다(열저장고 역할).
// - modes: 이차 모드마다 진동자 하나. 진폭 ∝ √E.
// - energy: 계 전체 에너지를 게이지로 보여 주고 U(평균) 위치를 표시한다.
// - spins: ↑·↓ 스핀. ring은 이웃끼리 결합한 고리(어긋난 결합을 강조), grid는 독립 스핀.

export type SimKind = 'levels' | 'modes' | 'particles' | 'energy' | 'spins'

const MAX_LADDER = 10
const MAX_DOTS = 100
const HEIGHT = 300

interface Props {
  kind: SimKind
  frames: Frame[]
  index: number
  playing: boolean
  fps: number
  levels: LevelEnergy[] | null
  layout?: 'ring' | 'grid' | 'collide' | null
  params?: AnimationParams | null
}

interface Palette {
  text: string
  muted: string
  border: string
  accent: string
}

function readPalette(el: Element): Palette {
  const s = getComputedStyle(el)
  const v = (n: string, d: string) => s.getPropertyValue(n).trim() || d
  return {
    text: v('--text', '#1d1d1f'),
    muted: v('--muted', '#6b6b70'),
    border: v('--border', '#e2e2e0'),
    accent: v('--accent', '#2f6fde'),
  }
}

/** 0(차갑다)~1(뜨겁다) → 색 */
function heat(x: number): string {
  const t = Math.max(0, Math.min(1, x))
  const hue = 220 - 200 * t
  return `hsl(${hue}, 75%, 52%)`
}

const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

/** 개수를 합이 total인 정수로 비례 축소(최대 나머지 방식). */
function scaleCounts(counts: number[], total: number): number[] {
  const sum = counts.reduce((a, b) => a + b, 0)
  if (sum <= total) return counts.slice()
  const raw = counts.map((c) => (c * total) / sum)
  const out = raw.map(Math.floor)
  let left = total - out.reduce((a, b) => a + b, 0)
  const order = raw.map((r, i) => [r - Math.floor(r), i] as const).sort((a, b) => b[0] - a[0])
  for (const [, i] of order) {
    if (left <= 0) break
    out[i]++
    left--
  }
  return out
}

/** 준위 사다리에 보일 줄: 아래 10단 + 나머지를 묶은 맨 윗줄. */
function ladderCounts(counts: number[]): number[] {
  if (counts.length <= MAX_LADDER) return counts.slice()
  const shown = counts.slice(0, MAX_LADDER)
  shown.push(counts.slice(MAX_LADDER).reduce((a, b) => a + b, 0))
  return shown
}

/** 지금 배치(assign)를 목표 개수로 바꾸되, 제자리에 있어도 되는 입자는 움직이지 않는다. */
function reassign(assign: number[], target: number[]): number[] {
  const next = assign.slice()
  const have = new Array<number>(target.length).fill(0)
  const movers: number[] = []
  for (let p = 0; p < next.length; p++) {
    const l = next[p]
    if (l >= 0 && l < target.length && have[l] < target[l]) have[l]++
    else movers.push(p)
  }
  // 섞어서 어느 입자가 뛰는지 매번 달라 보이게 한다.
  for (let i = movers.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[movers[i], movers[j]] = [movers[j], movers[i]]
  }
  let m = 0
  for (let l = 0; l < target.length; l++) {
    while (have[l] < target[l] && m < movers.length) {
      next[movers[m++]] = l
      have[l]++
    }
  }
  return next
}

function initialAssign(target: number[]): number[] {
  const out: number[] = []
  target.forEach((c, l) => {
    for (let i = 0; i < c; i++) out.push(l)
  })
  return out
}

function fmt(x: number): string {
  return Math.abs(x) >= 1e4 || (x !== 0 && Math.abs(x) < 1e-3) ? x.toExponential(2) : x.toFixed(3)
}

export default function SimulationCanvas({
  kind,
  frames,
  index,
  playing,
  fps,
  levels,
  layout,
  params,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  // 그리기 루프가 최신 props를 읽도록 ref에 둔다.
  const live = useRef({ index, playing, fps })
  useEffect(() => {
    live.current = { index, playing, fps }
  }, [index, playing, fps])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || frames.length === 0) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let width = canvas.clientWidth || 600
    const resize = () => {
      const dpr = window.devicePixelRatio || 1
      width = canvas.clientWidth || 600
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(HEIGHT * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas)

    let palette = readPalette(canvas)
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onScheme = () => (palette = readPalette(canvas))
    mq.addEventListener('change', onScheme)

    // ---- 상태 ----
    let shownIndex = -1
    let changedAt = 0

    // levels
    let assign: number[] = []
    let prevAssign: number[] = []
    let totalLevelCount = 0

    // particles·modes: 표시 단위별 에너지(이전 → 다음)
    const valuesOf = (f: Frame) =>
      (kind === 'modes' ? f.mode_energies : f.particle_energies) ?? [f.energy]
    let prevVals: number[] = []
    let nextVals: number[] = []
    const allVals = frames.flatMap(valuesOf)
    const meanVal = allVals.reduce((a, b) => a + b, 0) / Math.max(1, allVals.length) || 1
    const maxVal = Math.max(...allVals, 1e-12)

    // spins
    let prevSpins: number[] = []
    let nextSpins: number[] = []

    // particles: 위치·방향
    const nP = kind === 'particles' ? valuesOf(frames[0]).length : 0
    const pos = Array.from({ length: nP }, () => ({
      x: Math.random(),
      y: Math.random(),
      a: Math.random() * Math.PI * 2,
    }))
    // collide: 크기가 있는 입자의 위치·속도(상자 폭 = 1, 높이 = aspect)
    const collide = kind === 'particles' && layout === 'collide'
    const dims = params?.dimensions ?? 3
    const packing = params?.packing ?? 0
    // 실제 점유율이 너무 작으면 충돌이 거의 안 보여 화면에서는 키운다.
    const shownPacking = Math.min(0.35, Math.max(0.08, packing))
    const aspect = () => (HEIGHT - 40) / Math.max(1, width - 24)
    const base = 0.22 // 평균 에너지 입자가 1초에 상자 폭의 22%를 간다
    const radius = (() => {
      if (!collide || nP === 0) return 0
      if (dims === 1) return Math.min(0.03, shownPacking / (2 * nP))
      return Math.min(0.06, Math.sqrt((shownPacking * aspect()) / (nP * Math.PI)))
    })()
    const discs: { x: number; y: number; vx: number; vy: number; hit: number }[] = []
    if (collide) {
      const h = aspect()
      for (let i = 0; i < nP; i++) {
        let x = 0
        let y = h / 2
        for (let t = 0; t < 200; t++) {
          x = radius + Math.random() * (1 - 2 * radius)
          y = dims === 1 ? h / 2 : radius + Math.random() * (h - 2 * radius)
          if (discs.every((d) => (d.x - x) ** 2 + (d.y - y) ** 2 > 4 * radius * radius)) break
        }
        const e = valuesOf(frames[0])[i] ?? meanVal
        const speed = base * Math.sqrt(Math.max(0, e) / meanVal)
        const a = dims === 1 ? (Math.random() < 0.5 ? 0 : Math.PI) : Math.random() * Math.PI * 2
        discs.push({ x, y, vx: speed * Math.cos(a), vy: speed * Math.sin(a), hit: -1e9 })
      }
    }
    // 표본이 바뀌면 방향·분배는 그대로 두고 총 운동에너지(Σv²)만 표본 값에 맞춘다.
    const thermostat = (es: number[]) => {
      const target = es.reduce((a, b) => a + Math.max(0, b), 0) / meanVal
      const now = discs.reduce((a, d) => a + (d.vx ** 2 + d.vy ** 2) / base ** 2, 0)
      if (now <= 0 || target <= 0) return
      const s = Math.sqrt(target / now)
      for (const d of discs) {
        d.vx *= s
        d.vy *= s
      }
    }
    // modes: 위상
    const nM = kind === 'modes' ? valuesOf(frames[0]).length : 0
    const phase = Array.from({ length: nM }, () => Math.random() * Math.PI * 2)
    const omega = Array.from({ length: nM }, (_, i) => 2.2 + 0.35 * Math.sin(i * 1.7))

    // energy
    const energies = frames.map((f) => f.energy)
    const eMin = Math.min(...energies)
    const eMax = Math.max(...energies)
    const eMean = energies.reduce((a, b) => a + b, 0) / energies.length
    let prevE = energies[0]
    let nextE = energies[0]

    if (kind === 'levels') {
      const first = ladderCounts(frames[0].level_counts ?? [])
      totalLevelCount = first.reduce((a, b) => a + b, 0)
    }

    const applyFrame = (i: number, now: number) => {
      const f = frames[i]
      if (kind === 'levels') {
        const target = scaleCounts(ladderCounts(f.level_counts ?? []), MAX_DOTS)
        prevAssign = assign.length ? assign : initialAssign(target)
        assign = assign.length ? reassign(assign, target) : prevAssign.slice()
      } else if (kind === 'spins') {
        const spins = f.spins ?? []
        prevSpins = nextSpins.length ? nextSpins : spins
        nextSpins = spins
      } else if (kind === 'particles' || kind === 'modes') {
        prevVals = nextVals.length ? nextVals : valuesOf(f)
        nextVals = valuesOf(f)
        if (collide) thermostat(nextVals)
      } else {
        prevE = shownIndex < 0 ? f.energy : nextE
        nextE = f.energy
      }
      shownIndex = i
      changedAt = now
    }

    let last = performance.now()
    let simTime = 0
    let raf = 0

    const draw = (now: number) => {
      const { index: idx, playing: isPlaying, fps: rate } = live.current
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      if (isPlaying) simTime += dt
      if (idx !== shownIndex && idx < frames.length) applyFrame(idx, now)
      // 보간 시간: 한 프레임 간격의 70%, 최대 0.6초
      const dur = Math.min(600, (1000 / rate) * 0.7)
      const p = Math.min(1, (now - changedAt) / dur)
      const k = ease(p)

      ctx.clearRect(0, 0, width, HEIGHT)
      ctx.font = '12px system-ui, sans-serif'
      ctx.textBaseline = 'middle'

      if (kind === 'levels') drawLevels(k)
      else if (kind === 'particles' && collide) drawCollide(now, isPlaying ? dt : 0)
      else if (kind === 'particles') drawParticles(k, isPlaying ? dt : 0)
      else if (kind === 'modes') drawModes(k)
      else if (kind === 'spins') drawSpins(k)
      else drawEnergy(k)

      raf = requestAnimationFrame(draw)
    }

    const drawLevels = (k: number) => {
      const rows = ladderCounts(frames[0].level_counts ?? []).length
      const left = 92
      const right = width - 16
      const top = 40
      const bottom = HEIGHT - 22
      // 준위 에너지에 따라 높이를 정하되, 너무 붙지 않게 순위와 섞는다.
      const es = Array.from({ length: rows }, (_, r) =>
        levels && r < levels.length && r < MAX_LADDER ? levels[r].energy : NaN,
      )
      const finite = es.filter(Number.isFinite)
      const lo = finite.length ? Math.min(...finite) : 0
      const hi = finite.length ? Math.max(...finite) : 1
      const yOf = (r: number) => {
        const rank = rows > 1 ? r / (rows - 1) : 0.5
        const byE = Number.isFinite(es[r]) && hi > lo ? (es[r] - lo) / (hi - lo) : rank
        const t = r === MAX_LADDER ? 1 : (0.5 * rank + 0.5 * byE) * (rows > MAX_LADDER ? 0.88 : 1)
        return bottom - t * (bottom - top)
      }

      // 줄과 라벨
      for (let r = 0; r < rows; r++) {
        const y = yOf(r)
        ctx.strokeStyle = palette.border
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.moveTo(left, y)
        ctx.lineTo(right, y)
        ctx.stroke()
        ctx.fillStyle = palette.muted
        ctx.textAlign = 'right'
        const label =
          r === MAX_LADDER ? '그 위' : Number.isFinite(es[r]) ? `E=${fmt(es[r])}` : `#${r}`
        const g = levels && r < MAX_LADDER && levels[r] ? levels[r].degeneracy : 1
        ctx.fillText(g > 1 ? `${label} (g=${g})` : label, left - 8, y)
      }

      // 줄마다 자리 번호
      const slotOf = (arr: number[]) => {
        const seen = new Array<number>(rows).fill(0)
        return arr.map((l) => seen[l]++)
      }
      const nowSlots = slotOf(assign)
      const prevSlots = slotOf(prevAssign)
      const maxRow = Math.max(1, ...ladderCountsOf(assign, rows))
      const spacing = Math.min(18, (right - left - 16) / maxRow)
      const radius = Math.max(2.5, Math.min(7, spacing * 0.4))
      const xOf = (slot: number) => left + 10 + slot * spacing

      for (let pIdx = 0; pIdx < assign.length; pIdx++) {
        const l1 = assign[pIdx]
        const l0 = prevAssign[pIdx] ?? l1
        const x0 = xOf(prevSlots[pIdx] ?? nowSlots[pIdx])
        const x1 = xOf(nowSlots[pIdx])
        const y0 = yOf(l0) - radius - 1
        const y1 = yOf(l1) - radius - 1
        const x = x0 + (x1 - x0) * k
        // 점프하는 입자는 포물선으로
        const arc = l0 !== l1 ? Math.sin(Math.PI * k) * 18 : 0
        const y = y0 + (y1 - y0) * k - arc
        const lv = l0 + (l1 - l0) * k
        ctx.fillStyle = heat(rows > 1 ? lv / (rows - 1) : 0)
        ctx.beginPath()
        ctx.arc(x, y, radius, 0, Math.PI * 2)
        ctx.fill()
      }

      ctx.fillStyle = palette.muted
      ctx.textAlign = 'left'
      ctx.fillText(
        totalLevelCount > MAX_DOTS
          ? `입자 ${totalLevelCount}개 — 점 하나가 약 ${(totalLevelCount / MAX_DOTS).toFixed(1)}개`
          : totalLevelCount === 1
            ? '계 하나가 준위 사이를 오갑니다'
            : `입자 ${totalLevelCount}개`,
        left,
        10,
      )
    }

    const drawParticles = (k: number, dt: number) => {
      const pad = 12
      const bw = width - pad * 2
      const bh = HEIGHT - pad * 2 - 16
      ctx.strokeStyle = palette.border
      ctx.lineWidth = 2
      ctx.strokeRect(pad, pad + 16, bw, bh)
      for (let i = 0; i < pos.length; i++) {
        const e0 = prevVals[i] ?? 0
        const e1 = nextVals[i] ?? 0
        const e = e0 + (e1 - e0) * k
        const speed = base * Math.sqrt(Math.max(0, e) / meanVal)
        const q = pos[i]
        q.x += Math.cos(q.a) * speed * dt
        q.y += Math.sin(q.a) * speed * dt * (bw / bh)
        if (q.x < 0 || q.x > 1) {
          q.a = Math.PI - q.a
          q.x = Math.max(0, Math.min(1, q.x))
        }
        if (q.y < 0 || q.y > 1) {
          q.a = -q.a
          q.y = Math.max(0, Math.min(1, q.y))
        }
        ctx.fillStyle = heat(Math.sqrt(Math.max(0, e) / maxVal))
        ctx.beginPath()
        ctx.arc(pad + 5 + q.x * (bw - 10), pad + 21 + q.y * (bh - 10), 4.5, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.fillStyle = palette.muted
      ctx.textAlign = 'left'
      ctx.fillText('속력 ∝ √E, 색: 파랑(느림) → 빨강(빠름)', pad, 8)
    }

    const stepCollide = (dt: number, now: number) => {
      const h = aspect()
      const vmax = Math.max(1e-9, ...discs.map((d) => Math.hypot(d.vx, d.vy)))
      const steps = Math.min(40, Math.ceil((vmax * dt) / (radius * 0.5)) || 1)
      const sdt = dt / steps
      const dia2 = 4 * radius * radius
      for (let s = 0; s < steps; s++) {
        for (const d of discs) {
          d.x += d.vx * sdt
          d.y += d.vy * sdt
          if (d.x < radius || d.x > 1 - radius) {
            d.vx = -d.vx
            d.x = Math.min(1 - radius, Math.max(radius, d.x))
          }
          if (d.y < radius || d.y > h - radius) {
            d.vy = -d.vy
            d.y = Math.min(h - radius, Math.max(radius, d.y))
          }
        }
        for (let i = 0; i < discs.length; i++) {
          for (let j = i + 1; j < discs.length; j++) {
            const a = discs[i]
            const b = discs[j]
            const dx = b.x - a.x
            const dy = b.y - a.y
            const r2 = dx * dx + dy * dy
            if (r2 >= dia2 || r2 === 0) continue
            const r = Math.sqrt(r2)
            const nx = dx / r
            const ny = dy / r
            // 같은 질량의 탄성 충돌: 법선 방향 속도 성분을 맞바꾼다.
            const rel = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny
            if (rel > 0) {
              a.vx -= rel * nx
              a.vy -= rel * ny
              b.vx += rel * nx
              b.vy += rel * ny
              a.hit = now
              b.hit = now
            }
            // 겹친 만큼 떼어 놓는다.
            const push = (2 * radius - r) / 2
            a.x -= nx * push
            a.y -= ny * push
            b.x += nx * push
            b.y += ny * push
          }
        }
      }
    }

    const drawCollide = (now: number, dt: number) => {
      const pad = 12
      const bw = width - pad * 2
      const h = aspect()
      const bh = bw * h
      const top = pad + 16
      if (dt > 0) stepCollide(dt, now)
      ctx.strokeStyle = palette.border
      ctx.lineWidth = 2
      ctx.strokeRect(pad, top, bw, bh)
      const vRef = base * Math.sqrt(maxVal / meanVal)
      for (const d of discs) {
        const sp = Math.hypot(d.vx, d.vy)
        const color = heat(Math.min(1, sp / vRef))
        const cx = pad + d.x * bw
        const cy = top + d.y * bw
        const r = Math.max(2, radius * bw)
        ctx.fillStyle = color
        ctx.beginPath()
        if (dims === 1) ctx.rect(cx - r, cy - 10, 2 * r, 20)
        else ctx.arc(cx, cy, r, 0, Math.PI * 2)
        ctx.fill()
        if (now - d.hit < 160) {
          ctx.strokeStyle = palette.text
          ctx.lineWidth = 1.5
          ctx.stroke()
        }
      }
      ctx.fillStyle = palette.muted
      ctx.textAlign = 'left'
      const pct = (x: number) => `${(x * 100).toFixed(x < 0.1 ? 1 : 0)}%`
      const scaleNote =
        Math.abs(shownPacking - packing) > 1e-9 ? ` (화면 ${pct(shownPacking)}로 조정)` : ''
      ctx.fillText(
        `탄성 충돌(테두리: 방금 부딪침), 색: 속력 · 점유율 ${pct(packing)}${scaleNote}`,
        pad,
        8,
      )
    }

    const drawModes = (k: number) => {
      const n = nextVals.length
      const colW = width / Math.max(1, n)
      const mid = HEIGHT / 2 + 8
      const ampMax = HEIGHT / 2 - 30
      ctx.fillStyle = palette.muted
      ctx.textAlign = 'left'
      ctx.fillText('이차 모드 하나 = 진동자 하나, 진폭 ∝ √E', 8, 10)
      for (let i = 0; i < n; i++) {
        const e = (prevVals[i] ?? 0) + ((nextVals[i] ?? 0) - (prevVals[i] ?? 0)) * k
        const amp = ampMax * Math.sqrt(Math.max(0, e) / maxVal)
        const cx = colW * (i + 0.5)
        const y = mid + amp * Math.sin(omega[i] * simTime + phase[i])
        // 평형선과 용수철
        ctx.strokeStyle = palette.border
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.moveTo(cx - colW * 0.3, mid)
        ctx.lineTo(cx + colW * 0.3, mid)
        ctx.stroke()
        ctx.strokeStyle = palette.muted
        ctx.beginPath()
        const top = 24
        const coils = 8
        ctx.moveTo(cx, top)
        for (let c = 1; c <= coils * 2; c++) {
          const yy = top + ((y - top) * c) / (coils * 2)
          ctx.lineTo(cx + (c % 2 ? 5 : -5), yy)
        }
        ctx.lineTo(cx, y)
        ctx.stroke()
        ctx.fillStyle = heat(Math.sqrt(Math.max(0, e) / maxVal))
        ctx.beginPath()
        ctx.arc(cx, y, Math.min(9, colW * 0.3), 0, Math.PI * 2)
        ctx.fill()
      }
    }

    /** 스핀 하나: 뒤집힐 때 화살표가 세로로 접혔다 펴진다. */
    const arrow = (x: number, y: number, len: number, dir: number, color: string) => {
      const h = (len / 2) * dir
      ctx.strokeStyle = color
      ctx.fillStyle = color
      ctx.lineWidth = Math.max(1.5, len / 10)
      ctx.beginPath()
      ctx.moveTo(x, y + h)
      ctx.lineTo(x, y - h)
      ctx.stroke()
      const head = Math.min(len * 0.3, 7) * Math.sign(dir || 1) * Math.min(1, Math.abs(dir) * 2)
      ctx.beginPath()
      ctx.moveTo(x, y - h - head * 0.2)
      ctx.lineTo(x - Math.abs(head) * 0.7, y - h + head)
      ctx.lineTo(x + Math.abs(head) * 0.7, y - h + head)
      ctx.closePath()
      ctx.fill()
    }

    const spinColor = (dir: number) => (dir >= 0 ? heat(0.05) : heat(0.95))

    const drawSpins = (k: number) => {
      const n = nextSpins.length
      if (n === 0) return
      const dirOf = (i: number) => {
        const a = prevSpins[i] ?? nextSpins[i]
        const b = nextSpins[i]
        return a === b ? b : a * Math.cos(Math.PI * k)
      }
      ctx.textAlign = 'left'
      ctx.fillStyle = palette.muted
      if (layout === 'ring') {
        const cx = width / 2
        const cy = HEIGHT / 2 + 8
        const r = Math.min(width / 2 - 40, HEIGHT / 2 - 34)
        const pt = (i: number) => {
          const th = (2 * Math.PI * i) / n - Math.PI / 2
          return [cx + r * Math.cos(th), cy + r * Math.sin(th)] as const
        }
        // 결합: 이웃 스핀의 곱이 음수면(어긋남) 굵고 붉게
        for (let i = 0; i < n; i++) {
          const jx = (i + 1) % n
          if (n < 3 && i === n - 1) break
          const [x0, y0] = pt(i)
          const [x1, y1] = pt(jx)
          const broken = dirOf(i) * dirOf(jx) < 0
          ctx.strokeStyle = broken ? '#e0533d' : palette.border
          ctx.lineWidth = broken ? 3 : 1.5
          ctx.beginPath()
          ctx.moveTo(x0, y0)
          ctx.lineTo(x1, y1)
          ctx.stroke()
        }
        const len = Math.max(8, Math.min(28, ((2 * Math.PI * r) / n) * 0.9))
        for (let i = 0; i < n; i++) {
          const [x, y] = pt(i)
          const d = dirOf(i)
          arrow(x, y, len, d, spinColor(d))
        }
        ctx.fillStyle = palette.muted
        ctx.fillText('고리 모양 스핀 사슬 — 붉은 선: 이웃과 어긋난 결합(도메인 벽)', 8, 10)
      } else {
        const cols = Math.ceil(Math.sqrt(n * (width / (HEIGHT - 30))))
        const rows = Math.ceil(n / cols)
        const cw = (width - 20) / cols
        const ch = (HEIGHT - 30) / rows
        const len = Math.max(8, Math.min(30, Math.min(cw, ch) * 0.75))
        for (let i = 0; i < n; i++) {
          const x = 10 + cw * ((i % cols) + 0.5)
          const y = 24 + ch * (Math.floor(i / cols) + 0.5)
          const d = dirOf(i)
          arrow(x, y, len, d, spinColor(d))
        }
        ctx.fillStyle = palette.muted
        ctx.fillText('서로 독립인 스핀 — 파랑 ↑(낮은 에너지), 빨강 ↓(높은 에너지)', 8, 10)
      }
    }

    const drawEnergy = (k: number) => {
      const e = prevE + (nextE - prevE) * k
      const left = 40
      const right = width - 40
      const y = HEIGHT / 2
      const span = eMax - eMin || 1
      const xOf = (v: number) => left + ((v - eMin) / span) * (right - left)
      ctx.fillStyle = palette.border
      ctx.fillRect(left, y - 10, right - left, 20)
      ctx.fillStyle = heat((e - eMin) / span)
      ctx.fillRect(left, y - 10, Math.max(0, xOf(e) - left), 20)
      ctx.strokeStyle = palette.text
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(xOf(eMean), y - 22)
      ctx.lineTo(xOf(eMean), y + 22)
      ctx.stroke()
      ctx.fillStyle = palette.text
      ctx.textAlign = 'center'
      ctx.fillText(`표본 평균 ${fmt(eMean)}`, xOf(eMean), y - 32)
      ctx.fillStyle = palette.muted
      ctx.fillText(fmt(eMin), left, y + 32)
      ctx.fillText(fmt(eMax), right, y + 32)
      ctx.fillStyle = palette.text
      ctx.fillText(`지금 계의 총 에너지 ${fmt(e)}`, width / 2, y + 60)
      ctx.fillStyle = palette.muted
      ctx.fillText('열저장고와 에너지를 주고받으며 요동합니다', width / 2, 14)
    }

    raf = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      mq.removeEventListener('change', onScheme)
    }
  }, [kind, frames, levels, layout, params])

  return (
    <canvas
      ref={canvasRef}
      style={{ width: '100%', height: HEIGHT, display: 'block' }}
      aria-label="대표 시스템 시뮬레이션"
    />
  )
}

function ladderCountsOf(assign: number[], rows: number): number[] {
  const c = new Array<number>(rows).fill(0)
  for (const l of assign) c[l]++
  return c
}

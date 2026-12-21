import { useState } from 'react'

/**
 * 텍스트 입력칸 + 슬라이더. 텍스트(value)가 원본이고 슬라이더는 그 값을 쓰기만 한다.
 *
 * - linear: 주어진 min~max를 200단계로 나눈다(온도 T).
 * - auto: 기준값 v의 v/10 ~ 10v 로그 스케일(v ≤ 0이면 −10 ~ 10 선형). 기준값은 처음 그릴 때와
 *   텍스트로 값을 바꿀 때만 다시 잡으므로, 끄는 도중에는 범위가 움직이지 않는다.
 */
type Scale = { kind: 'linear'; min: number; max: number } | { kind: 'auto'; integer: boolean }

const LOG_STEPS = 1000

function tidy(x: number): string {
  return String(Number(x.toPrecision(3)))
}

export default function NumberField({
  label,
  value,
  onChange,
  scale,
  placeholder,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  scale: Scale | null
  placeholder?: string
}) {
  // 슬라이더가 마지막으로 쓴 값. value가 이것도 기준값도 아니면 밖(텍스트·예제)에서 바뀐 것이다.
  const [written, setWritten] = useState<string | null>(null)
  const [anchorSrc, setAnchorSrc] = useState(value)
  if (value !== anchorSrc && value !== written) {
    setAnchorSrc(value)
    setWritten(null)
  }

  const current = Number(value)
  const anchor = Number(anchorSrc)
  const write = (v: string) => {
    setWritten(v)
    onChange(v)
  }

  let slider = null
  if (scale?.kind === 'linear' && scale.max > scale.min) {
    const step = (scale.max - scale.min) / 200
    slider = (
      <input
        type="range"
        aria-label={`${label} 슬라이더`}
        min={scale.min}
        max={scale.max}
        step={step}
        value={Number.isFinite(current) ? current : scale.min}
        onChange={(e) => write(String(Number(Number(e.target.value).toPrecision(4))))}
      />
    )
  } else if (scale?.kind === 'auto' && value.trim() !== '' && Number.isFinite(anchor)) {
    if (anchor > 0) {
      // 위치 p ∈ [0, LOG_STEPS] ↔ 값 anchor·10^(2p/LOG_STEPS − 1)
      const toValue = (p: number) => anchor * 10 ** ((2 * p) / LOG_STEPS - 1)
      const pos =
        Number.isFinite(current) && current > 0
          ? Math.min(LOG_STEPS, Math.max(0, ((Math.log10(current / anchor) + 1) * LOG_STEPS) / 2))
          : LOG_STEPS / 2
      slider = (
        <input
          type="range"
          aria-label={`${label} 슬라이더`}
          aria-valuetext={value}
          min={0}
          max={LOG_STEPS}
          step={1}
          value={pos}
          onChange={(e) => {
            const v = toValue(Number(e.target.value))
            write(scale.integer ? String(Math.max(1, Math.round(v))) : tidy(v))
          }}
        />
      )
    } else {
      slider = (
        <input
          type="range"
          aria-label={`${label} 슬라이더`}
          min={-10}
          max={10}
          step={scale.integer ? 1 : 0.1}
          value={Number.isFinite(current) ? current : 0}
          onChange={(e) => write(tidy(Number(e.target.value)))}
        />
      )
    }
  }

  return (
    <label className="field">
      {label}
      <input value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      {slider}
    </label>
  )
}

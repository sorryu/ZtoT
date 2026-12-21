import { useEffect, useMemo, useState } from 'react'
import AnimationView from '../components/AnimationView.tsx'
import EChart from '../components/EChart.tsx'
import NumberField from '../components/NumberField.tsx'
import Tex from '../components/Tex.tsx'
import { ApiError, analyze, animate, infer, parse } from '../services/api.ts'
import type {
  AnalysisRequest,
  AnalysisResponse,
  AnimationResponse,
  ApiErrorBody,
  Check,
  ConjugateRole,
  DerivedKey,
  ParameterRoles,
  ParameterUnit,
  Parameters,
  PhysicalUnits,
  QuantityKey,
  TemperatureVariable,
} from '../types/api.ts'

interface Example {
  name: string
  latex: string
  variable: TemperatureVariable
  params: Record<string, string>
  temperature: string
}

interface RequestResult<T> {
  request: AnalysisRequest
  data: T
}

// M5 예제 입력. MVP 학생 시나리오 점검 표의 Z.
const EXAMPLES: Example[] = [
  {
    name: '이준위계',
    latex: '1 + e^{-\\beta \\epsilon}',
    variable: 'beta',
    params: { epsilon: '1' },
    temperature: '1',
  },
  {
    name: '양자 조화진동자',
    latex: '\\frac{1}{2\\sinh(\\beta\\hbar\\omega/2)}',
    variable: 'beta',
    params: { hbar: '1', omega: '1' },
    temperature: '1',
  },
  {
    name: '고전 이상기체',
    latex: '\\frac{V^N}{N!} \\left(\\frac{2\\pi m}{\\beta h^2}\\right)^{3N/2}',
    variable: 'beta',
    params: { V: '1', N: '50', m: '1', h: '1' },
    temperature: '1',
  },
  {
    name: 'N개 독립 스핀 (상자성체)',
    latex: '(2\\cosh(\\beta\\mu B))^N',
    variable: 'beta',
    params: { mu: '1', B: '1', N: '20' },
    temperature: '1',
  },
  {
    name: '아인슈타인 고체',
    latex: '\\left(\\frac{1}{2\\sinh(\\beta\\epsilon/2)}\\right)^{3N}',
    variable: 'beta',
    params: { epsilon: '1', N: '10' },
    temperature: '1',
  },
  {
    name: '1차원 이징 (N 스핀 고리)',
    latex: '(2\\cosh(\\beta J))^N + (2\\sinh(\\beta J))^N',
    variable: 'beta',
    params: { J: '1', N: '8' },
    temperature: '1',
  },
  {
    name: '조화진동자 (합으로 입력)',
    latex: '\\sum_{n=0}^{\\infty} e^{-\\beta\\hbar\\omega(n+1/2)}',
    variable: 'beta',
    params: { hbar: '1', omega: '1' },
    temperature: '1',
  },
]

const QUANTITIES: { key: QuantityKey; label: string; tex: string; unit: string }[] = [
  { key: 'f', label: '자유에너지', tex: 'F', unit: '에너지 단위' },
  { key: 'u', label: '내부에너지', tex: 'U', unit: '에너지 단위' },
  { key: 's', label: '엔트로피', tex: 'S', unit: '무차원' },
  { key: 'cv', label: '열용량', tex: 'C_V', unit: '무차원' },
]

// 개수를 뜻하는 파라미터(N, N_A, n …). 슬라이더가 정수로만 움직인다.
const COUNT_NAME = /^[Nn](_.*)?$/
const UNIT_OPTIONS: [string, string, string[]][] = [
  ['dimensionless', '무차원', ['1']],
  ['energy', '에너지', ['J', 'eV', 'meV', 'K', 'cm⁻¹']],
  ['temperature', '온도', ['K']],
  ['volume', '부피', ['m³', 'L', 'cm³']],
  ['pressure', '압력', ['Pa', 'kPa', 'bar']],
  ['mass', '질량', ['kg', 'g']],
  ['amount', '물질량', ['mol', 'mmol']],
  ['density', '질량 밀도', ['kg/m³', 'g/cm³']],
  ['molar_density', '몰 밀도', ['mol/m³', 'mol/L']],
  ['molar_energy', '몰 에너지', ['J/mol', 'kJ/mol']],
  ['molar_mass', '몰질량', ['kg/mol', 'g/mol']],
  ['length', '길이', ['m', 'cm', 'nm']],
  ['action', '작용량', ['J·s']],
  ['frequency', '진동수', ['Hz', 's⁻¹']],
  ['magnetic_field', '자기장', ['T']],
  ['magnetic_moment', '자기 모멘트', ['J/T']],
  ['boltzmann_constant', '볼츠만 상수', ['J/K']],
]
const BASIS_LABELS = {
  total: '총량',
  particle: '입자당',
  mole: '몰당',
  mass: '질량당',
  intensive: '세기량',
}

const CONJUGATE_LABELS: Record<ConjugateRole, string> = {
  pressure: '압력',
  chemical_potential: '화학 퍼텐셜',
  magnetization: '자화',
  tension: '장력',
}

const DERIVED_LABELS: Record<DerivedKey, string> = {
  g: '깁스 자유 에너지',
  h: '엔탈피',
  kappa_t: '등온 압축률',
  cp: '정압 열용량',
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms)
    return () => clearTimeout(id)
  }, [value, ms])
  return v
}

function ErrorBox({ error }: { error: ApiErrorBody['error'] }) {
  return (
    <div className="error">
      <strong>{error.message}</strong> <code>{error.code}</code>
      {error.details && (
        <ul>
          {error.details.map((d, i) => (
            <li key={i}>
              {d.position !== null && `위치 ${d.position}: `}
              {d.reason}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const CHECK_MARK: Record<Check['status'], string> = { pass: '✓', fail: '✗', skip: '–' }

/** 서버 점검 결과. pass·fail은 늘 보이고, skip은 "건너뜀 n개"로 접어 둔다. 자세한 값은 title로. */
function CheckBadges({ checks }: { checks: Check[] }) {
  const [showSkipped, setShowSkipped] = useState(false)
  const shown = checks.filter((c) => c.status !== 'skip')
  const skipped = checks.filter((c) => c.status === 'skip')
  const badge = (c: Check) => (
    <span
      key={c.code}
      className={`check-badge check-${c.status}`}
      title={c.detail}
      aria-label={`${c.label}: ${
        c.status === 'pass' ? '통과' : c.status === 'fail' ? '실패' : '건너뜀'
      } — ${c.detail}`}
    >
      {CHECK_MARK[c.status]} {c.label}
    </span>
  )
  return (
    <div className="check-row">
      {shown.map(badge)}
      {showSkipped && skipped.map(badge)}
      {skipped.length > 0 && (
        <button
          type="button"
          className="check-badge check-skip check-toggle"
          onClick={() => setShowSkipped((v) => !v)}
          aria-expanded={showSkipped}
        >
          {showSkipped ? '건너뜀 접기' : `건너뜀 ${skipped.length}개`}
        </button>
      )}
    </div>
  )
}

function toError(e: unknown): ApiErrorBody['error'] | null {
  if (e instanceof DOMException && e.name === 'AbortError') return null
  if (e instanceof ApiError) return e.body
  return { code: 'client-error', message: String(e) }
}

/**
 * 곡선의 최댓값이 양 끝점이 아닌 안쪽에 있으면 그 점. 상수 곡선의 반올림 흔들림에 찍히지 않도록
 * 최댓값이 양 끝값보다 곡선 폭(최대 − 최소)의 1% 이상 커야 봉우리로 본다.
 */
function interiorMax(xs: number[], ys: number[]): { t: number; y: number } | null {
  if (ys.length < 3) return null
  let i = 0
  let lo = Infinity
  for (let k = 0; k < ys.length; k++) {
    if (!Number.isFinite(ys[k])) return null
    if (ys[k] > ys[i]) i = k
    lo = Math.min(lo, ys[k])
  }
  const width = ys[i] - lo
  // 폭이 값 크기의 1e-6보다 작으면 사실상 상수 곡선이다.
  if (i === 0 || i === ys.length - 1 || width <= 1e-6 * Math.abs(ys[i])) return null
  const margin = 0.01 * width
  if (ys[i] - ys[0] < margin || ys[i] - ys[ys.length - 1] < margin) return null
  return { t: xs[i], y: ys[i] }
}

function fmt(x: number): string {
  return Math.abs(x) >= 1e5 || (x !== 0 && Math.abs(x) < 1e-4) ? x.toExponential(5) : x.toFixed(6)
}

function ThermoCurve({
  grid,
  values,
  temperature,
  unit,
  peak = false,
  temperatureUnit,
}: {
  grid: number[]
  values: (number | null)[]
  temperature: number
  unit: string
  peak?: boolean
  temperatureUnit?: string
}) {
  const max = peak ? interiorMax(grid, values as number[]) : null
  // ECharts는 SI 값(예: 1e-24 J/K)처럼 아주 작거나 큰 값에서 축 눈금을 못 잡는다.
  // 그래프에 넣는 값만 10의 거듭제곱으로 나누고 축 이름에 배율을 적는다.
  const largest = Math.max(
    0,
    ...values.map((v) => (v !== null && Number.isFinite(v) ? Math.abs(v) : 0)),
  )
  const exponent =
    largest > 0 && (largest < 1e-3 || largest >= 1e6) ? Math.floor(Math.log10(largest)) : 0
  const factor = 10 ** exponent
  return (
    <EChart
      height={200}
      option={{
        grid: { left: 56, right: 16, top: 16, bottom: 36 },
        tooltip: { trigger: 'axis' },
        xAxis: {
          type: 'value',
          name: temperatureUnit ? `T (${temperatureUnit})` : 'T',
          min: 'dataMin',
          max: 'dataMax',
        },
        yAxis: {
          type: 'value',
          name: exponent ? `${unit} (×10^${exponent})` : unit,
          scale: true,
        },
        series: [
          {
            type: 'line',
            showSymbol: false,
            data: grid.map((t, i) => [t, values[i] === null ? null : values[i]! / factor]),
            markLine:
              Number.isFinite(temperature) &&
              temperature >= grid[0] &&
              temperature <= grid[grid.length - 1]
                ? {
                    symbol: 'none',
                    silent: true,
                    data: [{ xAxis: temperature }],
                    label: { formatter: 'T' },
                  }
                : undefined,
            markPoint: max
              ? {
                  symbolSize: 10,
                  symbol: 'circle',
                  data: [{ coord: [max.t, max.y / factor] }],
                  label: {
                    position: 'right',
                    fontSize: 11,
                    formatter: `최대 C_V = ${max.y.toPrecision(4)}, T = ${max.t.toPrecision(3)}`,
                  },
                }
              : undefined,
          },
        ],
      }}
    />
  )
}

function ConjugateResults({
  analysis,
  temperature,
}: {
  analysis: AnalysisResponse
  temperature: number
}) {
  const rows = (analysis.conjugates ?? []).map((item) => ({
    ...item,
    key: item.parameter,
    label: CONJUGATE_LABELS[item.role],
  }))
  const derived = Object.entries(analysis.derived ?? {}).map(([key, item]) => ({
    ...item,
    key,
    parameter: '—',
    label: DERIVED_LABELS[key as DerivedKey],
  }))
  if (!rows.length && !derived.length) return null

  return (
    <div className="conjugate-results">
      <h3 id="conjugate-heading">상태방정식·공액량</h3>
      <div
        className="conjugate-table"
        role="region"
        aria-labelledby="conjugate-heading"
        tabIndex={0}
      >
        <table>
          <thead>
            <tr>
              <th scope="col">열역학량</th>
              <th scope="col">파라미터</th>
              <th scope="col">식</th>
              <th scope="col">현재 값</th>
            </tr>
          </thead>
          <tbody>
            {[...rows, ...derived].map((item) => (
              <tr key={`${item.parameter}/${item.key}`}>
                <th scope="row">{item.label}</th>
                <td>{item.parameter}</td>
                <td>
                  <Tex latex={`${item.label_latex} = ${item.expression_latex}`} />
                </td>
                <td>
                  {fmt(item.value)} {item.unit}{' '}
                  {item.basis && BASIS_LABELS[item.basis as keyof typeof BASIS_LABELS]}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {analysis.curves.p && (
        <div role="img" aria-label="온도에 따른 압력 곡선">
          <ThermoCurve
            grid={analysis.curves.temperature}
            values={analysis.curves.p}
            temperature={temperature}
            unit={analysis.units ? 'P (Pa)' : 'P'}
            temperatureUnit={analysis.units?.temperature}
          />
        </div>
      )}
    </div>
  )
}

export default function HomePage() {
  const [latex, setLatex] = useState(EXAMPLES[0].latex)
  const [variable, setVariable] = useState<TemperatureVariable>(EXAMPLES[0].variable)
  const [paramValues, setParamValues] = useState<Record<string, string>>(EXAMPLES[0].params)
  const [parameterRoles, setParameterRoles] = useState<ParameterRoles>({})
  const [physical, setPhysical] = useState(false)
  const [parameterUnits, setParameterUnits] = useState<Record<string, ParameterUnit>>({})
  const [basis, setBasis] = useState<PhysicalUnits['basis']>('total')
  const [basisInputs, setBasisInputs] = useState<Record<string, string>>({})
  const [reference, setReference] = useState('')
  const [temperature, setTemperature] = useState(EXAMPLES[0].temperature)
  const [rangeMin, setRangeMin] = useState('')
  const [rangeMax, setRangeMax] = useState('')

  const [preview, setPreview] = useState<{ latex: string; params: string[] } | null>(null)
  const [parseError, setParseError] = useState<ApiErrorBody['error'] | null>(null)
  const [analysisResult, setAnalysis] = useState<RequestResult<AnalysisResponse> | null>(null)
  const [analysisError, setAnalysisError] = useState<ApiErrorBody['error'] | null>(null)
  const [animationResult, setAnimation] = useState<RequestResult<AnimationResponse> | null>(null)
  const [animationKey, setAnimationKey] = useState(0)
  const [animationError, setAnimationError] = useState<ApiErrorBody['error'] | null>(null)
  const [loading, setLoading] = useState(false)
  const analysis = analysisResult?.data
  const animation = animationResult?.request === analysisResult?.request ? animationResult : null

  const [description, setDescription] = useState('')
  const [inferring, setInferring] = useState(false)
  const [inferNote, setInferNote] = useState<string | null>(null)
  const [inferError, setInferError] = useState<ApiErrorBody['error'] | null>(null)

  // 1) 식 미리보기와 파라미터 목록
  const debouncedLatex = useDebounced(latex, 300)
  useEffect(() => {
    const ctrl = new AbortController()
    const params: Parameters = Object.fromEntries(Object.keys(paramValues).map((k) => [k, null]))
    // 아직 모르는 기호는 파라미터로 받아들이도록, 선언되지 않은 기호 오류면 그 이름을 더해 다시 묻는다.
    const run = async (p: Parameters, depth: number): Promise<void> => {
      try {
        const r = await parse(debouncedLatex, variable, p, ctrl.signal)
        setPreview({ latex: r.expression_latex, params: r.variables.parameters })
        setParseError(null)
      } catch (e) {
        const err = toError(e)
        if (!err) return
        if (err.code === 'undeclared-variable' && err.details && depth < 2) {
          const more = { ...p }
          for (const d of err.details) more[d.reason] = null
          return run(more, depth + 1)
        }
        setPreview(null)
        setParseError(err)
      }
    }
    void run(params, 0)
    return () => ctrl.abort()
    // paramValues의 키만 쓴다. 값이 바뀔 때마다 미리보기를 다시 부르지 않는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedLatex, variable])

  const paramNames = useMemo(() => preview?.params ?? [], [preview])

  // 2) 분석 + 애니메이션 (입력이 바뀌면 자동으로 다시 계산)
  const request = useMemo(() => {
    if (!preview) return null
    const parameters: Parameters = {}
    for (const name of paramNames) {
      const v = Number(paramValues[name])
      if (paramValues[name] === undefined || paramValues[name].trim() === '' || !Number.isFinite(v))
        return null
      parameters[name] = v
    }
    const t = Number(temperature)
    if (temperature.trim() === '' || !Number.isFinite(t)) return null
    const lo = Number(rangeMin)
    const hi = Number(rangeMax)
    const range =
      rangeMin !== '' && rangeMax !== '' && Number.isFinite(lo) && Number.isFinite(hi)
        ? { min: lo, max: hi, points: 200 }
        : undefined
    return {
      partition_function: debouncedLatex,
      temperature_variable: variable,
      parameters,
      temperature: t,
      ...(range ? { temperature_range: range } : {}),
      ...(physical
        ? {
            units: {
              mode: 'physical' as const,
              parameters: Object.fromEntries(
                paramNames.flatMap((name) =>
                  parameterUnits[name] ? [[name, parameterUnits[name]]] : [],
                ),
              ),
              basis,
              ...Object.fromEntries(
                Object.entries(basisInputs).flatMap(([key, value]) =>
                  value.trim() && Number.isFinite(Number(value)) ? [[key, Number(value)]] : [],
                ),
              ),
              ...(reference.trim() ? { reference_state: reference.trim() } : {}),
            },
          }
        : {}),
    }
  }, [
    preview,
    paramNames,
    paramValues,
    temperature,
    rangeMin,
    rangeMax,
    debouncedLatex,
    variable,
    physical,
    parameterUnits,
    basis,
    basisInputs,
    reference,
  ])
  const debouncedRequest = useDebounced(request, 400)
  const debouncedRoles = useDebounced(parameterRoles, 400)
  // 값이 비었거나 숫자가 아닌 입력칸. 이때는 계산 요청이 나가지 않으므로 이전 결과를 숨기고 알린다.
  const missing = useMemo(() => {
    if (!preview) return []
    const bad = paramNames.filter((n) => {
      const raw = paramValues[n]
      return raw === undefined || raw.trim() === '' || !Number.isFinite(Number(raw))
    })
    if (temperature.trim() === '' || !Number.isFinite(Number(temperature))) bad.push('온도 T')
    return bad
  }, [preview, paramNames, paramValues, temperature])
  const showResult = request !== null

  useEffect(() => {
    if (!debouncedRequest) return
    const ctrl = new AbortController()
    setLoading(true)
    const roles = Object.fromEntries(
      Object.entries(debouncedRoles).filter(([key]) =>
        Object.hasOwn(debouncedRequest.parameters, key),
      ),
    )
    analyze(
      {
        ...debouncedRequest,
        ...(Object.keys(roles).length ? { parameter_roles: roles } : {}),
      },
      ctrl.signal,
    )
      .then((r) => {
        setAnalysis({ request: debouncedRequest, data: r })
        setAnalysisError(null)
      })
      .catch((e) => {
        const err = toError(e)
        if (err) {
          setAnalysis(null)
          setAnalysisError(err)
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false)
      })
    return () => ctrl.abort()
  }, [debouncedRequest, debouncedRoles])

  useEffect(() => {
    if (!debouncedRequest) return
    const ctrl = new AbortController()
    // M4는 별개 요청이다. 실패해도 M1~M3 결과는 그대로 보인다.
    const { partition_function, temperature_variable, parameters, temperature, units } =
      debouncedRequest
    animate(
      { partition_function, temperature_variable, parameters, temperature, units },
      ctrl.signal,
    )
      .then((r) => {
        setAnimation({ request: debouncedRequest, data: r })
        setAnimationKey((k) => k + 1)
        setAnimationError(null)
      })
      .catch((e) => {
        const err = toError(e)
        if (err) {
          setAnimation(null)
          setAnimationError(err)
        }
      })
    return () => ctrl.abort()
  }, [debouncedRequest])

  const loadExample = (ex: Example) => {
    setPhysical(false)
    setParameterUnits({})
    setLatex(ex.latex)
    setVariable(ex.variable)
    setParamValues(ex.params)
    setParameterRoles({})
    setTemperature(ex.temperature)
    setRangeMin('')
    setRangeMax('')
  }

  // 말로 쓴 설명에서 LLM이 Z를 추론해 입력칸을 채운다. 검증은 기존 미리보기(parse)가 맡는다.
  const runInfer = async () => {
    if (!description.trim() || inferring) return
    setInferring(true)
    setInferError(null)
    setInferNote(null)
    try {
      const r = await infer(description)
      if (r.partition_function === null) {
        setInferNote(`Z를 추론하지 못했습니다: ${r.system}`)
        return
      }
      setLatex(r.partition_function)
      setPhysical(false)
      setParameterUnits({})
      setVariable(r.temperature_variable ?? 'beta')
      setParamValues(
        Object.fromEntries(Object.entries(r.parameters ?? {}).map(([k, v]) => [k, String(v)])),
      )
      setParameterRoles({})
      setTemperature(String(r.temperature ?? 1))
      setRangeMin('')
      setRangeMax('')
      setInferNote(`추론한 계: ${r.system} — 아래 식을 확인하세요.`)
    } catch (e) {
      setInferError(toError(e))
    } finally {
      setInferring(false)
    }
  }

  const currentT = Number(temperature)
  const changeRole = (name: string, role: ParameterRoles[string] | 'auto') => {
    setParameterRoles((previous) => {
      const next = { ...previous }
      if (role === 'pressure') {
        for (const parameter of Object.keys(next)) {
          if (next[parameter] === 'pressure') delete next[parameter]
        }
      }
      if (role === 'auto') delete next[name]
      else next[name] = role
      return next
    })
  }

  return (
    <main>
      <header>
        <h1>ZtoT</h1>
        <p className="subtitle">분배함수 Z를 입력하면 F·U·S·Cv와 대표 시스템을 보여 줍니다.</p>
      </header>

      <section className="card">
        <label className="field">
          말로 설명하기 (LLM이 Z를 추론)
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) void runInfer()
            }}
            rows={2}
            maxLength={500}
            placeholder="예: 에너지 준위가 0, ε, 2ε인 입자 하나"
          />
        </label>
        <div className="row">
          <button
            type="button"
            onClick={() => void runInfer()}
            disabled={inferring || !description.trim()}
          >
            {inferring ? '추론 중…' : 'Z 추론'}
          </button>
          {inferNote && <span>{inferNote}</span>}
        </div>
        {inferError && <ErrorBox error={inferError} />}
      </section>

      <section className="card">
        <label className="field">
          예제
          <select
            onChange={(e) => {
              const ex = EXAMPLES[Number(e.target.value)]
              if (ex) loadExample(ex)
            }}
            defaultValue="0"
          >
            {EXAMPLES.map((ex, i) => (
              <option key={ex.name} value={i}>
                {ex.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          분배함수 Z (LaTeX)
          <textarea
            value={latex}
            onChange={(e) => setLatex(e.target.value)}
            rows={2}
            maxLength={500}
            spellCheck={false}
          />
        </label>
        <label className="field">
          단위 모드
          <select
            value={physical ? 'physical' : 'reduced'}
            onChange={(e) => setPhysical(e.target.value === 'physical')}
          >
            <option value="reduced">축약 단위 (k_B = 1)</option>
            <option value="physical">물리 단위 (SI)</option>
          </select>
        </label>
        <div className="row">
          <label className="field">
            온도 변수
            <select
              value={variable}
              onChange={(e) => setVariable(e.target.value as TemperatureVariable)}
            >
              <option value="beta">{physical ? 'β (= 1/(k_B T))' : 'β (= 1/T)'}</option>
              <option value="T">T</option>
            </select>
          </label>
          <NumberField
            label={physical ? '온도 T (K)' : '온도 T'}
            value={temperature}
            onChange={setTemperature}
            scale={
              analysis
                ? {
                    kind: 'linear',
                    min: analysis.meta.temperature_range.min,
                    max: analysis.meta.temperature_range.max,
                  }
                : null
            }
          />
          <label className="field">
            곡선 T 최소 {physical && '(K)'}
            <input
              value={rangeMin}
              placeholder={analysis ? String(analysis.meta.temperature_range.min) : '자동'}
              onChange={(e) => setRangeMin(e.target.value)}
            />
          </label>
          <label className="field">
            곡선 T 최대 {physical && '(K)'}
            <input
              value={rangeMax}
              placeholder={analysis ? String(analysis.meta.temperature_range.max) : '자동'}
              onChange={(e) => setRangeMax(e.target.value)}
            />
          </label>
        </div>
        {physical && (
          <div className="row">
            <label className="field">
              결과 기준
              <select
                value={basis}
                onChange={(e) => setBasis(e.target.value as PhysicalUnits['basis'])}
              >
                {Object.entries(BASIS_LABELS)
                  .filter(([key]) => key !== 'intensive')
                  .map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
              </select>
            </label>
            {basis !== 'total' &&
              Object.entries({
                particle_count: '입자 수',
                amount_mol: '물질량 (mol)',
                mass_kg: '질량 (kg)',
                molar_mass_kg_per_mol: '몰질량 (kg/mol)',
              }).map(([key, label]) => (
                <label className="field" key={key}>
                  {label}
                  <input
                    type="number"
                    min="0"
                    step="any"
                    placeholder="선택"
                    value={basisInputs[key] ?? ''}
                    onChange={(e) => setBasisInputs({ ...basisInputs, [key]: e.target.value })}
                  />
                </label>
              ))}
            <label className="field">
              정규화·기준 상태
              <input
                maxLength={500}
                placeholder="선택"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
              />
            </label>
          </div>
        )}
        {paramNames.length > 0 && (
          <div className="row">
            {paramNames.map((name) => (
              <div className="field" key={name}>
                <NumberField
                  label={name}
                  value={paramValues[name] ?? ''}
                  placeholder="값"
                  onChange={(v) => setParamValues((prev) => ({ ...prev, [name]: v }))}
                  scale={{ kind: 'auto', integer: COUNT_NAME.test(name) }}
                />
                {physical && (
                  <select
                    aria-label={`${name}의 차원과 단위`}
                    value={
                      parameterUnits[name]
                        ? `${parameterUnits[name].dimension}|${parameterUnits[name].unit}`
                        : ''
                    }
                    onChange={(e) => {
                      const [dimension, unit] = e.target.value.split('|')
                      const next = { ...parameterUnits }
                      if (dimension && unit) next[name] = { dimension, unit }
                      else delete next[name]
                      setParameterUnits(next)
                    }}
                  >
                    <option value="">차원과 단위 선택</option>
                    {UNIT_OPTIONS.map(([dimension, label, choices]) => (
                      <optgroup key={dimension} label={label}>
                        {choices.map((unit) => (
                          <option key={unit} value={`${dimension}|${unit}`}>
                            {unit}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                )}
                <select
                  aria-label={`${name}의 공액량`}
                  value={Object.hasOwn(parameterRoles, name) ? parameterRoles[name] : 'auto'}
                  onChange={(e) =>
                    changeRole(name, e.target.value as ParameterRoles[string] | 'auto')
                  }
                >
                  <option value="auto">공액량 자동</option>
                  {Object.entries(CONJUGATE_LABELS).map(([role, label]) => (
                    <option key={role} value={role}>
                      {label}
                    </option>
                  ))}
                  <option value="none">공액량 없음</option>
                </select>
              </div>
            ))}
          </div>
        )}
        <div className="preview">
          {preview && (
            <>
              <Tex latex={`Z = ${preview.latex}`} block />
            </>
          )}
          {parseError && <ErrorBox error={parseError} />}
          {missing.length > 0 && (
            <p className="warning">값을 넣으면 계산합니다: {missing.join(', ')}</p>
          )}
        </div>
      </section>

      {showResult && analysisError && <ErrorBox error={analysisError} />}

      {showResult && analysis && (
        <section className={loading ? 'card stale' : 'card'}>
          <h2>
            열역학량 (T = {temperature}
            {analysis.units && ' K'})
          </h2>
          {analysis.checks && analysis.checks.length > 0 && (
            <CheckBadges checks={analysis.checks} />
          )}
          <div className="grid">
            {QUANTITIES.map((q) => (
              <div className="quantity" key={q.key}>
                <div className="q-head">
                  <span>{q.label}</span>
                  <Tex
                    latex={`${q.tex} = ${fmt(analysis.thermodynamics[q.key].value).replace(/e([+-]?\d+)$/, '\\times 10^{$1}')}`}
                  />
                  {analysis.thermodynamics[q.key].unit && (
                    <span>
                      {analysis.thermodynamics[q.key].unit}{' '}
                      {
                        BASIS_LABELS[
                          analysis.thermodynamics[q.key].basis as keyof typeof BASIS_LABELS
                        ]
                      }
                    </span>
                  )}
                  {!analysis.units && analysis.thermodynamics[q.key].per_particle !== undefined && (
                    <span className="muted">
                      입자당 {fmt(analysis.thermodynamics[q.key].per_particle!)}
                    </span>
                  )}
                </div>
                <div className="q-expr">
                  <Tex
                    latex={`${q.tex} = ${analysis.thermodynamics[q.key].expression_latex}`}
                    block
                  />
                </div>
                <ThermoCurve
                  grid={analysis.curves.temperature}
                  values={analysis.curves[q.key]}
                  temperature={currentT}
                  unit={analysis.thermodynamics[q.key].unit ?? q.unit}
                  temperatureUnit={analysis.units?.temperature}
                  peak={q.key === 'cv'}
                />
              </div>
            ))}
          </div>
          <p className="assumption">
            가정: 정준 앙상블 ·{' '}
            <Tex
              latex={
                analysis.units
                  ? `k_B = ${analysis.units.constants.k_B.toPrecision(7).replace(/e([+-]?\d+)$/, '\\times 10^{$1}')}\\,\\mathrm{J/K},\\ \\beta = 1/(k_B T)`
                  : 'k_B = 1'
              }
            />{' '}
            · 에너지 원점과 겹침수는 입력한 Z 그대로 ·{' '}
            <Tex latex="U = -\partial \ln Z / \partial \beta" />, <Tex latex="F = -\ln Z / \beta" />
            , <Tex latex="S = \beta (U - F)" />, <Tex latex="C_V = \partial U / \partial T" />
          </p>
          <ConjugateResults analysis={analysis} temperature={currentT} />
          {analysis.warnings.map((w) => (
            <p className="warning" key={w.code}>
              {w.message}
            </p>
          ))}
        </section>
      )}

      {showResult && analysis && (
        <section className="card">
          <h2>대표 시스템</h2>
          <p>
            인식한 유형: <strong>{describe(analysis.recognition)}</strong>
          </p>
          {analysis.model && (
            <div className="model">
              <p>
                추론한 계: <strong>{analysis.model.label}</strong>
              </p>
              <p className="muted">{analysis.model.description}</p>
            </div>
          )}
          {animationError && <ErrorBox error={animationError} />}
          {animation?.data.meta.energy_over_k_b_unit && <p>표본 에너지 E/k_B의 단위는 K입니다.</p>}
          {animation && (
            <AnimationView
              key={animationKey}
              data={animation.data}
              recognition={analysis.recognition}
              fetchMore={(seed) => {
                const { partition_function, temperature_variable, parameters, temperature, units } =
                  animation.request
                return animate(
                  { partition_function, temperature_variable, parameters, temperature, units },
                  undefined,
                  seed,
                ).then((r) => r.animation.frames)
              }}
            />
          )}
        </section>
      )}
    </main>
  )
}

function describe(rec: AnalysisResponse['recognition']): string {
  switch (rec.type) {
    case 'A':
      return `A — 에너지 준위 ${rec.inferred.levels.length}개`
    case 'B':
      return `B — 이차 자유도 f = ${rec.inferred.degrees_of_freedom}`
    case 'C': {
      const s = rec.inferred.single_particle
      const single =
        s.type === 'A'
          ? `준위 ${s.inferred.levels.length}개`
          : s.type === 'B'
            ? `이차 자유도 f = ${s.inferred.degrees_of_freedom}`
            : '추론 불가'
      return `C — 독립 입자 ${rec.inferred.particle_count}개 (단일 입자: ${single})`
    }
    default:
      return '추론할 수 없음'
  }
}

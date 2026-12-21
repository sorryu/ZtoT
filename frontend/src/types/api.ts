// 공개 API(`/api/v1/...`)의 요청·응답 타입. 근거: 설계 문서의 Request / Response Schema.

export type TemperatureVariable = 'T' | 'beta'
export type Parameters = Record<string, number | null>

export interface TemperatureRange {
  min: number
  max: number
  points: number
}

export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details?: { position: number | null; reason: string }[]
  }
}

export interface Warning {
  code: string
  message: string
}

export interface Variables {
  temperature: TemperatureVariable
  parameters: string[]
}

export interface ParseResponse {
  expression_latex: string
  variables: Variables
  warnings: Warning[]
}

export type QuantityKey = 'f' | 'u' | 's' | 'cv'
export type ConjugateRole = 'pressure' | 'chemical_potential' | 'magnetization' | 'tension'
export type ParameterRoles = Record<string, ConjugateRole | 'none'>
export type DerivedKey = 'g' | 'h' | 'kappa_t' | 'cp'

export interface ParameterUnit {
  dimension: string
  unit: string
}

export interface PhysicalUnits {
  mode: 'physical'
  parameters: Record<string, ParameterUnit>
  basis: 'total' | 'particle' | 'mole' | 'mass'
  particle_count?: number
  amount_mol?: number
  mass_kg?: number
  molar_mass_kg_per_mol?: number
  reference_state?: string
}

export interface EquationValue {
  label_latex: string
  expression_latex: string
  value: number
  unit?: string
  basis?: string
}

export interface Conjugate extends EquationValue {
  parameter: string
  role: ConjugateRole
}

export interface ThermodynamicValue {
  expression_latex: string
  value: number
  /** 입자 수 N을 인식한 경우(유형 C) 값/N */
  per_particle?: number
  method: string
  unit?: string
  basis?: string
}

export interface LevelEnergy {
  energy: number
  degeneracy: number
}

export type SingleInferred =
  | { type: 'A'; inferred: { levels: LevelEnergy[] } }
  | { type: 'B'; inferred: { degrees_of_freedom: number } }
  | { type: 'none'; inferred: null }

export type Recognition =
  | { type: 'A'; inferred: { levels: LevelEnergy[] }; notice: string }
  | { type: 'B'; inferred: { degrees_of_freedom: number }; notice: string }
  | {
      type: 'C'
      inferred: { particle_count: number; single_particle: SingleInferred }
      notice: string
    }
  | { type: 'none'; inferred: null; notice: null }

/** Z와 맞는 계 하나(형태 목록 맞추기). 같은 Z를 갖는 다른 계도 있을 수 있다. */
export interface InferredModel {
  id:
    | 'ising-1d'
    | 'paramagnet'
    | 'oscillators'
    | 'ideal-gas'
    | 'levels'
    | 'quadratic'
    | 'energy-approx'
  label: string
  description: string
  parameters: Record<string, unknown>
}

export interface AnalysisResponse {
  parse: { expression_latex: string; variables: Variables }
  thermodynamics: Record<QuantityKey, ThermodynamicValue>
  curves: Record<QuantityKey | 'temperature', number[]> & { p?: (number | null)[] }
  conjugates?: Conjugate[]
  derived?: Partial<Record<DerivedKey, EquationValue>>
  recognition: Recognition
  model: InferredModel
  warnings: Warning[]
  /** 열역학 일관성·극한 자동 점검. 옛 서버 응답에는 없을 수 있다. */
  checks?: Check[]
  units?: {
    mode: 'physical'
    temperature: 'K'
    representative_energy: 'K'
    /** 계산에 쓴 SI 상수값(k_B·h·c·N_A). 덮어쓴 값이 있으면 그 값. */
    constants: Record<'k_B' | 'h' | 'c' | 'N_A', number>
  }
  meta: { temperature_range: TemperatureRange; app_version: string }
}

export interface Check {
  code: string
  label: string
  status: 'pass' | 'fail' | 'skip'
  detail: string
}

export interface Frame {
  energy: number
  level_counts?: number[]
  mode_energies?: number[]
  particle_energies?: number[]
  /** 배제 부피 기체: 위치에너지(상수)를 뺀 운동에너지 */
  kinetic_energy?: number
  spins?: number[]
}

/** 그림에 필요한 계의 값. collide(부딪치는 기체)일 때 점유율과 차원. */
export interface AnimationParams {
  packing?: number
  dimensions?: number
}

export interface AnimationResponse {
  verification: {
    mean_energy: number
    u: number
    standard_error: number
    passed: boolean
  } | null
  animation: {
    available: boolean
    reason: string | null
    kind: 'levels' | 'modes' | 'particles' | 'energy' | 'spins' | null
    layout?: 'ring' | 'grid' | 'collide' | null
    params?: AnimationParams | null
    frames: Frame[]
  }
  warnings: Warning[]
  meta: { seed: number; app_version: string; energy_over_k_b_unit?: 'K' }
}

export interface AnalysisRequest {
  partition_function: string
  temperature_variable: TemperatureVariable
  parameters: Parameters
  temperature: number
  temperature_range?: TemperatureRange
  parameter_roles?: ParameterRoles
  units?: PhysicalUnits
}

/** 자연어 → Z 추론 결과. partition_function이 null이면 물리계로 해석하지 못한 것이다(이유는 system). */
export interface InferResponse {
  partition_function: string | null
  temperature_variable?: TemperatureVariable
  parameters?: Record<string, number>
  temperature?: number
  system: string
}

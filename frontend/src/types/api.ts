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

export interface ThermodynamicValue {
  expression_latex: string
  value: number
  method: string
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

export interface AnalysisResponse {
  parse: { expression_latex: string; variables: Variables }
  thermodynamics: Record<QuantityKey, ThermodynamicValue>
  curves: Record<QuantityKey | 'temperature', number[]>
  recognition: Recognition
  warnings: Warning[]
  meta: { temperature_range: TemperatureRange; app_version: string }
}

export interface Frame {
  energy: number
  level_counts?: number[]
  mode_energies?: number[]
  particle_energies?: number[]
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
    kind: 'levels' | 'modes' | 'particles' | 'energy' | null
    frames: Frame[]
  }
  warnings: Warning[]
  meta: { seed: number; app_version: string }
}

export interface AnalysisRequest {
  partition_function: string
  temperature_variable: TemperatureVariable
  parameters: Parameters
  temperature: number
  temperature_range?: TemperatureRange
}

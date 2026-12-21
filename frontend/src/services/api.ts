import type {
  AnalysisRequest,
  AnalysisResponse,
  AnimationResponse,
  ApiErrorBody,
  InferResponse,
  Parameters,
  ParseResponse,
  TemperatureVariable,
} from '../types/api.ts'

export class ApiError extends Error {
  readonly body: ApiErrorBody['error']

  constructor(body: ApiErrorBody['error']) {
    super(body.message)
    this.body = body
  }
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError({ code: 'network-error', message: '서버에 연결할 수 없습니다.' })
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const err = (data as ApiErrorBody | null)?.error
    throw new ApiError(err ?? { code: 'internal-error', message: `서버 오류 (${res.status})` })
  }
  return data as T
}

export function parse(
  partition_function: string,
  temperature_variable: TemperatureVariable,
  parameters: Parameters,
  signal?: AbortSignal,
) {
  return post<ParseResponse>(
    '/partition-functions/parse',
    { partition_function, temperature_variable, parameters },
    signal,
  )
}

export function infer(description: string, signal?: AbortSignal) {
  return post<InferResponse>('/partition-functions/infer', { description }, signal)
}

export function analyze(req: AnalysisRequest, signal?: AbortSignal) {
  return post<AnalysisResponse>('/analyses', req, signal)
}

export function animate(
  req: Omit<AnalysisRequest, 'temperature_range' | 'parameter_roles'>,
  signal?: AbortSignal,
  seed = 42,
) {
  return post<AnimationResponse>('/animations', { ...req, frame_count: 200, seed }, signal)
}

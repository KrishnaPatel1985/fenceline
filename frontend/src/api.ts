const DEFAULT_API_URL = 'http://localhost:8000'
const API_URL = (
  import.meta.env.VITE_FENCELINE_API_URL || DEFAULT_API_URL
).replace(/\/+$/, '')

export type ChatRole = 'system' | 'developer' | 'user' | 'assistant'

export interface ChatMessage {
  role: ChatRole
  content: string
}

export type Verdict = 'ALLOW' | 'REDACT' | 'BLOCK'
export type Severity = 'low' | 'medium' | 'high' | 'critical'
export type RiskType =
  | 'secret'
  | 'pii'
  | 'contextual_privacy'
  | 'jailbreak'
  | 'prompt_injection'
  | 'concealment'

export interface Finding {
  risk_type: RiskType
  severity: Severity
  detector: string
  description: string
  placeholder: string | null
}

export interface FencelineResult {
  verdict: Verdict
  redacted_prompt: string
  findings: Finding[]
  input_hash: string
  latency_ms: number
  model: string
  mode: string
}

export interface AssistantMessage {
  role: 'assistant'
  content: string
}

export interface ChatCompletionChoice {
  message: AssistantMessage
  [key: string]: unknown
}

export interface ChatCompletionResponse {
  choices: ChatCompletionChoice[]
  fenceline: FencelineResult
  fenceline_unrestored_content?: string
  [key: string]: unknown
}

export interface GatewayError {
  message: string
  type: string
}

export interface BlockResponse {
  error: GatewayError
  fenceline: FencelineResult & { verdict: 'BLOCK' }
}

export type FencelineResponse = ChatCompletionResponse | BlockResponse

export async function sendMessages(
  messages: ChatMessage[],
  model = 'gpt-4o-mini',
  signal?: AbortSignal,
): Promise<FencelineResponse> {
  const response = await fetch(`${API_URL}/v1/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, messages, stream: false }),
    signal,
  })

  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new Error(`Fenceline returned a non-JSON response (${response.status})`)
  }

  if (response.status === 403) {
    return payload as BlockResponse
  }

  if (!response.ok) {
    const gatewayError = payload as { error?: Partial<GatewayError> }
    throw new Error(
      gatewayError.error?.message ??
        `Fenceline request failed (${response.status})`,
    )
  }

  return payload as ChatCompletionResponse
}

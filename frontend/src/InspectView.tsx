import { useState } from 'react'
import type { FormEvent } from 'react'
import { sendMessages } from './api.ts'
import type {
  BlockResponse,
  FencelineResponse,
  FencelineResult,
} from './api.ts'

interface Inspection {
  originalText: string
  result: FencelineResult
  blockedMessage?: string
}

function isBlockResponse(
  response: FencelineResponse,
): response is BlockResponse {
  return (
    'error' in response &&
    response.fenceline.verdict === 'BLOCK'
  )
}

function InspectView() {
  const [text, setText] = useState('')
  const [inspection, setInspection] = useState<Inspection | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!text.trim() || isLoading) {
      return
    }

    const submittedText = text
    setInspection(null)
    setError(null)
    setIsLoading(true)

    try {
      const response = await sendMessages([
        { role: 'user', content: submittedText },
      ])

      if (isBlockResponse(response)) {
        setInspection({
          originalText: submittedText,
          result: response.fenceline,
          blockedMessage: `${response.error.message} Nothing was forwarded.`,
        })
        return
      }

      setInspection({
        originalText: submittedText,
        result: response.fenceline,
      })
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : 'The inspection failed unexpectedly.',
      )
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <section className="inspect">
      <form className="inspect-form" onSubmit={handleSubmit}>
        <label htmlFor="inspect-text">Text to inspect</label>
        <textarea
          id="inspect-text"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Paste a prompt, document excerpt, or message"
          rows={7}
        />
        <button type="submit" disabled={!text.trim() || isLoading}>
          {isLoading ? 'Inspecting…' : 'Inspect text'}
        </button>
      </form>

      {error && (
        <div className="inspect-error" role="alert">
          {error}
        </div>
      )}

      {inspection && (
        <section className="inspect-report" aria-label="Inspection report">
          {inspection.blockedMessage && (
            <div className="inspect-blocked" role="alert">
              <strong>BLOCK</strong>
              <span>{inspection.blockedMessage}</span>
            </div>
          )}

          <dl className="inspect-metrics">
            <div>
              <dt>Verdict</dt>
              <dd>{inspection.result.verdict}</dd>
            </div>
            <div>
              <dt>Findings</dt>
              <dd>{inspection.result.findings.length}</dd>
            </div>
            <div>
              <dt>Latency</dt>
              <dd>{inspection.result.latency_ms.toFixed(1)} ms</dd>
            </div>
            <div>
              <dt>Mode</dt>
              <dd>{inspection.result.mode}</dd>
            </div>
          </dl>

          <div className="inspect-comparison">
            <div>
              <span className="inspect-label">Original</span>
              <pre>{inspection.originalText}</pre>
            </div>
            <div>
              <span className="inspect-label">Redacted prompt</span>
              <pre>{inspection.result.redacted_prompt}</pre>
            </div>
          </div>

          <section className="inspect-findings" aria-label="Findings">
            {inspection.result.findings.length === 0 ? (
              <p className="inspect-empty">No findings.</p>
            ) : (
              inspection.result.findings.map((finding, index) => (
                <details
                  className="inspect-finding"
                  key={`${finding.detector}-${finding.risk_type}-${index}`}
                  open
                >
                  <summary>
                    <span
                      className={`severity-badge severity-badge--${finding.severity}`}
                    >
                      {finding.severity}
                    </span>
                    <span>{finding.risk_type.replaceAll('_', ' ')}</span>
                  </summary>
                  <dl>
                    <div>
                      <dt>Detector</dt>
                      <dd>{finding.detector}</dd>
                    </div>
                    <div>
                      <dt>Description</dt>
                      <dd>{finding.description}</dd>
                    </div>
                    <div>
                      <dt>Placeholder</dt>
                      <dd>{finding.placeholder ?? '—'}</dd>
                    </div>
                  </dl>
                </details>
              ))
            )}
          </section>
        </section>
      )}
    </section>
  )
}

export default InspectView

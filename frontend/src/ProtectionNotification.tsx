import { useState } from 'react'
import type { Finding, FencelineResult } from './api.ts'

export type ProtectionPresentation = 'notification' | 'demonstration'

interface ProtectionNotificationProps {
  originalText: string
  presentation: ProtectionPresentation
  result: FencelineResult
}

const placeholderKinds: Array<[string, string]> = [
  ['[AWS_KEY_', 'AWS access key'],
  ['[API_KEY_', 'API key'],
  ['[CREDIT_CARD_', 'credit card number'],
  ['[EMAIL_', 'email address'],
  ['[IP_', 'IP address'],
  ['[PHONE_', 'phone number'],
]

const riskKinds: Record<Finding['risk_type'], string> = {
  secret: 'secret',
  pii: 'personal data',
  contextual_privacy: 'contextual private information',
  jailbreak: 'jailbreak attempt',
  prompt_injection: 'prompt injection',
  concealment: 'concealment attempt',
}

function findingKind(finding: Finding) {
  if (finding.placeholder) {
    const match = placeholderKinds.find(([prefix]) =>
      finding.placeholder?.startsWith(prefix),
    )
    if (match) {
      return match[1]
    }
  }

  return riskKinds[finding.risk_type]
}

function ProtectionNotification({
  originalText,
  presentation,
  result,
}: ProtectionNotificationProps) {
  const demonstration = presentation === 'demonstration'
  const [isExpanded, setIsExpanded] = useState(demonstration)

  if (result.findings.length === 0) {
    return null
  }

  const count = result.findings.length
  const itemLabel = count === 1 ? 'item' : 'items'
  const kinds = [...new Set(result.findings.map(findingKind))]

  return (
    <details
      className={[
        'protection-notice',
        demonstration ? 'protection-notice--demonstration' : '',
      ]
        .filter(Boolean)
        .join(' ')}
      open={isExpanded}
      onToggle={(event) => setIsExpanded(event.currentTarget.open)}
    >
      <summary>
        <span className="protection-check" aria-hidden="true">
          ✓
        </span>
        {demonstration ? (
          <span>
            Counterfactual demonstration · Fenceline still protected this
            request
          </span>
        ) : (
          <span>
            Protected {count} {itemLabel} before sending · {kinds.join(', ')}
          </span>
        )}
        <span className="protection-chevron" aria-hidden="true">
          ›
        </span>
      </summary>

      <div className="protection-details">
        {demonstration && (
          <p className="demonstration-note">
            Fenceline protected the request regardless. This comparison shows
            the text that would have left without protection beside the text
            that actually passed through the gateway.
          </p>
        )}
        <div className="protection-comparison">
          <div>
            <span className="protection-label">
              {demonstration ? 'Would have left without protection' : 'Original'}
            </span>
            <pre>{originalText}</pre>
          </div>
          <div>
            <span className="protection-label">
              {demonstration ? 'Actually sent through Fenceline' : 'Actually sent'}
            </span>
            <pre>{result.redacted_prompt}</pre>
          </div>
        </div>

        <ul className="finding-list" aria-label="Protection findings">
          {result.findings.map((finding, index) => (
            <li key={`${finding.detector}-${finding.risk_type}-${index}`}>
              <div className="finding-heading">
                <span
                  className={`severity-badge severity-badge--${finding.severity}`}
                >
                  {finding.severity}
                </span>
                <span className="finding-detector">{finding.detector}</span>
              </div>
              <p>{finding.description}</p>
            </li>
          ))}
        </ul>

        <dl className="protection-metrics">
          <div>
            <dt>Verdict</dt>
            <dd>{result.verdict}</dd>
          </div>
          <div>
            <dt>Latency</dt>
            <dd>{result.latency_ms.toFixed(1)} ms</dd>
          </div>
          <div>
            <dt>Mode</dt>
            <dd>{result.mode}</dd>
          </div>
        </dl>
      </div>
    </details>
  )
}

export default ProtectionNotification

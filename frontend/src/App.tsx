import { useState } from 'react'
import type { FormEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import { sendMessages } from './api.ts'
import type {
  BlockResponse,
  ChatMessage,
  FencelineResult,
  FencelineResponse,
} from './api.ts'
import ProtectionNotification from './ProtectionNotification.tsx'
import './App.css'

type MessageState = 'blocked' | 'error'

type DisplayMessage = ChatMessage & {
  state?: MessageState
  protection?: {
    originalText: string
    result: FencelineResult
  }
}

function isBlockResponse(
  response: FencelineResponse,
): response is BlockResponse {
  return (
    'error' in response &&
    response.fenceline.verdict === 'BLOCK'
  )
}

function App() {
  const [displayHistory, setDisplayHistory] = useState<DisplayMessage[]>([])
  const [wireHistory, setWireHistory] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const content = draft.trim()
    if (!content || isLoading) {
      return
    }

    const userMessage: ChatMessage = { role: 'user', content }
    const priorWireHistory = wireHistory
    const requestMessages = [...priorWireHistory, userMessage]

    setDisplayHistory((current) => [...current, userMessage])
    setDraft('')
    setIsLoading(true)

    try {
      const response = await sendMessages(requestMessages)

      if (isBlockResponse(response)) {
        setDisplayHistory((current) => [
          ...current,
          {
            role: 'assistant',
            content: `${response.error.message} Nothing was forwarded.`,
            state: 'blocked',
            protection: {
              originalText: content,
              result: response.fenceline,
            },
          },
        ])
        return
      }

      const restoredReply = response.choices[0]?.message.content
      const unrestoredReply = response.fenceline_unrestored_content
      if (
        typeof restoredReply !== 'string' ||
        typeof unrestoredReply !== 'string'
      ) {
        throw new Error(
          'The gateway response did not include complete conversation data.',
        )
      }

      setDisplayHistory((current) => [
        ...current,
        {
          role: 'assistant',
          content: restoredReply,
          protection: {
            originalText: content,
            result: response.fenceline,
          },
        },
      ])
      setWireHistory([
        ...priorWireHistory,
        {
          role: 'user',
          content: response.fenceline.redacted_prompt,
        },
        {
          role: 'assistant',
          content: unrestoredReply,
        },
      ])
    } catch (error) {
      setDisplayHistory((current) => [
        ...current,
        {
          role: 'assistant',
          content:
            error instanceof Error
              ? error.message
              : 'The request failed unexpectedly.',
          state: 'error',
        },
      ])
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <main className="chat">
      <ol className="message-list" aria-label="Conversation">
        {displayHistory.map((message, index) => (
          <li
            className={[
              'message-row',
              `message-row--${message.role}`,
              message.state ? `message-row--${message.state}` : '',
            ]
              .filter(Boolean)
              .join(' ')}
            key={`${message.role}-${index}`}
          >
            <article
              className={[
                'message',
                message.protection ? 'message--protected' : '',
              ]
                .filter(Boolean)
                .join(' ')}
            >
              <span className="message-author">
                {message.role === 'user'
                  ? 'You'
                  : message.state === 'blocked'
                    ? 'Blocked'
                    : message.state === 'error'
                      ? 'Error'
                      : 'Assistant'}
              </span>
              {message.protection && (
                <ProtectionNotification
                  originalText={message.protection.originalText}
                  result={message.protection.result}
                />
              )}
              {message.role === 'assistant' ? (
                <div className="message-markdown">
                  <ReactMarkdown>{message.content}</ReactMarkdown>
                </div>
              ) : (
                <p>{message.content}</p>
              )}
            </article>
          </li>
        ))}
        {isLoading && (
          <li
            className="message-row message-row--assistant message-row--loading"
            aria-live="polite"
          >
            <article className="message">
              <span className="message-author">Assistant</span>
              <p>Checking and sending…</p>
            </article>
          </li>
        )}
      </ol>

      <div className="composer">
        <form className="composer-inner" onSubmit={handleSubmit}>
          <label className="sr-only" htmlFor="message-input">
            Message
          </label>
          <input
            id="message-input"
            type="text"
            placeholder="Message Fenceline"
            autoComplete="off"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={isLoading}
          />
          <button type="submit" disabled={!draft.trim() || isLoading}>
            {isLoading ? 'Sending…' : 'Send'}
          </button>
        </form>
      </div>
    </main>
  )
}

export default App

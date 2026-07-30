import type { ChatMessage } from './api.ts'
import './App.css'

const messages: ChatMessage[] = [
  {
    role: 'user',
    content: 'Can you help me understand why my API request is failing?',
  },
  {
    role: 'assistant',
    content:
      'Of course. Share the error message and the request details you can safely provide.',
  },
  {
    role: 'user',
    content:
      'The server returns 401 Unauthorized even though the authorization header is present.',
  },
  {
    role: 'assistant',
    content:
      'Check that the token has not expired, the header uses the expected scheme, and the request targets the correct environment.',
  },
]

function App() {
  return (
    <main className="chat">
      <ol className="message-list" aria-label="Conversation">
        {messages.map((message, index) => (
          <li
            className={`message-row message-row--${message.role}`}
            key={`${message.role}-${index}`}
          >
            <article className="message">
              <span className="message-author">
                {message.role === 'user' ? 'You' : 'Assistant'}
              </span>
              <p>{message.content}</p>
            </article>
          </li>
        ))}
      </ol>

      <div className="composer">
        <div className="composer-inner">
          <label className="sr-only" htmlFor="message-input">
            Message
          </label>
          <input
            id="message-input"
            type="text"
            placeholder="Message Fenceline"
            autoComplete="off"
          />
        </div>
      </div>
    </main>
  )
}

export default App

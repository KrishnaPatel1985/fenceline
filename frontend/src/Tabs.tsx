import { useState } from 'react'
import type { ReactNode } from 'react'
import DemoBanner from './DemoBanner.tsx'

type Tab = 'chat' | 'inspect'

const REPOSITORY_URL = 'https://github.com/KrishnaPatel1985/fenceline'
const LIMITATIONS_URL = `${REPOSITORY_URL}#limitations`

interface TabsProps {
  chat: ReactNode
  inspect: ReactNode
}

function Tabs({ chat, inspect }: TabsProps) {
  const [activeTab, setActiveTab] = useState<Tab>('chat')

  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="site-header-inner">
          <div>
            <h1>Fenceline</h1>
            <p>An HTTP checkpoint between your application and its model.</p>
          </div>
          <a
            className="site-header-link"
            href={REPOSITORY_URL}
            target="_blank"
            rel="noreferrer"
          >
            GitHub
          </a>
        </div>
      </header>

      <main className="tabs-shell">
        <DemoBanner />
        <section
          className="results-strip"
          aria-label="Published evaluation results"
        >
          <dl className="results-strip-metrics">
            <div>
              <dt>Detection rate</dt>
              <dd>73.8%</dd>
            </div>
            <div>
              <dt>False-positive rate</dt>
              <dd>8.2%</dd>
            </div>
            <div>
              <dt>p50 latency</dt>
              <dd>1,348 ms</dd>
            </div>
            <div>
              <dt>p95 latency</dt>
              <dd>3,343 ms</dd>
            </div>
          </dl>
          <p>
            Measured on{' '}
            <a href={REPOSITORY_URL} target="_blank" rel="noreferrer">
              150 labeled prompts
            </a>
            .
          </p>
        </section>
        <div className="tab-list" role="tablist" aria-label="Fenceline views">
          <button
            id="chat-tab"
            type="button"
            role="tab"
            aria-controls="chat-panel"
            aria-selected={activeTab === 'chat'}
            className={activeTab === 'chat' ? 'tab tab--active' : 'tab'}
            onClick={() => setActiveTab('chat')}
          >
            Chat
          </button>
          <button
            id="inspect-tab"
            type="button"
            role="tab"
            aria-controls="inspect-panel"
            aria-selected={activeTab === 'inspect'}
            className={activeTab === 'inspect' ? 'tab tab--active' : 'tab'}
            onClick={() => setActiveTab('inspect')}
          >
            Inspect
          </button>
        </div>

        <section
          id="chat-panel"
          className="tab-panel"
          role="tabpanel"
          aria-labelledby="chat-tab"
          hidden={activeTab !== 'chat'}
        >
          {chat}
        </section>
        <section
          id="inspect-panel"
          className="tab-panel"
          role="tabpanel"
          aria-labelledby="inspect-tab"
          hidden={activeTab !== 'inspect'}
        >
          {inspect}
        </section>
      </main>

      <footer className="site-footer">
        <div className="site-footer-inner">
          <p>Open source and self-hostable.</p>
          <nav aria-label="Project links">
            <a href={REPOSITORY_URL} target="_blank" rel="noreferrer">
              Repository
            </a>
            <a href={LIMITATIONS_URL} target="_blank" rel="noreferrer">
              Limitations
            </a>
          </nav>
        </div>
      </footer>
    </div>
  )
}

export default Tabs

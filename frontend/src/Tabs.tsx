import { useState } from 'react'
import type { ReactNode } from 'react'

type Tab = 'chat' | 'inspect'

interface TabsProps {
  chat: ReactNode
  inspect: ReactNode
}

function Tabs({ chat, inspect }: TabsProps) {
  const [activeTab, setActiveTab] = useState<Tab>('chat')

  return (
    <main className="tabs-shell">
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
        role="tabpanel"
        aria-labelledby="chat-tab"
        hidden={activeTab !== 'chat'}
      >
        {chat}
      </section>
      <section
        id="inspect-panel"
        role="tabpanel"
        aria-labelledby="inspect-tab"
        hidden={activeTab !== 'inspect'}
      >
        {inspect}
      </section>
    </main>
  )
}

export default Tabs

import { useState } from 'react'

const DEMO_MODE = import.meta.env.VITE_FENCELINE_DEMO_MODE === 'true'
const REPOSITORY_URL = 'https://github.com/KrishnaPatel1985/fenceline'

function DemoBanner() {
  const [dismissed, setDismissed] = useState(false)

  if (!DEMO_MODE || dismissed) {
    return null
  }

  return (
    <aside className="demo-banner" aria-label="Public demo disclosure">
      <span className="demo-banner-label">Public demo</span>
      <p>
        This is a public demo running against a third-party API. Do not paste
        real credentials. Self-host with <code>MODE=local</code> to remove the
        third party entirely.{' '}
        <a href={REPOSITORY_URL} target="_blank" rel="noreferrer">
          GitHub repository
        </a>
      </p>
      <button
        type="button"
        className="demo-banner-dismiss"
        aria-label="Dismiss demo disclosure"
        onClick={() => setDismissed(true)}
      >
        &times;
      </button>
    </aside>
  )
}

export default DemoBanner

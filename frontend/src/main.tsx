import '@fontsource-variable/schibsted-grotesk'
import '@mantine/core/styles.css'
import '@mantine/notifications/styles.css'
import './styles.css'

import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import Providers from './Providers'

const root = document.getElementById('root')!
const app = (
  <StrictMode>
    <Providers>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </Providers>
  </StrictMode>
)

// Public pages arrive prerendered (scripts/prerender.mjs), so React takes over the HTML that's
// already there. Everything else (company sites, sign-up success) starts from an empty root.
if (root.hasChildNodes()) hydrateRoot(root, app)
else createRoot(root).render(app)

import { MantineProvider } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import type { ReactNode } from 'react'
import { cssVariablesResolver, theme } from './theme'

/** Everything around the router. The browser (main.tsx) and the build's prerender step
 *  (prerender.tsx) both use it, so a prerendered page and the app that takes it over render
 *  the same tree. */
export default function Providers({ children }: { children: ReactNode }) {
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} forceColorScheme="light">
      <Notifications position="top-right" />
      {children}
    </MantineProvider>
  )
}

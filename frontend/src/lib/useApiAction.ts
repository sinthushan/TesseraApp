import { notifications } from '@mantine/notifications'
import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

/** Load a resource on mount and expose a reload function. */
export function useApiResource<T>(path: string) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    try {
      setData(await api<T>(path))
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }, [path])

  useEffect(() => {
    // Fetching from the server is syncing with an external system; state is set after the
    // response arrives, not synchronously.
    // oxlint-disable-next-line react/set-state-in-effect
    void reload()
  }, [reload])

  return { data, error, reload, setData }
}

/** Run an API call, show success/failure as a notification, return the result or null. */
export async function runAction<T>(action: () => Promise<T>, success?: string): Promise<T | null> {
  try {
    const result = await action()
    if (success) notifications.show({ color: 'green', message: success })
    return result
  } catch (err) {
    notifications.show({ color: 'red', message: err instanceof Error ? err.message : String(err) })
    return null
  }
}

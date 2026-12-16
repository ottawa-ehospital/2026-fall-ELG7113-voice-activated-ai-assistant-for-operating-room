import { useEffect, useState } from 'react'
import { errorMessage, getCase } from '../api/client'
import type { CaseInfo } from '../types'

/** Loads the active patient + procedure. `clockOffsetMs` = server time minus browser time. */
export function useCase(refreshMs = 60_000) {
  const [info, setInfo] = useState<CaseInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [clockOffsetMs, setClockOffsetMs] = useState(0)

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const data = await getCase()
        if (!alive) return
        setInfo(data)
        setClockOffsetMs(new Date(data.server_time).getTime() - Date.now())
        setError(null)
      } catch (e) {
        if (alive) setError(errorMessage(e, 'Could not load the active case.'))
      }
    }
    load()
    const id = setInterval(load, refreshMs)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [refreshMs])

  return { info, error, clockOffsetMs }
}

import { useEffect, useState } from 'react'
import { getStatus } from '../api/client'
import type { SystemStatus } from '../types'

/** Polls the backend for LLM / speech-input / speech-output health. `null` until the first answer. */
export function useSystemStatus(intervalMs = 15_000) {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [unreachable, setUnreachable] = useState(false)

  useEffect(() => {
    let alive = true
    const check = async () => {
      try {
        const s = await getStatus()
        if (!alive) return
        setStatus(s)
        setUnreachable(false)
      } catch {
        if (alive) setUnreachable(true)
      }
    }
    check()
    const id = setInterval(check, intervalMs)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [intervalMs])

  return { status, unreachable }
}

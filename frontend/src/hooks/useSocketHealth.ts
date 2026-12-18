import { useEffect, useState } from 'react'

export type CheckState = 'checking' | 'ok' | 'failed'

/** Opens /ws/health/ once and reports whether the server's message came back. */
export function useSocketHealth(): CheckState {
  const [state, setState] = useState<CheckState>('checking')

  useEffect(() => {
    let active = true
    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const socket = new WebSocket(`${scheme}://${window.location.host}/ws/health/`)

    socket.onmessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as { type?: string; status?: string }
      if (active && message.type === 'health' && message.status === 'ok') setState('ok')
    }
    // The server closes the socket after replying, so closing only means failure
    // if no reply arrived first.
    socket.onclose = () => {
      if (active) setState((current) => (current === 'ok' ? current : 'failed'))
    }

    return () => {
      active = false
      socket.close()
    }
  }, [])

  return state
}

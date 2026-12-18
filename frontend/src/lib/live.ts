import { useEffect, useRef, useState } from 'react'

export interface LiveEvent {
  type: string
  id?: string
  version?: number
}
export type LiveState = 'connecting' | 'live' | 'offline'

/** Closed for good by the server: not allowed any more, or the visit has ended. */
const FINAL = [4403, 4410]

/**
 * Listens for changes. An event only says that something changed, so `onEvent` should load the
 * data again. It is also called after every reconnection, because events may have been missed.
 */
export function useLive(path: string | null, onEvent: (event: LiveEvent) => void): LiveState {
  const [state, setState] = useState<LiveState>('connecting')
  const handler = useRef(onEvent)
  useEffect(() => {
    handler.current = onEvent
  })

  useEffect(() => {
    if (!path) return
    let socket: WebSocket | null = null
    let timer: number | undefined
    let attempts = 0
    let over = false

    function connect() {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${scheme}://${window.location.host}${path}`)
      socket.onopen = () => {
        setState('live')
        if (attempts > 0) handler.current({ type: 'reconnected' })
        attempts = 0
      }
      socket.onmessage = (message: MessageEvent<string>) => {
        handler.current(JSON.parse(message.data) as LiveEvent)
      }
      socket.onclose = (event) => {
        if (over) return
        setState('offline')
        if (FINAL.includes(event.code)) {
          handler.current({ type: 'closed' })
          return
        }
        attempts += 1
        // Longer and longer waits, and not all screens at the same moment.
        const wait = Math.min(1000 * 2 ** attempts, 20_000) * (0.5 + Math.random() / 2)
        timer = window.setTimeout(connect, wait)
      }
    }

    connect()
    return () => {
      over = true
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [path])

  return state
}

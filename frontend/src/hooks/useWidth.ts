import { useEffect, useRef, useState } from 'react'

/** How wide an element is at the moment, for drawings that must fit it. */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === 'undefined') return
    const watcher = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width))
    watcher.observe(ref.current)
    return () => watcher.disconnect()
  }, [])
  return [ref, width] as const
}

import { useEffect } from 'react'

const SITE = 'Bhoj'

/** The name of the page in the browser's tab, which screen readers say first. */
export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · ${SITE}`
    return () => {
      document.title = SITE
    }
  }, [title])
}

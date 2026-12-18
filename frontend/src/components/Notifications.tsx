import { useQuery } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { useState } from 'react'

import { apiGet, apiPost, type Schemas } from '../api/client'
import { useAction } from '../lib/action'
import { formatDateTime, words } from '../lib/format'
import { useRestaurant } from '../lib/restaurant'
import { Dialog, ErrorNotice } from './ui'

type Notice = Schemas['Notification']

/** What a notice says. Unknown kinds still show something sensible. */
function text({ type, data }: Notice): { title: string; more?: string } {
  const value = (name: string) => String(data[name] ?? '')
  switch (type) {
    case 'stock.low':
      return {
        title: `${value('ingredient')} is running low`,
        more: `${value('left')} left at ${value('branch')}`,
      }
    case 'task.assigned':
      return { title: 'New task for you', more: value('title') }
    default:
      return { title: words(type) }
  }
}

/** The bell. Opening it marks everything as read. */
export function NotificationBell() {
  const { api, id } = useRestaurant()
  const [open, setOpen] = useState(false)
  const key = ['notifications', id]
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['NotificationList']>(`${api}/notifications/`, signal),
    refetchInterval: 60_000,
  })
  const read = useAction(() => apiPost(`${api}/notifications/`), { refresh: [key] })
  const unread = list.data?.unread ?? 0
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={unread ? `Notices, ${unread} new` : 'Notices'}
        className="relative grid size-11 place-items-center rounded-full text-white hover:bg-white/10"
      >
        <Bell className="size-5" aria-hidden />
        {unread > 0 && (
          <span className="tabular absolute top-1 right-1 grid h-5 min-w-5 animate-rise place-items-center rounded-full bg-accent px-1 text-xs font-bold text-[#2a1c00]">
            {unread}
          </span>
        )}
      </button>
      {open && (
        <Dialog
          title="Notices"
          onClose={() => {
            setOpen(false)
            if (unread) read.mutate()
          }}
        >
          <ErrorNotice error={list.error} />
          {list.data?.results.length === 0 && <p className="text-muted">Nothing new.</p>}
          <ul className="divide-y divide-line">
            {list.data?.results.map((notice) => {
              const { title, more } = text(notice)
              return (
                <li key={notice.id} className="flex gap-3 py-3">
                  <span
                    className={`mt-2 size-2 shrink-0 rounded-full ${notice.read_at ? 'bg-line' : 'bg-accent'}`}
                    aria-hidden
                  />
                  <div>
                    <p className={notice.read_at ? '' : 'font-semibold'}>{title}</p>
                    {more && <p className="text-muted">{more}</p>}
                    <p className="text-sm text-muted">{formatDateTime(notice.created_at)}</p>
                  </div>
                </li>
              )
            })}
          </ul>
        </Dialog>
      )}
    </>
  )
}

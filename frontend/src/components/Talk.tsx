import { SendHorizontal } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

import { formatTime } from '../lib/format'
import { Button, ErrorNotice } from './ui'

export interface Bubble {
  id: string
  body: string
  created_at: string
  /** Written by the person looking at it, so it is on the right. */
  mine: boolean
  author?: string | null
}

/** Messages with the newest at the bottom. Follows new ones, unless one scrolled back up. */
export function Bubbles({
  messages,
  empty,
  className = '',
}: {
  messages: Bubble[]
  empty?: ReactNode
  className?: string
}) {
  const box = useRef<HTMLOListElement>(null)
  const atEnd = useRef(true)
  const last = messages.at(-1)?.id
  useEffect(() => {
    const list = box.current
    if (list && atEnd.current) list.scrollTop = list.scrollHeight
  }, [last])
  return (
    <ol
      ref={box}
      aria-live="polite"
      onScroll={({ currentTarget: list }) => {
        atEnd.current = list.scrollHeight - list.scrollTop - list.clientHeight < 60
      }}
      className={`flex flex-col gap-2 overflow-y-auto p-4 ${className}`}
    >
      {messages.length === 0 && empty}
      {messages.map((message, index) => {
        const before = messages[index - 1]
        const follows = before?.mine === message.mine && before.author === message.author
        return (
          <li
            key={message.id}
            className={`flex max-w-[85%] flex-col ${message.mine ? 'items-end self-end' : 'items-start self-start'} ${follows ? '' : 'mt-2'}`}
          >
            {!follows && message.author && (
              <span className="mb-0.5 px-1 text-sm font-medium text-muted">{message.author}</span>
            )}
            <p
              className={`animate-rise rounded-xl px-3.5 py-2 break-words whitespace-pre-line ${message.mine ? 'rounded-br-sm bg-brand text-white' : 'rounded-bl-sm border border-line bg-surface'}`}
            >
              {message.body}
            </p>
            <time className="px-1 text-xs text-muted" dateTime={message.created_at}>
              {formatTime(message.created_at)}
            </time>
          </li>
        )
      })}
    </ol>
  )
}

/** Where one writes. Enter sends, Shift and Enter make a new line. */
export function Composer({
  label,
  onSend,
  busy,
  error,
  maxLength = 1000,
}: {
  label: string
  onSend: (body: string) => Promise<unknown>
  busy: boolean
  error: unknown
  maxLength?: number
}) {
  const [text, setText] = useState('')
  async function send(event?: FormEvent) {
    event?.preventDefault()
    const body = text.trim()
    if (!body || busy) return
    try {
      await onSend(body)
      setText('')
    } catch {
      // The text stays, and the error shows above it.
    }
  }
  return (
    <form onSubmit={(event) => void send(event)} className="border-t border-line bg-surface p-3">
      <ErrorNotice error={error} />
      <div className="flex items-end gap-2">
        <textarea
          aria-label={label}
          placeholder={label}
          rows={1}
          maxLength={maxLength}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              void send()
            }
          }}
          className="field-sizing-content max-h-32 min-h-11 grow resize-none rounded-lg border border-line bg-canvas px-3 py-2.5"
        />
        <Button
          type="submit"
          variant="primary"
          busy={busy}
          disabled={!text.trim()}
          aria-label="Send"
        >
          {!busy && <SendHorizontal aria-hidden />}
        </Button>
      </div>
    </form>
  )
}

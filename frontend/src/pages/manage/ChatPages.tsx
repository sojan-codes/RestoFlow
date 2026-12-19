import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Bot, Hand, MessagesSquare, Plus, UserRound } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'

import { apiGet, apiPost, apiPut, withQuery, type Schemas } from '../../api/client'
import { Checkbox, Field, Form, Select, fieldErrors } from '../../components/form'
import { Bubbles, Composer } from '../../components/Talk'
import {
  Badge,
  Button,
  Card,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  Segments,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { can, useBranch, useRestaurant } from '../../lib/restaurant'
import { minutesSince, useLiveBranch, useNow, waited } from '../../lib/service'

type Conversation = Schemas['Conversation']
type Rule = Schemas['ChatbotRule']

const HANDLER = {
  bot: { label: 'Chatbot', tone: 'neutral', icon: Bot },
  waiting: { label: 'Wants a person', tone: 'warn', icon: Hand },
  person: { label: 'With a person', tone: 'info', icon: UserRound },
} as const

export function ConversationsPage() {
  const { api, access } = useRestaurant()
  const { branch } = useBranch()
  // In the address, so that a notice can lead here and a reload changes nothing.
  const [params, setParams] = useSearchParams()
  const chosen = params.get('conversation')
  const choose = (id: string | null) => setParams(id ? { conversation: id } : {})
  const now = useNow()
  useLiveBranch()
  const list = useQuery({
    queryKey: ['live', branch.id, 'conversations'],
    queryFn: ({ signal }) =>
      apiGet<Schemas['ConversationList']>(`${api}/conversations/`, signal),
    refetchInterval: 30_000,
  })
  const rows = [...(list.data?.results ?? [])].sort(
    // Those waiting for a person come first, and those that ended last.
    (a, b) =>
      Number(!!a.closed_at) - Number(!!b.closed_at) ||
      Number(b.handler === 'waiting') - Number(a.handler === 'waiting'),
  )
  const several = access.branches.length > 1
  return (
    <>
      <PageHeader
        title="Guest messages"
        intro={
          several
            ? 'From your public page, for every branch where you answer guests'
            : `From the page of ${branch.name}`
        }
      />
      <ErrorNotice error={list.error} />
      {list.isPending && <Loading />}
      {list.data && rows.length === 0 && (
        <Empty icon={MessagesSquare} title="No messages yet">
          Visitors of your page can ask the chatbot, and then a person.
        </Empty>
      )}
      {rows.length > 0 && (
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[22rem_minmax(0,1fr)]">
          <ul className={`space-y-2 ${chosen ? 'max-lg:hidden' : ''}`}>
            {rows.map((row) => {
              const { label, tone, icon } = HANDLER[row.handler]
              return (
                <li key={row.id}>
                  <button
                    type="button"
                    aria-pressed={row.id === chosen}
                    onClick={() => choose(row.id)}
                    className="w-full rounded-lg border border-line bg-surface p-4 text-left shadow-card transition hover:border-brand/50 aria-pressed:border-brand aria-pressed:ring-1 aria-pressed:ring-brand"
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-semibold">{row.person}</span>
                      {row.closed_at ? (
                        <Badge>Ended</Badge>
                      ) : (
                        <Badge tone={tone} icon={icon}>
                          {row.is_mine ? 'With you' : label}
                        </Badge>
                      )}
                    </span>
                    <span className="mt-1 block truncate text-muted">{row.last_message}</span>
                    <span className="text-sm text-muted">
                      {several && `${row.branch.name} · `}
                      {waited(minutesSince(row.last_message_at, now))} ago
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
          {chosen ? (
            <Talk
              key={chosen}
              id={chosen}
              branchId={rows.find((row) => row.id === chosen)?.branch.id ?? branch.id}
              onBack={() => choose(null)}
            />
          ) : (
            <div className="max-lg:hidden">
              <Empty icon={MessagesSquare} title="Choose a conversation" />
            </div>
          )}
        </div>
      )}
    </>
  )
}

function Talk({ id, branchId, onBack }: { id: string; branchId: string; onBack: () => void }) {
  const { api, access } = useRestaurant()
  const { branch } = useBranch()
  // The branch the guest wrote to, which need not be the one chosen in the menu.
  const path = `${api}/branches/${branchId}/conversations/${id}/`
  const all = ['live', branch.id]
  const detail = useQuery({
    queryKey: [...all, 'conversation', id],
    queryFn: ({ signal }) => apiGet<Schemas['ConversationDetail']>(path, signal),
    refetchInterval: 15_000,
  })
  const act = useAction(
    ({ step, body }: { step: 'take' | 'reply' | 'close'; body?: string }) =>
      apiPost(`${path}${step}/`, body === undefined ? {} : { body }),
    { refresh: [all] },
  )
  if (!detail.data) return detail.error ? <ErrorNotice error={detail.error} /> : <Loading />
  const { conversation, messages } = detail.data
  const mine = conversation.is_mine
  const waiting = conversation.handler === 'waiting'
  const mayTake = waiting || can(access, 'conversation.takeover', branchId)
  // Answering someone who waits also takes the conversation.
  const mayWrite = !conversation.closed_at && (mine || waiting)
  return (
    <section
      aria-label={`Conversation with ${conversation.person}`}
      className="flex h-[calc(100dvh-13rem)] min-h-96 flex-col overflow-hidden rounded-lg border border-line bg-canvas shadow-card"
    >
      <header className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-3">
        <Button size="small" className="lg:hidden" onClick={onBack}>
          Back
        </Button>
        <div className="mr-auto">
          <p className="font-display text-lg leading-tight font-bold">{conversation.person}</p>
          <p className="text-sm text-muted">{stateOf(conversation)}</p>
        </div>
        {!conversation.closed_at && !mine && mayTake && (
          <Button
            size="small"
            variant="primary"
            busy={act.isPending}
            onClick={() => act.mutate({ step: 'take' })}
          >
            <Hand aria-hidden /> {waiting ? 'Answer' : 'Take over'}
          </Button>
        )}
        {!conversation.closed_at && mine && (
          <Button size="small" onClick={() => act.mutate({ step: 'close' })}>
            End the conversation
          </Button>
        )}
      </header>
      <Bubbles
        className="grow"
        messages={messages.map((message: Schemas['ConversationMessage']) => ({
          ...message,
          mine: message.sender !== 'customer',
          author: message.sender === 'bot' ? 'Chatbot' : message.author,
        }))}
      />
      {mayWrite && (
        <Composer
          label="Write to the guest"
          maxLength={2000}
          onSend={(body) => act.mutateAsync({ step: 'reply', body })}
          busy={act.isPending}
          error={act.error}
        />
      )}
      {!mayWrite && <ErrorNotice error={act.error} />}
    </section>
  )
}

function stateOf(conversation: Conversation) {
  if (conversation.closed_at) return 'This conversation has ended'
  if (conversation.is_mine) return 'You are answering'
  if (conversation.assigned_to) return `${conversation.assigned_to} is answering`
  return conversation.handler === 'waiting'
    ? 'Waiting for someone to answer'
    : 'The chatbot is answering'
}

// --- what the chatbot says ----------------------------------------------------------------

const ANSWERS = {
  text: 'Says a text of yours',
  hours: 'Tells the opening hours',
  place: 'Tells the address and phone number',
  menu: 'Tells what is on the menu',
  reservation: 'Explains how to reserve',
  person: 'Calls a person',
}

export function ChatbotPage() {
  const { api, id } = useRestaurant()
  const [editing, setEditing] = useState<Rule | 'new' | null>(null)
  const [type, setType] = useState<string>('text')
  const rulesKey = ['chatbot-rules', id]
  const settingsKey = ['chat-settings', id]
  const rules = useQuery({
    queryKey: rulesKey,
    queryFn: ({ signal }) => apiGet<Schemas['ChatbotRuleList']>(`${api}/chatbot-rules/`, signal),
  })
  const settings = useQuery({
    queryKey: settingsKey,
    queryFn: ({ signal }) => apiGet<Schemas['ChatSettings']>(`${api}/chat-settings/`, signal),
  })
  const row = editing === 'new' ? null : editing
  const options = { refresh: [rulesKey], onSuccess: () => setEditing(null) }
  const save = useAction(
    (values: Record<string, string>) => {
      const data = {
        keywords: values
          .keywords!.split(',')
          .map((word) => word.trim())
          .filter(Boolean),
        answer_type: type,
        answer: values.answer ?? '',
        position: row?.position ?? rules.data?.results.length ?? 0,
      }
      return row
        ? apiPut(`${api}/chatbot-rules/${row.id}/`, data)
        : apiPost(`${api}/chatbot-rules/`, data)
    },
    { ...options, success: 'Answer saved' },
  )
  const remove = useAction(() => apiPost(`${api}/chatbot-rules/${row?.id}/remove/`), options)
  const errors = fieldErrors(save.error)
  const open = (rule: Rule | 'new') => {
    setType(rule === 'new' ? 'text' : (rule.answer_type ?? 'text'))
    setEditing(rule)
  }
  return (
    <>
      <PageHeader
        title="Chatbot"
        intro="It knows your opening hours, address, dishes and prices already. Teach it the rest here."
        actions={
          <Button variant="primary" onClick={() => open('new')}>
            <Plus aria-hidden /> Teach it an answer
          </Button>
        }
      />
      <ErrorNotice error={rules.error ?? settings.error} />
      <div className="grid items-start gap-6 lg:grid-cols-[1.4fr_1fr]">
        <div>
          {rules.isPending && <Loading />}
          {rules.data?.results.length === 0 && (
            <Empty icon={Bot} title="No answers of your own yet">
              For example: when someone writes “parking”, say where they can leave the car. Words
              can be in any language.
            </Empty>
          )}
          <ul className="space-y-3">
            {rules.data?.results.map((rule) => (
              <li key={rule.id}>
                <button
                  type="button"
                  onClick={() => open(rule)}
                  className="w-full rounded-lg border border-line bg-surface p-4 text-left shadow-card transition hover:border-brand/50"
                >
                  <span className="flex flex-wrap gap-1.5">
                    {rule.keywords.map((word) => (
                      <Badge key={word} tone="brand">
                        {word}
                      </Badge>
                    ))}
                  </span>
                  <span className="mt-2 block text-muted">
                    {rule.answer_type === 'text'
                      ? rule.answer
                      : ANSWERS[rule.answer_type ?? 'text']}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        {settings.data && <ChatSettingsCard settings={settings.data} refresh={settingsKey} />}
      </div>
      {editing && (
        <Dialog title={row ? 'Change the answer' : 'A new answer'} onClose={() => setEditing(null)}>
          <Form onSubmit={save.mutate} error={save.error ?? remove.error}>
            <Field
              name="keywords"
              label="When someone writes"
              placeholder="parking, car, bike"
              hint="One or more words or phrases, with commas between them."
              maxLength={600}
              defaultValue={row?.keywords.join(', ')}
              errors={errors}
            />
            <Select name="answer_type" label="The chatbot" value={type} onChange={setType}>
              {Object.entries(ANSWERS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
            {type === 'text' && (
              <Field
                name="answer"
                label="The text"
                multiline
                maxLength={1000}
                defaultValue={row?.answer}
                errors={errors}
              />
            )}
            <div className="flex justify-between gap-3">
              <Button type="submit" variant="primary" busy={save.isPending}>
                Save
              </Button>
              {row && (
                <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              )}
            </div>
          </Form>
        </Dialog>
      )}
    </>
  )
}

function ChatSettingsCard({
  settings,
  refresh,
}: {
  settings: Schemas['ChatSettings']
  refresh: string[]
}) {
  const { api } = useRestaurant()
  const [enabled, setEnabled] = useState(settings.is_enabled ?? true)
  const save = useAction(
    (values: Record<string, string>) =>
      apiPut(`${api}/chat-settings/`, { ...values, is_enabled: enabled }),
    { refresh: [refresh], success: 'Chat settings saved' },
  )
  const errors = fieldErrors(save.error)
  return (
    <Card>
      <Form onSubmit={save.mutate} error={save.error}>
        <Checkbox
          label="Show the chat on our page"
          checked={enabled}
          onChange={(event) => setEnabled(event.target.checked)}
        />
        <Field
          name="welcome"
          label="First words"
          multiline
          maxLength={300}
          defaultValue={settings.welcome}
          errors={errors}
        />
        <Field
          name="closing_message"
          label="When a conversation ends"
          multiline
          maxLength={300}
          defaultValue={settings.closing_message}
          errors={errors}
        />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Card>
  )
}

// --- the team's own chat ------------------------------------------------------------------

export function TeamChatPage() {
  const { api, restaurant } = useRestaurant()
  const { branch } = useBranch()
  const [room, setRoom] = useState<'branch' | 'all'>('branch')
  const branchId = room === 'branch' ? branch.id : null
  useLiveBranch()
  const key = ['live', branch.id, 'team', room]
  const list = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam, signal }) =>
      apiGet<Schemas['TeamMessagePage']>(
        withQuery(`${api}/team-chat/`, {
          branch_id: branchId,
          cursor: pageParam,
        }),
        signal,
      ),
    initialPageParam: '',
    getNextPageParam: (page) => page.next_cursor,
    refetchInterval: 30_000,
  })
  const write = useAction(
    (body: string) => apiPost(`${api}/team-chat/`, { body, branch_id: branchId }),
    { refresh: [key] },
  )
  const messages = (list.data?.pages.flatMap((page) => page.results) ?? []).toReversed()
  return (
    <>
      <PageHeader
        title="Team chat"
        intro="Only people who work here can read this. Guests never can."
        actions={
          <Segments
            label="Room"
            value={room}
            onChange={setRoom}
            options={[
              ['branch', branch.name],
              ['all', `Everyone at ${restaurant.name}`],
            ]}
          />
        }
      />
      <section className="flex h-[calc(100dvh-13rem)] min-h-96 flex-col overflow-hidden rounded-lg border border-line bg-canvas shadow-card">
        {list.hasNextPage && (
          <div className="border-b border-line bg-surface p-2 text-center">
            <Button
              size="small"
              busy={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              Show earlier messages
            </Button>
          </div>
        )}
        <ErrorNotice error={list.error} />
        <Bubbles
          key={room}
          className="grow"
          messages={messages.map((message) => ({
            ...message,
            mine: message.is_mine,
            author: message.is_mine ? null : message.author,
          }))}
          empty={
            <li className="m-auto text-center text-muted">
              {list.isPending ? 'Loading…' : 'Nothing written yet. Say hello!'}
            </li>
          }
        />
        <Composer
          label="Write to the team"
          maxLength={2000}
          onSend={write.mutateAsync}
          busy={write.isPending}
          error={write.error}
        />
      </section>
    </>
  )
}

import { useQuery } from '@tanstack/react-query'
import {
  ArrowDown,
  ArrowUp,
  CalendarPlus,
  Check,
  CircleHelp,
  Clock,
  ExternalLink,
  Eye,
  EyeOff,
  Images,
  ImageUp,
  Image as Picture,
  MessageSquareQuote,
  Plus,
  Sparkles,
  Trash2,
  Type,
  UtensilsCrossed,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { apiGet, apiPost, apiPut, type Schemas } from '../../api/client'
import { fieldErrors } from '../../components/form'
import { Badge, Button, Card, ErrorNotice, Loading, PageHeader } from '../../components/ui'
import { useAction } from '../../lib/action'
import { randomId } from '../../lib/random'
import { useRestaurant } from '../../lib/restaurant'
import { Themed, type Theme } from '../../lib/theme'
import { RestaurantView, usePublicRestaurant } from '../guest/RestaurantPages'
import type { Section } from '../guest/SiteSections'

type Site = Schemas['SiteEditor']
type Kind = Section['kind']
type Draft = Theme & { sections: Section[] }

const KIND: Record<Kind, { label: string; hint: string; icon: LucideIcon }> = {
  menu: { label: 'Menu', hint: 'Always on the page', icon: UtensilsCrossed },
  reviews: { label: 'Reviews', hint: 'What guests say', icon: MessageSquareQuote },
  highlights: { label: 'Favourite dishes', hint: 'Up to eight dishes', icon: Sparkles },
  picture: { label: 'Picture and text', hint: 'For example your story', icon: Picture },
  gallery: { label: 'Gallery', hint: 'Up to twelve pictures', icon: Images },
  text: { label: 'Text', hint: 'News, or a welcome', icon: Type },
  hours: { label: 'Address and hours', hint: 'From your branch', icon: Clock },
  questions: { label: 'Questions', hint: 'With their answers', icon: CircleHelp },
  reserve: { label: 'Reserve a table', hint: 'A large button', icon: CalendarPlus },
}

/** What these show comes from the whole restaurant, so two of them would be the same. */
const ONCE: Kind[] = ['reviews']

const PALETTES: [name: string, brand: string, accent: string][] = [
  ['Juniper', '#0b6b50', '#ffb31f'],
  ['Wine', '#7a1f2b', '#ffc56b'],
  ['Midnight', '#1d3557', '#f4a261'],
  ['Terracotta', '#9c3d1e', '#ffd166'],
  ['Plum', '#5a2a6e', '#f7b2d9'],
  ['Coffee', '#4a3426', '#e6b980'],
]

const INPUT = 'mt-1 w-full min-h-11 rounded-md border border-line bg-surface px-3 py-2'

/** The restaurant's own page: colours, and what is on it, with the real page beside it. */
export function SitePage() {
  const { api, id } = useRestaurant()
  const site = useQuery({
    queryKey: ['site', id],
    queryFn: ({ signal }) => apiGet<Site>(`${api}/site/`, signal),
    staleTime: Infinity, // A reload in the background must not undo unsaved work.
  })
  if (!site.data) return site.error ? <ErrorNotice error={site.error} /> : <Loading />
  return <Editor site={site.data} />
}

const draftOf = ({ brand_color, accent_color, font, sections }: Draft): Draft => ({
  brand_color,
  accent_color,
  font,
  sections,
})

function Editor({ site }: { site: Site }) {
  const { api, id, restaurant } = useRestaurant()
  const [draft, setDraft] = useState<Draft>(() => draftOf(site))
  const [saved, setSaved] = useState(draft)
  const [version, setVersion] = useState(site.version)
  const [open, setOpen] = useState<string | null>(null)
  const changed = draft !== saved
  const save = useAction(
    () => apiPut<Site>(`${api}/site/`, { ...draft, version }),
    {
      refresh: [['public', restaurant.slug]],
      success: 'Your page is published',
      onSuccess: (next) => {
        const fresh = draftOf(next)
        setVersion(next.version)
        setDraft(fresh)
        setSaved(fresh)
      },
    },
  )
  const errors = fieldErrors(save.error)
  useEffect(() => {
    if (!changed) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [changed])

  const set = (values: Partial<Draft>) => setDraft({ ...draft, ...values })
  const change = (next: Section) =>
    set({ sections: draft.sections.map((entry) => (entry.id === next.id ? next : entry)) })
  function move(index: number, by: number) {
    const sections = [...draft.sections]
    const [section] = sections.splice(index, 1)
    sections.splice(index + by, 0, section!)
    set({ sections })
  }
  const there = (kind: Kind) =>
    ONCE.includes(kind) ? draft.sections.find((entry) => entry.kind === kind) : undefined
  function add(kind: Kind) {
    const old = there(kind)
    if (old) {
      // A second one would only repeat it further down. So show where it is.
      if (old.is_visible === false) change({ ...old, is_visible: true })
      setOpen(old.id)
      return
    }
    const section: Section = {
      id: randomId().slice(0, 18),
      kind,
      is_visible: true,
      title: '',
      body: '',
      images: [],
      item_ids: [],
      questions: [],
    }
    set({ sections: [...draft.sections, section] })
    setOpen(section.id)
  }

  return (
    <>
      <PageHeader
        title="Website"
        intro="Your own page. Guests see it once you publish."
        actions={
          <>
            {changed && <Badge tone="warn">Not published</Badge>}
            <a
              href={`/r/${restaurant.slug}`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex min-h-11 items-center gap-2 px-3 font-semibold text-brand hover:underline"
            >
              <ExternalLink className="size-4" aria-hidden /> Open the page
            </a>
            <Button
              variant="primary"
              disabled={!changed}
              busy={save.isPending}
              onClick={() => save.mutate()}
            >
              Publish
            </Button>
          </>
        }
      />
      <ErrorNotice error={save.error} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[26rem_minmax(0,1fr)]">
        <div className="space-y-5">
          <Card>
            <h2 className="text-lg font-bold">Look</h2>
            <ul className="mt-3 flex flex-wrap gap-2" aria-label="Ready-made colours">
              {PALETTES.map(([name, brand, accent]) => (
                <li key={name}>
                  <button
                    type="button"
                    aria-pressed={draft.brand_color === brand && draft.accent_color === accent}
                    onClick={() => set({ brand_color: brand, accent_color: accent })}
                    className="inline-flex min-h-9 items-center gap-2 rounded-full border border-line bg-surface pr-3 pl-1.5 text-sm font-medium hover:border-brand/50 aria-pressed:ring-2 aria-pressed:ring-brand"
                  >
                    <span
                      aria-hidden
                      className="size-6 rounded-full"
                      style={{ background: `linear-gradient(135deg, ${brand} 55%, ${accent} 55%)` }}
                    />
                    {name}
                  </button>
                </li>
              ))}
            </ul>
            <div className="mt-4 grid grid-cols-2 gap-4">
              <ColorInput
                label="Main colour"
                value={draft.brand_color}
                problem={errors.brand_color}
                onChange={(brand_color) => set({ brand_color })}
              />
              <ColorInput
                label="Buttons"
                value={draft.accent_color}
                problem={errors.accent_color}
                onChange={(accent_color) => set({ accent_color })}
              />
            </div>
            <label className="mt-4 block text-sm font-medium">
              Headlines
              <select
                className={INPUT}
                value={draft.font}
                onChange={(event) => set({ font: event.target.value as Theme['font'] })}
              >
                <option value="modern">Modern</option>
                <option value="classic">Classic</option>
                <option value="round">Round</option>
              </select>
            </label>
            <p className="mt-3 text-sm text-muted">
              The logo, the cover picture and the description are in the settings.
            </p>
          </Card>
          <section aria-labelledby="parts">
            <h2 id="parts" className="mb-3 text-lg font-bold">
              On the page
            </h2>
            <ol className="space-y-2">
              {draft.sections.map((section, index) => (
                <li key={section.id}>
                  <SectionRow
                    section={section}
                    open={open === section.id}
                    onOpen={() => setOpen(open === section.id ? null : section.id)}
                    onChange={change}
                    onRemove={() =>
                      set({ sections: draft.sections.filter((entry) => entry !== section) })
                    }
                    onUp={index > 0 ? () => move(index, -1) : undefined}
                    onDown={index < draft.sections.length - 1 ? () => move(index, 1) : undefined}
                  />
                </li>
              ))}
            </ol>
          </section>
          <Card>
            <h2 className="text-lg font-bold">Add a part</h2>
            <ul className="mt-3 flex flex-wrap gap-2">
              {(Object.keys(KIND) as Kind[])
                .filter((kind) => kind !== 'menu')
                .map((kind) => {
                  const { label, icon: Icon } = KIND[kind]
                  return (
                    <li key={kind}>
                      <Button
                        size="small"
                        disabled={draft.sections.length >= 25}
                        onClick={() => add(kind)}
                      >
                        <Icon aria-hidden /> {label}
                        {there(kind) && (
                          <>
                            <Check aria-hidden className="text-good" />
                            <span className="sr-only">, on the page already</span>
                          </>
                        )}
                      </Button>
                    </li>
                  )
                })}
            </ul>
          </Card>
        </div>
        <Preview key={id} draft={draft} focus={open} />
      </div>
    </>
  )
}

/** The real page with the unsaved changes, made small. One can look at it but not use it. */
function Preview({ draft, focus }: { draft: Draft; focus: string | null }) {
  const { restaurant } = useRestaurant()
  const page = usePublicRestaurant(restaurant.slug)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // Only this box moves. scrollIntoView would also move the editor beside it.
    const part = focus && box.current?.querySelector(`[data-part="${focus}"]`)
    if (!part || !box.current) return
    const by = part.getBoundingClientRect().top - box.current.getBoundingClientRect().top
    box.current.scrollTop += by - 12
  }, [focus, page.data])
  return (
    <section aria-label="Preview" className="xl:sticky xl:top-6">
      <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-raised">
        <p className="flex items-center gap-1.5 border-b border-line bg-canvas px-4 py-2.5 text-sm text-muted">
          <Eye className="size-4" aria-hidden /> How guests will see it
        </p>
        <div
          ref={box}
          className="max-h-[80dvh] overflow-y-auto"
          tabIndex={0}
          role="region"
          aria-label="Preview, scrollable"
        >
          <ErrorNotice error={page.error} />
          {page.data && (
            <div inert className="bg-canvas [zoom:0.62]">
              <Themed theme={draft}>
                <RestaurantView
                  restaurant={{
                    ...page.data,
                    site: {
                      ...draft,
                      sections: draft.sections.filter((section) => section.is_visible !== false),
                    },
                  }}
                  preview
                />
              </Themed>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function ColorInput({
  label,
  value,
  problem,
  onChange,
}: {
  label: string
  value: string
  problem?: string[]
  onChange: (value: string) => void
}) {
  return (
    <label className="text-sm font-medium">
      {label}
      <span className="mt-1 flex min-h-11 items-center gap-2 rounded-md border border-line bg-surface px-2">
        <input
          type="color"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="h-8 w-10 cursor-pointer rounded border-0 bg-transparent"
        />
        <span className="tabular font-normal text-muted">{value}</span>
      </span>
      {problem && <span className="mt-1 block font-normal text-bad">{problem.join(' ')}</span>}
    </label>
  )
}

function SectionRow({
  section,
  open,
  onOpen,
  onChange,
  onRemove,
  onUp,
  onDown,
}: {
  section: Section
  open: boolean
  onOpen: () => void
  onChange: (section: Section) => void
  onRemove: () => void
  onUp?: () => void
  onDown?: () => void
}) {
  const { label, hint, icon: Icon } = KIND[section.kind]
  const hidden = section.is_visible === false
  const fixed = section.kind === 'menu'
  const name = section.title || label
  const icon =
    'grid size-9 place-items-center rounded-md text-muted hover:bg-canvas hover:text-ink disabled:opacity-30'
  return (
    <div className={`rounded-lg border border-line bg-surface shadow-card ${hidden ? 'opacity-70' : ''}`}>
      <div className="flex items-center gap-1 p-2">
        <button
          type="button"
          aria-expanded={fixed ? undefined : open}
          disabled={fixed}
          onClick={onOpen}
          className="flex min-w-0 grow items-center gap-3 rounded-md p-1.5 text-left enabled:hover:bg-canvas"
        >
          <span className="grid size-9 shrink-0 place-items-center rounded-md bg-brand-soft text-brand">
            <Icon className="size-5" aria-hidden />
          </span>
          <span className="min-w-0">
            <span className="block truncate font-semibold">{name}</span>
            <span className="block truncate text-sm text-muted">
              {hidden ? 'Hidden' : section.title ? label : hint}
            </span>
          </span>
        </button>
        <button type="button" className={icon} disabled={!onUp} onClick={onUp} aria-label={`Move ${name} up`}>
          <ArrowUp className="size-4" aria-hidden />
        </button>
        <button type="button" className={icon} disabled={!onDown} onClick={onDown} aria-label={`Move ${name} down`}>
          <ArrowDown className="size-4" aria-hidden />
        </button>
        {!fixed && (
          <button
            type="button"
            className={icon}
            aria-label={hidden ? `Show ${name}` : `Hide ${name}`}
            onClick={() => onChange({ ...section, is_visible: hidden })}
          >
            {hidden ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
          </button>
        )}
      </div>
      {open && !fixed && (
        <div className="space-y-4 border-t border-line p-4">
          <SectionFields section={section} onChange={onChange} />
          <Button size="small" variant="danger" onClick={onRemove}>
            <Trash2 aria-hidden /> Remove this part
          </Button>
        </div>
      )}
    </div>
  )
}

function SectionFields({
  section,
  onChange,
}: {
  section: Section
  onChange: (section: Section) => void
}) {
  const { kind, title = '', body = '', images = [], questions = [] } = section
  const set = (values: Partial<Section>) => onChange({ ...section, ...values })
  return (
    <>
      <label className="block text-sm font-medium">
        Headline
        <input
          className={INPUT}
          value={title}
          maxLength={100}
          onChange={(event) => set({ title: event.target.value })}
        />
      </label>
      {['text', 'picture', 'highlights', 'hours', 'reserve'].includes(kind) && (
        <label className="block text-sm font-medium">
          Text
          <textarea
            className={INPUT}
            rows={kind === 'text' || kind === 'picture' ? 5 : 2}
            value={body}
            maxLength={3000}
            onChange={(event) => set({ body: event.target.value })}
          />
        </label>
      )}
      {(kind === 'picture' || kind === 'gallery') && (
        <PictureFields
          images={images}
          most={kind === 'picture' ? 1 : 12}
          onChange={(next) => set({ images: next })}
        />
      )}
      {kind === 'highlights' && (
        <DishFields chosen={section.item_ids ?? []} onChange={(item_ids) => set({ item_ids })} />
      )}
      {kind === 'questions' && (
        <div className="space-y-4">
          {questions.map((entry, index) => {
            const put = (values: Partial<typeof entry>) =>
              set({ questions: questions.map((q, i) => (i === index ? { ...q, ...values } : q)) })
            return (
              <fieldset key={index} className="rounded-md border border-line p-3">
                <legend className="px-1 text-sm font-medium">Question {index + 1}</legend>
                <input
                  aria-label={`Question ${index + 1}`}
                  className={INPUT}
                  value={entry.question}
                  maxLength={200}
                  placeholder="Do you have parking?"
                  onChange={(event) => put({ question: event.target.value })}
                />
                <textarea
                  aria-label={`Answer ${index + 1}`}
                  className={INPUT}
                  rows={2}
                  value={entry.answer}
                  maxLength={1000}
                  placeholder="The answer"
                  onChange={(event) => put({ answer: event.target.value })}
                />
                <Button
                  size="small"
                  variant="quiet"
                  onClick={() => set({ questions: questions.filter((_, i) => i !== index) })}
                >
                  Remove
                </Button>
              </fieldset>
            )
          })}
          <Button
            size="small"
            disabled={questions.length >= 15}
            onClick={() => set({ questions: [...questions, { question: '', answer: '' }] })}
          >
            <Plus aria-hidden /> Add a question
          </Button>
        </div>
      )}
    </>
  )
}

type SectionImage = NonNullable<Section['images']>[number]

function PictureFields({
  images,
  most,
  onChange,
}: {
  images: SectionImage[]
  most: number
  onChange: (images: SectionImage[]) => void
}) {
  const { api } = useRestaurant()
  const upload = useAction(async (files: File[]) => {
    const added: SectionImage[] = []
    for (const file of files.slice(0, most === 1 ? 1 : most - images.length)) {
      const form = new FormData()
      form.set('image', file)
      const { id, url } = await apiPost<Schemas['SiteImage']>(`${api}/site/images/`, form)
      added.push({ id, url, caption: '' })
    }
    onChange(most === 1 ? added : [...images, ...added])
  })
  return (
    <div>
      <ul className="space-y-2">
        {images.map((image, index) => (
          <li key={image.id} className="flex items-center gap-3">
            <img src={image.url} alt="" className="size-14 rounded-md object-cover" />
            <input
              aria-label="What the picture shows"
              placeholder="What it shows"
              maxLength={150}
              value={image.caption}
              onChange={(event) =>
                onChange(
                  images.map((entry, i) =>
                    i === index ? { ...entry, caption: event.target.value } : entry,
                  ),
                )
              }
              className="min-h-11 min-w-0 grow rounded-md border border-line px-3"
            />
            <button
              type="button"
              aria-label="Remove the picture"
              onClick={() => onChange(images.filter((entry) => entry !== image))}
              className="grid size-9 place-items-center rounded-md text-muted hover:bg-canvas"
            >
              <X className="size-4" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
      {(most === 1 || images.length < most) && (
        <label className="mt-3 inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm font-semibold shadow-card focus-within:outline-2 focus-within:outline-brand hover:border-brand/50">
          <ImageUp className="size-4" aria-hidden />
          {upload.isPending ? 'Uploading…' : most === 1 ? 'Choose a picture' : 'Add pictures'}
          <input
            type="file"
            multiple={most > 1}
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            disabled={upload.isPending}
            onChange={(event) => {
              upload.mutate([...(event.target.files ?? [])])
              event.target.value = ''
            }}
          />
        </label>
      )}
      <ErrorNotice error={upload.error} />
    </div>
  )
}

function DishFields({ chosen, onChange }: { chosen: string[]; onChange: (ids: string[]) => void }) {
  const { api, id } = useRestaurant()
  const items = useQuery({
    queryKey: ['menu-items', id, 'names'],
    queryFn: ({ signal }) => apiGet<Schemas['MenuItemList']>(`${api}/menu/items/`, signal),
    select: (data) => data.results,
  })
  return (
    <fieldset>
      <legend className="text-sm font-medium">Dishes ({chosen.length} of 8)</legend>
      <div className="mt-2 flex max-h-60 flex-wrap gap-2 overflow-y-auto">
        {items.data?.map((item) => {
          const on = chosen.includes(item.id)
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={on}
              disabled={!on && chosen.length >= 8}
              onClick={() => onChange(on ? chosen.filter((e) => e !== item.id) : [...chosen, item.id])}
              className="min-h-9 rounded-full border border-line px-3 text-sm font-medium hover:border-brand/50 disabled:opacity-40 aria-pressed:border-brand aria-pressed:bg-brand aria-pressed:text-white"
            >
              {item.name}
            </button>
          )
        })}
      </div>
      <ErrorNotice error={items.error} />
    </fieldset>
  )
}

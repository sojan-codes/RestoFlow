import { Star } from 'lucide-react'
import { useState } from 'react'

const WORDS = ['', 'Bad', 'Not so good', 'All right', 'Good', 'Wonderful']

export function Stars({ rating }: { rating: number }) {
  return (
    <span role="img" aria-label={`${rating} out of 5 stars`} className="inline-flex gap-0.5">
      {[1, 2, 3, 4, 5].map((star) => (
        <Star
          key={star}
          aria-hidden
          className={`size-4.5 ${star <= rating ? 'fill-accent text-accent-strong' : 'text-line'}`}
        />
      ))}
    </span>
  )
}

/** Choosing one to five stars, with the mouse, a finger or the arrow keys. */
export function StarInput({
  value,
  onChange,
}: {
  value: number
  onChange: (value: number) => void
}) {
  const [over, setOver] = useState(0)
  const shown = over || value
  return (
    <fieldset>
      <legend className="text-sm font-medium">Your rating</legend>
      <div className="mt-1 flex items-center gap-1" onMouseLeave={() => setOver(0)}>
        {[1, 2, 3, 4, 5].map((star) => (
          <label
            key={star}
            onMouseEnter={() => setOver(star)}
            className="cursor-pointer rounded-md p-1 transition has-checked:scale-110 has-focus-visible:outline-2 has-focus-visible:outline-brand"
          >
            <input
              type="radio"
              name="rating"
              value={star}
              required
              checked={value === star}
              onChange={() => onChange(star)}
              className="sr-only"
            />
            <span className="sr-only">
              {star} {star === 1 ? 'star' : 'stars'}, {WORDS[star]}
            </span>
            <Star
              aria-hidden
              className={`size-9 transition-colors ${star <= shown ? 'fill-accent text-accent-strong' : 'text-line'}`}
            />
          </label>
        ))}
        <span aria-hidden className="ml-2 font-semibold text-muted">
          {WORDS[shown]}
        </span>
      </div>
    </fieldset>
  )
}

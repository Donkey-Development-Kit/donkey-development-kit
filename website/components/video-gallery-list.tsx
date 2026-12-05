'use client'

import React, { useMemo, useState } from 'react'
import Link from 'next/link'

/* The filterable video gallery (#2026). The server (components/index.tsx,
 * VideoGallery) passes each video's map entry, its published duration and its
 * page's status; this list filters them by search text and tag. Filtering is
 * client-side, so every card is in the HTML for search engines and for visitors
 * without JavaScript. Styles live in ../styles/globals.css (.af-video-*). */

type Tag = 'Intro' | 'Feature' | 'Tutorial'

export type VideoEntry = {
  id: string
  title: string
  module: string
  tag: Tag
  page: string
  duration: number | null
  status: { label: string; tone: 'live' | 'roadmap' | 'neutral' | 'accent'; summary: string }
}

const TAGS: ('All' | Tag)[] = ['All', 'Intro', 'Feature', 'Tutorial']

function duration(seconds: number | null): string {
  if (seconds === null) return 'Coming soon'
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

export function VideoGalleryList({ entries }: { entries: VideoEntry[] }) {
  const [query, setQuery] = useState('')
  const [tag, setTag] = useState<'All' | Tag>('All')

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    return entries.filter(
      e =>
        (tag === 'All' || e.tag === tag) &&
        (q === '' || `${e.title} ${e.module} ${e.tag}`.toLowerCase().includes(q)),
    )
  }, [entries, query, tag])

  const modules = [...new Set(shown.map(e => e.module))]

  return (
    <div className="af-video-gallery">
      <div className="af-video-controls">
        <input
          type="search"
          className="af-video-search"
          placeholder="Search videos"
          aria-label="Search videos"
          value={query}
          onChange={ev => setQuery(ev.target.value)}
        />
        <div className="af-video-chips" role="group" aria-label="Filter by type">
          {TAGS.map(t => (
            <button
              key={t}
              type="button"
              className="af-video-chip"
              aria-pressed={tag === t}
              onClick={() => setTag(t)}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <p className="af-video-count" aria-live="polite">
        {shown.length} of {entries.length} videos
      </p>
      {modules.map(module => (
        <section key={module}>
          <h2>{module}</h2>
          <div className="af-card-grid">
            {shown
              .filter(e => e.module === module)
              .map(e => (
                <Link key={e.id} href={e.page} className="af-card">
                  <span className="af-card-head">
                    <span className="af-card-title">{e.title}</span>
                  </span>
                  <span className="af-card-body">
                    {duration(e.duration)} · Related docs →
                  </span>
                  <span className="af-card-badges">
                    <span className={`af-badge af-badge-${e.tag === 'Tutorial' ? 'accent' : 'neutral'}`}>{e.tag}</span>{' '}
                    <span className={`af-badge af-badge-${e.status.tone}`} title={e.status.summary}>
                      {e.status.label}
                    </span>
                  </span>
                </Link>
              ))}
          </div>
        </section>
      ))}
      {shown.length === 0 && <p>No videos match. Clear the search or pick another type.</p>}
    </div>
  )
}

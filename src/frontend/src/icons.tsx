const paths = {
  home: <><path d="m3 10 9-7 9 7v10H3z"/><path d="M9 20v-6h6v6"/></>,
  farm: <><path d="M3 20v-9l9-7 9 7v9z"/><path d="M8 20v-6h8v6M8 14l8 6m0-6-8 6M10 10h4"/></>,
  products: <><path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9m-4-15.75 8 4.5"/></>,
  sales: <><path d="M4 4v16h16"/><path d="m7 15 4-5 4 2 5-6"/></>,
  promotions: <><path d="M3 4h8l10 10-7 7L4 11z"/><circle cx="8" cy="8" r=".75"/></>,
  segments: <><circle cx="9" cy="8" r="3"/><path d="M3 20v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2m1-15a3 3 0 0 1 0 6m2 3a4 4 0 0 1 3 4v2"/></>,
  chat: <><path d="M20 11.5c0 3.6-3.6 6.5-8 6.5-1 0-2-.15-2.9-.45L5 20l.85-4.2A6.1 6.1 0 0 1 4 11.5C4 7.9 7.6 5 12 5s8 2.9 8 6.5Z"/><path d="M8.5 10.5h7m-7 3h4"/></>,
  journal: <><rect x="5" y="4" width="14" height="16" rx="1"/><path d="M9 4v16m3-11h4m-4 4h4"/></>,
  sources: <><ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0"/></>,
  more: <><circle cx="5" cy="12" r=".9"/><circle cx="12" cy="12" r=".9"/><circle cx="19" cy="12" r=".9"/></>,
  chevron: <path d="m7 9 5 5 5-5"/>,
  settings: <><path d="m10 3-.8 2.5-2 .9L4.8 5.3 2.9 8.6l1.9 1.8v2.4l-1.9 1.8 1.9 3.3 2.4-1.1 2 .9.8 2.5h4l.8-2.5 2-.9 2.4 1.1 1.9-3.3-1.9-1.8v-2.4l1.9-1.8-1.9-3.3-2.4 1.1-2-.9L14 3z"/><circle cx="12" cy="11.6" r="2.8"/></>,
  calendar: <><rect x="4" y="6" width="16" height="14" rx="1"/><path d="M8 4v4m8-4v4M4 10h16m-12 5h2m4 0h2"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
  send: <><path d="m3 4 18 8-18 8 3-8z"/><path d="M6 12h15"/></>,
  upload: <><path d="M12 16V4m-5 5 5-5 5 5M4 16v4h16v-4"/></>,
  download: <><path d="M12 4v12m-5-5 5 5 5-5M4 16v4h16v-4"/></>,
  logout: <><path d="M10 4H4v16h6m-2-8h13m-5-5 5 5-5 5"/></>,
} as const

export type IconName = keyof typeof paths

export function Icon({ name }: { name: IconName }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  )
}

import React from 'react'

const paths = {
  logo: 'm8 6-6 6 6 6m8-12 6 6-6 6m-3-14-2 16',
  chat: 'M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l1.5-3A7.5 7.5 0 1 1 20 11.5Z',
  plus: 'M12 5v14M5 12h14',
  sidebar: 'M4 5h16v14H4zM9 5v14',
  close: 'm6 6 12 12M6 18 18 6',
  check: 'm5 12 4 4L19 6',
  progress: 'M12 3a9 9 0 1 0 9 9',
  warning: 'M12 9v4m0 4h.01M12 3 2 20h20L12 3Z',
  trash: 'M4 7h16M9 7V4h6v3m3 0-.8 13H6.8L6 7m4 4v5m4-5v5',
  folder: 'M3 7V5h6l2 2h10v12H3V7Z',
  clip: 'm8 13 6-6a2.5 2.5 0 0 1 3.5 3.5l-7.5 7.5a4 4 0 0 1-5.7-5.7l8-8',
  send: 'M12 19V5m-6 6 6-6 6 6',
  stop: 'M7 7h10v10H7z',
  chevron: 'm7 10 5 5 5-5',
  arrow: 'M7 17 17 7M7 7h10v10',
  back: 'M20 12H4m7-7-7 7 7 7',
  terminal: 'm5 7 5 5-5 5m8 0h6',
  chip: 'M7 7h10v10H7zM10 10h4v4h-4zM10 4v3m4-3v3m-4 10v3m4-3v3M4 10h3m-3 4h3m10-4h3m-3 4h3',
  document: 'M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6',
  image: 'M4 4h16v16H4zM4 16l5-5 4 4 3-3 4 4M15 8h.01',
  edit: 'M4 20h4L19 9l-4-4L4 16v4ZM13 7l4 4',
  brush: 'm10 13 8-9 3 3-9 8m-2-2a3 3 0 0 0-4 3c0 2-1 3-3 4 4 1 8 0 9-3a3 3 0 0 0-2-4Z',
  target: 'M12 2v4m0 12v4M2 12h4m12 0h4M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0Zm-8 0h.01',
  eraser: 'm4 13 8-9a2 2 0 0 1 3 0l5 5a2 2 0 0 1 0 3l-7 8H9l-5-4a2 2 0 0 1 0-3Zm4-4 9 8m-5 3h8',
  expand: 'M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  refresh: 'M20 8a8 8 0 1 0 .1 8M20 4v4h-4',
  zoomIn: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm5 12 4 4M8 11h6m-3-3v6',
  zoomOut: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm5 12 4 4M8 11h6',
}

export function Icon({ name, className = 'size-5' }) {
  return (
    <svg aria-hidden="true" className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  )
}

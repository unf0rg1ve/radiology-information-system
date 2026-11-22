// Small, consistent symbols for the imaging workspace. Labels live on controls.
const paths = {
  series: 'M4 4h12v12H4z M8 20h12V8 M8 8h4 M8 12h4',
  Scroll: 'M5 8h14M5 16h14M12 3v18M9 6l3-3 3 3M9 18l3 3 3-3',
  WindowLevel: 'M12 3a9 9 0 1 0 0 18V3Z M12 3a9 9 0 0 1 0 18',
  ZoomAndPan: 'M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3',
  Ruler: 'm3 16 13-13 5 5L8 21zM7 12l2 2M10 9l2 2M13 6l2 2',
  Protractor: 'M4 4v16h16M4 12a8 8 0 0 1 8 8M4 20 18 6',
  Rectangle: 'M4 5h16v14H4z',
  Ellipse: 'M21 12a9 7 0 1 1-18 0 9 7 0 0 1 18 0',
  Arrow: 'M5 19 19 5M9 5h10v10',
  invert: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 3v18M8 7v10M5 10v4',
  fit: 'M9 3H3v6M15 3h6v6M21 15v6h-6M9 21H3v-6M8 8h8v8H8z',
  reset: 'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  undo: 'm8 5-5 5 5 5M3 10h10a7 7 0 0 1 7 7',
  redo: 'm16 5 5 5-5 5M21 10H11a7 7 0 0 0-7 7',
  trash: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  previous: 'm15 5-7 7 7 7',
  next: 'm9 5 7 7-7 7',
  fullscreen: 'M9 3H3v6M15 3h6v6M21 15v6h-6M9 21H3v-6',
  exitFullscreen: 'M3 9h6V3M15 3v6h6M21 15h-6v6M9 21v-6H3',
  info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 11v6M12 7v.5',
  close: 'm6 6 12 12M6 18 18 6',
} as const;

export type ViewerIconName = keyof typeof paths;

export function ViewerIcon({ name }: { name: ViewerIconName }) {
  return <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor"
    strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name]} />
  </svg>;
}

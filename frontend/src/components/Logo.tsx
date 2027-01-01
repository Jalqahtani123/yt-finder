export const Mark = ({ className = "size-6" }: { className?: string }) => (
  <svg viewBox="0 0 24 24" className={className} fill="none" aria-hidden>
    <rect width="24" height="24" rx="6" fill="var(--ink-primary)" />
    <path d="M6 18A12 12 0 0 1 18 6" stroke="var(--bg-canvas)" strokeWidth="1.8" strokeLinecap="round" />
    <path d="M10.5 18A7.5 7.5 0 0 1 18 10.5" stroke="var(--bg-canvas)" strokeWidth="1.8" strokeLinecap="round" />
    <circle cx="16.6" cy="16.6" r="2" fill="var(--accent)" />
  </svg>
);

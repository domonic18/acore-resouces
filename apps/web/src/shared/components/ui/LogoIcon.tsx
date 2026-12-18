interface LogoIconProps {
  className?: string;
}

export function LogoIcon({ className }: LogoIconProps) {
  return (
    <svg className={className} viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="resWood" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="var(--logo-wood-light)" />
          <stop offset="100%" stopColor="var(--logo-wood-dark)" />
        </linearGradient>
        <linearGradient id="resGold" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="var(--logo-gold-light)" />
          <stop offset="50%" stopColor="var(--logo-gold-mid)" />
          <stop offset="100%" stopColor="var(--logo-gold-deep)" />
        </linearGradient>
        <linearGradient id="resGlow" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="var(--logo-glow)" />
          <stop offset="100%" stopColor="var(--logo-gold-light)" />
        </linearGradient>
      </defs>

      <rect
        x="4"
        y="14"
        width="24"
        height="12"
        rx="1.5"
        fill="url(#resWood)"
        stroke="var(--logo-outline)"
        strokeWidth="1"
      />
      <path
        d="M3 14l3.5-7h19l3.5 7H3z"
        fill="url(#resWood)"
        stroke="var(--logo-outline)"
        strokeWidth="1"
        strokeLinejoin="round"
      />
      <rect x="7" y="14" width="2" height="12" fill="url(#resGold)" />
      <rect x="23" y="14" width="2" height="12" fill="url(#resGold)" />
      <rect x="4" y="14" width="24" height="2.5" fill="url(#resGold)" />
      <circle
        cx="16"
        cy="17"
        r="3"
        fill="url(#resGold)"
        stroke="var(--logo-gold-outline)"
        strokeWidth="0.5"
      />
      <rect x="15" y="16" width="2" height="2.5" rx="0.3" fill="var(--logo-outline)" />
      <path d="M16 19l2.5 2.5-2.5 2.5-2.5-2.5 2.5-2.5z" fill="url(#resGlow)" opacity="0.95" />
      <path
        d="M10 11l1-2M22 11l-1-2M16 9v-2"
        stroke="url(#resGlow)"
        strokeWidth="1"
        strokeLinecap="round"
      />
    </svg>
  );
}

interface BrandMarkProps {
  variant?: 'app' | 'channel';
  size?: number;
}

/**
 * Geometric isometric parcel + live-recovery dot emblem.
 * Replaces generic single-letter ("D") square/circle avatars across the app.
 */
export function BrandMark({ variant = 'app', size = 24 }: BrandMarkProps) {
  const isChannel = variant === 'channel';
  const bg = isChannel ? '#0B3D37' : '#0F172A';
  const dotFill = isChannel ? '#25D366' : '#10B981';

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={isChannel ? 'brand-mark-svg channel' : 'brand-mark-svg'}
    >
      <rect width="32" height="32" rx={isChannel ? 16 : 7} fill={bg} />
      <path
        d="M16 7.5L23.5 11.75V20.25L16 24.5L8.5 20.25V11.75L16 7.5Z"
        stroke="#FFFFFF"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
      <path
        d="M8.5 11.75L16 16L23.5 11.75"
        stroke="#FFFFFF"
        strokeWidth="1.75"
        strokeLinejoin="round"
      />
      <path d="M16 16V24.5" stroke="#FFFFFF" strokeWidth="1.75" strokeLinecap="round" />
      <circle cx="23.2" cy="8.8" r="2.9" fill={dotFill} stroke={bg} strokeWidth="1.4" />
    </svg>
  );
}

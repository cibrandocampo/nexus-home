// The app's logo, the same drawing as public/icons/source.svg (the installed app's icon): a house in
// one round stroke with the amber dot as its chimney, on a dark rounded square. Decorative: the app's
// name is always written next to it.
export function Logo({ size = 28, className }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 512 512"
      width={size}
      height={size}
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      <rect width="512" height="512" rx="96" fill="#1a1a2e" />
      <g transform="translate(0 16)">
        <path
          d="M148 380 V276 Q148 248 170 230 L238 172 Q256 156 274 172 L342 230 Q364 248 364 276 V380"
          fill="none"
          stroke="#e2e8f0"
          strokeWidth="72"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="362" cy="110" r="42" fill="#FCD34D" />
      </g>
    </svg>
  );
}

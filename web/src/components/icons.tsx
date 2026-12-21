// Small inline SVG icons (no icon library needed).
const base = {
  width: 22,
  height: 22,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
};

export const MicIcon = () => (
  <svg {...base}>
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
  </svg>
);
export const MicOffIcon = () => (
  <svg {...base}>
    <path d="M15 9.5V6a3 3 0 0 0-5.7-1.3M9 9v2a3 3 0 0 0 5 2.2M5 11a7 7 0 0 0 11.3 5.5M19 11a7 7 0 0 1-.6 2.8M12 18v3M3 3l18 18" />
  </svg>
);
export const ChatIcon = () => (
  <svg {...base}>
    <path d="M4 5h16v11H9l-5 4z" />
    <path d="M8 9.5h8M8 12.5h5" />
  </svg>
);
export const EndIcon = () => (
  <svg {...base}>
    <path d="M3 14.5c5-4.6 13-4.6 18 0l-2.4 2.4-3.3-1.6v-2.5a12 12 0 0 0-6.6 0v2.5L5.4 17z" />
  </svg>
);
export const SendIcon = () => (
  <svg {...base}>
    <path d="M4 12 20 4l-6 16-3-7z" />
  </svg>
);
export const ChevronIcon = () => (
  <svg {...base} width={16} height={16}>
    <path d="m6 9 6 6 6-6" />
  </svg>
);
export const SunIcon = () => (
  <svg {...base} width={20} height={20}>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </svg>
);
export const MoonIcon = () => (
  <svg {...base} width={20} height={20}>
    <path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" />
  </svg>
);
export const SpeakerIcon = () => (
  <svg {...base}>
    <path d="M4 9h4l5-4v14l-5-4H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" />
  </svg>
);
export const WaveLogo = () => (
  <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
    <circle cx="16" cy="16" r="13" fill="rgba(120,215,255,.18)" stroke="rgba(210,245,255,.85)" strokeWidth="1.5" />
    <path d="M5 18c3.5-3 7.5 3 11 0s7.5 3 11 0" stroke="#fff" strokeWidth="1.8" fill="none" strokeLinecap="round" />
    <circle cx="11" cy="10" r="2" fill="rgba(255,255,255,.8)" />
  </svg>
);

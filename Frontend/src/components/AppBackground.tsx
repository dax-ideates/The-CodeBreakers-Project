export function AppBackground() {
  return (
    <div
      aria-hidden="true"
      className="no-print pointer-events-none fixed inset-0 -z-10 overflow-hidden select-none"
    >
      {/* Base Canvas Gradient (Light: Warm Parchment to Glacier Mist | Dark: Deep Midnight Teal) */}
      <div
        className="
          absolute inset-0 transition-colors duration-300
          bg-[linear-gradient(135deg,#f7f4ec_0%,#eff4f4_48%,#e6efef_100%)]
          dark:bg-[linear-gradient(135deg,#07161e_0%,#0b232e_52%,#071922_100%)]
        "
      />

      {/* Ambient Atmospheric Glows inspired by legal-parchment & mineral-teal lighting */}
      <div
        className="
          absolute -top-32 -left-24 h-[34rem] w-[34rem] rounded-full blur-3xl opacity-75 dark:opacity-100
          bg-[radial-gradient(circle,rgba(224,194,132,0.22)_0%,rgba(224,194,132,0)_70%)]
          dark:bg-[radial-gradient(circle,rgba(24,98,112,0.34)_0%,rgba(24,98,112,0)_70%)]
        "
      />
      <div
        className="
          absolute top-[18%] -right-28 h-[38rem] w-[38rem] rounded-full blur-3xl opacity-80 dark:opacity-100
          bg-[radial-gradient(circle,rgba(28,108,118,0.12)_0%,rgba(28,108,118,0)_70%)]
          dark:bg-[radial-gradient(circle,rgba(230,202,145,0.10)_0%,rgba(230,202,145,0)_70%)]
        "
      />
      <div
        className="
          absolute -bottom-36 left-[28%] h-[36rem] w-[44rem] rounded-full blur-3xl opacity-75 dark:opacity-100
          bg-[radial-gradient(circle,rgba(32,108,116,0.10)_0%,rgba(32,108,116,0)_70%)]
          dark:bg-[radial-gradient(circle,rgba(19,86,100,0.28)_0%,rgba(19,86,100,0)_70%)]
        "
      />

      {/* Fine Architectural Drafting Grid (fades gently toward bottom/edges) */}
      <div
        className="
          absolute inset-0 opacity-[0.42] dark:opacity-[0.22]
          bg-[linear-gradient(to_right,rgba(15,61,76,0.05)_1px,transparent_1px),linear-gradient(to_bottom,rgba(15,61,76,0.05)_1px,transparent_1px)]
          dark:bg-[linear-gradient(to_right,rgba(148,210,216,0.08)_1px,transparent_1px),linear-gradient(to_bottom,rgba(148,210,216,0.08)_1px,transparent_1px)]
          bg-[size:64px_64px]
          [mask-image:radial-gradient(ellipse_85%_75%_at_50%_22%,black_35%,transparent_100%)]
        "
      />

      {/* Sweeping Luminous Document Flow Ribbons (SVG) */}
      <svg
        className="absolute inset-0 h-full w-full opacity-75 dark:opacity-90"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
      >
        <defs>
          <linearGradient id="ks-stream-gold-light" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#c99b42" stopOpacity="0" />
            <stop offset="38%" stopColor="#c99b42" stopOpacity="0.22" />
            <stop offset="72%" stopColor="#0f5c6e" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#0f5c6e" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="ks-stream-teal-light" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#0f5c6e" stopOpacity="0" />
            <stop offset="45%" stopColor="#0f5c6e" stopOpacity="0.16" />
            <stop offset="85%" stopColor="#c99b42" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#c99b42" stopOpacity="0" />
          </linearGradient>

          <linearGradient id="ks-stream-gold-dark" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#e6cfa0" stopOpacity="0" />
            <stop offset="35%" stopColor="#e6cfa0" stopOpacity="0.26" />
            <stop offset="70%" stopColor="#5cc4cf" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#5cc4cf" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="ks-stream-teal-dark" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#5cc4cf" stopOpacity="0" />
            <stop offset="45%" stopColor="#5cc4cf" stopOpacity="0.20" />
            <stop offset="82%" stopColor="#e6cfa0" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#e6cfa0" stopOpacity="0" />
          </linearGradient>
        </defs>

        {/* Light Mode Flowing Ribbons */}
        <g className="dark:hidden">
          <path
            d="M-120 210 C 260 120, 560 320, 960 220 C 1220 155, 1360 190, 1560 125"
            stroke="url(#ks-stream-gold-light)"
            strokeWidth="1.5"
          />
          <path
            d="M-80 238 C 300 154, 590 342, 985 246 C 1240 184, 1380 218, 1560 155"
            stroke="url(#ks-stream-teal-light)"
            strokeWidth="1"
          />
          <path
            d="M-100 710 C 280 810, 620 560, 1020 670 C 1260 735, 1390 660, 1560 590"
            stroke="url(#ks-stream-gold-light)"
            strokeWidth="1.75"
          />
          <path
            d="M-60 742 C 320 834, 650 592, 1040 698 C 1280 760, 1410 690, 1560 622"
            stroke="url(#ks-stream-teal-light)"
            strokeWidth="1"
          />
        </g>

        {/* Dark Mode Flowing Ribbons */}
        <g className="hidden dark:block">
          <path
            d="M-120 210 C 260 120, 560 320, 960 220 C 1220 155, 1360 190, 1560 125"
            stroke="url(#ks-stream-gold-dark)"
            strokeWidth="1.5"
          />
          <path
            d="M-80 238 C 300 154, 590 342, 985 246 C 1240 184, 1380 218, 1560 155"
            stroke="url(#ks-stream-teal-dark)"
            strokeWidth="1"
          />
          <path
            d="M-100 710 C 280 810, 620 560, 1020 670 C 1260 735, 1390 660, 1560 590"
            stroke="url(#ks-stream-gold-dark)"
            strokeWidth="1.75"
          />
          <path
            d="M-60 742 C 320 834, 650 592, 1040 698 C 1280 760, 1410 690, 1560 622"
            stroke="url(#ks-stream-teal-dark)"
            strokeWidth="1"
          />
        </g>
      </svg>
    </div>
  );
}

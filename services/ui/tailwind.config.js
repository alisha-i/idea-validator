/** Design tokens — "decision IDE": the app is an editor that compiles an idea into a verdict.
 *  Colours are CSS variables (index.css) so the dark default and the light theme share one set of names. */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        paper: "rgb(var(--paper) / <alpha-value>)",     // editor background
        surface: "rgb(var(--surface) / <alpha-value>)", // panels
        raised: "rgb(var(--raised) / <alpha-value>)",   // hover, inputs, code blocks
        ink: "rgb(var(--ink) / <alpha-value>)",
        muted: "rgb(var(--muted) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        signal: "rgb(var(--signal) / <alpha-value>)",   // the caret: focus, primary action, live state
        string: "rgb(var(--string) / <alpha-value>)",   // ids, paths, quotes — the "string literal" colour
        go: "rgb(var(--go) / <alpha-value>)",
        pivot: "rgb(var(--pivot) / <alpha-value>)",
        nogo: "rgb(var(--nogo) / <alpha-value>)",
        unknown: "rgb(var(--unknown) / <alpha-value>)",
        s1: "rgb(var(--s1) / <alpha-value>)",           // chart series (validated: dataviz validate_palette.js)
        s2: "rgb(var(--s2) / <alpha-value>)",
        s3: "rgb(var(--s3) / <alpha-value>)",
      },
      fontFamily: {
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
        display: ['"JetBrains Mono Variable"', "ui-monospace", "monospace"],
        sans: ['"IBM Plex Sans Variable"', "system-ui", "sans-serif"],
      },
      fontSize: {
        // modular scale ~1.2 on a 15px base — mono text runs wide, so the scale is tighter than for a serif
        xs: ["0.75rem", "1.1rem"], sm: ["0.8125rem", "1.25rem"], base: ["0.9375rem", "1.6rem"],
        lg: ["1.125rem", "1.65rem"], xl: ["1.35rem", "1.85rem"], "2xl": ["1.62rem", "2.05rem"],
        "3xl": ["1.94rem", "2.3rem"], "4xl": ["2.33rem", "2.6rem"], "5xl": ["2.8rem", "3rem"],
        "6xl": ["3.6rem", "3.7rem"], "7xl": ["4.6rem", "4.6rem"],
      },
      borderRadius: { tight: "4px", soft: "8px", pill: "999px" },
      maxWidth: { prose: "68ch" },
      keyframes: {
        blink: { "0%, 49%": { opacity: "1" }, "50%, 100%": { opacity: "0" } },
        type: { from: { clipPath: "inset(0 100% 0 0)" }, to: { clipPath: "inset(0 0 0 0)" } },
        fill: { from: { transform: "scaleX(0)" }, to: { transform: "scaleX(1)" } },
        rise: { from: { opacity: "0", transform: "translateY(4px)" }, to: { opacity: "1", transform: "none" } },
        scan: { from: { transform: "translateX(-100%)" }, to: { transform: "translateX(100%)" } },
        slidein: { from: { transform: "translateX(24px)", opacity: "0" }, to: { transform: "none", opacity: "1" } },
        pop: { from: { transform: "translate(-50%, -48%) scale(.97)", opacity: "0" }, to: { transform: "translate(-50%, -50%) scale(1)", opacity: "1" } },
      },
      animation: {
        blink: "blink 1.05s step-end infinite",
        type: "type 0.7s steps(12, end) both",
        fill: "fill 0.9s cubic-bezier(.2,.8,.2,1) both",
        rise: "rise 0.28s cubic-bezier(.2,.8,.2,1) both",
        scan: "scan 1.4s linear infinite",
        slidein: "slidein .26s cubic-bezier(.2,.8,.2,1) both",
        pop: "pop .18s cubic-bezier(.2,.8,.2,1) both",
      },
    },
  },
  plugins: [],
};

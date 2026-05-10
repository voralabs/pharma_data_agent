import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#091520",
        mist: "#dbe9f4",
        cyan: "#59d0ff",
        ember: "#ff8d4d",
        shell: "#0f1f2d",
      },
      boxShadow: {
        glow: "0 24px 80px rgba(7, 18, 28, 0.35)",
      },
      fontFamily: {
        sans: ["'Source Sans 3'", "ui-sans-serif", "system-ui"],
        display: ["'Space Grotesk'", "ui-sans-serif", "system-ui"],
      },
    },
  },
  plugins: [],
} satisfies Config;

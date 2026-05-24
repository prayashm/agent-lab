import type { Config } from "tailwindcss";

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        ink: {
          50: "#f6f7f9",
          100: "#eceef2",
          200: "#d3d8e1",
          300: "#a4adbd",
          400: "#737e92",
          500: "#525c70",
          600: "#3a4254",
          700: "#262c3b",
          800: "#181d28",
          900: "#0c1018",
        },
        accent: {
          DEFAULT: "#ff8a3d",
          soft: "#ffb986",
        },
      },
      fontFamily: {
        sans: ["ui-sans-serif", "system-ui", "Inter", "sans-serif"],
        mono: ["ui-monospace", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;

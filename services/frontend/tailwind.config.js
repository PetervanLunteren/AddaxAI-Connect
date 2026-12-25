/** @type {import('tailwindcss').Config} */
export default {
  // The `dark` class on <html>, set by public/theme.js
  darkMode: 'class',
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))",
          light: "hsl(var(--primary-light))",
        },
        alert: "hsl(var(--alert))",
        brand: "hsl(var(--brand))",
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))",
        },
        // Messages and states: `subtle` is the tinted surface, `ink` the text
        // or icon, `border` the edge of the tinted surface.
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))",
          ink: "var(--destructive-ink)",
          subtle: "var(--destructive-subtle)",
          border: "var(--destructive-border)",
        },
        success: { ink: "var(--success-ink)", subtle: "var(--success-subtle)", border: "var(--success-border)" },
        warning: { ink: "var(--warning-ink)", subtle: "var(--warning-subtle)", border: "var(--warning-border)" },
        info: { ink: "var(--info-ink)", subtle: "var(--info-subtle)", border: "var(--info-border)" },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      animation: {
        'slide-in-from-right': 'slideInFromRight 0.2s ease-out',
      },
      keyframes: {
        slideInFromRight: {
          '0%': { transform: 'translateX(100%)' },
          '100%': { transform: 'translateX(0)' },
        },
      },
    },
  },
  plugins: [],
}

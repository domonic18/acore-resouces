import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
      },
      colors: {
        bg: {
          DEFAULT: 'var(--bg)',
          elevated: 'var(--bg-elevated)',
          surface: 'var(--bg-surface)',
          hover: 'var(--bg-hover)',
          input: 'var(--bg-input)',
        },
        border: {
          DEFAULT: 'var(--border)',
          hover: 'var(--border-hover)',
          focus: 'var(--border-focus)',
        },
        text: {
          primary: 'var(--text-primary)',
          secondary: 'var(--text-secondary)',
          tertiary: 'var(--text-tertiary)',
        },
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          soft: 'var(--accent-soft)',
        },
        logo: {
          'wood-light': 'var(--logo-wood-light)',
          'wood-dark': 'var(--logo-wood-dark)',
          outline: 'var(--logo-outline)',
          'gold-light': 'var(--logo-gold-light)',
          'gold-mid': 'var(--logo-gold-mid)',
          'gold-deep': 'var(--logo-gold-deep)',
          'gold-outline': 'var(--logo-gold-outline)',
          glow: 'var(--logo-glow)',
        },
        relationship: {
          ok: 'var(--relationship-ok)',
          mismatch: 'var(--relationship-mismatch)',
          missing: 'var(--relationship-missing)',
        },
        success: 'var(--success)',
        warning: 'var(--warning)',
        danger: 'var(--danger)',
        info: 'var(--info)',
      },
      borderRadius: {
        sm: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
      },
      boxShadow: {
        DEFAULT: 'var(--shadow)',
      },
    },
  },
  plugins: [],
} satisfies Config;

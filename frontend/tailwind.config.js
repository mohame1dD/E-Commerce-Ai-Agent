/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F5F6F8',
        ink: { DEFAULT: '#172033', soft: '#2A3550' },
        signal: { DEFAULT: '#D6246E', soft: '#FBE7EF', dark: '#A8174F' },
        harbor: { DEFAULT: '#0E7C7B', soft: '#E3F3F2', dark: '#0A5E5D' },
        line: '#DDE1E7',
        muted: '#5B6475',
        warn: { DEFAULT: '#9A5B00', soft: '#FFF4DE' },
        danger: { DEFAULT: '#B42318', soft: '#FDECEA' },
      },
      fontFamily: {
        display: ['"Bricolage Grotesque Variable"', '"IBM Plex Sans Arabic"', 'system-ui', 'sans-serif'],
        sans: ['"IBM Plex Sans"', '"IBM Plex Sans Arabic"', 'system-ui', 'sans-serif'],
      },
      borderRadius: { ctl: '10px', card: '14px', ticket: '18px' },
      maxWidth: { page: '1280px' },
    },
  },
  plugins: [],
}

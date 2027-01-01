import { createTheme, type CSSVariablesResolver, type MantineColorsTuple } from '@mantine/core'

/** Tesserari's identity: glass mosaic tiles (smalti) set in cool lime plaster.
 *  Plaster is the page, Lapis the ink, Verdigris the action colour, Grout every hairline,
 *  and Gilt is kept for the one tile that matters (the mark, and "arrived complete"). */
export const BRAND = {
  plaster: '#EEF1EC',
  lapis: '#18233A',
  verdigris: '#0D6B66',
  grout: '#C8CFC9',
  gilt: '#C99A2E',
} as const

const verdigris: MantineColorsTuple = [
  '#e8f4f3', '#cfe7e5', '#a0d0cc', '#6db7b1', '#43a099',
  '#28908a', '#178680', '#0d6b66', '#065c57', '#004a46',
]
const lapis: MantineColorsTuple = [
  '#eef1f7', '#d9deea', '#b0bbd3', '#8697bb', '#6377a7',
  '#4c639b', '#3d5288', '#2d3f6c', '#223152', '#18233a',
]
const gilt: MantineColorsTuple = [
  '#fbf6e8', '#f4e9c8', '#e9d495', '#dcbd62', '#d1aa40',
  '#c99a2e', '#b08424', '#8f6a1c', '#6e5115', '#4d390e',
]
/** Greys tinted toward the plaster, so borders and dimmed text belong to the same wall.
 *  gray.3 is Grout; gray.6 (dimmed text) keeps 4.9:1 contrast even on Plaster. */
const gray: MantineColorsTuple = [
  '#f7f9f6', '#eef1ec', '#e1e6e1', '#c8cfc9', '#adb6af',
  '#88928b', '#5f6962', '#4b544e', '#363d39', '#222824',
]

export const theme = createTheme({
  colors: { verdigris, lapis, gilt, gray },
  primaryColor: 'verdigris',
  primaryShade: 7,
  black: BRAND.lapis,
  fontFamily: "'Schibsted Grotesk Variable', system-ui, sans-serif",
  fontFamilyMonospace: "ui-monospace, 'SF Mono', Menlo, monospace",
  defaultRadius: 'sm',
  radius: { xs: '2px', sm: '4px', md: '6px', lg: '8px', xl: '12px' },
  lineHeights: { xs: '1.45', sm: '1.5', md: '1.55', lg: '1.55', xl: '1.5' },
  headings: {
    fontFamily: "'Schibsted Grotesk Variable', system-ui, sans-serif",
    fontWeight: '750',
    sizes: {
      h1: { fontSize: '3.25rem', lineHeight: '1.04', fontWeight: '820' },
      h2: { fontSize: '1.875rem', lineHeight: '1.15' },
      h3: { fontSize: '1.375rem', lineHeight: '1.25' },
      h4: { fontSize: '1.125rem', lineHeight: '1.3', fontWeight: '700' },
    },
  },
  components: {
    Badge: { defaultProps: { radius: 'xs' } },
    Paper: { defaultProps: { radius: 'sm' } },
  },
})

/** Hairlines are Grout. The page itself is painted Plaster in styles.css (only <body>):
 *  Mantine also uses --mantine-color-body for Paper, menus and modals, which stay white so
 *  content reads as tiles set on the wall. */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: { '--mantine-color-default-border': BRAND.grout },
  dark: {},
})

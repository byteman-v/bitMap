// Button icons shared by the app's pages (used by the calculator window): static SVG markup drawn with the
// button's text color (currentColor). If this file is missing, buttons fall back to a text glyph.
(function () {
  if (window.mmIcons) return;
  const svg = (d) =>
    '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" fill="none" stroke="currentColor" ' +
    'stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    d +
    '"/></svg>';
  window.mmIcons = {
    recipe: svg('M3.5 1.5H12.5V14.5H3.5ZM6 5H10M6 8H10M6 11H8.5'),
    checks: svg('M4 3.2L6 5.2L11.5 1.2M4 8.2L6 10.2L11.5 6.2M4 13.2L6 15.2L11.5 11.2'),
    unfold: svg('M5 4.5L8 1.5L11 4.5M5 11.5L8 14.5L11 11.5M3 8H13'),
    fold: svg('M5 1.5L8 4.5L11 1.5M5 14.5L8 11.5L11 14.5M3 8H13'),
    markAll: svg('M2.5 2.5H13.5V13.5H2.5ZM5 8L7.2 10.2L11 5.8'),
    unmarkAll: svg('M2.5 2.5H13.5V13.5H2.5Z'),
  };
})();

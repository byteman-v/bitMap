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
    stock: svg('M2 5.5L8 2.5L14 5.5V13.5H2ZM2 5.5H14M6.5 8.5H9.5'),
    edit: svg('M3 13L3.6 10.4L10.8 3.2L12.8 5.2L5.6 12.4ZM9.6 4.4L11.6 6.4'),
    search: svg('M11.5 7A4.5 4.5 0 1 1 2.5 7A4.5 4.5 0 1 1 11.5 7ZM10.3 10.3L14 14'),
    eye: svg('M1.5 8C1.5 8 4 3.5 8 3.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8ZM10 8A2 2 0 1 1 6 8A2 2 0 1 1 10 8Z'),
    reset: svg('M2.8 8A5.2 5.2 0 1 0 4.4 4.2M2.8 2.2V5.4H6'),
    info: svg('M14 8A6 6 0 1 1 2 8A6 6 0 1 1 14 8ZM8 7.3V11M8 5V5.1'),
    calc: svg('M3.5 1.5H12.5V14.5H3.5ZM5.5 4.5H10.5M5.6 8H5.7M8 8H8.1M10.4 8H10.5M5.6 11H5.7M8 11H8.1M10.4 11H10.5'),
    settings: svg(
      'M2.5 4H8.5M11.5 4H13.5M10 2.5V5.5M2.5 8H4.5M7.5 8H13.5M6 6.5V9.5M2.5 12H10M13 12H13.5M11.5 10.5V13.5',
    ),
    minimize: svg('M4 8H12'),
    close: svg('M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5'),
    anchor: svg('M9.3 3A1.3 1.3 0 1 1 6.7 3A1.3 1.3 0 1 1 9.3 3ZM8 4.3V14M5.5 6.8H10.5M3 9A5 5 0 0 0 13 9'),
    check: svg('M3.5 8.5L6.5 11.5L12.5 4.5'),
  };
})();

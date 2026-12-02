// Window frame markup shared by the minimap and the calculator (rules and colors are in frame.css). The map
// page gets it through window.mmFrame.build(); the calculator page has an empty #mm-frame filled here.
// The corner is inline SVG, not a background image: a data: image cannot see the page's CSS variables.
(function () {
  if (window.mmFrame) return;
  const CORNER =
    '<svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true">' +
    '<path class="mm-c1" d="M0 0H18V5H5V18H0Z"/>' +
    '<path class="mm-c2" d="M0 0H8L0 8Z"/>' +
    '<path class="mm-c3" d="M2 18V9L9 2H18" fill="none" stroke-width="2"/>' +
    '<path class="mm-c4" d="M5.5 16V10.5L10.5 5.5H16" fill="none" stroke-width="2.2"/></svg>';
  const INNER =
    ['mm-tl', 'mm-tr', 'mm-bl', 'mm-br'].map((c) => '<i class="mm-c ' + c + '">' + CORNER + '</i>').join('') +
    '<i class="mm-sep"></i>';

  function build() {
    const frame = document.createElement('div');
    frame.id = 'mm-frame';
    frame.innerHTML = INNER;
    return frame;
  }
  window.mmFrame = { build };

  const slot = document.getElementById('mm-frame');
  if (slot && !slot.firstChild) slot.innerHTML = INNER;
})();

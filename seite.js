// Baut die Parkliste fest in die Startseite ein, damit Suchmaschinen sie ohne JavaScript lesen können.
// Läuft bei jeder Veröffentlichung auf GitHub: node seite.js parks.js index.html _site/index.html
// Der Status fehlt hier mit Absicht, er wäre in Suchergebnissen schnell veraltet.
function einbauen(html, quelltext) {
  const parks = new Function(quelltext + ';return PARKS')();
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt() + ';');
  const ticket = (name, ja, info) => `<div><dt>${name}</dt><dd>${ja ? 'Dabei' + (info ? `<small>${esc(info)}</small>` : '') : 'Nicht dabei'}</dd></div>`;
  const liste = parks.map(p => `<li><div><h2>${esc(p.name)}</h2><p class="ort">${esc(p.gebiet)}, ${esc(p.region)}</p></div>
<div><p class="teile">${esc((p.elemente || []).join(', '))}</p><p>${esc(p.setup)}</p></div>
<div><dl>${ticket('Freizeitticket', p.freizeitticket, p.freizeitticketInfo)}${ticket('Snow Card', p.snowcard, p.snowcardInfo)}</dl><p><a href="${esc(p.link)}">Zur Quelle</a></p></div></li>`).join('\n');
  const leer = '<ul id="list"></ul>';
  if (!parks.length || html.split(leer).length !== 2) throw new Error('Liste konnte nicht eingebaut werden');
  return html.replace(leer, () => `<ul id="list">${liste}</ul>`);
}

if (typeof require === 'function' && typeof process === 'object') {
  const fs = require('fs');
  const [parks, von, nach] = process.argv.slice(2);
  fs.writeFileSync(nach, einbauen(fs.readFileSync(von, 'utf8'), fs.readFileSync(parks, 'utf8')));
  console.log('Parkliste eingebaut');
}

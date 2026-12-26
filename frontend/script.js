(() => {
const $ = s => document.querySelector(s);
const state = { file: null, url: null, resultUrl: null, busy: false, formats: ['.mp4','.avi','.mov','.mkv','.webm'], maxMb: 100 };

// Navigation (hash based, no reload)
const pages = [
  ['home','Home','M3 11l9-8 9 8v10h-6v-7H9v7H3z'],
  ['studio','Analysis Studio','M3 5h18v14H3zM10 9l5 3-5 3z'],
  ['results','Results','M4 21V10M12 21V3M20 21v-7'],
  ['how','How It Works','M3 3h6v6H3zM15 15h6v6h-6zM9 6h9v9'],
  ['about','About','M12 3a9 9 0 1 0 .1 0M12 11v6M12 7v.1']];
$('#nav').innerHTML = pages.map(([id,label,d]) => `<a href="#${id}"><svg viewBox="0 0 24 24"><path d="${d}"/></svg>${label}</a>`).join('');
function menu(open) { $('#side').classList.toggle('open', open); $('#menu').setAttribute('aria-expanded', open); }
function route() {
  const id = pages.some(p => p[0] === location.hash.slice(1)) ? location.hash.slice(1) : 'home';
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('on', v.id === id));
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('on', a.hash === '#' + id));
  document.body.dataset.page = id;
  menu(false); scrollTo(0, 0);
}
addEventListener('hashchange', route);
$('#menu').onclick = () => menu(!$('#side').classList.contains('open'));

// Supported actions: [name, description, head, figure, equipment]
const circle = (x, y, r) => `M${x-r} ${y}a${r} ${r} 0 1 0 ${2*r} 0a${r} ${r} 0 1 0 ${-2*r} 0`;
const actions = [
  ['Basketball','Shooting or handling a basketball.',[28,18],'M28 25l2 15-6 10 2 10M30 40l8 9-2 10M28 27l10-3 4-10M28 27l8 3 5-12',circle(46,9,6)],
  ['Biking','Pedalling and riding a bicycle.',[40,12],'M37 19L26 29l11 7-4 10M35 21l5 7 4 6',circle(16,46,11)+circle(48,46,11)+'M16 46l11-12h15l6 12M27 34l6 12H16M33 46l9-12'],
  ['CricketShot','A batter striking the ball with a bat.',[26,13],'M26 20l2 18-10 10-4 12M28 38l10 8 2 14M26 23l8 9 6-2','M40 30l13-18M6 60V44M11 60V44'+circle(54,45,3)],
  ['FrontCrawl','Freestyle swimming with alternating strokes.',[46,28],'M39 33L18 36 6 31M18 36L6 42M38 33Q38 14 57 24M34 34l-4 11','M4 50q7-5 14 0t14 0 14 0 14 0M4 59q7-5 14 0t14 0 14 0 14 0'],
  ['JumpingJack','Jumping while spreading arms and legs.',[32,11],'M32 18v18L18 56M32 36l14 20M32 22l-14-6-4-11M32 22l14-6 4-11','M8 61h12M44 61h12'],
  ['Lunges','Stepping forward and lowering the hips.',[30,11],'M30 18v18l16 4v18h6M30 36l-8 16-14 4M30 22l7 9-6 4','M4 62h56'],
  ['PullUps','Lifting the body up to an overhead bar.',[32,17],'M32 25v17l-4 12 4 6M32 42l6 12M32 27l-12-7V8M32 27l12-7V8','M6 8h52'],
  ['PushUps','Raising and lowering the body from the floor.',[52,27],'M45 33L26 43 8 54M45 33l4 11-3 11','M4 59h56'],
  ['TennisSwing','Swinging a racket to hit a tennis ball.',[24,13],'M24 20l2 18-10 10-4 12M26 38l12 9v13M24 24l10 4 8-6M24 24l-10 8','M42 22l5-5'+circle(52,12,7)+circle(55,37,3)],
  ['WalkingWithDog','A person walking alongside a dog.',[18,11],'M18 18v18l-7 24M18 36l8 12-1 12M18 22l10 10','M28 32l13 7M38 36l-2-4M44 43l3 3h10l5-9M47 46v14M57 46v14'+circle(41,40,3.5)]];
$('#gallery').innerHTML = actions.map(([name, text, head, body, gear]) => `<li class="action">
  <svg viewBox="0 0 64 66" aria-hidden="true"><path class="gear" d="${gear}"/><path d="${body}${circle(...head, 5)}"/></svg>
  <b>${name}</b><small>${text}</small></li>`).join('');

// Server limits and status
const hint = () => { $('#hint').textContent = `${state.formats.join(', ')} up to ${state.maxMb} MB`; $('#input').accept = state.formats.join(','); };
fetch('/health').then(r => { if (!r.ok) throw 0; return r.json(); })
  .then(h => { state.formats = h.formats; state.maxMb = h.max_mb; hint(); $('#status').textContent = `● Server online (${h.device})`; })
  .catch(() => $('#status').textContent = '○ Server offline');

// File selection
function removeVideo() {
  if (state.url) URL.revokeObjectURL(state.url);
  state.file = state.url = null;
  $('#video').removeAttribute('src'); $('#video').load();
  $('#input').value = ''; $('#preview').hidden = true; $('#drop').hidden = false; $('#analyze').disabled = true;
}
function select(file) {
  if (!file || state.busy) return;
  removeVideo(); $('#error').textContent = '';
  const ext = '.' + file.name.split('.').pop().toLowerCase();
  const problem = !state.formats.includes(ext) ? 'Unsupported format.' : !file.size ? 'The file is empty.'
    : file.size > state.maxMb * 1048576 ? `File is larger than ${state.maxMb} MB.` : '';
  if (problem) return void ($('#error').textContent = problem);
  state.file = file; state.url = URL.createObjectURL(file);
  $('#name').textContent = file.name; $('#duration').textContent = 'Reading duration…';
  $('#video').src = state.url; $('#preview').hidden = false; $('#drop').hidden = true; $('#analyze').disabled = false;
}
$('#video').onloadedmetadata = e => { const d = e.target.duration; $('#duration').textContent = Number.isFinite(d) ? `Duration: ${d.toFixed(1)} s` : 'Duration unavailable'; };
$('#video').onerror = () => { if (state.file) $('#duration').textContent = 'Your browser cannot preview this format. You can still analyze it.'; };
$('#input').onchange = e => select(e.target.files[0]);
$('#remove').onclick = removeVideo;
const drop = $('#drop');
drop.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('#input').click(); } };
['dragenter','dragover','dragleave','drop'].forEach(type => drop.addEventListener(type, e => {
  e.preventDefault(); drop.classList.toggle('over', type === 'dragenter' || type === 'dragover');
  if (type === 'drop') select(e.dataTransfer.files[0]);
}));
['dragover','drop'].forEach(t => addEventListener(t, e => e.preventDefault()));

// Prediction
function busy(on) {
  state.busy = on; $('#loading').hidden = !on;
  $('#analyze').disabled = on || !state.file; $('#remove').disabled = on;
}
$('#analyze').onclick = async () => {
  if (state.busy || !state.file) return;
  const file = state.file, stages = ['Preparing video','Processing frames','Analysing motion','Generating prediction'];
  let i = 0; $('#stage').textContent = stages[0]; $('#error').textContent = ''; busy(true);
  const timer = setInterval(() => $('#stage').textContent = stages[i = Math.min(i + 1, 3)], 1800);
  try {
    const body = new FormData(); body.append('file', file);
    const response = await fetch('/predict', { method: 'POST', body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.success) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status}).`);
    render(data, file); location.hash = 'results';
  } catch (err) {
    $('#error').textContent = err instanceof TypeError ? 'Cannot reach the server. Check that it is running.' : err.message;
  } finally { clearInterval(timer); busy(false); }
};

// Results
function clearResults() {
  if (state.resultUrl) URL.revokeObjectURL(state.resultUrl);
  state.resultUrl = null; $('#resultVideo').removeAttribute('src'); $('#resultVideo').load();
  $('#output').hidden = true; $('#empty').hidden = false;
}
function render(data, file) {
  clearResults();
  const ranked = Object.entries(data.probabilities).sort((a, b) => b[1] - a[1]);
  const pct = v => v.toFixed(2) + '%';
  $('#label').textContent = data.predicted_class;
  $('#conf').textContent = pct(data.confidence);
  $('#resultName').textContent = file.name;
  $('#resultVideo').src = state.resultUrl = URL.createObjectURL(file);
  $('#top').innerHTML = ranked.slice(0, 3).map(([n, v]) => `<div class="card">${n}<b>${pct(v)}</b></div>`).join('');
  $('#bars').innerHTML = ranked.map(([n, v], i) => `<div class="row${i ? '' : ' best'}"><span>${n}</span><div class="track"><i data-w="${v}"></i></div><span>${pct(v)}</span></div>`).join('');
  $('#empty').hidden = true; $('#output').hidden = false;
  const start = performance.now();
  (function animate(now) {
    const t = Math.max(0, Math.min((now - start) / 1000, 1));
    $('#ring').style.setProperty('--v', data.confidence * t);
    document.querySelectorAll('.track i').forEach(b => b.style.width = b.dataset.w + '%');
    if (t < 1) requestAnimationFrame(animate);
  })(start);
}
$('#clear').onclick = clearResults;
$('#again').onclick = removeVideo;

hint(); route();
})();

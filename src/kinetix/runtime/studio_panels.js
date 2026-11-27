// Kinetix Studio workspaces (ADR-090): the left panel and the bottom page bar.
//
// DaVinci-style pages at the bottom (EDIT, PINS, ROTO, WORDS, BEATS, GUIDES) switch what the
// left panel shows; the picture and the timeline are the same on every page, so nothing
// jumps or disappears. Everything here goes through `window.studio` (studio.html), which
// owns the model, the playhead and every edit: this file only renders and asks.
(() => {
  'use strict';
  const S = window.studio, side = document.getElementById('side'), work = document.getElementById('work');
  const pagesEl = document.getElementById('pages');
  const esc = (v) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const clock = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(2).padStart(5, '0')}`;
  const store = { // a remembered page is a convenience: storage may be blocked
    get(k, d) { try { return localStorage.getItem(k) || d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private window: forget it */ } },
  };
  let page = store.get('kinetix:page', 'pins');
  const press = (code, key, extra = {}) => S.onKey({ code, key, shiftKey: false, ctrlKey: false, metaKey: false,
    altKey: false, target: document.body, preventDefault() {}, stopPropagation() {}, ...extra });
  const copy = async (text, what) => {
    try { await navigator.clipboard.writeText(text); S.say(`copied ${what}`); }
    catch (error) { S.say(`copy failed (${error.message}): ${text}`, true); }
  };
  const box = (title, body) => `<section class="kx-box"><h4>${title}</h4>${body}</section>`;

  const style = document.createElement('style');
  style.textContent = `
    #side h3 { margin: 2px 0 10px; font-size: 14px; letter-spacing: .04em; }
    #side h4 { margin: 0 0 6px; font-size: 12px; color: var(--dim); text-transform: uppercase; letter-spacing: .06em; }
    #side .kx-box { background: #141518; border: 1px solid var(--line); border-radius: 6px; padding: 9px 10px; margin-bottom: 10px; }
    #side p, #side li { color: #c9c6bf; line-height: 1.45; margin: 4px 0; }
    #side ol, #side ul { padding-left: 18px; margin: 4px 0; }
    #side button, #side select, #side input { background: var(--line); color: var(--ink); border: 1px solid #34373d;
      border-radius: 4px; padding: 4px 8px; font: 12px system-ui, sans-serif; }
    #side button { cursor: pointer; } #side button:hover { border-color: var(--sel); }
    #side button.go { background: var(--sel); color: #111; border: 0; font-weight: 600; }
    #side input { width: 100%; box-sizing: border-box; }
    #side .row { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin: 5px 0; }
    #side .item { display: flex; gap: 8px; padding: 6px; border-radius: 5px; cursor: pointer; border: 1px solid transparent; }
    #side .item:hover { background: #1f2125; } #side .item.now { border-color: var(--sel); }
    #side .item img { width: 72px; height: 41px; object-fit: cover; border-radius: 3px; flex: none; background: #000; }
    #side .item .t { flex: 1; min-width: 0; }
    #side .chip { display: inline-block; font-size: 10px; padding: 0 5px; border-radius: 3px; background: #3a320f; color: #ffd228; margin-right: 3px; }
    #side .done { color: #8fd17a; } #side .wait { color: #ffd228; } #side .dim { color: var(--dim); font-size: 12px; }
    #side code { background: #0b0b0c; padding: 1px 4px; border-radius: 3px; font-size: 11px; word-break: break-all; }
    #side details { border-bottom: 1px solid var(--line); padding: 6px 0; } #side summary { cursor: pointer; font-weight: 600; }
    #side kbd { background: #2a2c31; border-radius: 3px; padding: 0 4px; font-size: 11px; }
    #side .words span { cursor: pointer; padding: 1px 2px; border-radius: 2px; } #side .words span.now { background: var(--sel); color: #111; }`;
  document.head.appendChild(style);

  // ---------------------------------------------------------------- EDIT: media + tools
  function edit(m) {
    const q = (side.querySelector('#kx-find') || {}).value || '';
    const clips = Object.entries(m.clips || {}).filter(([n]) => n.toLowerCase().includes(q.toLowerCase()));
    const items = clips.map(([name, secs]) => {
      const shots = m.cuts.filter((c) => c.clip === name);
      const first = shots[0];
      return `<div class="item" data-seek="${first ? Math.round(first.at * m.fps) : 0}">
        <img loading="lazy" src="/__kinetix/studio/thumb?clip=${encodeURIComponent(name)}&t=${first ? first.src : 0}&w=160" alt="">
        <div class="t"><b>${esc(name.split('/').pop())}</b><div class="dim">${secs.toFixed(1)} s of footage · in ${shots.length} shot(s)</div></div></div>`;
    }).join('');
    return `<h3>EDIT</h3>
      ${box('Tools for the shot under the playhead', `<div class="row">
        <button data-key="KeyE" title="speed curve + effect stack of the shot">E speed &amp; effects</button>
        <button data-key="KeyA" title="apply a value to many shots: drops, 2-5, beats:4…">A apply to many</button>
        <button data-key="KeyS" title="split the shot at the playhead">S split</button>
        <button data-key="KeyX" title="delete the selected shot">X delete</button>
        <button data-key="KeyM">M marker</button><button data-key="KeyC" title="9:16 edits: move the crop window">C crop</button>
        <button data-key="KeyR" title="render, lint and show findings">R review</button></div>
        <p class="dim">Ctrl+Z / Ctrl+Y undo and redo every change, yours or an agent's.</p>`)}
      ${box('Media in this edit', `<input id="kx-find" placeholder="search clips" value="${esc(q)}">${items || '<p class="dim">no clips</p>'}
        <p class="dim">Click a clip to jump to its first shot. Importing new clips into an open edit lands with Studio 2
        (plan E4); today: put clips in a folder and draft it from the Home.</p>`)}`;
  }

  // ---------------------------------------------------------------- PINS: talk to the agent
  function pins(m) {
    const list = [...m.notes].reverse().map((n) => {
      const kinds = (n.kinds || []).filter((k) => k !== 'other').map((k) => `<span class="chip">${esc(k)}</span>`).join('');
      const shape = n.point ? '● spot' : n.region ? '▭ area' : 'whole picture';
      const span = n.until ? ` → ${clock(n.until / m.fps)}` : '';
      return `<div class="item" data-seek="${n.frame}" data-pin="${n.i}">
        ${n.look ? `<img loading="lazy" src="/__kinetix/studio/look?name=${encodeURIComponent(n.look.split('/').pop())}" alt="">` : ''}
        <div class="t"><b>#${n.i}</b> ${clock(n.frame / m.fps)}${span} · ${shape} ${kinds}
          <div>${esc(n.show ? `“${n.show}” on screen` : n.text)}</div>
          <div class="${n.done ? 'done' : 'wait'}">${n.done ? `✓ done${n.reply ? `: ${esc(n.reply)}` : ''}` : '⏳ waiting for the agent'}</div>
          ${n.track ? '<div class="dim">tracked through its shot</div>' : n.track_note ? `<div class="dim">${esc(n.track_note)}</div>` : ''}
        </div><button data-unpin="${n.i}" title="delete this pin">×</button></div>`;
    }).join('');
    const waiting = m.notes.filter((n) => !n.done).length;
    const folder = m.folder || '.';
    return `<h3>PINS <span class="dim">· tell the agent what you imagine, exactly where</span></h3>
      ${box('1 · What are you pointing at?', `<div class="row">
        <button data-pin-mode="point" title="an object that moves: the pin follows it">● a spot (follows it)</button>
        <button data-pin-mode="box">▭ an area</button>
        <button data-pin-mode="range">↔ from–to (time)</button>
        <button data-pin-mode="moment">⏱ this moment</button>
        <button data-pin-mode="text">T words on screen</button></div>
        <p class="dim">Or press <kbd>N</kbd>, or double-click the timeline. Click the picture = spot, drag = area;
        a from–to can have a spot too ("glow on his eye from 0:01 to 0:02").</p>`)}
      ${box('2 · Say it', '<p>Write it like you would to an editor: <i>"red glow on his eye + a shing sound"</i>, <i>"slow-mo here"</i>, <i>"cut to the titan on this beat"</i>. Enter saves it. The bar under the timeline reads your pin back so you can check it.</p>')}
      ${box(`3 · Hand it to the agent <span class="wait">${waiting} waiting</span>`, `
        <p>An agent works when you ask it; it does not watch the screen. Two ways:</p>
        <div class="row"><button class="go" data-copy="prompt">copy agent prompt</button><span class="dim">paste into Claude: it does every waiting pin</span></div>
        <div class="row"><button data-copy="watch">copy live-mode prompt</button><span class="dim">Claude listens and does each pin as you drop it</span></div>
        <p class="dim">Each pin is saved in <code>${esc(folder)}/directives.json</code> with its time, bar.beat, shot, the spot's path
        through the shot and a picture of what you saw. When the agent is done it writes a reply here (✓).</p>`)}
      ${list ? box('Your pins (newest first)', list) : '<p class="dim">No pins yet.</p>'}`;
  }

  // ---------------------------------------------------------------- ROTO
  function roto(m) {
    const shots = m.cuts.map((c) => `<div class="item" data-seek="${Math.round(c.at * m.fps)}" data-roto="${c.i}">
      <img loading="lazy" src="/__kinetix/studio/thumb?clip=${encodeURIComponent(c.clip)}&t=${c.src}&w=160" alt="">
      <div class="t"><b>shot #${c.i}</b> ${clock(c.at)} <div class="${c.matte ? 'done' : 'dim'}">${c.matte ? '✓ subject cut out (matte)' : 'no matte'}</div></div>
      <button data-roto="${c.i}">roto</button></div>`).join('');
    return `<h3>ROTO <span class="dim">· cut the subject out, put type behind it</span></h3>
      ${box('How', `<ol><li>Press <b>roto</b> on a shot (or <kbd>O</kbd> on the shot under the playhead). Its first frame opens.</li>
        <li>Click ON the subject (green points); Shift-click what is NOT the subject (red). The mask shows in ~0.1 s.</li>
        <li><kbd>Enter</kbd> bakes the whole shot (SAM2 + MatAnyone2, a few seconds). <kbd>Backspace</kbd> undoes a click, <kbd>Esc</kbd> closes.</li></ol>
        <p class="dim">The matte is saved in the edit's <code>mattes/</code> folder and set on <code>/cuts/i/matte</code>: drafts draw the subject over
        titles and captions. Exporting a matte on its own (alpha video / PNGs) lands with Studio 2.</p>`)}
      ${box('Shots', shots)}`;
  }

  // ---------------------------------------------------------------- WORDS: transcribe + export
  let wordsBusy = false;
  function words(m) {
    const w = (m.words && m.words.words) || [];
    const sources = (m.word_sources || []).map((s) => `<option ${m.words.source === s ? 'selected' : ''}>${esc(s)}</option>`).join('');
    const engine = (side.querySelector('#kx-model') || {}).value || ((m.words.source || 'music') === 'music' ? 'lyrics' : 'small');
    const said = w.map((u, k) => `<span data-word="${k}" data-seek="${Math.round(u.t0 * m.fps)}">${esc(u.w)}</span>`).join(' ');
    return `<h3>WORDS <span class="dim">· song lyrics + speech to text, timed to the word</span></h3>
      ${box('Transcribe', `<div class="row"><select id="kx-src">${sources}</select>
        <select id="kx-model" title="songs: lyrics · speech: whisper">
          <option value="lyrics" ${engine === 'lyrics' ? 'selected' : ''}>lyrics (songs: vocals separated → Qwen3-ASR)</option>
          <option value="small" ${engine === 'small' ? 'selected' : ''}>whisper small (speech, fastest)</option><option value="medium" ${engine === 'medium' ? 'selected' : ''}>whisper medium</option>
          <option value="large-v3-turbo" ${engine === 'large-v3-turbo' ? 'selected' : ''}>whisper large-v3-turbo (speech, best)</option></select>
        <button class="go" id="kx-transcribe">${wordsBusy ? 'transcribing…' : 'transcribe'}</button></div>
        <p class="dim"><b>lyrics</b> isolates the voice first (BS-RoFormer), then Qwen3-ASR writes it and an aligner times every word:
        right for loud, bass-boosted or fast songs (~40 s the first time for a 1:20 song, instant after).
        <b>whisper</b> is for clean speech in clips. Words appear on the timeline's bottom lane.</p>`)}
      ${w.length ? box(`${w.length} words from ${esc(m.words.source)}`, `<div class="words">${said}</div>`) : ''}
      ${box('Export the words anywhere', `<div class="row"><select id="kx-fmt"><option value="srt">SRT subtitles</option>
        <option value="txt">plain text</option><option value="json">JSON (word times)</option></select>
        <input id="kx-name" value="${esc((m.page || 'edit').replace(/\.html$/, ''))}-words" style="width:150px"></div>
        <input id="kx-folder" value="${esc(m.folder || '')}" title="any folder on this computer: it is created if missing">
        <div class="row"><button class="go" id="kx-export">export</button><span id="kx-out" class="dim"></span></div>`)}
      ${box('Just the vocals', `<p>Isolate the voice of the selected source as a WAV (into the folder above): the editor as a vocal remover.</p>
        <div class="row"><button id="kx-vocals">export vocals</button><span id="kx-vout" class="dim"></span></div>`)}
      ${box('Still wrong or missing?', `<p>Very buried vocals can still slip. Type the words exactly where they go:</p>
        <div class="row"><button data-pin-mode="text">T words on screen</button><span class="dim">from the playhead to where you click</span></div>`)}`;
  }

  // ---------------------------------------------------------------- BEATS
  function beats(m) {
    const b = m.beats || [];
    const gaps = b.slice(1).map((v, k) => v - b[k]).sort((x, y) => x - y);
    const bpm = gaps.length ? 60 / gaps[Math.floor(gaps.length / 2)] : 0;
    const bars = [];
    for (let k = 0; k < b.length; k += 4) bars.push(`<button data-seek="${Math.round(b[k] * m.fps)}" title="${clock(b[k])}">${k / 4 + 1}</button>`);
    return `<h3>BEATS <span class="dim">· the music's grid</span></h3>
      ${box('This song', b.length ? `<p><b style="font-size:20px">${bpm.toFixed(1)} BPM</b> · ${b.length} beats · ~${Math.ceil(b.length / 4)} bars</p>
        <p class="dim">Beats are the small ticks on the ruler; drops are D1, D2… Tempo comes from a grid fit (fixes 3:2 errors such as 112 vs 168 BPM).
        Bars count 4 beats from the first beat (assumed 4/4).</p>` : '<p class="dim">No music analysed (the edit names no music).</p>')}
      ${b.length ? box('Jump to a bar', `<div class="row">${bars.join('')}</div><p class="dim">Say "on bar 12" in a pin and the agent knows exactly where.</p>`) : ''}
      ${box('Use the grid', `<ul><li><kbd>B</kbd> snap: drags and markers land on beats.</li>
        <li><kbd>A</kbd> apply: <code>beats:4 whip=90</code> = a whip on every 4th beat; <code>drops whip=0</code> = none on drops.</li>
        <li>Pins remember the nearest beat as bar.beat (e.g. 12.3).</li></ul>`)}`;
  }

  // ---------------------------------------------------------------- GUIDES
  const GUIDES = [
    ['Start here: what this editor is', `<p>An edit is code (edit.html) plus data (timeline.json). You change the data here; an AI agent (Claude through MCP)
      changes the same data or the code. Every change from either side is a logged, undoable patch, and shows up here within a second.</p>`],
    ['Pins: tell the agent what you imagine, exactly where', `<ol><li>PINS page (or <kbd>N</kbd>, or double-click the timeline).</li>
      <li>Choose what it points at: <b>● spot</b> (click the picture; it follows that thing through the shot), <b>▭ area</b> (drag),
      <b>↔ from–to</b> (click the timeline where it ends), <b>⏱ this moment</b>, or <b>T words on screen</b>.</li>
      <li>Write it plainly and press Enter. The bar reads the pin back; a pin missing its spot or end is refused with what's missing.</li>
      <li>Hand it over: <b>copy agent prompt</b> and paste it to Claude, or <b>copy live-mode prompt</b> so Claude reacts to every new pin.
      The agent writes ✓ and a reply on each pin when done.</li></ol>`],
    ['How to rotoscope (cut a subject out)', `<p>ROTO page → <b>roto</b> on a shot → click the subject, Shift-click the background → Enter.
      The matte is saved in <code>mattes/</code> and drafts put titles behind the subject.</p>`],
    ['How to transcribe (lyrics too)', `<p>WORDS page → pick a source (song, a clip, or the export) and an engine: <b>lyrics</b> for songs (the voice is isolated first, then Qwen3-ASR + an aligner time each word), <b>whisper</b> for speech → transcribe. Words land on the timeline's bottom lane;
      click one to jump there. Export as SRT / TXT / JSON into any folder. For lyrics buried in loud music, use <b>T words on screen</b> pins.</p>`],
    ['Beats, bars and drops', `<p>BEATS page: tempo, bars to jump to. Ruler ticks are beats, D1… are drops. <kbd>B</kbd> snaps to beats.</p>`],
    ['Speed curves and effects', `<p>Select a shot, <kbd>E</kbd>: drag speed points and their ease handles; tick effects on/off, 1-9 toggles, add from the menu.</p>`],
    ['Apply to many shots at once', `<p><kbd>A</kbd> then e.g. <code>drops whip=0</code>, <code>2-5,9 speed/0/1=0.4</code>, <code>section:run whip=90</code>, <code>beats:4 …</code>.
      What it names lights up as you type.</p>`],
    ['Review: let the machine check the edit', `<p><kbd>R</kbd> renders, lints and marks findings on the bottom row; <kbd>F</kbd> jumps to the next one with its fix.</p>`],
    ['Working with Claude', `<p>Start the server for agents: <code>uv run kinetix mcp --http --port 8765</code>. Claude sees your pins in <code>review</code>
      and in directives.json. Live mode: Claude runs <code>uv run python -m kinetix.pins "&lt;edit folder&gt;"</code> under its Monitor and wakes on each pin.</p>`],
    ['All shortcuts', `<p><kbd>Space</kbd> play · <kbd>←/→</kbd> frame (Shift 10) · <kbd>↑/↓</kbd> shot · <kbd>J/K/L</kbd> shuttle · <kbd>S</kbd> split ·
      <kbd>X</kbd> delete · <kbd>M</kbd> marker · <kbd>N</kbd> pin · <kbd>B</kbd> snap · <kbd>A</kbd> apply · <kbd>E</kbd> curve + effects ·
      <kbd>R</kbd> review · <kbd>F</kbd> next finding · <kbd>O</kbd> roto · <kbd>C</kbd> crop · <kbd>Ctrl+Z/Y</kbd> undo/redo ·
      mouse wheel on the timeline zooms down to single frames (0.05 s labels).</p>`],
  ];
  const guides = () => `<h3>GUIDES</h3>${GUIDES.map(([t, b], k) => `<details ${k < 2 ? 'open' : ''}><summary>${t}</summary>${b}</details>`).join('')}`;

  const PAGES = { edit, pins, roto, words, beats, guides };
  function render() {
    const m = S.model;
    if (!m) return;
    for (const b of pagesEl.children) b.classList.toggle('on', b.dataset.page === page);
    const pinsBtn = pagesEl.querySelector('[data-page="pins"]'), waiting = m.notes.filter((n) => !n.done).length;
    pinsBtn.innerHTML = `PINS${waiting ? `<span class="badge">${waiting}</span>` : ''}`;
    const focused = document.activeElement && side.contains(document.activeElement) ? document.activeElement.id : '';
    const caret = focused && document.activeElement.selectionStart;
    side.innerHTML = PAGES[page](m);
    if (focused && document.getElementById(focused)) { // re-render keeps typing where it was
      const el = document.getElementById(focused); el.focus();
      if (caret != null && el.setSelectionRange) el.setSelectionRange(caret, caret);
    }
    onFrame();
  }
  function onFrame() {
    const m = S.model, f = S.frame;
    if (!m) return;
    for (const el of side.querySelectorAll('[data-pin]')) {
      const n = m.notes.find((x) => x.i === Number(el.dataset.pin));
      el.classList.toggle('now', Boolean(n) && Math.abs(n.frame - f) <= 6);
    }
    if (page === 'words') {
      const w = m.words.words, t = f / m.fps;
      for (const el of side.querySelectorAll('[data-word]')) {
        const u = w[Number(el.dataset.word)];
        el.classList.toggle('now', t >= u.t0 && t <= u.t1);
      }
    }
  }

  pagesEl.addEventListener('click', (e) => {
    const p = e.target.closest('button') && e.target.closest('button').dataset.page;
    if (!p) return;
    if (p === 'wide') { work.classList.toggle('wide'); return; }
    page = p; store.set('kinetix:page', p); work.classList.remove('wide'); render();
  });
  side.addEventListener('input', (e) => { if (e.target.id === 'kx-find') render(); });
  side.addEventListener('keydown', (e) => e.stopPropagation()); // typing here is not a shortcut
  side.addEventListener('click', async (e) => {
    const t = e.target.closest('[data-key],[data-pin-mode],[data-copy],[data-unpin],[data-roto],[data-seek],#kx-transcribe,#kx-export,#kx-vocals');
    if (!t) return;
    const m = S.model;
    if (t.dataset.key) { press(t.dataset.key, t.dataset.key.slice(3).toLowerCase()); return; }
    if (t.dataset.pinMode) { S.openNote(t.dataset.pinMode); return; }
    if (t.dataset.unpin) {
      e.stopPropagation();
      const n = m.notes.find((x) => x.i === Number(t.dataset.unpin));
      if (n && confirm(`Delete pin #${n.i}: "${n.text}"?`)) await S.edit({ kind: 'unpin', i: n.i, text: n.text }, 'pin deleted');
      return;
    }
    if (t.dataset.copy === 'prompt') { document.getElementById('prompt-btn').click(); return; }
    if (t.dataset.copy === 'watch') {
      await copy(`Live-edit my Kinetix pins. Edit folder: "${m.folder}". Arm a Monitor on: uv run python -m kinetix.pins "${m.folder}" `
        + '(run from the kinetix-html folder). Each line it prints is a new pin (JSON: when, bar, cut, clip, src, kinds, point/region, '
        + 'until, show, text, look = a JPEG of what I saw; the full track is in directives.json). For each one: do it in timeline.json '
        + 'or edit.html, then patch file="directives.json" /notes/<pin>/done=true and /notes/<pin>/reply="what you did". Keep listening '
        + 'until I say stop.', 'the live-mode prompt');
      return;
    }
    if (t.id === 'kx-transcribe') {
      wordsBusy = true; render();
      const source = document.getElementById('kx-src').value, model = document.getElementById('kx-model').value;
      S.say(`transcribing ${source} with whisper ${model}… (first time loads the model)`);
      const answer = await S.post('/__kinetix/studio/words', { source, model });
      wordsBusy = false; render();
      if (answer) S.say(answer.count ? `✓ ${answer.count} words from ${answer.source}: they are on the timeline's bottom lane`
        : `no words heard in ${answer.source} (instrumental, or a voice buried under a loud mix): type them with T words on screen`, !answer.count);
      return;
    }
    if (t.id === 'kx-vocals') {
      const source = document.getElementById('kx-src').value;
      S.say(`isolating the vocals of ${source}… (~14 s per minute the first time)`);
      const answer = await S.post('/__kinetix/studio/words/vocals', { source,
        folder: document.getElementById('kx-folder').value, name: `${document.getElementById('kx-name').value}-vocals` });
      if (answer) { document.getElementById('kx-vout').innerHTML = `saved: <code>${esc(answer.path)}</code>`; copy(answer.path, `the path ${answer.path}`); }
      return;
    }
    if (t.id === 'kx-export') {
      const answer = await S.post('/__kinetix/studio/words/export', { format: document.getElementById('kx-fmt').value,
        folder: document.getElementById('kx-folder').value, name: document.getElementById('kx-name').value });
      if (answer) { document.getElementById('kx-out').innerHTML = `saved: <code>${esc(answer.path)}</code>`; copy(answer.path, `the path ${answer.path}`); }
      return;
    }
    if (t.dataset.roto && t.tagName === 'BUTTON') {
      const c = m.cuts.find((x) => x.i === Number(t.dataset.roto));
      if (c) { S.seek(Math.round(c.at * m.fps) + 1); S.openRoto(); }
      return;
    }
    if (t.dataset.seek) S.seek(Number(t.dataset.seek));
  });
  document.addEventListener('studio:model', render);
  document.addEventListener('studio:frame', onFrame);
  render();
})();

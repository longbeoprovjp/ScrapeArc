/* The bell: how many posts the scrapes saved since you last opened it, and which scrapes they came from. The New posts
   list (/new) has its own count, .newn. Looks again
   every minute while the page is on screen; posts that arrive meanwhile are also told in a small message. */
(function () {
  const bell = document.getElementById('bell'), badge = bell.querySelector('i');
  let data = null, box = null, told = null, generation = 0;
  const posts = n => n + ' new post' + (n === 1 ? '' : 's');

  function ago(t) {
    const m = Math.round((Date.now() - new Date(t.replace(' ', 'T') + 'Z')) / 60000);
    if (m < 1) return 'just now';
    if (m < 60) return m + ' min ago';
    if (m < 48 * 60) { const h = Math.round(m / 60); return h + ' hour' + (h === 1 ? '' : 's') + ' ago'; }
    return Math.round(m / 1440) + ' days ago';
  }
  function el(tag, text, cls) { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; }

  function counts(r) {
    document.querySelectorAll('.newn').forEach(n => { n.hidden = !r.list; n.textContent = r.list > 999 ? '999+' : r.list; });
    badge.hidden = !r.unread; badge.textContent = r.unread > 999 ? '999+' : r.unread;
    const label = r.unread ? posts(r.unread) : 'New posts'; bell.title = label; bell.setAttribute('aria-label', label);
  }
  async function look() {
    const gen = generation;
    let r; try { const a = await fetch('/news'); if (!a.ok || a.redirected) return; r = await a.json(); } catch (e) { return; }
    if (gen !== generation) return look();
    data = r; counts(r);
    const fresh = told && r.runs.some(x => !told.has(x.id));
    const late = told && r.runs.filter(x => x.unread && !told.has(x.id)).reduce((n, x) => n + x.new, 0);
    told = new Set([...(told || []), ...r.runs.map(x => x.id)]);
    if (fresh && box) { close(); return open(); }
    if (late && !box) toast(late);
  }
  function toast(n) {
    document.querySelectorAll('.newstoast').forEach(t => t.remove());
    const t = el('div', '', 'newstoast'), b = el('button', 'Show'); t.setAttribute('role', 'status'); b.type = 'button';
    b.onclick = e => { e.stopPropagation(); t.remove(); location.href = '/new'; };
    t.append(el('span', posts(n) + ' saved'), b); document.body.append(t); setTimeout(() => t.remove(), 8000);
  }
  function close() { if (box) { box.remove(); box = null; bell.setAttribute('aria-expanded', 'false'); } }
  async function open() {
    if (!data) await look();
    if (!data || box) return;
    box = el('div', '', 'newsbox'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', 'New posts'); box.append(el('h3', 'New posts'));
    if (!data.runs.length) box.append(el('p', 'Nothing yet. When a scrape saves posts, it shows up here.'));
    if (data.list) { const all = el('a', '', 'all'); all.href = '/new'; all.append(el('b', 'Show all ' + posts(data.list)), el('span', 'that you haven\'t seen yet')); box.append(all); }
    for (const r of data.runs) {
      const a = el('a', '', r.unread ? 'unread' : ''); a.href = '/?q=run:' + r.id;
      a.append(el('b', posts(r.new)), el('span', [r.site, r.words, (r.auto ? 'auto rescan, ' : '') + ago(r.finished)].filter(Boolean).join(' · ')));
      box.append(a);
    }
    document.body.append(box); bell.setAttribute('aria-expanded', 'true');
    if (data.runs.some(r => r.unread)) {
      try { const a = await fetch('/news/seen', { method: 'POST', body: new URLSearchParams({ upto: data.runs[0].finished }) }); if (!a.ok || a.redirected) return; } catch (e) { return; }
      generation++;
      look();
    }
  }
  bell.onclick = e => { e.stopPropagation(); box ? close() : open(); };
  document.addEventListener('click', e => { if (box && !box.contains(e.target)) close(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && box) { close(); bell.focus(); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) look(); });
  setInterval(() => { if (!document.hidden) look(); }, 60000);
  look();

  /* New posts: a post with a dot has been seen once its middle went above the top of the page, or after 2 seconds on the
     screen (the last ones can't be scrolled past). Any list counts. With the "open it" rule only opening a post does. */
  const STAY = 2000, grid = document.getElementById('bulk');
  if (!grid || grid.dataset.seen !== 'scroll') return;
  let left = [...grid.querySelectorAll('.cell[data-new]')], out = [], sending = false, frame = 0;
  const since = new Map(), head = document.querySelector('header');
  function check() {
    frame = 0;
    if (document.hidden || head.classList.contains('menu-open')) { since.clear(); return; }
    const top = Math.max(0, head.getBoundingClientRect().bottom), now = Date.now();
    left = left.filter(cell => {
      const r = cell.getBoundingClientRect(), mid = r.top + r.height / 2;
      if (r.height && mid >= top) {
        if (mid > innerHeight) { since.delete(cell); return true; }
        if (!since.has(cell)) since.set(cell, now);
        if (now - since.get(cell) < STAY) return true;
      } else if (!r.height) return true;
      out.push(cell.dataset.new); cell.removeAttribute('data-new'); since.delete(cell); return false;
    });
  }
  async function send() {
    if (!out.length || sending) return;
    const ids = out; out = []; sending = true;
    try {
      const a = await fetch('/new/seen', { method: 'POST', keepalive: true, body: new URLSearchParams(ids.map(i => ['ids', i])) });
      if (!a.ok || a.redirected) throw 0;
      const r = await a.json(); generation++; if (data) Object.assign(data, r); counts(r);
    } catch (e) { out.push(...ids); }          // no connection: tried again with the next ones
    sending = false;
  }
  function leave() {                           // going to another page or app: the rest goes along
    check();
    if (out.length && navigator.sendBeacon('/new/seen', new URLSearchParams(out.map(i => ['ids', i])))) out = [];
  }
  addEventListener('scroll', () => { if (left.length && !frame) frame = requestAnimationFrame(check); }, { passive: true });
  addEventListener('pagehide', leave);
  document.addEventListener('visibilitychange', () => { if (document.hidden) leave(); });
  setInterval(() => { if (left.length) check(); send(); }, 700);
})();

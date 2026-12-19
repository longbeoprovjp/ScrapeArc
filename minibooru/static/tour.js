/* The quick tour of the gallery. Offered once per browser in a small card, never started by itself; "Take the tour" in
   the menu (a link to /#tour) starts it any time. Steps point at what is really on screen: the sidebar on computers,
   the header buttons on phones. A step whose part of the page isn't there is left out. */
(function () {
  const KEY = 'mb-tour';
  const asked = () => { try { return localStorage.getItem(KEY) } catch (e) { return 'no storage' } };   // can't remember: don't ask
  const remember = v => { try { localStorage.setItem(KEY, v) } catch (e) {} };
  const shown = sel => [...document.querySelectorAll(sel)].find(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');

  function steps() {
    const wide = !!shown('.side');
    return [
      { at: '#up-open', title: 'Add your pictures', side: 'bottom', align: 'end',
        text: 'Upload pictures and videos here, many at once if you like. Give them a few <b>tags</b>: that\'s how you find them again.' },
      { at: wide ? 'form.hsearch' : '#hs-toggle, form.hsearch', title: 'Search by tag', side: 'bottom',
        text: 'Type tags with spaces between them. Put <code>-</code> in front of one to leave it out: <code>flower -night</code> shows flowers, but none at night.' },
      { at: wide ? '#side-library' : '.fchips', title: 'Filter what you see', side: wide ? 'right' : 'bottom',
        text: wide ? 'Only videos, your favorites, posts that still need tags, or possible duplicates to clean up.'
                   : 'Only videos, favorites or possible duplicates. Swipe the row sideways for more.' },
      { at: wide ? '#side-saved' : '', title: 'Keep a search', side: 'right',
        text: 'After a search, give it a name here. Then it\'s one click away, on all your computers.' },
      { at: wide ? '#side-add' : '', title: 'Add posts from websites', side: 'right',
        text: '<b>Scrape</b> saves posts from a site that allows it, once or on a timer. The <b>Save button</b> saves the single post you\'re looking at in your browser.' },
      { at: wide ? '#side-manage' : '#hm-toggle, #hnav', title: wide ? 'Make it yours' : 'Everything else', side: wide ? 'right' : 'bottom', align: 'end',
        text: wide ? '<b>Customize</b> changes the colours, name, icon and background. Deleted posts wait in the <b>Bin</b> for 30 days. This tour is here too, whenever you want it again.'
                   : '<b>Scrape</b> saves posts from websites, <b>Tags</b> tidies your tags and <b>Customize</b> changes the colours and background. This tour is here too, whenever you want it again.' },
    ].filter(s => s.at && shown(s.at));
  }

  function start() {
    const card = document.getElementById('tourcard'); if (card) card.remove();
    remember('seen');
    const list = steps(); if (!list.length) return;
    driver.js.driver({
      popoverClass: 'mb-tour', showProgress: list.length > 1, progressText: '{{current}} of {{total}}',
      nextBtnText: 'Next', prevBtnText: 'Back', doneBtnText: 'Done', closeBtnLabel: 'Close the tour',
      animate: !matchMedia('(prefers-reduced-motion: reduce)').matches, stagePadding: 6, stageRadius: 10,
      disableActiveInteraction: true, overlayClickBehavior: 'none',   // a stray tap neither ends the tour nor opens something
      steps: list.map(s => ({ element: shown(s.at), popover: { title: s.title, description: s.text, side: s.side, align: s.align || 'start' } })),
    }).drive();
  }

  function offer() {
    if (asked()) return;
    const c = document.createElement('section'); c.id = 'tourcard'; c.className = 'tourcard'; c.setAttribute('aria-label', 'Tour');
    c.innerHTML = '<b>Want a quick tour?</b><p>It takes about a minute. You can find it in the menu later, too.</p>' +
      '<div><button type="button" class="ghost" data-no>No thanks</button><button type="button" data-yes>Show me</button></div>';
    c.querySelector('[data-no]').onclick = () => { remember('no'); c.remove() };
    c.querySelector('[data-yes]').onclick = start;
    document.body.appendChild(c);
  }

  function fromLink() {
    if (location.hash !== '#tour') return false;
    history.replaceState(history.state, '', location.pathname + location.search);   // a reload doesn't start it again
    const h = document.querySelector('header'); h.classList.remove('menu-open');
    start(); return true;
  }
  addEventListener('hashchange', fromLink);
  if (!fromLink()) offer();
})();

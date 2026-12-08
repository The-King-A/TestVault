/* Shared, always-visible operation feedback.
 *
 * The page-level status nodes (#message/#error/#asset-message/#asset-error/
 * #learning-error) stay exactly as they are: they remain the authoritative
 * text that browsers and tests read. This script only mirrors new non-empty
 * text into a viewport-fixed notice, because those nodes sit in the document
 * flow at the top of a long page and scroll out of sight. */
(() => {
  'use strict';

  const WATCH = [
    {id: 'message', kind: 'success'},
    {id: 'error', kind: 'error'},
    {id: 'asset-message', kind: 'success'},
    {id: 'asset-error', kind: 'error'},
    {id: 'learning-error', kind: 'error'},
    {id: 'workflow-status', kind: 'info', keep: true},
    {id: 'review-message', kind: 'success'},
    {id: 'review-error', kind: 'error'},
  ];
  const IN_PROGRESS = ['正在', '运行中', '等待', '请稍候', '本次响应'];
  const LIFETIME = {success: 4500, info: 3500, error: 10000};
  // The in-flow banner keeps its text so readers and tests can still see the
  // result, but it must not stay there for the rest of the session: clear it
  // once the notice has had its time on screen.
  const EXPIRE = {success: 6000, info: 6000, error: 20000};
  const LIMIT = 3;
  const recent = new Map();

  function region(kind) {
    const id = kind === 'error' ? 'notice-alert' : 'notice-status';
    let node = document.getElementById(id);
    if (!node) {
      node = document.createElement('div');
      node.id = id;
      node.className = 'notice-region';
      if (kind === 'error') {
        node.setAttribute('role', 'alert');
        node.setAttribute('aria-live', 'assertive');
        node.setAttribute('aria-label', '错误提示');
      } else {
        node.setAttribute('role', 'status');
        node.setAttribute('aria-live', 'polite');
        node.setAttribute('aria-label', '操作提示');
      }
      document.body.append(node);
    }
    return node;
  }

  function dismiss(item) {
    if (item.dataset.leaving === '1') return;
    item.dataset.leaving = '1';
    item.classList.add('notice-toast-leaving');
    setTimeout(() => item.remove(), 200);
  }

  // In-progress wording ("正在保存…") describes work that has not finished yet:
  // it must never become a toast, and it must never expire on its own.
  const pending = (body) => body.endsWith('\u2026') || body.endsWith('...') || IN_PROGRESS.some((word) => body.startsWith(word));

  function show(text, kind = 'success') {
    const body = String(text ?? '').trim();
    if (!body) return null;
    if (pending(body)) return null;
    const stamp = Date.now();
    const key = kind + '\u0000' + body;
    if (stamp - (recent.get(key) || 0) < 800) return null;
    recent.set(key, stamp);
    const host = region(kind);
    const item = document.createElement('div');
    item.className = 'notice-toast notice-toast-' + kind;
    const paragraph = document.createElement('p');
    paragraph.textContent = body;
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'notice-toast-close';
    close.textContent = '关闭';
    close.setAttribute('aria-label', '关闭这条提示');
    close.addEventListener('click', () => dismiss(item));
    item.append(paragraph, close);
    host.append(item);
    while (host.children.length > LIMIT) host.firstElementChild.remove();
    const life = LIFETIME[kind] || 4500;
    item.dataset.expires = String(stamp + life);
    setTimeout(() => dismiss(item), life);
    return item;
  }

  function watch(node, kind, keep) {
    let seen = node.textContent.trim();
    let shownAt = 0;
    let timer = 0;
    // Some pages hide their banner with the `hidden` attribute and unhide it on
    // every write; others rely on `:empty`. Only touch `hidden` where the page
    // itself already does, or the banner could stay hidden after the next write.
    const usesHidden = node.hasAttribute('hidden');
    const clear = () => {
      node.textContent = '';
      if (usesHidden) node.hidden = true;
    };
    const expire = (text) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (node.textContent.trim() === text) clear();
      }, EXPIRE[kind] || 6000);
    };
    new MutationObserver(() => {
      const current = node.textContent.trim();
      if (!current) {
        seen = '';
        return;
      }
      // Re-saving an unchanged form republishes the same sentence. That is a new
      // result for the user, so it must be shown again; only burst duplicates
      // inside one dispatch are collapsed.
      const stamp = Date.now();
      if (current === seen && stamp - shownAt < 300) return;
      seen = current;
      shownAt = stamp;
      show(current, kind);
      if (!keep && !pending(current)) expire(current);
    }).observe(node, {childList: true, characterData: true, subtree: true});
  }

  // A background tab can throttle timers, and a throttled timer would leave a
  // notice on screen indefinitely. Sweep expired notices instead of trusting
  // one-shot timers alone.
  function sweep() {
    const now = Date.now();
    for (const item of document.querySelectorAll('.notice-toast')) {
      if (Number(item.dataset.expires || 0) <= now) dismiss(item);
    }
  }

  function reset() {
    for (const {id, keep} of WATCH) {
      const node = document.getElementById(id);
      if (!node || keep || !node.textContent.trim()) continue;
      node.textContent = '';
      if (node.hasAttribute('hidden')) node.hidden = true;
    }
    for (const item of document.querySelectorAll('.notice-toast')) dismiss(item);
  }

  function init() {
    setInterval(sweep, 1000);
    window.addEventListener('hashchange', reset);
    window.addEventListener('popstate', reset);
    region('success');
    region('error');
    for (const {id, kind, keep} of WATCH) {
      const node = document.getElementById(id);
      if (node) watch(node, kind, keep);
    }
  }

  window.Notify = {show, success: (text) => show(text, 'success'), error: (text) => show(text, 'error')};
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, {once: true});
  } else {
    init();
  }
})();

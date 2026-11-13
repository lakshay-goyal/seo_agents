"""In-browser Web Vitals probe for every rendered page (Playwright Chromium), next to the SEO DOM summary.

Lighthouse runs on a few representative pages only; this probe runs on EVERY measured page and device, using the
browser's own Performance APIs (the same ones the `web-vitals` library reads):

    largest-contentful-paint   which element was the LCP and when it painted
    layout-shift               each shift, its score, whether it followed user input (excluded from CLS: within
                               500 ms of an observed pointerdown/keydown; Chromium's own hadRecentInput flag is wrong
                               under headless mobile emulation) and the elements that moved (`sources`).
                               CLS = the largest session window (shifts < 1 s apart, window <= 5 s)
    long-animation-frame       frames > 50 ms and the scripts that ran in them (what blocks the main thread)
    event                      interaction latency split into input delay / processing / presentation delay
    navigation + paint         TTFB, FCP, DOMContentLoaded, load

Synthetic interactions (SEO_WEB_VITALS_INTERACTIONS, default on): up to 3 clicks on disclosure widgets only
(`[aria-expanded]`, `summary`, `[aria-haspopup]`) outside forms, never links, never controls whose text suggests a
destructive or transactional action. On mobile the CPU is slowed 4x during the clicks (Chrome DevTools Protocol)
to approximate a mid-range phone. The page is never navigated: a click that changes the URL stops the probe.

What the numbers are: one unthrottled-network page load in a headless browser ("browser-observed lab"). They locate
causes (which element shifted, which script blocked) - they are NOT field data and a synthetic click is NOT INP.
"""

from __future__ import annotations


from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.utils.config import setting_text

# Registered with add_init_script: runs before any page script, so buffered entries from the start are kept.
OBSERVER_INIT_JS = r"""
(() => {
  if (window.__seoAgentsVitals) return;
  const store = window.__seoAgentsVitals = {lcp: [], shifts: [], frames: [], events: [], inputs: []};
  // Input timestamps for the CLS "recent input" rule (see COLLECT_JS); passive capture listeners cost nothing.
  for (const type of ['pointerdown', 'keydown', 'mousedown']) {
    addEventListener(type, () => store.inputs.push(performance.now()), {capture: true, passive: true});
  }
  const describe = node => {
    if (!node || node.nodeType !== 1) return null;
    const parts = [];
    for (let n = node; n && n.nodeType === 1 && parts.length < 5; n = n.parentElement) {
      let part = n.tagName.toLowerCase();
      if (n.id) { part += '#' + n.id; parts.unshift(part); break; }
      const cls = (typeof n.className === 'string' ? n.className : '').trim().split(/\s+/).filter(Boolean).slice(0, 2);
      if (cls.length) part += '.' + cls.join('.');
      parts.unshift(part);
    }
    return {selector: parts.join(' > '), snippet: (node.outerHTML || '').slice(0, 200)};
  };
  store.describe = describe;
  const observe = (type, handle, extra) => {
    try { new PerformanceObserver(list => list.getEntries().forEach(handle)).observe({type, buffered: true, ...(extra || {})}); }
    catch (e) { store.unsupported = (store.unsupported || []).concat(type); }
  };
  observe('largest-contentful-paint', e => store.lcp.push({time: e.startTime, render: e.renderTime, load: e.loadTime,
    size: e.size, url: e.url || null, element: describe(e.element)}));
  observe('layout-shift', e => store.shifts.push({time: e.startTime, value: e.value, input: e.hadRecentInput,
    sources: (e.sources || []).slice(0, 3).map(s => ({...(describe(s.node) || {}),
      previous: s.previousRect && [Math.round(s.previousRect.y), Math.round(s.previousRect.height)],
      current: s.currentRect && [Math.round(s.currentRect.y), Math.round(s.currentRect.height)]}))}));
  observe('long-animation-frame', e => store.frames.push({time: e.startTime, duration: e.duration,
    blocking: e.blockingDuration, scripts: (e.scripts || []).slice(0, 3).map(s => ({source: s.sourceURL || null,
      invoker: s.invoker || null, duration: Math.round(s.duration), forced_layout: Math.round(s.forcedStyleAndLayoutDuration || 0)}))}));
  observe('event', e => { if (e.interactionId) store.events.push({id: e.interactionId, name: e.name, start: e.startTime,
    duration: e.duration, processing_start: e.processingStart, processing_end: e.processingEnd, target: describe(e.target)}); },
    {durationThreshold: 16});
})();
"""

COLLECT_JS = r"""
() => {
  const s = window.__seoAgentsVitals;
  if (!s) return {status: 'unavailable', reason: 'observer not installed'};
  const nav = performance.getEntriesByType('navigation')[0];
  const fcp = performance.getEntriesByName('first-contentful-paint')[0];
  let cls = 0, win = 0, winStart = -1, last = -1, windowShifts = [], worst = [];
  // Shifts within 500 ms of a discrete user input are expected and excluded from CLS. Chromium's mobile emulation sets
  // hadRecentInput on shifts with no input at all in headless runs, so the rule is applied to inputs we observed.
  const afterInput = shift => s.inputs.some(t => shift.time >= t && shift.time - t <= 500);
  for (const shift of s.shifts) {
    shift.input = afterInput(shift);
    if (shift.input) continue;
    if (last >= 0 && shift.time - last < 1000 && shift.time - winStart < 5000) { win += shift.value; windowShifts.push(shift); }
    else { win = shift.value; winStart = shift.time; windowShifts = [shift]; }
    last = shift.time;
    if (win > cls) { cls = win; worst = windowShifts.slice(); }
  }
  const lcp = s.lcp.length ? s.lcp[s.lcp.length - 1] : null;
  // One interaction (a tap = pointerdown + pointerup + click) has several entries: its latency is the longest entry,
  // its processing spans every handler of the interaction (as the web-vitals attribution build computes it).
  const byInteraction = {};
  for (const e of s.events) {
    const g = byInteraction[e.id];
    if (!g) { byInteraction[e.id] = {...e, busiest: e.processing_end - e.processing_start}; continue; }
    if (e.processing_end - e.processing_start > g.busiest) { g.name = e.name; g.target = e.target || g.target; g.busiest = e.processing_end - e.processing_start; }
    g.duration = Math.max(g.duration, e.duration); g.start = Math.min(g.start, e.start);
    g.processing_start = Math.min(g.processing_start, e.processing_start); g.processing_end = Math.max(g.processing_end, e.processing_end);
  }
  const interactions = Object.values(byInteraction).map(e => ({name: e.name, target: e.target, duration_ms: Math.round(e.duration),
    input_delay_ms: Math.round(e.processing_start - e.start), processing_ms: Math.round(e.processing_end - e.processing_start),
    presentation_delay_ms: Math.max(0, Math.round(e.start + e.duration - e.processing_end))}));
  const frames = s.frames.filter(f => f.duration > 50).sort((a, b) => b.blocking - a.blocking).slice(0, 5)
    .map(f => ({start_ms: Math.round(f.time), duration_ms: Math.round(f.duration), blocking_ms: Math.round(f.blocking), scripts: f.scripts}));
  return {status: 'success',
    navigation: nav ? {ttfb_ms: Math.round(nav.responseStart), dom_content_loaded_ms: Math.round(nav.domContentLoadedEventEnd),
      load_ms: Math.round(nav.loadEventEnd), transfer_bytes: nav.transferSize, protocol: nav.nextHopProtocol || null} : null,
    fcp_ms: fcp ? Math.round(fcp.startTime) : null,
    lcp: lcp ? {time_ms: Math.round(lcp.time), element: lcp.element, url: lcp.url, size: lcp.size,
      resource_load_ms: lcp.load ? Math.round(lcp.load) : null} : null,
    cls: Math.round(cls * 10000) / 10000,
    cls_window: worst.map(w => ({time_ms: Math.round(w.time), value: Math.round(w.value * 10000) / 10000, sources: w.sources})),
    shifts_after_input: s.shifts.filter(x => x.input).length,
    long_animation_frames: frames,
    total_blocking_ms: Math.round(s.frames.reduce((sum, f) => sum + (f.blocking || 0), 0)),
    interactions,
    unsupported: s.unsupported || []};
}
"""

# Disclosure widgets only: they open/close UI and are designed to be clicked repeatedly without side effects.
INTERACTION_CANDIDATES_JS = r"""
() => {
  const risky = /(delete|remove|pay|buy|checkout|order|purchase|subscribe|submit|send|log ?out|sign ?out|confirm|cancel|unsubscribe|book|reserve|donate|upload|reset)/i;
  const seen = new Set(); const picked = [];
  for (const el of document.querySelectorAll('[aria-expanded], summary, [aria-haspopup]')) {
    if (picked.length >= 3) break;
    if (el.closest('form') || el.closest('a[href]') || (el.tagName === 'A' && el.getAttribute('href'))) continue;
    if (el.form || el.disabled || el.getAttribute('aria-disabled') === 'true') continue;  // a <button> outside a form submits nothing
    const labelledBy = (el.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => (document.getElementById(id) || {}).textContent || '').join(' ');
    const label = [el.getAttribute('aria-label'), labelledBy, el.getAttribute('title'), el.value, el.innerText]
      .filter(Boolean).join(' ').replace(/\s+/g, ' ').trim().slice(0, 120);
    if (!label || risky.test(label)) continue;  // unlabeled controls are never clicked: we cannot tell what they do
    const r = el.getBoundingClientRect(); const st = getComputedStyle(el);
    if (!r.width || !r.height || st.visibility === 'hidden' || st.display === 'none') continue;
    const key = el.tagName + '|' + label; if (seen.has(key)) continue; seen.add(key);
    el.setAttribute('data-seo-agents-probe', String(picked.length));
    picked.push({index: picked.length, label, tag: el.tagName.toLowerCase()});
  }
  return picked;
}
"""

MOBILE_CPU_SLOWDOWN = 4


def probe_enabled():
    return setting_text('SEO_WEB_VITALS_PROBE') != '0'


def interactions_enabled():
    return setting_text('SEO_WEB_VITALS_INTERACTIONS') != '0'


def install_observers(context):
    """Register the observers on a browser context before any page loads (best effort)."""
    if probe_enabled():
        context.add_init_script(OBSERVER_INIT_JS)


def set_cpu_slowdown(page, rate):
    """Slow the CPU through the DevTools Protocol (Chromium only); False when the session cannot be opened."""
    session = page.context.new_cdp_session(page)
    session.send('Emulation.setCPUThrottlingRate', {'rate': rate})
    return True


def run_synthetic_interactions(page, device, error_type):
    """Click up to 3 disclosure widgets twice (open, close). Returns notes; stops if the URL changes."""
    notes = []
    start_url = page.url
    candidates = page.evaluate(INTERACTION_CANDIDATES_JS) or []
    if not candidates:
        return {'clicked': 0, 'notes': ['no safe disclosure widget (aria-expanded / summary / aria-haspopup) to click']}
    throttled = False
    if device == 'mobile':
        try:
            throttled = set_cpu_slowdown(page, MOBILE_CPU_SLOWDOWN)
        except (error_type, AttributeError, OSError) as error:
            notes.append('CPU slowdown unavailable: ' + describe_error(error, 120))
    clicked = 0
    try:
        for candidate in candidates:
            selector = f'[data-seo-agents-probe="{candidate["index"]}"]'
            for _ in range(2):  # open, then close: leaves the page as it was
                page.click(selector, timeout=2000, no_wait_after=True)
                page.wait_for_timeout(250)
                if page.url != start_url:
                    notes.append('a click changed the URL; interaction probe stopped')
                    return {'clicked': clicked, 'notes': notes, 'cpu_slowdown': MOBILE_CPU_SLOWDOWN if throttled else 1}
            clicked += 1
    except error_type as error:
        notes.append('click failed: ' + describe_error(error, 120))
    finally:
        if throttled:
            try:
                set_cpu_slowdown(page, 1)
            except (error_type, AttributeError, OSError):
                pass  # the context is closed right after the probe; nothing else runs on this page
    return {'clicked': clicked, 'notes': notes, 'cpu_slowdown': MOBILE_CPU_SLOWDOWN if throttled else 1,
            'targets': [c['label'] or c['tag'] for c in candidates[:clicked]]}


def collect_page_vitals(page, device, error_type):
    """The probe result for an already-loaded page (see the module docstring); never raises a Playwright error."""
    if not probe_enabled():
        return {'status': 'skipped', 'reason': 'SEO_WEB_VITALS_PROBE=0'}
    try:
        interaction = run_synthetic_interactions(page, device, error_type) if interactions_enabled() else \
            {'clicked': 0, 'notes': ['SEO_WEB_VITALS_INTERACTIONS=0']}
        page.wait_for_timeout(150)
        result = page.evaluate(COLLECT_JS)
    except error_type as error:
        return {'status': 'failed', 'error': describe_error(error, 200)}
    if isinstance(result, dict):
        result.update(device=device, data_kind='browser-observed-lab', synthetic_interactions=interaction,
                      caveat='One headless page load (network not throttled). Locates causes; not field data, and a '
                             'synthetic click is not INP.')
    return result

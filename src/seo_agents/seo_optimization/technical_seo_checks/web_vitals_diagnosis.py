"""Root-cause diagnosis for Web Vitals (pure functions over the exploration's performance records; no IO).

Used by performance_check.py. Each diagnose_* function returns a list of cause rows
{'cause', 'evidence', 'fix'} ordered most-likely first, or [] when the evidence does not support a diagnosis
(we then say "no root cause identified" instead of guessing).

LCP is split into four phases (web.dev "Optimize LCP"):
    time_to_first_byte      the HTML is slow to arrive               -> server / CDN / redirects
    resource_load_delay     the LCP image is discovered late         -> in initial HTML? lazy? fetchpriority?
    resource_load_duration  the LCP image downloads slowly           -> bytes: format, size, compression
    element_render_delay    loaded but not painted yet               -> render-blocking CSS/JS, long tasks, fonts, CSR
The phase with the largest share of the total is the bottleneck. Lighthouse's phase times come from the unthrottled
trace, so shares (not absolute values) are compared.

An interaction (INP) is split the same way: input delay (main thread was busy), processing (the event handlers' own
work) and presentation delay (rendering the next frame after the handlers).
"""

from __future__ import annotations

LCP_PHASE_FIX = {
    'time_to_first_byte': ('the HTML document arrives late',
                           'cache the HTML at the CDN edge or pre-render the route, remove redirects before the page, and '
                           'reduce server work per request'),
    'resource_load_delay': ('the LCP resource starts downloading late',
                            'make the LCP image discoverable in the initial HTML (an <img> with src/srcset, not a CSS '
                            'background or a JS-inserted element), never lazy-load it, and give it fetchpriority="high"'),
    'resource_load_duration': ('the LCP resource takes long to download',
                               'serve it smaller: AVIF/WebP, sized to the rendered width with srcset/sizes, compressed, '
                               'from a CDN close to users'),
    'element_render_delay': ('the LCP element is ready but painted late',
                             'remove render-blocking CSS/JS from <head> (defer/async scripts, inline critical CSS), shorten '
                             'long main-thread tasks, and render the LCP content in the initial HTML instead of after '
                             'client-side JavaScript'),
}
LCP_PHASE_LABEL = {'time_to_first_byte': 'Time to first byte', 'resource_load_delay': 'Resource load delay',
                   'resource_load_duration': 'Resource load duration', 'element_render_delay': 'Element render delay'}
CLS_CAUSE_FIX = (
    ('unsized', 'give the image/video/iframe explicit width and height attributes (or CSS aspect-ratio) so the browser '
                'reserves its space before it loads'),
    ('font', 'use font-display: optional or a size-adjusted fallback font (size-adjust / ascent-override) so swapping '
             'the web font does not reflow text'),
    ('injected', 'reserve space (min-height) for late content such as banners, ads and embeds, or insert it below the '
                 'visible area / in response to a user action'),
    ('iframe', 'reserve the embed\'s height with a sized container before the iframe loads'),
    ('animation', 'animate with transform/opacity instead of top/left/width/height, which move surrounding content'),
)
INTERACTION_PHASE_FIX = {
    'input_delay_ms': ('the main thread was busy when the user interacted',
                       'break up long tasks (yield to the main thread with scheduler.yield() / setTimeout), and defer '
                       'non-critical and third-party scripts so they do not run during interactions'),
    'processing_ms': ('the event handlers themselves run too long',
                      'do only the visible update in the handler and move the rest after the next paint '
                      '(requestAnimationFrame + setTimeout, scheduler.yield()), debounce input handlers, move heavy '
                      'computation to a Web Worker'),
    'presentation_delay_ms': ('rendering the next frame after the handler is slow',
                              'make the DOM update smaller (render fewer nodes, avoid re-rendering whole lists, use '
                              'content-visibility for off-screen sections) and avoid forced synchronous layout'),
}
# Official optimisation features per detected framework (Next.js / Nuxt / Astro / SvelteKit / Gatsby / Angular docs).
FRAMEWORK_HINTS = {
    'next': {'lcp_image': 'next/image: set `preload` (Next.js 16+; `priority` before 16) or `loading="eager"` + '
                          '`fetchPriority="high"` on the hero <Image> only',
             'font': 'next/font self-hosts fonts and generates a size-adjusted fallback (no font layout shift)',
             'javascript': 'keep components as Server Components unless they need interactivity; load heavy client '
                           'components with next/dynamic',
             'third_party': 'next/script with strategy="lazyOnload" (or @next/third-parties) for tags and widgets'},
    'nuxt': {'lcp_image': '@nuxt/image <NuxtImg preload fetchpriority="high" loading="eager"> for the hero image',
             'font': '@nuxt/fonts generates fallback metrics automatically',
             'javascript': 'Lazy-prefixed components and lazy hydration (hydrate-on-visible) for below-the-fold islands',
             'third_party': 'Nuxt Scripts (useScript) loads third-party scripts on idle or on interaction'},
    'astro': {'lcp_image': 'astro:assets <Image loading="eager" fetchpriority="high"> for the hero image',
              'javascript': 'prefer client:visible / client:idle over client:load for islands',
              'third_party': 'move third-party scripts off the main thread (e.g. Partytown) or load them on interaction'},
    'sveltekit': {'lcp_image': '@sveltejs/enhanced-img for responsive formats; fetchpriority="high" on the hero image',
                  'javascript': 'dynamic import() for heavy components; keep pages server-rendered (ssr: true)'},
    'gatsby': {'lcp_image': 'gatsby-plugin-image: loading="eager" on the hero GatsbyImage',
               'third_party': 'the Gatsby Script API with strategy="idle" or "off-main-thread"'},
    'angular': {'lcp_image': 'NgOptimizedImage with the `priority` attribute on the hero image',
                'javascript': '@defer blocks for below-the-fold components; enable hydration with SSR'},
}
SPA_FRAMEWORKS = {'react-spa', 'vue-spa', 'svelte-spa', 'preact-spa'}
SPA_HINT = ('this is a client-rendered SPA: content (and the LCP element) exist only after the JavaScript bundle runs; '
            'pre-render the main routes at build time (static generation) or move to SSR so content is in the HTML')


def framework_hint(framework, topic):
    """The detected framework's own feature for a topic ('lcp_image' / 'font' / 'javascript' / 'third_party'), or None."""
    name = framework.get('primary') if isinstance(framework, dict) else framework  # ctx['framework'] is the name string
    name = str(name or '').lower()
    if name in SPA_FRAMEWORKS and topic in ('javascript', 'lcp_render'):
        return SPA_HINT
    return (FRAMEWORK_HINTS.get(name) or {}).get('lcp_image' if topic == 'lcp_render' else topic)


def dominant_lcp_phase(breakdown):
    """(phase, share 0..1) of the largest LCP phase, or (None, None) when there is no breakdown."""
    phases = {k: v for k, v in (breakdown or {}).items() if k in LCP_PHASE_FIX and isinstance(v, (int, float)) and v >= 0}
    total = sum(phases.values())
    if not phases or total <= 0:
        return None, None
    phase = max(phases, key=phases.get)
    return phase, round(phases[phase] / total, 2)


def opportunity(lab, topic):
    return next((o for o in (lab or {}).get('opportunities') or [] if isinstance(o, dict) and o.get('topic') == topic), None)


def simulated_download_ms(lab):
    """Estimated download time of the LCP resource on Lighthouse's simulated network (bytes * 8 / throughput), or None."""
    resource, network = (lab or {}).get('lcp_resource') or {}, (lab or {}).get('simulated_network') or {}
    if not resource.get('transfer_bytes') or not network.get('throughput_kbps'):
        return None
    return round(resource['transfer_bytes'] * 8 / network['throughput_kbps'] + (network.get('rtt_ms') or 0))


def diagnose_lcp(lab, field_record=None, runtime=None, rendering=None, framework=None):
    """LCP causes (see the module docstring), certain facts first: discovery problems (lazy-loaded, not in the HTML,
    no priority) are binary audit results; the phase split is a proportion and comes after them. Field LCP subparts
    win over lab ones when CrUX has them."""
    causes = []
    breakdown = (field_record or {}).get('lcp_subparts_p75') or (lab or {}).get('lcp_breakdown')
    source = 'CrUX field p75 subparts' if (field_record or {}).get('lcp_subparts_p75') else 'Lighthouse trace (unthrottled)'
    phase, share = dominant_lcp_phase(breakdown)
    element = (lab or {}).get('lcp_element') or ((runtime or {}).get('lcp') or {}).get('element')
    discovery = (lab or {}).get('lcp_discovery') or {}
    for key, cause, fix in (('eagerly_loaded', 'the LCP image is lazy-loaded', 'remove loading="lazy" from the LCP image'),
                            ('request_discoverable', 'the LCP image is not discoverable in the initial HTML',
                             'put the LCP image in the server HTML as an <img> (not a CSS background or JS-inserted)'),
                            ('priority_hinted', 'the LCP image has no fetchpriority="high"',
                             'add fetchpriority="high" to the LCP image only')):
        if discovery.get(key) is False:
            causes.append({'cause': cause, 'evidence': {'lighthouse': 'lcp-discovery', 'lcp_element': element}, 'fix': fix})
    download_ms = simulated_download_ms(lab)
    lab_lcp = ((lab or {}).get('metrics') or {}).get('lcp_ms')
    if download_ms and lab_lcp and download_ms >= 0.3 * lab_lcp:
        resource = lab['lcp_resource']
        causes.append({'cause': f"the LCP resource is {round(resource['transfer_bytes'] / 1024)} KB: ~{download_ms} ms to download on "
                                f"Lighthouse's simulated network ({lab['simulated_network']['throughput_kbps']} Kbps)",
                       'evidence': {'lcp_resource': resource, 'simulated_network': lab['simulated_network']},
                       'fix': LCP_PHASE_FIX['resource_load_duration'][1]})
    if phase:
        what, fix = LCP_PHASE_FIX[phase]
        causes.append({'cause': f'{LCP_PHASE_LABEL[phase]} is {round(share * 100)}% of LCP: {what}',
                       'evidence': {'phase_ms': breakdown, 'source': source, 'lcp_element': element}, 'fix': fix})
    blocking = opportunity(lab, 'render_blocking')
    if blocking and phase in (None, 'element_render_delay'):
        causes.append({'cause': 'render-blocking CSS/JS delays the first paint',
                       'evidence': {'urls': [i.get('url') for i in blocking.get('items') or []][:5], 'savings_ms': blocking.get('savings_ms')},
                       'fix': 'defer/async non-critical scripts and inline the critical CSS'})
    if (rendering or {}).get('js_dependent') and phase in (None, 'element_render_delay', 'resource_load_delay'):
        causes.append({'cause': 'main content is rendered by client-side JavaScript',
                       'evidence': {k: (rendering or {}).get(k) for k in ('raw_html_words', 'rendered_words')},
                       'fix': framework_hint(framework, 'lcp_render') or SPA_HINT})
    hint = framework_hint(framework, 'lcp_image')
    if hint and element and '<img' in str(element.get('snippet') or '') and causes:
        causes.append({'cause': 'framework feature for the LCP image', 'evidence': {'framework': framework}, 'fix': hint})
    return causes


def classify_layout_shift_cause(text):
    text = str(text or '').lower()
    if 'unsized' in text or 'lacking an explicit size' in text or 'without dimensions' in text:
        return 'unsized'
    if 'font' in text:
        return 'font'
    if 'iframe' in text or 'embed' in text:
        return 'iframe'
    if 'injected' in text or 'inserted' in text:
        return 'injected'
    if 'animation' in text:
        return 'animation'
    return None


def diagnose_cls(lab, runtime=None):
    """Which elements moved and why (Lighthouse culprits + the browser probe's layout-shift sources)."""
    causes, seen = [], set()
    for culprit in (lab or {}).get('layout_shift_culprits') or []:
        for text in culprit.get('causes') or ['unknown cause']:
            kind = classify_layout_shift_cause(text)
            fix = dict(CLS_CAUSE_FIX).get(kind, 'reserve space for content that loads late and avoid inserting content above it')
            elements = culprit.get('culprit_elements') or [{'selector': culprit.get('selector'), 'snippet': culprit.get('snippet')}]
            key = (kind, tuple(e.get('selector') for e in elements))
            if key in seen:
                continue
            seen.add(key)
            causes.append({'cause': f'{text} (shift score {culprit.get("score")})', 'evidence': {'elements': elements[:3],
                           'source': 'Lighthouse layout-shift culprits'}, 'fix': fix})
    window = (runtime or {}).get('cls_window') or []
    moved = [source for shift in window for source in shift.get('sources') or [] if source.get('selector')]
    if moved and not causes:
        largest = max(window, key=lambda s: s.get('value') or 0)
        causes.append({'cause': f'{len(moved)} element(s) moved without user input (largest shift {largest.get("value")} at '
                                f'{largest.get("time_ms")} ms)',
                       'evidence': {'elements': moved[:3], 'source': 'browser layout-shift entries (sources)'},
                       'fix': dict(CLS_CAUSE_FIX)['injected']})
    return causes


def slowest_interaction(runtime_by_device):
    """(device, interaction) with the longest synthetic interaction, or (None, None)."""
    best = (None, None)
    for device, runtime in (runtime_by_device or {}).items():
        for interaction in (runtime or {}).get('interactions') or []:
            if best[1] is None or (interaction.get('duration_ms') or 0) > (best[1].get('duration_ms') or 0):
                best = (device, interaction)
    return best


def diagnose_interaction(interaction):
    """The dominant phase of one interaction and its fix, or []."""
    phases = {k: interaction.get(k) or 0 for k in INTERACTION_PHASE_FIX}
    if not any(phases.values()):
        return []
    phase = max(phases, key=phases.get)
    what, fix = INTERACTION_PHASE_FIX[phase]
    return [{'cause': f'{phase.replace("_ms", "").replace("_", " ")} is {phases[phase]} ms of {interaction.get("duration_ms")} ms: {what}',
             'evidence': {'target': interaction.get('target'), 'phases_ms': phases}, 'fix': fix}]


def main_thread_blockers(lab, runtime_by_device=None):
    """Scripts that BLOCK the main thread: Lighthouse long tasks (> 50 ms each) + the browser's long animation frames.
    Total JS CPU time (bootup-time) is not used: work split into short tasks costs CPU but blocks nothing."""
    rows = []
    for row in (lab or {}).get('long_tasks') or []:
        if (row.get('duration_ms') or 0) > 50 and row.get('url') not in (None, 'Unattributable'):
            rows.append({'script': row['url'], 'cpu_ms': row.get('duration_ms'), 'source': 'Lighthouse long-tasks'})
    for device, runtime in (runtime_by_device or {}).items():
        for frame in (runtime or {}).get('long_animation_frames') or []:
            for script in frame.get('scripts') or []:
                if (script.get('duration') or 0) >= 50:
                    rows.append({'script': script.get('source') or script.get('invoker'), 'invoker': script.get('invoker'),
                                 'cpu_ms': script.get('duration'), 'source': f'long animation frame ({device})'})
    unique = {}
    for row in sorted(rows, key=lambda r: -(r.get('cpu_ms') or 0)):
        unique.setdefault((row['script'], row.get('invoker')), row)
    return list(unique.values())[:6]

"""Web Vitals metric definitions: the one place that knows each metric's thresholds, unit, kind and source names.

Why one table: Google changes these standards (FID was replaced by INP in March 2024). A new threshold or metric is a
one-row change here; every measurement, check and report reads the table instead of hard-coding numbers.

Three kinds of metric, never mixed into one score:

    core_web_vital        LCP, INP, CLS. Judged on the 75th percentile (p75) of real-user (field) data, per device.
    supporting_metric     FCP, TTFB. Field or lab; they explain a slow LCP but are not Core Web Vitals.
    lab_diagnostic        TBT, Speed Index. Lighthouse-only. TBT correlates with INP but is NOT a measurement of INP.

Thresholds (web.dev, checked 2026-11-07): `good` is the inclusive upper bound of "good"; `poor` is the inclusive upper
bound of "needs improvement" (so LCP 2500 = good, 2501..4000 = needs improvement, 4001 = poor).

    classify_metric_value(key, value)        'good' | 'needs-improvement' | 'poor' | None
    core_web_vitals_assessment(p75_by_key)   'passed' | 'failed' | 'insufficient-data' (field data only)
"""

from __future__ import annotations

from dataclasses import dataclass

CORE_WEB_VITAL = 'core_web_vital'
SUPPORTING_METRIC = 'supporting_metric'
LAB_DIAGNOSTIC = 'lab_diagnostic'


@dataclass(frozen=True)
class WebVitalMetricDefinition:
    """One metric: our key, label, unit, thresholds, kind and the names the data sources use for it."""

    key: str
    label: str
    unit: str
    good: float
    poor: float
    kind: str
    crux_metric_name: str | None = None
    lighthouse_audit_id: str | None = None
    pagespeed_field_names: tuple[str, ...] = ()


WEB_VITAL_METRICS = {
    definition.key: definition for definition in (
        WebVitalMetricDefinition('lcp_ms', 'Largest Contentful Paint', 'ms', 2500, 4000, CORE_WEB_VITAL,
                                 'largest_contentful_paint', 'largest-contentful-paint', ('largest_contentful_paint_ms',)),
        WebVitalMetricDefinition('inp_ms', 'Interaction to Next Paint', 'ms', 200, 500, CORE_WEB_VITAL,
                                 'interaction_to_next_paint', None, ('interaction_to_next_paint',)),
        WebVitalMetricDefinition('cls', 'Cumulative Layout Shift', '', 0.1, 0.25, CORE_WEB_VITAL,
                                 'cumulative_layout_shift', 'cumulative-layout-shift', ('cumulative_layout_shift_score',)),
        WebVitalMetricDefinition('fcp_ms', 'First Contentful Paint', 'ms', 1800, 3000, SUPPORTING_METRIC,
                                 'first_contentful_paint', 'first-contentful-paint', ('first_contentful_paint_ms',)),
        WebVitalMetricDefinition('ttfb_ms', 'Time to First Byte', 'ms', 800, 1800, SUPPORTING_METRIC,
                                 'experimental_time_to_first_byte', 'server-response-time', ('experimental_time_to_first_byte',)),
        # Lighthouse mobile scoring curve: TBT 200 ms scores ~0.9, 600 ms ~0.5. A lab proxy for main-thread blocking.
        WebVitalMetricDefinition('tbt_ms', 'Total Blocking Time', 'ms', 200, 600, LAB_DIAGNOSTIC, None, 'total-blocking-time'),
        WebVitalMetricDefinition('si_ms', 'Speed Index', 'ms', 3400, 5800, LAB_DIAGNOSTIC, None, 'speed-index'),
    )
}
CORE_WEB_VITAL_KEYS = ('lcp_ms', 'inp_ms', 'cls')
# Metrics whose value Lighthouse reports in a navigation run (INP needs a real interaction, so it is never lab here).
LIGHTHOUSE_METRIC_AUDITS = {key: d.lighthouse_audit_id for key, d in WEB_VITAL_METRICS.items() if d.lighthouse_audit_id}
LIGHTHOUSE_METRIC_AUDITS['tti_ms'] = 'interactive'  # kept for continuity; TTI is not used for any judgement
CRUX_METRIC_KEYS = {d.crux_metric_name: key for key, d in WEB_VITAL_METRICS.items() if d.crux_metric_name}
# CrUX LCP subparts (field breakdown of LCP for image LCPs) -> our subpart names (same names Lighthouse uses).
CRUX_LCP_SUBPART_KEYS = {
    'largest_contentful_paint_image_time_to_first_byte': 'time_to_first_byte',
    'largest_contentful_paint_image_resource_load_delay': 'resource_load_delay',
    'largest_contentful_paint_image_resource_load_duration': 'resource_load_duration',
    'largest_contentful_paint_image_element_render_delay': 'element_render_delay',
}
GOOD, NEEDS_IMPROVEMENT, POOR = 'good', 'needs-improvement', 'poor'


def classify_metric_value(key, value):
    """'good' | 'needs-improvement' | 'poor' for one metric value; None for an unknown metric or a non-number."""
    definition = WEB_VITAL_METRICS.get(key)
    if definition is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value <= definition.good:
        return GOOD
    return NEEDS_IMPROVEMENT if value <= definition.poor else POOR


def core_web_vitals_assessment(p75_by_key):
    """The Core Web Vitals assessment of FIELD p75 values ({'lcp_ms': .., 'inp_ms': .., 'cls': ..}).

    Passed when every available Core Web Vital is good. LCP and CLS are required; when only INP lacks data the
    assessment uses LCP and CLS (as PageSpeed Insights does) and the caller should say INP was not assessed.
    Lab values must never be passed here: a lab run is one synthetic load, not the p75 of real users."""
    values = {key: p75_by_key.get(key) for key in CORE_WEB_VITAL_KEYS if p75_by_key.get(key) is not None}
    if 'lcp_ms' not in values or 'cls' not in values:
        return 'insufficient-data'
    return 'passed' if all(classify_metric_value(key, value) == GOOD for key, value in values.items()) else 'failed'


def format_metric_value(key, value):
    """'2.61 s' / '340 ms' / '0.12' for display."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return 'n/a'
    if key == 'cls':
        return f'{value:.2f}'
    return f'{value / 1000:.2f} s' if value >= 1000 else f'{round(value)} ms'

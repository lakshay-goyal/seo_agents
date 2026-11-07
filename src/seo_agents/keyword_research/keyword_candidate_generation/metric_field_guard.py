"""The metric guard: the model must never output a metric (volume, difficulty, CPC, ...); metrics come from providers.

metric_errors() lists every metric-named key, and every numeric value below the top level, of a model answer.
"""

from __future__ import annotations

# Metrics come from providers only; the model must never output them.
METRIC_FIELDS = {'volume', 'search_volume', 'monthly_volume', 'searches', 'difficulty', 'keyword_difficulty', 'kd',
                 'cpc', 'competition', 'ads_competition', 'traffic', 'clicks', 'impressions', 'ctr', 'position', 'rank',
                 'score', 'opportunity'}


def metric_errors(obj, where='answer'):
    """Any metric-named key or numeric value is an error (the model never outputs metrics)."""
    errors = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            name = str(key).lower()
            if name in METRIC_FIELDS or any(name.startswith(m + '_') or name.endswith('_' + m) for m in METRIC_FIELDS):
                errors.append(f'{where}: metric field "{key}" is not allowed (metrics come from providers)')
            elif isinstance(value, (int, float)) and not isinstance(value, bool) and where != 'answer':
                errors.append(f'{where}: numeric value in "{key}" is not allowed')
            elif isinstance(value, (dict, list)):
                errors.extend(metric_errors(value, where + '.' + str(key)))
    elif isinstance(obj, list):
        for index, item in enumerate(obj):
            errors.extend(metric_errors(item, f'{where}[{index}]'))
    return errors

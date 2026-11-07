"""Ordered rule chain (Chain of Responsibility): try rules in priority order; the first rule that matches wins.

Many decisions in the pipeline are a priority list: "if the script runs `next start` use these flags, else if it runs
`vite preview` use those, ...". Instead of one long if/elif, each case is a small rule object with

    name        a short label that says which case the rule handles
    matches()   the rule's condition (exactly the old if/elif test)
    result() / apply()   what the rule produces or does when it is the winning rule

and the rules sit in an ordered tuple named `<THING>_RULES_IN_PRIORITY_ORDER`. Order matters: when two conditions
overlap, the earlier rule wins, exactly like the earlier `elif` did. What happens when no rule matches (the old
`else`) stays at the call site.

    first_matching_rule(rules, *args)   the first rule whose matches(*args) is true, or None when none matches
"""


def first_matching_rule(rules, *args, **kwargs):
    """The first rule in `rules` (an ordered iterable) whose `matches(*args, **kwargs)` is true; None when none is.

    Rules after the winning rule are not tested, so a rule's condition may rely on the earlier conditions having
    been false (the same short-circuit order as an if/elif chain)."""
    for rule in rules:
        if rule.matches(*args, **kwargs):
            return rule
    return None

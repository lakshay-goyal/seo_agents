"""The evaluators' view of one run.

    agent_run_record.py          AgentRunRecord (spans, point events, reports, pipeline state) and AgentRunSpan
    agent_run_record_loader.py   AgentRunRecordLoader: run folder (agent_run_log.jsonl + run_manifest.json) -> AgentRunRecord

For tests of evaluators (the agent is never run to test one):

    synthetic_run_builder.py            SyntheticRunBuilder: a hand-written run LOG (steps, nodes, tool and model calls)
    synthetic_report_builder.py         SyntheticReportsBuilder: a hand-written seo_reports/ tree (+ bundle) with one
                                        named method per broken situation
    synthetic_report_healthy_tree.py    the healthy tree it starts from (shapes copied from the real writers)
"""

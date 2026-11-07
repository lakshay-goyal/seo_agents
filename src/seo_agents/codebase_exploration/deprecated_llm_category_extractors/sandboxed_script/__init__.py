"""DEPRECATED sandbox for model-written extractor scripts (run with python -I in a subprocess).

    script_policy.py                      validate the small allowed Python extraction language before any execution
    compact_element_index_payload.py      compact_index: the element index shaped into the payload a script receives
    extraction_script_sandbox_runner.py   execute_script: run a validated script in the worker subprocess, return its report
    script_worker.py                      stdlib-only worker that runs a validated script; never imports target code
"""

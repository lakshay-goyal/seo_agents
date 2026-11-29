"""SEO pipeline: the eight-step run that happens inside the sandbox container (clone -> ... -> report bundle ->
evaluation of the run).

Files, in reading order:
    seo_pipeline_orchestrator.py   SeoPipelineOrchestrator: one method per step, explicit LangGraph edges;
                                   run_pipeline() is the entry point of the container's `analyze` phase
    seo_pipeline_state.py          SeoPipelineState: the fields each step fills in
    seo_stage_workflow_factory.py  SeoStageWorkflowFactory: builds the workflow / tool each step runs
"""

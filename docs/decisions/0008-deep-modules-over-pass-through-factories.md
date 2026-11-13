# ADR 0008: Deep modules at the real seams; factories only for interchangeable families

Status: accepted (2026-11-13). Refines ADR 0004 §4-5 (factories, constructor injection); its other decisions stand.

## Context

ADR 0004 put a factory in front of every family of classes and split modules to one class each. An architecture
review (2026-11-13) found that some of those factories and modules were shallow: their interface was nearly as big as
their implementation, and a reader bounced between many small files to follow one concept.

- `SiteModelStageFactory` held 8 stages with one implementation each. Its docstring called its tuple "the one place
  to reorder a stage", but the graph edges were hard-coded elsewhere, so the tuple decided nothing.
- `LlmGapResolver` forwarded to six module functions and dropped the model it was given, so the site model could not
  run with a fake model; the test wired the gap steps together by hand instead.
- The off-page and keyword-research node factories built 15-line nodes that received the whole workflow and reached
  into up to 21 of its attributes. Learning one step took four hops.
- A change proposal's status was set in 7 places. Two checks edited other checks' results in place through shared
  workflow state, and the meaning of each field was spread over four tables.
- Checks read about 60 keys of an untyped page dict through five small helper modules that callers often bypassed.
  Ten checks had no tests, because building a page context by hand was too costly.

## Decision

1. **A factory exists only where something actually varies.** Keep it when two or more implementations are chosen at
   runtime or in tests (`CommandRunnerFactory`, `SeoStageWorkflowFactory`, `SeoSignalCollectorFactory`,
   `SeoCheckFactory`, `SourceFileParserFactory`, `FrameworkRouteAdapterFactory`, `SiteServingStrategyFactory`,
   `ChatModelFactory`). Pipeline stages and workflow nodes are steps, not a family: no factory. Each workflow
   declares its nodes and edges in one `build_graph()`.
2. **Inject at the real seam.** The site-model run takes the model provider (`SiteModelWorkflow(config,
   model_factory=...)`, `explore_site(..., model_factory=...)`); tests pass a fake model and exercise the real gap
   order. A workflow node receives only the collaborators it uses, never the whole workflow.
3. **One owner per lifecycle.** `PageChangeProposals` is the only place a proposal status changes; checks return
   proposals and verdicts and never edit each other's results. `CHANGE_FIELD_MEANINGS` is the one table of what each
   field means. `SiteModelWorkflow` opens and closes the served site exactly once.
4. **One owner per page view.** `PageContext` answers the questions checks ask about a page (target keywords, page
   type, site-wide ownership, head insertion point); `SiteContextFacts` holds what every page of a run shares and is
   read once per run.
5. **The exploration contract has one owner.** `shared/exploration_contract/` defines the field record, the edit
   reference (with the shard-format translations such as `confidence` -> `conf`, `cms` -> `platform`) and
   `ExplorationSignals` / `SiteSignalSummary`. Exploration writers and the report reader both import it; it imports
   nothing else from `seo_agents`. Collector names read across the seam are named constants checked against the
   collector registry.
6. **"One module per class" still holds** — a class split over mixin files (the old exploration shard builder) is
   folded back into one module.
7. **Data contracts do not change** (ADR 0004 §6): JSON written to `seo_reports/`, collector / check / node names,
   environment variables and prompts are byte-identical, checked with a hermetic snapshot of all 19 fixture sites.
   The static Tool facade classes in `TOOL_CLASSES` stay as they are.

## Consequences

- Deleted: `SiteModelStageFactory`, `LlmGapResolutionStage`, the off-page node package and its factory, the keyword
  node factory and two pass-through keyword nodes, five page-context helper modules, five shard-builder mixins.
- New tests go through the deep interfaces: the site-model run with a fake model, proposal sets in and out, page
  contexts built through the real builder, and at least one test for each of the ten previously untested checks.
- Raw page fetches reuse isolated probe worker processes (`HttpProbeWorkerPool`) instead of starting one process per
  URL. Workers still run with an empty environment and are discarded after any overrun, crash or malformed answer;
  the trade-off is that one worker handles many URLs of the same served site.
- On a 300-page synthetic site: exploration 10.3 s -> 4.3 s, on-page 2.6 s -> 0.9 s, keyword research 0.37 s ->
  0.21 s, with identical output. The gains came from removing per-page recomputation of site-wide data (page
  context, attribution edge map, keyword cannibalisation pairs), memoising per-path work shared by every signal,
  reusing probe workers, and closing the served site once with a short shutdown poll.
- Known, kept on purpose: the `images`, `links`, `metadata`, `summary` and `pages/` exploration shards are written
  but not read by any stage; they stay because they are part of the written output contract. Also `page_inventory` parses titles separately
  from the element index.
- A future review should not propose re-adding factories for stages or nodes, nor splitting `PageChangeProposals`
  back into per-check status updates.

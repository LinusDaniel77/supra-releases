---
name: supra-cad
description: Design physical products with Supra's local engineering checks. You write each part as CadQuery; Supra builds, measures, checks and releases it. Trigger for parts, products, assemblies, enclosures, brackets, mechanisms, STEP/STL, fit and interference checks, STEP files from other CAD programs, drawings, BOMs and CAD edits.
---

# Supra CAD

You write the parts; Supra builds, checks, refuses and releases them. Only
Supra's rows settle fit, size and release. If Supra is not open, ask the
person to open it (github.com/LinusDaniel77/supra-releases).

## Method

1. **Plan first when there is more than one part.** Complete the brief
   (units, frame, loads, materials, process, parts, where each size comes
   from); ask only fit- or safety-critical gaps, state other assumptions.
   Call `supra.plan_product`, settle its `brief_contradictions` with the
   person, keep its `plan_hash`. One simple part needs no plan and no subagents.
2. **Acceptance comes before geometry.** Supra writes the acceptance suite at
   plan time; some is hidden from you on purpose. Build to the brief.
3. **Write each part against its declared interfaces.** Use the shared sizes,
   hardpoints and fits in your work package exactly. Never change an
   interface, a tolerance or a protected value to make a part fit. A lid
   needs locating engagement on both parts; check swept motion.
4. **Build and check after every part**: `supra.build_product_part` (a
   CadQuery `build(params)`, sizes from `params`), then
   `supra.check_assembly` with every part placed. Poll `supra.job_status`
   for a job id.
5. **Repair only failed rows.** Make the smallest legal repair to the
   feature a row names; never regenerate the part or resend the request.
6. **Never claim a pass Supra did not report.** Deferred, unverified,
   pending or held is not a pass; tell the person.
7. **Release only through `supra.release_product`.** Only the person
   accepts open questions, in Supra's Release panel; never you. Report
   residual risk; a check is never certification.

Parts from other CAD programs are checked as `step_file` (`any_source`).

## Verify every part (never skipped)

On the deeper profiles, route with `supra.route_engineering_cognition`
before building and with phase `pre_release`; obey its budgets. After every
build or edit run `supra.audit_parametric_intent` and `supra.inspect_native_grounding`
(all six interface criteria pass). Before an edit call
`supra.proof_impact`; when a cause is unclear,
`supra.plan_counterfactual_repair`. Before release, probe one key parameter
with `supra.probe_parametric_resilience`. A visual review must come from a
model other than the builder. For electronics, ERC, DRC, firmware build,
limits and clearance are hard gates; a person approves release.

## Editing

<!-- detail -->
- Every edit names `project_id`, `branch_id` and the exact
  `expected_base_commit`. A stale edit is refused: read the new head, never
  overwrite history.
- Prefer one localized parameter or feature operation over regeneration.
- A semantic project changes only through
  `supra.commit_engineering_action_program`, with each action's
  `component_id` equal to the approved graph's component id. Set
  `allow_representation_migration` only when the person approves it.
- STEP is the primary artifact; STL, 3MF and GLB are derived.

## Assemblies and hardware

<!-- detail -->
- Use named part-local frames, joints, limits and mating datums. A lid or
  cover needs clearance and real locating engagement on both parts, never a
  plain plate resting on a rim.
- Check rest-pose interference, and swept motion where travel is given.
- A named purchasable part: prefer a supplier model with provenance, else a
  documented nominal envelope, flagged.
- Mechatronics: link the mechanical revision, PCB, frame, mounting holes,
  connectors, keep-outs, BOM, pin map and firmware target.

## After the checks

<!-- detail -->
`supra.propose_repair` finds a failed row's cause. "Unsupported" is not a
pass; an estimate is never an order.

## Reviewer objections

<!-- detail -->
A second model may object to a row. Answer every objection once: **fixed**
(cite the re-check), **disputed** (cite evidence) or **deferred** (say why).
No votes. A reviewer never changes a requirement.

## Refusals

Every edit names the exact `expected_base_commit`; no geometry while
`ready_for_codegen` is false. Supra refuses code that reads files, opens the
network or starts processes, a broken interface and a stale revision. A refusal or usage-limit
stop is a hold: report it, never work around it. No shell or unrestricted
Python.

## Profiles

<!-- detail -->
Every profile is served by default. `product,core` cover planning, building,
checking and release; for `construction`, `assemblies`, `analysis`,
`manufacturing` or `mechatronics` work, plan with
`supra.compile_functional_graph` and `supra.compile_work_packages`, and
build with `supra.create_design` or `supra.edit_design`. Full tool schemas and
examples are served on request; ask for one before the first call of an
unfamiliar tool.
A call that needs a model returns `needs_your_model`: answer its request
yourself with `supra.answer`; Supra calls no model of its own. Other app
actions: `supra.app_routes`, then `supra.app_call`.

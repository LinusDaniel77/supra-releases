---
name: supra-cad
description: Design physical products with Supra's local engineering checks. You write each part as CadQuery; Supra builds, measures, checks and releases it. Trigger for parts, products, assemblies, enclosures, brackets, mechanisms, STEP/STL, fit and interference checks, STEP files from other CAD programs, drawings, BOMs and CAD edits.
---

# Supra CAD

You write the parts; only Supra's rows settle fit, size and release. If
Supra is not open, ask the person to open it
(github.com/LinusDaniel77/supra-releases).

## Method

1. **Plan first when there is more than one part.** Complete the brief
   (units, frame, loads, materials, process, parts, each size's source);
   ask only fit- or safety-critical gaps, state other assumptions. Call
   `supra.plan_product` with `operating_context`, settle what it lists,
   keep its `plan_hash`. One simple part needs no plan and no subagents.
2. **Make the real thing, unasked.** For a real object, find its
   published sizes and pictures first, list its features as
   `reference_features` ({feature, part, source}) and model all a person
   would recognise; no stand-in blocks.
3. **Acceptance comes before geometry.** Some checks are hidden on
   purpose; build to the brief.
4. **Write each part against its declared interfaces.** Use shared sizes
   and fits exactly; never change an interface or tolerance to fit.
   A lid needs locating engagement on both parts; check swept motion.
5. **Build and check after every part**: `supra.build_product_part` (or
   `supra.build_product_parts` for many), then `supra.check_assembly`
   with every part placed. Poll `supra.job_status`.
6. **Look at it** (`views: true`); fix what is missing.
7. **Repair only failed rows.** The smallest legal repair to the feature a
   row names; never regenerate the part.
8. **Review it as an expert would**: `supra.design_review`, with how you
   think it could fail. Fix `to_change`, then recheck.
9. **Never claim a pass Supra did not report.** Deferred, unverified or
   held is not a pass.
10. **Release only through `supra.release_product`.** Only the person
    accepts open questions, in Supra's Release panel. Pass on the
    review's tests. A check is never certification.

## Verify every part (never skipped)

On deeper profiles: `supra.route_engineering_cognition` before building
and at `pre_release` (obey its budgets); after each build or edit,
`supra.audit_parametric_intent` and `supra.inspect_native_grounding` (all
six interface criteria); before an edit, `supra.proof_impact`; for an
unclear cause, `supra.plan_counterfactual_repair`; before release,
`supra.probe_parametric_resilience` on one key parameter. A visual review
must come from a model other than the builder. For electronics, ERC, DRC,
firmware build, limits and clearance are hard gates; a person approves
release.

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
- Parts from other CAD programs are checked as `step_file` (`any_source`).
- Use named part-local frames, joints, limits and mating datums. A lid or
  cover needs clearance and real locating engagement on both parts, never a
  plain plate resting on a rim.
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

Edits name the exact `expected_base_commit`; no geometry while
`ready_for_codegen` is false. Supra refuses file, network or process
access, a broken interface and a stale revision: a hold to report, never
to work around, as is a usage-limit stop. No shell or unrestricted Python.

## Profiles

<!-- detail -->
Every profile is served by default. `product,core` cover planning, building,
checking and release; for `construction`, `assemblies`, `analysis`,
`manufacturing` or `mechatronics` work, plan with
`supra.compile_functional_graph` and `supra.compile_work_packages`, and
build with `supra.create_design` or `supra.edit_design`. Before their first
call, read the schemas of all you plan to use in one `supra.describe_tool`.
A call that needs a model returns `needs_your_model`: answer its request
yourself with `supra.answer`; Supra calls no model of its own. Other app
actions: `supra.app_routes`, then `supra.app_call`.

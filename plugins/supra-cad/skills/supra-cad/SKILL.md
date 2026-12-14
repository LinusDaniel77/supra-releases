---
name: supra-cad
description: Design physical products with Supra's local engineering checks. You write each part as CadQuery; Supra builds, measures, checks and releases it. Trigger for parts, products, assemblies, enclosures, brackets, mechanisms, STEP/STL, fit and interference checks, checking STEP files from other CAD programs, engineering checks, drawings, BOMs, localized CAD edits, and design verdicts.
---

# Supra CAD

Use the bundled `supra.*` MCP tools. They call Supra's own engineering checks
in the Supra app on this computer; do not claim checks the tools did not run.
If a call says Supra is not open, ask the person to open the Supra app. If the
tools are missing, Supra is not installed: it is free from
https://github.com/LinusDaniel77/supra-releases/releases/latest.

## Designing on the person's own plan (the product tools, default)

You are the designer. Supra calls no model of its own on this path, so the
person pays nothing beyond the plan they use you on. Model text, yours
included, is never proof: only Supra's rows settle fit, size and release.

1. Agree the brief with the person: what it is for, every size that matters
   (with where each comes from: stated, a standard, a calculation, or an
   assumption you name), the material and process (fdm, sla, cnc), and the
   parts. Ask about anything fit-critical or safety-critical you would
   otherwise guess.
2. `supra.plan_product` with that brief (`request`, `part_names`,
   `engineering_values`, `constraints`, `process`). Settle every
   `brief_contradictions` entry with the person before drawing anything. Keep
   the returned `plan_hash`.
3. `supra.build_product_part` once per part: `name`, `material`, `parameters`
   ({name: number}, millimetres), and `source`, a CadQuery program:

   ```python
   import cadquery as cq
   import math

   def build(params):
       L = float(params["length_mm"])
       ...
       return solid  # a cq.Workplane or Shape, in mm
   ```

   Read every size from `params`; put each part in its own frame (origin where
   it is easiest to place). Only `cadquery` and `math` may be imported: no
   files, network, `os`, `while` loops or dunder access; the sandbox refuses
   them and says which line. Check the returned `measured` sizes against the
   brief before going on; a refused build says why, so fix that line.
4. `supra.check_assembly` with the same brief, the `plan_hash`, and every part
   placed as it assembles (`part_id`, `role` in plain words such as "lift-off
   lid", `material`, `placement` {x, y, z, rx, ry, rz}: rotate in degrees,
   then move in mm). Read the rows: `hard` rows must pass; `warn` and
   `deferred` rows are told to the person, never hidden. It returns a job id
   unless you pass `wait_for_completion: true`; poll `supra.job_status`.
5. Repair only the parts a failed row names, using its expected and measured
   values; build them again and check again. Never loosen a size in the brief
   to make a row pass without the person agreeing.
6. When no hard row fails, tell the person what passed, what was deferred and
   why, then `supra.release_product` with the `check_id`. It saves the product
   as a project in the Supra app and writes its release package. Open
   questions are accepted only by the person, by name
   (`accept_open_questions`); never accept them yourself.

To check parts made elsewhere, pass `step_file` (a .step path) instead of
`part_id` in `check_assembly`, with `parameters` for the sizes it was made to.
Those rows say `any_source`; Supra checks such parts but does not release them.

## The full engineering path (core and construction profiles)

The rest of this skill is for the deeper tools, when the person enables them.

## Required workflow

1. Convert the request into a complete design brief: units, coordinate system,
   functional intent, constraints, named components, assumptions, manufacturing
   process, acceptance criteria, and required checks.
2. Resolve fit-critical, safety-critical, or impossible omissions. Otherwise use
   explicit assumptions and continue.
3. Call `supra.route_engineering_cognition` before construction. This local,
   deterministic policy allocates one, two, or three candidates plus rebuild,
   solver, and human-review budgets from typed complexity, uncertainty,
   consequence, novelty, and verifier evidence. If it returns
   `blocked_for_clarification`, resolve its blocking questions before any CAD
   generation. Do not exceed its information budget. Simple parts stay
   single-candidate; risk or uncertainty must justify extra model calls.
4. Call `supra.compile_functional_graph` before construction. Confirm that every
   component has function-bearing surfaces, mating interfaces are reciprocal and
   parameterized, negative spaces are explicit, and load/motion/heat/electrical
   paths are continuous. Do not generate when `ready_for_codegen` is false.
   Planned surfaces are design obligations, not measured CAD topology. Give each
   analytic functional face a world-frame `surface_witness` (point, signed plane
   normal or unsigned axis, radius/angle where applicable). Never name a face
   index, loosen witness tolerances, or treat the proposed witness as evidence.
   For every coordinate, radius, or angle that depends on an editable parameter,
   use witness version `2` plus an `AffineParameterExpression`; the static value
   is only a readable reference. Do not freeze a witness at the default revision.
   For an assembly with an approved Product Plan, call
   `supra.compile_work_packages` (construction profile) before building it. Build
   one ready package at a time inside its own parts and budget share; a blocked
   package names the interface, brief, or approval that must be settled first,
   and is never started on a guessed size. The tool only splits the plan: it
   approves nothing, and a ready package is permission to start, not a result.
5. Before the expensive CAD build, review the app's XY/XZ/YZ Intent Blueprint,
   paired-interface cards, required empty spaces, and protected invariants with
   the user. It is a schematic contract, not a beauty render. If a component,
   location, axis, fit basis, retention method, motion, or void is wrong, revise
   the plan now; do not hope the source generator will reinterpret it correctly.
   Check the confirmation box only after this review; build/edit controls remain
   locked until it is checked, and that approval is recorded for data curation.
6. Create or edit through the smallest enabled MCP profile. The default Core
   profile is sufficient for ordinary planning and deterministic parameter
   edits. For new exact geometry, enable the `construction` profile. Prefer
   `supra.plan_engineering_action_program` first when the reviewed brief and
   exact spatial plan may fit the bounded grammar. Supply an explicit
   `revision_id`; a `compiled` result is the only permission to use its returned
   program, while a typed `refused` result must remain visible and must never be
   repaired by inventing dimensions or dropping features. This planning call is
   local, makes no model call, executes no CAD, and creates no commit. It
   currently lowers exact single-body structural plates, open-top enclosures,
   and symmetric two- or four-hole mounting plates. Mounting plates require an
   explicit hole count plus every hole centre or exact X/Y pattern spacings.

   Call `supra.execute_engineering_action_program` whenever its semantic recipes
   cover the design. Each engineering action must state intent, preconditions,
   postconditions, failure conditions, evidence obligations, governed
   parameters, affected/protected entities, requirement links, and causal
   invalidations. The deterministic tri-graph compiler lowers that one action
   into an executable geometry DAG, proof DAG, and invalidation DAG; it refuses
   unsupported operations instead of accepting hidden source code. The current
   semantic recipes cover structural plates, open-top enclosure shells, mounting
   interfaces, bearing seats, structural ribs, and box/cylinder clearances.
   For any program intended to become a project revision, set every action's
   `component_id` to the exact component id in the approved
   `FunctionalSurfaceGraph`; never invent a near-matching component name. A
   detached preview may omit that binding, but the commit transaction may not.
   Treat its result as a detached preview/evidence bundle. For disposable
   candidate previews, `verify_replay: false` avoids paying the independent
   replay cost repeatedly, but the result is never release or imitation evidence.
   Once the user selects a program, call
   `supra.commit_engineering_action_program` with the complete reviewed
   `DesignBrief`, `project_id`, `branch_id`, and exact
   `expected_base_commit`. That transaction requires native construction and
   sandbox replay, binds the program and causal compilation into
   `EngineeringDocumentV2`, persists a held immutable revision through the
   shared delivery spine, and leaves the released branch head unchanged. An
   accepting verdict on that exact revision may then release it and advance the
   branch only if the base is still current. Set
   `allow_representation_migration: true` only when the user explicitly approves
   the audited one-way migration from a legacy authoritative representation.

   If the semantic vocabulary does not cover the required feature, use
   `supra.execute_cad_action_program` as the bounded low-level fallback, not an
   opaque one-shot Python response. Every L1 profile, L2 feature, L3 transform,
   and L4 assertion must name affected and protected entities, predict a
   measurable effect, and pass the native transition gate. Unit-mismatched
   affine parameters are invalid. Material-changing operations must prove actual
   added or removed volume; a valid but unchanged solid is not success. A failed
   node rolls back atomically; repair only the returned action scope. Require
   exact B-rep/STEP inventory replay parity before treating compiled CadQuery
   source as reproducible evidence. Do not hide unsupported geometry in source.
7. Treat STEP as the primary CAD artifact. STL, 3MF, and GLB are derived outputs.
8. Read the returned verification ledger and repair packets. Before an edit, call
   `supra.proof_impact` with the exact entities, parameters, and operations that
   may change. Repair only the failed criterion and protect preserved claims.
   When the cause is uncertain, call `supra.plan_counterfactual_repair`; run the
   smallest two-sided perturbation that can falsify the hypothesis before widening
   scope. Unknown changes must invalidate proof broadly instead of being guessed.
   Long operations return a job id; poll `supra.job_status` until completed.
9. After every create or edit, call `supra.audit_parametric_intent` first. Every
   approved dimension, fit, feature, and witness input must exist in the typed
   schema and reach a geometry constructor, returned shape, or topology-control
   branch through a literal `params[...]` dependency. Reading a value only into
   metadata is decorative, not editable CAD. This AST taint proof is fast and
   executes no generated source; its remaining numerical-influence risk must stay visible.
10. Submit `supra.probe_parametric_resilience` with `max_parameters: 1` for the
   highest-value functional control. Let it return a job id and continue the
   snapshot/native review while it rebuilds locally; do not force ordinary chat
   to wait. Before release, tuning eligibility, or a claim of proven editability,
   poll `supra.job_status`. A pass requires a changed normalized native B-rep and
   preserved functional/interface proof after the one-at-a-time perturbation.
   The job records append-only evidence bound to the exact source and STEP hashes;
   it does not edit project geometry, but it is correctly advertised as a
   nondestructive evidence write.
11. Call `supra.inspect_native_grounding`. Confirm each
   parametric witness was evaluated against the returned revision parameters. A
   surface is proved only when the pinned OCP kernel finds exactly one STEP face
   satisfying every evaluated analytic constraint. Zero matches are orphaned and
   multiple matches are ambiguous; never choose the nearest face. Then inspect
   every `interface_proof`: alignment, clearance, material interference,
   engagement, retention, and motion are separate authorities. All six declared
   criteria must pass; one passing dimension cannot hide another failure or
   unknown. Missing legacy witnesses and unproved retention stay deferred.
12. Review the generated snapshot whenever geometry visibly changes. Report if a
   valid snapshot was unavailable; numeric checks do not replace visual review.
   A visual verifier must be a different configured model from the generator;
   a self-judgment or missing verifier is deferred, never passed.
13. Re-run `supra.route_engineering_cognition` with phase `pre_release`, the
   complete verifier ledger, and the actual candidate count. Complete every
   blocking evidence action. `human_release_required` means Supra may deliver a
   revision for review but cannot authorize it as released engineering.
14. Report commit IDs, artifacts, measurements, static and numerical parameter-influence evidence, native surface bindings, the
   per-interface six-criterion proof matrix, passed/deferred/failed checks,
   assumptions, and residual risk. Never turn "checks passed" into certification.
15. Ask the user to accept or reject the delivered revision. Only accepted,
   fully verified revisions are eligible for retrieval or SFT data. Acceptance
   queues one free local resilience probe in the background for single parts;
   training remains ineligible until that exact evidence record passes.

## Editing contract

- Legacy generated projects are authoritative in CadQuery source and named
  parameters. A semantic proof-carrying project is authoritative in its bound
  `EngineeringActionProgram` inside `EngineeringDocumentV2`; its deterministic
  `EngineeringCompilation` and `CadActionProgram` are inspectable bytecode, and
  compiled source is only a replay artifact. Hash or parameter divergence across
  those layers is an error. A low-level action-only project remains authoritative
  in its typed `CadActionProgram`.
- Browser Modeler projects are authoritative in their feature-timeline document.
- Never switch representations silently.
- Never edit a semantic-authority commit through the legacy CadQuery parameter
  patcher. Submit the revised semantic program through
  `supra.commit_engineering_action_program`; it rejects stale bases and refuses
  to silently drop prior requirements or protected invariants.
- Every edit must name the current project, branch, and expected base commit.
  A stale edit is rejected; never overwrite history.
- Prefer localized parameter/feature operations over whole-part regeneration.
- For a failed interface, repair only the responsible paired surfaces and named
  criterion using its expected and measured values. Do not alter the interface
  contract, witness, tolerance, or unrelated features to manufacture a pass.

## Assemblies and hardware

- Use named part-local frames, joints, limits, and mating datums.
- Every cover or lid needs clearance and nonzero locating engagement on both
  owning parts. A loose lift-off fit may omit latches or friction, but a
  featureless plate resting on a rim is not a functional interface.
- Check rest-pose interference and swept motion where travel is specified.
- For named purchasable parts, prefer a provenance-backed manufacturer/supplier
  model. If none is available, use a documented nominal envelope and flag it.
- For mechatronics, link the mechanical revision, PCB project, coordinate frame,
  mounting holes, connectors, keep-outs, BOM, pin map, firmware target, and checks.
- ERC, DRC, firmware compilation, voltage/current limits, and mechanical
  clearance are hard release gates. Human approval remains required.

## Tool-profile routing

- `core`: deterministic risk/value-of-information routing, physical-function compilation, zero-execution parameter-influence audit,
  asynchronous numerical edit-resilience probes, revision-evaluated parametric witnesses, exact native surface grounding,
  six-criterion native interface proof, proof impact, counterfactual repair,
  create/edit, variants, constraints, materials, fits, fasteners, and diffs.
- `construction`: causal semantic engineering actions first, then proof-carrying
  native-authoritative semantic commit transactions, then L0-L4 profiles,
  features, transforms, assertions, atomic rollback, exact transition evidence,
  and sandbox source replay.
- `assemblies`: mechanisms, kinematics, dynamics, gears, control, tolerance stacks.
- `analysis`: structural, thermal, aero, electromagnetic, optical, acoustic work.
- `manufacturing`: drawings, trade studies, machining, build and sourcing plans.
- `mechatronics`: electrical/mechanical integration and release checks.

If a needed tool is not advertised, enable the smallest additional profile and
restart the MCP connection. Do not expose shell or unrestricted Python execution.

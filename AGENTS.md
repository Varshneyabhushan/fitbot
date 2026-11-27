# fitbot

A health-tracking agent built on Hermes Agent.

## Docs

- [docs/principles.md](docs/principles.md): **read first.** The rules for designing the
  core, each with the mistake that taught it: facts not judgements, no preferences in
  code, the model is adopted from standards, simple before clever, no code before the
  design is agreed.
- [docs/domain.md](docs/domain.md): the domain, in two halves: the facts (measures
  adopted from Health Connect and IEEE 1752.1, in code) and the practice (skills). Every
  name, unit, range and definition says where it comes from.
- [docs/raw-requirements.md](docs/raw-requirements.md): what we need from this repository.
  It covers the build (what the developer ships, reproducible and out of the agent's
  reach), the overlay (every change made after install, reversible change by change), the
  shared integration data and visibility. Read it before changing how the agent, its
  skills, its integrations or its configuration are laid out.
- [docs/plan.md](docs/plan.md): how we meet those requirements with Hermes: the four
  pieces (core, data, overlay, history), the OS users, the data service, what the agent
  can and cannot do, milestones and risks. Follow it when building `dist/`.
- [docs/whoop.md](docs/whoop.md): how each WHOOP record becomes measures, field by field,
  and what stays in WHOOP's original record.
- [docs/DECISIONS.md](docs/DECISIONS.md): why things are the way they are, newest first.
  Add an entry when a decision changes the design.

## Working on `dist/`

- Python 3.12+, standard library only. Code lives in `dist/lib/fitbot/`: the pure
  `domain/` in the middle, with `use_cases/`, `persistence/`, `integrations/`, `adapters/`
  and `apps/` around it. The import rules are in docs/plan.md ("Code structure") and
  enforced by a test.
- The core holds facts, not judgements; see docs/principles.md.
- Run the tests: `python3 -m unittest discover -s dist/tests`.
- Schema changes are new files in `dist/data/migrations/`, never edits to applied ones.

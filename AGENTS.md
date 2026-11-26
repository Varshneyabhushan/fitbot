# fitbot

A health-tracking agent built on Hermes Agent.

## Docs

- [docs/raw-requirements.md](docs/raw-requirements.md): what we need from this repository.
  It covers the build (what the developer ships, reproducible and out of the agent's
  reach), the overlay (every change made after install, reversible change by change), the
  shared integration data and visibility. Read it before changing how the agent, its
  skills, its integrations or its configuration are laid out.
- [docs/plan.md](docs/plan.md): how we meet those requirements with Hermes: the four
  pieces (core, data, overlay, history), the OS users, the data service, what the agent
  can and cannot do, milestones and risks. Follow it when building `dist/`.

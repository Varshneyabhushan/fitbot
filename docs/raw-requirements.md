# Raw requirements

The requirements as stated, before any design. Scope: Hermes Agent only.

## Background

We have built a health-tracking agent on Hermes. So far the agent has been developing
itself inside a repository we only just started. That leaves us with these problems:

- **No visibility.** We can't track what the agent has changed, so we can't tell whether
  anything has gone wrong.
- **Not reproducible.** We can't set up the same agent on another machine.
- **No enforcement.** Nothing stops the agent from changing parts of the system that
  should stay fixed.
- **Work at risk.** The effort put into external integrations, tweaks and platform
  gateways could be lost.

## Two kinds of configuration

### 1. Agent-level configuration (system)

This defines what the agent *is*. It has to be built into the system and reproduced the
same way on every deployment:

- which databases to use
- skills:
  - how to track fitness
  - how to interview the user when there is an issue
  - how to give fitness advice
  - how to plan diets
  - how to track diets
  - how to plan and track workouts
  - how to motivate

### 2. User-level configuration (personal)

This belongs to each user and their deployment:

- how the user wants to be addressed
- the agent's voice
- the agent's name
- which gateway to use and how it is configured
- whether tool calls are shown in the gateway

## What the agent may change

- The agent **may** change all user-level configuration.
- The agent **may not** change agent-level configuration, or at least the protected
  parts of it.

The boundary must not limit what the agent can do. It protects what we built; it does
not stop the agent from adding its own capabilities:

| Situation | Allowed? |
|---|---|
| Add a new integration next to ours, e.g. a Google Fit sync next to our Whoop sync | Yes |
| Change a core skill we own, e.g. calorie calculation | No |
| Add its own user-level skills, e.g. a more data-driven or more critical interviewing style if the user prefers one | Yes |

## Open questions

1. **Where to draw the line:** which parts of the agent-level configuration are fully
   protected, and which can the agent extend?
2. **Git or user config:** what should be tracked in git (reproduced on every
   deployment), and what should live as user configuration (per deployment, owned by
   the user and the agent)?

## What we need

Research how Hermes supports this, and recommend the best way to do it.

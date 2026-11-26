# Raw requirements

The requirements as stated, before any design. Scope: Hermes Agent, plus the
integrations and data the agent depends on.

## Background

We have built a health-tracking agent on Hermes. So far the agent has been developing
itself on a single machine, and nothing is in git. That leaves us with these problems:

- **No visibility.** We can't tell when something goes wrong: a failing job, stale data,
  or bad coaching.
- **Not reproducible.** We can't set up the same agent on another machine, or give it to
  someone else.
- **Nothing is protected.** The agent can change any part of itself, so a bad change can
  break it, and there is no way back.
- **Work at risk.** The effort put into integrations, tweaks and platform gateways lives
  only in that one install.

An earlier design locked a protected core against the agent, with overridable defaults
and a separate volatile layer. It was too complex. These requirements replace it.

## Roles

- **Developer:** builds and ships the agent.
- **User:** runs a deployment and owns it. The developer may also be a user.
- **Agent:** the running agent in one deployment.

## The build

The build is what the developer ships. It must be:

1. **Reproducible:** installing it gives the same agent on any machine.
2. **Distributable:** anyone can install it. It must not hard-code the developer's own
   setup: no secrets or tokens, no personal data (name, health data, memories, logs), and
   no host-specific details (paths, OS users, services, ports). Each user supplies their
   own.
3. **A protected core:** once installed, the build stays unchanged. It runs with higher
   privilege than the agent, so the agent cannot modify, replace or update it, whatever
   it is told. Only the developer changes the build, and only an install or upgrade puts
   a new build on a machine.

The build contains the agent-level behaviour that every deployment should start from:

- the data model, the databases used, and how data is stored
- skills:
  - how to track fitness
  - how to interview the user when there is an issue
  - how to give fitness advice
  - how to plan and track diets
  - how to plan and track workouts
  - how to motivate
  - core rules such as calorie calculation
- integrations the developer has built, such as the WHOOP sync

## The overlay

Everything that changes in a deployment after install sits on top of the build, in an
overlay. Changes reach the overlay in three ways:

- the agent learns something by itself
- the user asks the agent to change something
- the user writes the change themselves

Requirements for the overlay:

1. **Extend or override, never edit.** The core stays protected. The user changes the
   agent's behaviour only by extending it, or by overriding a part of the core in the
   overlay, including core rules such as calorie calculation. The overridden part of the
   core stays intact underneath.
2. **Autonomy follows Hermes's settings.** How freely the agent changes the overlay by
   itself is governed by Hermes's own configuration, which the user controls. We add no
   mechanism of our own for this.
3. **The user can reshape the agent completely.** Hermes lets the user change any
   setting, turn off toolsets, skills and plugins, and replace the persona, up to
   removing all of the agent's capabilities. The core must not take that away: it
   stays intact underneath whatever the user turns off or overrides. The core
   therefore must not pin settings through Hermes's managed scope, because the user
   cannot override pinned settings.
4. **Reversible, change by change.** Every change in the overlay can be seen and undone
   on its own, without losing the rest of what the agent has learned. Removing an
   override brings back the core's behaviour.

User-level settings belong in the overlay too:

- how the user wants to be addressed
- the agent's name and voice
- which gateway to use and how it is configured
- whether tool calls are shown in the gateway

## Integrations and data

1. **Integrations can be added over time.** The build ships some (WHOOP). The agent or
   the user can add more (e.g. Google Fit) without the developer shipping a new build.
2. **One shared database.** All integrations, whether shipped or added later, write to
   the same database, so data from different sources can be used together.
3. **Independent of any one source.** The data model describes health data, not one
   vendor's API. A new source maps its data into the same model.
4. **The schema is protected.** Integrations and the agent write data, but cannot
   change or damage the schema.
5. **Extensible without schema changes.** The user or the agent can add extra fields
   (stored as JSON) when an integration has data the data model doesn't cover.

## Upgrades

- When the developer ships a new build, a deployment is upgraded to it.
- The overlay survives the upgrade.
- The requirements don't fix which wins when the overlay overrides something the new
  build changed; that is a design decision.

## Visibility

- Each deployment must surface two kinds of problems to its user:
  - **runtime failures:** failing jobs or scripts, stale integration data, undelivered
    messages
  - **bad coaching:** wrong advice, or drifting from how the agent should coach and talk
- Problems stay with the user. Nothing is reported back to the developer.

## Principles

- **Simplicity is a requirement.** The earlier design failed by being too complex.
  Prefer few moving parts, and what Hermes already provides.
- **Protect by privilege, not by refusal.** The core is protected because the agent
  lacks the privilege to change it, not because the agent is asked or told not to. The
  user can still change behaviour, through overrides, so nothing they want is refused.

## Open questions

1. Which parts of the current deployment become the build, and which become the overlay?
2. How the overlay is stored and versioned so single changes can be reverted.
3. How the build, the overlay and the shared database are packaged: one repository or
   several.

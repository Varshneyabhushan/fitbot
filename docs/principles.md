# Principles

How to design fitbot's core, written down after getting it wrong several times. Read
this before adding anything to `dist/`. Each rule comes with the mistake that taught it.

## What belongs in the core

**1. The core holds facts, not judgements.**
A fact is true for every person and stays true as they change: what a record is, what
makes it valid, what follows from it by definition (time asleep from sleep stages,
minutes from milliseconds). A judgement depends on the person: what is hard, short, low,
unusual or worrying for them. Judgements belong to the agent, guided by skills.
*Test:* could two good coaches disagree, or would the answer change as the person gets
fitter or older? Then it is a judgement, and it is not core.
*Mistake:* the core grew readiness bands, a short-night rule, a hard-session rule, an
illness watch, sleep debt and calibration. Each encoded a judgement that would go stale
(a "hard" threshold gets easier as the person gets fitter) and each needed settings to
undo it.

**2. If a rule needs a setting to correct it, the rule is not core.**
Settings were added to undo the core's judgements, then calibration to tune the
settings, then knobs to bound the calibration. That chain is a sign the rule belongs to
the agent, which can ask the person and adapt.

**3. Nothing in the core is anyone's preference.**
A number in core code is either a definition (a unit conversion, a statistical constant,
the definition of a named method) or a sanity limit that catches unit mistakes (a heart
rate of 400). Say which, and where it comes from.
*Mistakes:* thresholds copied from the first agent's own scripts, set from one person's
history; then defaults chosen from my own preferences and dressed up as config.

**4. A computation joins the core only once it has earned it.**
Start with facts. If the agent keeps needing the same computation, or keeps getting it
wrong, promote it into the core then, from evidence, with tests. Do not build ahead.

## The data model

**5. Adopt the model; every source fits into it.**
The measures, their names, units, valid ranges and vocabularies are adopted from Health
Connect, and definitions from IEEE 1752.1 (see domain.md), not designed by us. Fields
describe what was measured, not a vendor's product. A vendor's own scores, estimates and
definitions stay in its original records, kept verbatim, so nothing is lost and nothing
vendor-specific becomes the model.
*Mistakes:* tables named after WHOOP; a readiness score and strain as core fields; zones
defined as WHOOP's percentages of maximum heart rate and imposed on every source; then
record types of my own design, shaped like WHOOP's payload.

**6. Take whatever a source gives.**
Every measured field is optional unless a record makes no sense without it. A missing
value narrows what can be said; it never blocks the rest. Missing is not false.
*Mistake:* `is_nap = 0` silently dropped every sleep from a source that sends no nap
flag, because NULL is not 0.

**7. Relational, not a document store.**
A concept is a typed table, added by a migration. `extra` is a sidecar for a source's
details on a record, never a place for whole concepts. Data the agent invents for itself
goes in its own database in the overlay, where it owns the schema.
*Mistake:* an `entries` table with runtime-defined kinds and a field registry: NoSQL
rebuilt inside SQLite.

**8. A list is coded only when the core depends on it.**
A vocabulary goes in the code only when a fact the core defines depends on it, and then
it is adopted, not invented (sleep stage types decide total sleep time). Otherwise the
record keeps the source's own words (an activity's name, a device's type) and the agent,
which understands them, does any grouping.
*Mistakes:* normalising vendor spellings into a vocabulary of my own; then copying Health
Connect's 61 exercise types into the code, which turned lacrosse into "other workout"
and would go stale as the list grows.

## Settings

**9. Settings are operational, not opinions.**
The only settings left are the data service's limits. If a value is about a person, it
is the agent's to learn and keep in the overlay, not a setting the build ships.

**10. Typed fields, every one used.**
A settings section is a dataclass with typed fields, not string keys checked against a
registry. A test fails if any setting is unused.
*Mistake:* a generic registry with string keys and meaningless bounds (`0, 0` on a list
of names).

## Structure

**11. The domain is in the middle and does no I/O.**
`domain/` imports nothing outside itself; `persistence/`, `use_cases/`,
`integrations/`, `adapters/` and `apps/` sit around it. A test enforces the layering.
*Mistake:* naming storage bookkeeping "domain", which made the code say "this bot stores
data".

**12. Borrow architecture selectively.**
From use-case architecture take named use cases, thin adapters and one composition root
per process. Do not take repository interfaces or in-memory fakes: the database is
SQLite by design, and tests run against a real SQLite file.

**13. Writes through the gateway; reads go direct.**
Every write goes through the data service, which knows the caller from the OS, not the
request. Reads are read-only SQL, so the agent can analyse freely and cannot break a
rule.

**14. Encapsulation: the agent uses interfaces, not the source.**
The agent learns what data exists and how facts are defined from `describe`, the tables
and the skills, never by reading fitbot's code, which may change between releases.

## Process

**15. Do not write code before the design is agreed.** When the owner questions the
direction, stop and settle it first. Code written ahead of agreement was thrown away
three times.

**16. Keep it simple.** Before adding a layer, a setting or a mechanism, say what it
buys. Prefer removing to adding.

**17. Check against real data.** Run new code on a copy of a real history before
calling it done; verify surprising numbers against the source before calling them bugs
(a 99% sleep efficiency was correct, and matched WHOOP's own). Keep the copy on the
server it came from and delete it afterwards.

**18. Review for hard-coding.** Have an independent reviewer read each piece with one
question: does this hard-code an assumption or restrict a user or a source? Give the
reviewer the code, not your conclusions.

**19. Each commit stands alone.** One feature per commit, domain first. Test every
commit by itself before proposing it.

**20. No personal data in the repository.** No names, hosts, paths or numbers taken
from one person's setup. The first agent's name is not the product's name.

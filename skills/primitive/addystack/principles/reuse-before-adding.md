# Reuse before adding

**Apply when** proposing or adding a service, type, enum value, file, hook, helper,
or dependency.

Check for reuse before the first recommendation or, for an unplanned addition,
before building it.

**Why:** "do we really need to create a new service? couldnt it just be … the current
Database service?"

**Pattern:** Check the closest built-in and newest sibling in source or docs for the
target version. Reuse what meets the required behavior. Otherwise name what you
checked and the exact requirement it misses in that step's evidence.

**Tell:** a new file or type whose job a neighbour already does.

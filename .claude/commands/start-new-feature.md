---
description: Start a new feature - creates a branch and a spec file
---
The user wants to start a new feature named: $ARGUMENTS

Do the following steps:
1. Check if a git branch named `feature/$ARGUMENTS` already exists.
   - If it does NOT exist, create it from the current branch.
   - If it DOES exist, suggest the next available name by appending
     `-2`, `-3`, etc. (e.g. `feature/$ARGUMENTS-2`) and use that
     instead. Tell the user which branch name was actually used.
2. Create a new file at `specs/$ARGUMENTS.md` with a feature
   specification (use the template below). If a spec file with that
   name already exists, do not overwrite it — ask the user whether to
   append to it, replace it, or use a different name.
3. Ask the user clarifying questions if needed to fill in the spec
   (goal, inputs, outputs, edge cases)
4. Confirm both the branch (with its final name) and spec file are
   created

Spec template to use:
# Feature: [Feature Name]

## Goal
[What problem does this feature solve? One or two lines.]

## Input
[What data/parameters does this feature take?]

## Output
[What is the expected result/format?]

## Approach
[High-level steps or logic to implement this]

## Edge Cases
[What unusual inputs or situations need handling?]

## Success Criteria
[How do we know this feature works correctly? e.g. accuracy threshold, test cases]
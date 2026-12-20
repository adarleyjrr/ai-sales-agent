# Application workflow

Read the constitution before planning. Use the linked feature skills in .agents/skills. Read the corresponding SKILL.md directly if discovery is stale.

- Use `$feature-start` for a new feature, pause or resume. It coordinates `$speckit-specify` once. Keep routine fixes outside this lifecycle.
- Use the existing numbered spec directory. Clarify uncertainties, then plan, generate tasks and analyze consistency before implementation. Respect review boundaries.
- For completion, check the acceptance evidence, run `$speckit-converge` and resolve gaps before `$feature-closeout`. Review-only requests stop at review.
- This repository opts into status updates and concise returns only on the matching feature in the user's designated vault. Use the originating vault or local Git setting `feature.vault`. Use in-progress, paused and verified for vault status. Track deployment separately.
- Leave edits unstaged unless asked to commit. Never publish client data.

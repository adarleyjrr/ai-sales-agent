# Feature record

For a vault-backed feature, keep these files together in the numbered Spec Kit directory.

- `handoff.md` is the entire original note, byte for byte, including frontmatter. Add no header or return.
- `source.json` records the feature ID, vault-relative path, full Git revision and SHA-256 digest. Keep both intake files immutable.
- `spec.md` links to the intake files and defines acceptance scenarios. Spec Kit produces the plan and tasks separately.
- `verification.md` records the tested scope, criterion-by-criterion results, limitations and deployment state. Return only a short dated summary and evidence pointer to the vault.

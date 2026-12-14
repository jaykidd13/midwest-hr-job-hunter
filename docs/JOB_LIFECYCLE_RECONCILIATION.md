# Successful employer-board scan reconciliation

The existing jobs schema already contains board identity, canonical URL,
missing-scan count, active state, and last-seen timestamp fields.

The new helper is deliberately conservative:
- Invoke only after a complete successful scan. Never call it for a failed,
  timed-out, or partial scan.
- Scope all changes to the exact platform and board token.
- Require two successful scans without a listing before marking it inactive.
- Reset the missing counter and refresh last-seen when a listing returns.
- Preserve records already in the application pipeline.
- Leave transaction ownership with the caller.

This PR adds the tested reconciliation primitive only. Scan orchestration is
not wired to it yet, so existing runtime behavior remains unchanged until a
separate integration change calls it at the successful scan completion point.

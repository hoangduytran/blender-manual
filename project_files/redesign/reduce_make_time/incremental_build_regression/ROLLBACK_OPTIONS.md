# Rollback options

Reverting the include-routing commit restores the two known untranslated cases. Cache schema is unchanged; the versioned source stamp triggers revalidation when switching revisions. A release rollback rehearsal is still outstanding.

The Phase 5 race fix changes no persistent schema. It can be reverted independently of the tests and reports, but doing so restores stale-success behavior during cache validation. Nothing from Phase 5 has been deployed.

Do not revert the navigation hook: it is not the source of mass rereads and
is necessary for structural correctness and recovery. Do not revert shared
assets merely because its inventory appears in the same log.

Restoring the compiler from the historical warm matrix would restore the same
implementation and retain this defect. Instead, review the narrow candidate
and retest before deployment. If later deployed, roll back matching code,
configuration and build generation together. Preserve live PO edits separately;
never roll those back as part of a code revert. Do not delete recovery markers
or caches to manufacture a passing warm run.

Phase 2 still does not justify a subsystem rollback. Reusing the existing
routing map removes redundant resolution without touching navigation policy.
Prefer integrating the previously tested fragment routing correction to
loosening the missing-source integrity check or ignoring legitimate layouts.

For E, keep a coherent pre-migration generation: code, PO state, shards,
compiler cache, doctrees, HTML and shared output. Restoring code alone against
the migrated layout is not the rollback plan. The rehearsal used a disposable
scratch copy and did not exercise production cutover.

Keep E at 648cd0ee0 for comparison, not as an approved rollback target.
Its cache shortcuts have both reproduced correctness defects. Restore
matching code and output generation together; never roll back user PO edits.

# Engine separation — draft candidate

The existing engine is preserved at `engine/boghrat`, based on Git commit `c301b4aadc990ff665b9fc5f9247f22ff7dbba91`. This is not a copy of the newer production engine.

This draft removes the executable importer tree, importer-only installation/maintenance scripts, browser service definitions and importer test workflow from the core package. Fresh setup no longer installs the browser worker. Existing schema, clinical document paths, imported-data presentation and administrative archive compatibility are intentionally retained. The normal import action is disabled. The legacy action implementation is retained temporarily for dependency review, not exposed by the normal dispatcher. Existing-installation upgrade deliberately refuses execution pending migration validation.

Required before merge: isolated fresh installation; full clinical integration and authorization tests; audit all remaining import handlers and stale documentation; verify historical document and financial access, backup/restore and the independent engine integration contract. No production rollout or data migration has been performed. No credentials, real records or session state are included.

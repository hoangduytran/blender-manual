# C4p-4c pending-startup re-run (202ff3c7a + patch3.patch)
Fresh disposable copy fx2/rm3 + fresh store fx2/private; v5 pin from fee3681b8 (vi 0ef39371, complete), offline OFFZ edit, sync to fixed tree.
- Startup: served and idle, 34.01 s; liveall ran until the clean stop (rc 0).
- Key line (r2 log :362): MIHR Git environment of vi not used (Sphinx discarded it: BuildEnvironmentError: build environment version not current); rendering a fresh native build
- 'MIHR retrying': 0; 'proof unavailable': 0; ReconciliationError / managed live / traceback / failed batch: 0.
- OFFZ served once on /vi/addons/rigify/rig_features.html; after startup vi pending {}, rendered 4, receipt pin None, guard .mihr-environment-git absent.
- Later saves: edit native (first save after start, 'generation declined', 2.87 s); restore MIHR (0.44 s, v6 receipt pin d1317367; guard present again, as for any MIHR pin). Clean stop rc 0.
- HTML vs fresh managed build of second copy (same catalogues, same tree): en/vi/fr 59/59 identical each, 0 differing; reading_hints.json identical; 0 marker hits.
- Store: pin refs 4 -> 8 (vi 3 -> 6), reachable commits 9 -> 18; 0 pin refs lost, 0 commits lost.
- Catalogues vi/fr byte-equal to originals at the end; no LiveHTML process left.

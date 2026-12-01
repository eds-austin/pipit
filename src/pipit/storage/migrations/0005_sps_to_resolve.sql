-- Schema 5: the sp. a taxonomy upgrade left for the user to resolve (Scythebill's
-- ReportSet.spsToResolve, which it keeps only while the window is open). Kept here until
-- the user is done, and journaled, so undoing a resolution brings it back.
CREATE TABLE sps_to_resolve(
    taxon_ids TEXT PRIMARY KEY  -- the sp.'s base-taxonomy IDs, sorted, joined by commas
) STRICT;

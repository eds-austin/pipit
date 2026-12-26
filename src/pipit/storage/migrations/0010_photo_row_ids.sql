-- Schema 10: a photo link's row id is never used again (AUTOINCREMENT). Another app (Wingbeat)
-- changes links outside the undo history (pipit.photo_links), and undo steps name rows by
-- number: a step that puts back a deleted link needs its number still free, and one that takes
-- back an added link must not find another link there. docs/LISTS.md says more.
CREATE TABLE photos_new(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sighting_id INTEGER REFERENCES sightings(id) ON DELETE CASCADE,
    trip_id INTEGER REFERENCES trips(id) ON DELETE CASCADE,
    visit_id INTEGER REFERENCES visits(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    uri TEXT NOT NULL,
    name TEXT,
    favorite INTEGER NOT NULL DEFAULT 0 CHECK (favorite IN (0, 1)),
    CHECK ((sighting_id IS NOT NULL) + (trip_id IS NOT NULL) + (visit_id IS NOT NULL) = 1)
) STRICT;
INSERT INTO photos_new(id, sighting_id, trip_id, visit_id, ord, uri, name, favorite)
    SELECT id, sighting_id, trip_id, visit_id, ord, uri, name, favorite FROM photos;
DROP TABLE photos;
ALTER TABLE photos_new RENAME TO photos;
CREATE INDEX photos_sighting ON photos(sighting_id) WHERE sighting_id IS NOT NULL;
CREATE INDEX photos_trip ON photos(trip_id) WHERE trip_id IS NOT NULL;
CREATE INDEX photos_visit ON photos(visit_id) WHERE visit_id IS NOT NULL;

-- Count on from the highest number in the table or in an undo or redo step recorded before
-- this. An INSERT step has the number first in its values (the first ") VALUES (" ends the
-- column list); a DELETE or UPDATE step ends with it.
DELETE FROM sqlite_sequence WHERE name IN ('photos', 'photos_new');
INSERT INTO sqlite_sequence(name, seq) SELECT 'photos', max(
    (SELECT coalesce(max(id), 0) FROM photos),
    (SELECT coalesce(max(CAST(
        substr(statement, instr(statement, ') VALUES (') + length(') VALUES (')) AS INTEGER)), 0)
     FROM undo_log WHERE statement LIKE 'INSERT INTO "photos"(rowid, %'),
    (SELECT coalesce(max(CAST(
        substr(statement, length(rtrim(statement, '0123456789')) + 1) AS INTEGER)), 0)
     FROM undo_log WHERE statement LIKE 'DELETE FROM "photos" WHERE rowid = %'
                      OR statement LIKE 'UPDATE "photos" SET %'));

-- Schema 7: a random, permanent id for every sighting, so another app (Wingbeat) can keep
-- track of one. The row id can't do that: SQLite gives a deleted sighting's to a new one,
-- and restoring a backup would do the same even with AUTOINCREMENT. Row ids stay as they
-- are for Pipit's own use. docs/LISTS.md says what keeps the id and what makes a new one.
ALTER TABLE sightings ADD COLUMN uuid TEXT;  -- never NULL: see the triggers

UPDATE sightings SET uuid = lower(
    hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)), 2)
    || '-' || substr('89ab', 1 + (random() & 3), 1) || substr(hex(randomblob(2)), 2)
    || '-' || hex(randomblob(6)));

CREATE UNIQUE INDEX sightings_uuid ON sightings(uuid);

-- ALTER TABLE can't add a NOT NULL column without a default, and rebuilding the table would
-- cascade to its child rows, so triggers refuse a missing id. They also keep it permanent.
CREATE TRIGGER sightings_uuid_insert BEFORE INSERT ON sightings WHEN NEW.uuid IS NULL BEGIN
    SELECT RAISE(ABORT, 'a sighting needs a uuid');
END;
CREATE TRIGGER sightings_uuid_update BEFORE UPDATE OF uuid ON sightings
WHEN NEW.uuid IS NOT OLD.uuid BEGIN
    SELECT RAISE(ABORT, 'a sighting''s uuid never changes');
END;

-- Undo and redo steps recorded before this that put back a deleted sighting name only the
-- old columns: INSERT INTO "sightings"(rowid, "id", ...) VALUES (5, 5, ...). Give each its
-- id, first in both lists. (The first ") VALUES (" ends the column list: values follow it.)
UPDATE undo_log SET statement =
    'INSERT INTO "sightings"("uuid", '
    || substr(statement, length('INSERT INTO "sightings"(') + 1,
              instr(statement, ') VALUES (') + length(') VALUES (')
              - length('INSERT INTO "sightings"(') - 1)
    || '''' || lower(
        hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)), 2)
        || '-' || substr('89ab', 1 + (random() & 3), 1) || substr(hex(randomblob(2)), 2)
        || '-' || hex(randomblob(6)))
    || ''', ' || substr(statement, instr(statement, ') VALUES (') + length(') VALUES ('))
WHERE statement LIKE 'INSERT INTO "sightings"(rowid, %';

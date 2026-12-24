-- Schema 9: a random, permanent id for the list itself, so another app (Wingbeat) can tell
-- one list from another. docs/LISTS.md says what keeps the id and what makes a new one.
--
-- Undo and redo steps name meta's rows by rowid, and a recorded step may put back a row that
-- isn't there now. So the id goes in row 0, which SQLite never picks for a row of its own
-- here (it counts up from 1). OR IGNORE: restoring an older backup over a list has already
-- put that list's id here (backup.restore).
INSERT OR IGNORE INTO meta(rowid, key, value) VALUES (0, 'list_id', lower(
    hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)), 2)
    || '-' || substr('89ab', 1 + (random() & 3), 1) || substr(hex(randomblob(2)), 2)
    || '-' || hex(randomblob(6))));

CREATE TRIGGER list_id_insert BEFORE INSERT ON meta
WHEN NEW.key = 'list_id' AND EXISTS (SELECT 1 FROM meta WHERE key = 'list_id') BEGIN
    SELECT RAISE(ABORT, 'a list''s id never changes');
END;
CREATE TRIGGER list_id_update BEFORE UPDATE ON meta
WHEN 'list_id' IN (OLD.key, NEW.key) AND (NEW.key <> OLD.key OR NEW.value <> OLD.value) BEGIN
    SELECT RAISE(ABORT, 'a list''s id never changes');
END;
CREATE TRIGGER list_id_delete BEFORE DELETE ON meta WHEN OLD.key = 'list_id' BEGIN
    SELECT RAISE(ABORT, 'a list''s id never changes');
END;

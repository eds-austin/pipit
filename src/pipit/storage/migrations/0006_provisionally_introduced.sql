-- Schema 6: Scythebill renamed its Provisional status to Provisionally introduced (PI)
-- before releasing it (Scythebill 340fadb25). A sighting's "provisional" becomes
-- "provisionallyIntroduced" and a checklist's "provisional" becomes
-- "provisionally-introduced", here and in saved reports and the entry draft.
-- If any undo or redo step would bring the old text back, the whole history is cleared
-- (its steps depend on one another).
DELETE FROM undo_actions
WHERE EXISTS (SELECT 1 FROM undo_log WHERE statement LIKE '%''provisional''%');
DELETE FROM undo_log WHERE action_id NOT IN (SELECT id FROM undo_actions);

UPDATE sightings SET status = 'provisionallyIntroduced' WHERE status = 'provisional';
UPDATE checklist_entries SET status = 'provisionally-introduced'
WHERE status = 'provisional';

UPDATE report_prefs SET json = replace(replace(replace(json,
    '"statusId":"provisional"', '"statusId":"provisionallyIntroduced"'),
    '\"statusId\":\"provisional\"', '\"statusId\":\"provisionallyIntroduced\"'),
    '"statusId": "provisional"', '"statusId": "provisionallyIntroduced"')
WHERE json LIKE '%provisional%';
UPDATE entry_drafts SET session = replace(session,
    '"status": "provisional"', '"status": "provisionallyIntroduced"')
WHERE session LIKE '%provisional%';

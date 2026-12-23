-- Schema 8: the regions of a list's own taxonomies, the eBird codes of the places a regional
-- one covers (Scythebill 21.7). A JSON array, sorted; '[]' is none. NULL is a taxonomy stored
-- before this, its regions never recorded: it's read with the regions Scythebill ships for its
-- ID, if any (pipit_taxonomy.taxa.shipped_regions), as Scythebill reads an old file.
ALTER TABLE ext_taxonomies ADD COLUMN regions TEXT;

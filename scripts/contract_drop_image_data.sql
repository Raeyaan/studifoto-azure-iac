-- Parallel Change Phase 3 (Contract): Drop legacy BYTEA column and reclaim disk space.
-- Must only be executed AFTER all app instances run the Contract release (no reads/writes to image_data).

DO $$
DECLARE
    unmigrated_count INTEGER;
BEGIN
    SELECT count(*) INTO unmigrated_count FROM photos WHERE image_key IS NULL;
    IF unmigrated_count > 0 THEN
        RAISE EXCEPTION 'Refusing to drop image_data: % photos still have image_key IS NULL', unmigrated_count;
    END IF;
END $$;

ALTER TABLE photos ALTER COLUMN image_key SET NOT NULL;
ALTER TABLE photos DROP COLUMN IF EXISTS image_data;

-- Reclaim PostgreSQL TOAST + heap space back to the OS filesystem
VACUUM FULL ANALYZE photos;

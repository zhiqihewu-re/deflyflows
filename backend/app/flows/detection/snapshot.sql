-- Revision 1, explicit installation in a blank development database only.
CREATE SCHEMA flows_snapshot;
REVOKE ALL ON SCHEMA flows_snapshot FROM PUBLIC;
SET LOCAL search_path TO flows_snapshot, pg_catalog;
CREATE TABLE domain (singleton boolean PRIMARY KEY CHECK(singleton), scope text NOT NULL CHECK(scope IN ('synthetic','restricted-dev')));
CREATE TABLE package (
    id text PRIMARY KEY CHECK(id = encode(sha256(manifest),'hex')),
    manifest bytea NOT NULL,
    previous text REFERENCES package
);
CREATE TABLE asset (
    snapshot text REFERENCES package, path text, payload bytea NOT NULL,
    PRIMARY KEY(snapshot,path)
);
CREATE TABLE head (
    singleton boolean PRIMARY KEY CHECK(singleton), generation bigint NOT NULL,
    snapshot text REFERENCES package
);
INSERT INTO head VALUES(true,0,NULL);
CREATE TABLE decision (
    snapshot text PRIMARY KEY REFERENCES package, reviewer text NOT NULL,
    approval text NOT NULL CHECK(length(trim(approval))>0), reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE history (
    generation bigint PRIMARY KEY, old_id text REFERENCES package, new_id text REFERENCES package,
    action text NOT NULL CHECK(action IN ('publish','rollback','stop')),
    actor text NOT NULL, reason text NOT NULL CHECK(length(trim(reason))>0),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE retired (snapshot text PRIMARY KEY REFERENCES package, generation bigint NOT NULL REFERENCES history);

CREATE FUNCTION validate_package(target text) RETURNS void LANGUAGE plpgsql
SET search_path = pg_catalog,flows_snapshot,pg_temp AS $$
DECLARE data jsonb;
BEGIN
    SELECT convert_from(manifest,'UTF8')::jsonb INTO STRICT data FROM package WHERE id=target;
    IF data->>'schema_version' IS DISTINCT FROM '1'
        OR data->>'scope' IS DISTINCT FROM (SELECT scope FROM domain)
        OR data->>'previous' IS DISTINCT FROM (SELECT previous FROM package WHERE id=target)
        OR jsonb_typeof(data->'files') IS DISTINCT FROM 'object'
        OR data->'files'='{}'::jsonb
        OR (SELECT count(*) FROM jsonb_each(data->'files'))<>(SELECT count(*) FROM asset WHERE snapshot=target)
        OR EXISTS (
            SELECT 1 FROM asset WHERE snapshot=target AND
            (data->'files'->path->>'sha256' IS DISTINCT FROM encode(sha256(payload),'hex')
             OR data->'files'->path->>'bytes' IS DISTINCT FROM octet_length(payload)::text)
        )
    THEN RAISE EXCEPTION 'invalid package'; END IF;
END $$;

CREATE FUNCTION review(target text, reference text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog,flows_snapshot,pg_temp AS $$
BEGIN
    PERFORM validate_package(target);
    IF (SELECT convert_from(manifest,'UTF8')::jsonb->'exceptions' FROM package WHERE id=target) IS DISTINCT FROM '[]'::jsonb
        THEN RAISE EXCEPTION 'unresolved exceptions'; END IF;
    INSERT INTO decision(snapshot,reviewer,approval) VALUES(target,session_user,reference);
END $$;

CREATE FUNCTION change_head(expected bigint,target text,operation text,note text) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog,flows_snapshot,pg_temp AS $$
DECLARE prior text; epoch bigint;
BEGIN
    SELECT generation,snapshot INTO STRICT epoch,prior FROM head FOR UPDATE;
    IF epoch IS DISTINCT FROM expected THEN RAISE EXCEPTION 'stale generation'; END IF;
    IF operation='stop' THEN
        IF target IS NOT NULL OR prior IS NULL THEN RAISE EXCEPTION 'invalid stop'; END IF;
    ELSE
        PERFORM validate_package(target);
        IF NOT EXISTS (SELECT 1 FROM decision WHERE snapshot=target)
            OR EXISTS (SELECT 1 FROM retired WHERE snapshot=target)
            OR prior IS NOT DISTINCT FROM target THEN RAISE EXCEPTION 'ineligible target'; END IF;
        IF operation='publish' THEN
            IF (SELECT previous FROM package WHERE id=target) IS DISTINCT FROM prior
                OR EXISTS (SELECT 1 FROM history WHERE new_id=target) THEN RAISE EXCEPTION 'invalid parent'; END IF;
        ELSIF operation='rollback' THEN
            IF NOT EXISTS (SELECT 1 FROM history WHERE new_id=target) THEN RAISE EXCEPTION 'no publication'; END IF;
        ELSE RAISE EXCEPTION 'invalid operation'; END IF;
    END IF;
    INSERT INTO history(generation,old_id,new_id,action,actor,reason) VALUES(epoch+1,prior,target,operation,session_user,note);
    IF operation='stop' THEN INSERT INTO retired VALUES(prior,epoch+1); END IF;
    UPDATE head SET generation=epoch+1,snapshot=target;
    RETURN epoch+1;
END $$;

CREATE FUNCTION read_asset(target text, name text) RETURNS bytea LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog,flows_snapshot,pg_temp AS $$
    SELECT a.payload FROM asset a JOIN package p ON p.id=a.snapshot JOIN decision d ON d.snapshot=p.id
    WHERE p.id=target AND a.path=name
      AND EXISTS (SELECT 1 FROM history h WHERE h.new_id=p.id)
      AND NOT EXISTS (SELECT 1 FROM retired r WHERE r.snapshot=p.id)
      AND convert_from(p.manifest,'UTF8')::jsonb->'files'->a.path->>'sha256'=encode(sha256(a.payload),'hex')
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA flows_snapshot FROM PUBLIC;

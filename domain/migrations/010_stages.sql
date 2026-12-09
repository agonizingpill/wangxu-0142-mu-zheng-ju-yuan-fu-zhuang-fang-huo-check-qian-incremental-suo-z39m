CREATE TABLE stages_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    hall TEXT NOT NULL CHECK(length(hall) BETWEEN 1 AND 400),
    rig_height INTEGER NOT NULL CHECK (rig_height BETWEEN 1 AND 80),
    audience INTEGER NOT NULL CHECK (audience IN (0,1)),
    proof_class TEXT NOT NULL,
    cabinet TEXT NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES stages_revisions (ref, revision)
);
CREATE INDEX stages_unwithdrawn_reference ON stages_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX stages_by_timestamp ON stages_revisions (recorded_at, ref, revision);
CREATE VIEW stages_current AS
    SELECT r.* FROM stages_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM stages_revisions AS v WHERE v.ref=r.ref
    );

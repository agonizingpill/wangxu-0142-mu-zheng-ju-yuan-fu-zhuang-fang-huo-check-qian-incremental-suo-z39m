CREATE TABLE garments_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tag TEXT NOT NULL CHECK(length(tag) BETWEEN 1 AND 400),
    weave TEXT NOT NULL CHECK(length(weave) BETWEEN 1 AND 400),
    slot TEXT NOT NULL CHECK(length(slot) BETWEEN 1 AND 400),
    solvent_sensitive INTEGER NOT NULL CHECK (solvent_sensitive IN (0,1)),
    entry_key TEXT NOT NULL,
    handling TEXT NOT NULL,
    stages_ref TEXT NOT NULL,
    stages_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES garments_revisions (ref, revision),
    FOREIGN KEY (stages_ref,stages_revision) REFERENCES stages_revisions (ref, revision)
);
CREATE INDEX garments_unwithdrawn_reference ON garments_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX garments_by_timestamp ON garments_revisions (recorded_at, ref, revision);
CREATE VIEW garments_current AS
    SELECT r.* FROM garments_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM garments_revisions AS v WHERE v.ref=r.ref
    );

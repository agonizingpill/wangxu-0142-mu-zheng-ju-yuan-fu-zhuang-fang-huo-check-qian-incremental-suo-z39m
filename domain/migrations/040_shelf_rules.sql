CREATE TABLE shelf_rules_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    classification TEXT NOT NULL CHECK(length(classification) BETWEEN 1 AND 400),
    storage_limit INTEGER NOT NULL CHECK (storage_limit BETWEEN 1 AND 180),
    compartment TEXT NOT NULL CHECK(length(compartment) BETWEEN 1 AND 400),
    subject TEXT NOT NULL,
    accepted INTEGER NOT NULL CHECK (accepted IN (0,1)),
    checks_ref TEXT NOT NULL,
    checks_revision INTEGER NOT NULL,
    stages_ref TEXT NOT NULL,
    stages_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES shelf_rules_revisions (ref, revision),
    FOREIGN KEY (checks_ref,checks_revision) REFERENCES checks_revisions (ref, revision),
    FOREIGN KEY (stages_ref,stages_revision) REFERENCES stages_revisions (ref, revision)
);
CREATE INDEX shelf_rules_unwithdrawn_reference ON shelf_rules_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX shelf_rules_by_timestamp ON shelf_rules_revisions (recorded_at, ref, revision);
CREATE VIEW shelf_rules_current AS
    SELECT r.* FROM shelf_rules_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM shelf_rules_revisions AS v WHERE v.ref=r.ref
    );

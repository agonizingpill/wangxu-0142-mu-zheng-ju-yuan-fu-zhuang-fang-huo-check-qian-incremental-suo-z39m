CREATE TABLE checks_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    inspection TEXT NOT NULL CHECK(length(inspection) BETWEEN 1 AND 400),
    terms TEXT NOT NULL CHECK(length(terms) BETWEEN 1 AND 400),
    issued_on TEXT NOT NULL CHECK(length(issued_on) BETWEEN 1 AND 400),
    valid_until TEXT NOT NULL CHECK(length(valid_until) BETWEEN 1 AND 400),
    pass_mark INTEGER NOT NULL CHECK (pass_mark IN (0,1)),
    grade TEXT NOT NULL,
    validity_days INTEGER NOT NULL CHECK (validity_days BETWEEN 1 AND 1000),
    garments_ref TEXT NOT NULL,
    garments_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES checks_revisions (ref, revision),
    FOREIGN KEY (garments_ref,garments_revision) REFERENCES garments_revisions (ref, revision)
);
CREATE INDEX checks_unwithdrawn_reference ON checks_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX checks_by_timestamp ON checks_revisions (recorded_at, ref, revision);
CREATE VIEW checks_current AS
    SELECT r.* FROM checks_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM checks_revisions AS v WHERE v.ref=r.ref
    );

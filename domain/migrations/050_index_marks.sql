CREATE TABLE index_marks_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    review_date TEXT NOT NULL CHECK(length(review_date) BETWEEN 1 AND 400),
    marker TEXT NOT NULL CHECK(length(marker) BETWEEN 1 AND 400),
    approved INTEGER NOT NULL CHECK (approved IN (0,1)),
    proof_state TEXT NOT NULL,
    release_scope TEXT NOT NULL,
    shelf_rules_ref TEXT NOT NULL,
    shelf_rules_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES index_marks_revisions (ref, revision),
    FOREIGN KEY (shelf_rules_ref,shelf_rules_revision) REFERENCES shelf_rules_revisions (ref, revision)
);
CREATE INDEX index_marks_unwithdrawn_reference ON index_marks_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX index_marks_by_timestamp ON index_marks_revisions (recorded_at, ref, revision);
CREATE VIEW index_marks_current AS
    SELECT r.* FROM index_marks_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM index_marks_revisions AS v WHERE v.ref=r.ref
    );


CREATE TABLE wardrobe_changes (
    generation INTEGER PRIMARY KEY CHECK(generation>0),
    garment TEXT NOT NULL,
    proof TEXT NOT NULL,
    proof_revision INTEGER NOT NULL,
    stage TEXT NOT NULL,
    policy TEXT NOT NULL,
    mark TEXT NOT NULL,
    FOREIGN KEY(proof,proof_revision) REFERENCES checks_revisions(ref,revision)
);
CREATE INDEX wardrobe_garment_update ON wardrobe_changes(garment,generation);
CREATE TABLE wardrobe_postings (
    term TEXT NOT NULL,
    generation INTEGER NOT NULL REFERENCES wardrobe_changes(generation),
    PRIMARY KEY(term,generation)
);
CREATE TABLE wardrobe_head (
    slot INTEGER PRIMARY KEY CHECK(slot=1),
    generation INTEGER NOT NULL REFERENCES wardrobe_changes(generation)
);

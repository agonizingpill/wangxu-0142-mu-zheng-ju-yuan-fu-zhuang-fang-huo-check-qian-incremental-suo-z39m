-- 抽样轮次（开单）：轮号 + 检索范围构成幂等身份，名单快照不可变。
CREATE TABLE sampling_rounds (
    scope_key TEXT NOT NULL CHECK(length(scope_key)=32),
    round_no INTEGER NOT NULL CHECK(round_no BETWEEN 1 AND 1000000),
    series TEXT NOT NULL DEFAULT '' CHECK(length(series) BETWEEN 0 AND 80),
    terms TEXT NOT NULL CHECK(length(terms) BETWEEN 1 AND 400),
    stage TEXT NOT NULL CHECK(length(stage) BETWEEN 1 AND 80),
    check_date TEXT NOT NULL CHECK(length(check_date) BETWEEN 1 AND 10),
    size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 500),
    algorithm TEXT NOT NULL CHECK(length(algorithm) BETWEEN 1 AND 80),
    candidate_count INTEGER NOT NULL CHECK(candidate_count >= 0),
    seat TEXT NOT NULL DEFAULT '' CHECK(length(seat) BETWEEN 0 AND 80),
    created_by TEXT NOT NULL DEFAULT 'operator' CHECK(length(created_by) BETWEEN 1 AND 80),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ticket_digest TEXT NOT NULL CHECK(length(ticket_digest)=64),
    PRIMARY KEY (scope_key, round_no)
);
CREATE INDEX sampling_rounds_stage_date ON sampling_rounds (stage, check_date, round_no);

CREATE TABLE sampling_round_tickets (
    scope_key TEXT NOT NULL CHECK(length(scope_key)=32),
    round_no INTEGER NOT NULL CHECK(round_no BETWEEN 1 AND 1000000),
    position INTEGER NOT NULL CHECK(position >= 1),
    check_ref TEXT NOT NULL CHECK(length(check_ref) BETWEEN 1 AND 80),
    check_revision INTEGER NOT NULL CHECK(check_revision > 0),
    inspection TEXT NOT NULL CHECK(length(inspection) BETWEEN 1 AND 400),
    garment_ref TEXT NOT NULL CHECK(length(garment_ref) BETWEEN 1 AND 80),
    cabinet TEXT NOT NULL DEFAULT '' CHECK(length(cabinet) BETWEEN 0 AND 400),
    term_hits INTEGER NOT NULL DEFAULT 0 CHECK(term_hits >= 0),
    snapshot TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (scope_key, round_no, position),
    FOREIGN KEY (scope_key, round_no) REFERENCES sampling_rounds (scope_key, round_no)
);
CREATE INDEX sampling_round_tickets_check ON sampling_round_tickets (check_ref);
CREATE INDEX sampling_round_tickets_round ON sampling_round_tickets (scope_key, round_no);

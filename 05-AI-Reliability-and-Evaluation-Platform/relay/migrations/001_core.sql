CREATE TABLE owners(
 id TEXT PRIMARY KEY, created TEXT NOT NULL
);
CREATE TABLE suites(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES owners, name TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0), sha256 TEXT NOT NULL, created TEXT NOT NULL,
 UNIQUE(owner,name,revision)
);
CREATE TABLE cases(
 suite TEXT NOT NULL REFERENCES suites, case_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('rag','agent')), label TEXT NOT NULL, cohort TEXT NOT NULL,
 body TEXT NOT NULL CHECK(json_valid(body)), PRIMARY KEY(suite,case_id), UNIQUE(suite,ordinal)
);
CREATE TABLE runs(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES owners,
 suite TEXT NOT NULL REFERENCES suites, target TEXT NOT NULL, config TEXT NOT NULL,
 population TEXT NOT NULL, total INTEGER NOT NULL CHECK(total>0),
 version TEXT NOT NULL, idem TEXT NOT NULL, signature TEXT NOT NULL,
 created TEXT NOT NULL, updated TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('queued','running','completed','partial','cancelling','cancelled')),
 UNIQUE(owner,idem), UNIQUE(id,suite)
);
CREATE TABLE jobs(
 run TEXT NOT NULL, suite TEXT NOT NULL, case_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','running','done','error','cancelled')),
 tries INTEGER NOT NULL DEFAULT 0, ready REAL NOT NULL DEFAULT 0,
 PRIMARY KEY(run,case_id), FOREIGN KEY(run,suite) REFERENCES runs(id,suite),
 FOREIGN KEY(suite,case_id) REFERENCES cases(suite,case_id)
);
CREATE TABLE attempts(
 request TEXT PRIMARY KEY, run TEXT NOT NULL, case_id TEXT NOT NULL, number INTEGER NOT NULL,
 started TEXT NOT NULL, ended TEXT, ms REAL, outcome TEXT NOT NULL,
 FOREIGN KEY(run,case_id) REFERENCES jobs(run,case_id), UNIQUE(run,case_id,number)
);
CREATE TABLE results(
 run TEXT NOT NULL, case_id TEXT NOT NULL, request TEXT NOT NULL UNIQUE REFERENCES attempts,
 scores TEXT NOT NULL CHECK(json_valid(scores)), output TEXT, failure TEXT,
 PRIMARY KEY(run,case_id), FOREIGN KEY(run,case_id) REFERENCES jobs(run,case_id)
);
CREATE TABLE spans(
 request TEXT NOT NULL REFERENCES attempts, seq INTEGER NOT NULL, name TEXT NOT NULL, start TEXT NOT NULL,
 offset_ms REAL NOT NULL, ms REAL NOT NULL, status TEXT NOT NULL, attrs TEXT NOT NULL,
 PRIMARY KEY(request,seq)
);
CREATE TABLE audit(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL REFERENCES owners,
 at TEXT NOT NULL, event TEXT NOT NULL, resource TEXT NOT NULL, detail TEXT NOT NULL
);

"""Persistent ACL, vector, audit, and approval storage."""
from contextlib import contextmanager
import hashlib
import math
from pathlib import Path
import re
import sqlite3

import sqlite_vec

DIMENSIONS = 384
ROLES = ("analyst", "reviewer", "admin")
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_roles (
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    role TEXT NOT NULL, PRIMARY KEY(document_id, role)
);
CREATE INDEX IF NOT EXISTS document_roles_role ON document_roles(role, document_id);
CREATE TABLE IF NOT EXISTS chunks (
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    position INTEGER NOT NULL, text TEXT NOT NULL, embedding BLOB NOT NULL,
    PRIMARY KEY(document_id, position)
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, actor TEXT NOT NULL, event TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY, requester TEXT NOT NULL, title TEXT NOT NULL,
    state TEXT NOT NULL, reviewer TEXT, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tickets (
    action_id TEXT PRIMARY KEY, title TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY, result TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def embed(text):
    vector = [0.0] * DIMENSIONS
    for token in re.findall(r"\w+", text.casefold()):
        hashed = hashlib.blake2b(token.encode(), digest_size=4).digest()
        vector[int.from_bytes(hashed, "little") % DIMENSIONS] += 1
    norm = math.sqrt(sum(value * value for value in vector)) or 1
    return sqlite_vec.serialize_float32([value / norm for value in vector])


class Store:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, *, vectors=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if vectors:
                db.enable_load_extension(True)
                try:
                    sqlite_vec.load(db)
                finally:
                    db.enable_load_extension(False)
            with db:
                yield db
        finally:
            db.close()

    def add_document(self, title, body, roles, *, db=None):
        if db is None:
            with self.connect() as connection:
                return self.add_document(title, body, roles, db=connection)
        doc_id = db.execute("INSERT INTO documents(title,text) VALUES (?,?)",
                            (title, body)).lastrowid
        db.executemany("INSERT INTO document_roles VALUES (?,?)",
                       [(doc_id, role) for role in roles])
        words = body.split()
        chunks = [" ".join(words[start:start + 120]) for start in range(0, len(words), 100)]
        db.executemany("INSERT INTO chunks VALUES (?,?,?,?)", [
            (doc_id, position, chunk, embed(title + " " + chunk))
            for position, chunk in enumerate(chunks)
        ])
        return doc_id

    def search(self, role, query):
        with self.connect(vectors=True) as db:
            return db.execute("""
                WITH authorized AS MATERIALIZED (
                    SELECT d.id, d.title, c.text, c.position, c.embedding
                    FROM document_roles r JOIN documents d ON d.id=r.document_id
                    JOIN chunks c ON c.document_id=d.id WHERE r.role=?
                ), scored AS MATERIALIZED (
                    SELECT id,title,text,position,vec_distance_cosine(embedding,?) AS distance
                    FROM authorized
                )
                SELECT id,title,text FROM scored WHERE distance < 0.85
                ORDER BY distance,id,position LIMIT 4
            """, (role, embed(query))).fetchall()

    def catalog(self, role):
        with self.connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT d.id,d.title FROM documents d JOIN document_roles r ON d.id=r.document_id
                WHERE r.role=? ORDER BY d.id
            """, (role,))]

    def audit(self, actor, event, *, db=None):
        if db is None:
            with self.connect() as connection:
                self.audit(actor, event, db=connection)
            return
        db.execute("INSERT INTO audit(actor,event) VALUES (?,?)", (actor, event))

    def seed(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM documents LIMIT 1").fetchone():
                return
            self.add_document("Remote Work Policy", "Employees may work remotely up to three days per week. Managers approve recurring schedules during onboarding.", ROLES, db=db)
            self.add_document("Incident Response Playbook", "Report a suspected security incident through the internal ticket queue. Include impact, time observed, and the systems affected.", ROLES, db=db)
            self.add_document("Access Review Standard", "Reviewers complete quarterly access reviews. Application owners attest to current access and track removals in the ticket queue.", ("reviewer", "admin"), db=db)

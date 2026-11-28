"""User accounts and registered plates stored beside the Veritas records."""

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import uuid

from database import connect


SESSION_SECONDS = 30 * 24 * 60 * 60
PASSWORD_ITERATIONS = 310_000


def initialize():
    """Create only the user-portal tables in the shared Veritas SQLite file."""
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS user_portal_users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS user_portal_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires_at REAL NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES user_portal_users(id) ON DELETE CASCADE
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS user_portal_sessions_expiry_idx
            ON user_portal_sessions(expires_at)""")
        db.execute("""CREATE TABLE IF NOT EXISTS user_portal_vehicles (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            plate_number TEXT NOT NULL,
            plate_key TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, plate_key),
            FOREIGN KEY(user_id) REFERENCES user_portal_users(id) ON DELETE CASCADE
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS user_portal_vehicles_user_idx
            ON user_portal_vehicles(user_id)""")


def _normalize_plate(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _hash_password(password, salt):
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return digest.hex()


def _user_dict(row):
    return {"id": row["id"], "email": row["email"], "created_at": row["created_at"]}


def _create_session(db, user_id):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    db.execute("DELETE FROM user_portal_sessions WHERE expires_at <= ?", (time.time(),))
    db.execute(
        "INSERT INTO user_portal_sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (token_hash, user_id, time.time() + SESSION_SECONDS),
    )
    return token


def register(email, password):
    email = str(email or "").strip().lower()
    password = str(password or "")
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Enter a valid email address.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    salt = secrets.token_bytes(16)
    user_id = str(uuid.uuid4())
    try:
        with connect() as db:
            db.execute(
                "INSERT INTO user_portal_users(id, email, password_salt, password_hash) VALUES (?, ?, ?, ?)",
                (user_id, email, salt.hex(), _hash_password(password, salt)),
            )
            row = db.execute(
                "SELECT id, email, created_at FROM user_portal_users WHERE id = ?",
                (user_id,),
            ).fetchone()
            token = _create_session(db, user_id)
    except sqlite3.IntegrityError as error:
        raise ValueError("An account with that email already exists.") from error
    return token, _user_dict(row)


def login(email, password):
    email = str(email or "").strip().lower()
    password = str(password or "")
    with connect() as db:
        row = db.execute(
            "SELECT id, email, password_salt, password_hash, created_at "
            "FROM user_portal_users WHERE email = ? COLLATE NOCASE",
            (email,),
        ).fetchone()
        if row is None:
            raise ValueError("Email or password is incorrect.")
        calculated = _hash_password(password, bytes.fromhex(row["password_salt"]))
        if not hmac.compare_digest(calculated, row["password_hash"]):
            raise ValueError("Email or password is incorrect.")
        token = _create_session(db, row["id"])
        user = _user_dict(row)
    return token, user


def authenticate(token):
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    with connect() as db:
        row = db.execute("""SELECT u.id, u.email, u.created_at
            FROM user_portal_sessions s JOIN user_portal_users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?""", (token_hash, now)).fetchone()
        if row is None:
            db.execute("DELETE FROM user_portal_sessions WHERE token_hash = ? OR expires_at <= ?", (token_hash, now))
            return None
        return _user_dict(row)


def logout(token):
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connect() as db:
        db.execute("DELETE FROM user_portal_sessions WHERE token_hash = ?", (token_hash,))


def list_vehicles(user_id):
    with connect() as db:
        rows = db.execute("""SELECT id, plate_number, created_at
            FROM user_portal_vehicles WHERE user_id = ? ORDER BY created_at DESC""",
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def add_vehicle(user_id, plate_number):
    plate_number = str(plate_number or "").strip().upper()
    plate_key = _normalize_plate(plate_number)
    if not 2 <= len(plate_key) <= 20:
        raise ValueError("Enter a plate number between 2 and 20 letters or digits.")
    vehicle_id = str(uuid.uuid4())
    try:
        with connect() as db:
            db.execute("""INSERT INTO user_portal_vehicles
                (id, user_id, plate_number, plate_key) VALUES (?, ?, ?, ?)""",
                (vehicle_id, user_id, plate_number, plate_key),
            )
            row = db.execute("""SELECT id, plate_number, created_at
                FROM user_portal_vehicles WHERE id = ?""", (vehicle_id,)).fetchone()
            return dict(row)
    except sqlite3.IntegrityError as error:
        raise ValueError("That plate is already registered to your account.") from error


def remove_vehicle(user_id, vehicle_id):
    with connect() as db:
        cursor = db.execute(
            "DELETE FROM user_portal_vehicles WHERE id = ? AND user_id = ?",
            (vehicle_id, user_id),
        )
        return cursor.rowcount > 0


def matching_records(user_id):
    with connect() as db:
        vehicles = db.execute(
            "SELECT plate_number, plate_key FROM user_portal_vehicles WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        if not vehicles:
            return []

        plate_map = {}
        for vehicle in vehicles:
            plate_map.setdefault(vehicle["plate_key"], []).append(vehicle["plate_number"])

        rows = db.execute("""SELECT id, plate, last_zone, last_seen,
            violations_json, evidence_blob FROM leanbots
            WHERE approval = 'approved' AND plate IS NOT NULL AND trim(plate) <> ''
            ORDER BY updated_at DESC""").fetchall()

    matches = []
    for row in rows:
        plate_key = _normalize_plate(row["plate"])
        if plate_key not in plate_map:
            continue
        try:
            violations = json.loads(row["violations_json"] or "[]")
        except (TypeError, json.JSONDecodeError):
            violations = []
        matches.append({
            "id": row["id"],
            "plate_number": row["plate"],
            "matched_vehicles": plate_map[plate_key],
            "last_zone": row["last_zone"],
            "last_seen": row["last_seen"],
            "violations": violations if isinstance(violations, list) else [],
            "evidence_url": (
                f"/api/database/leanbots/{row['id']}/plate-image"
                if row["evidence_blob"] is not None else None
            ),
        })
    return matches

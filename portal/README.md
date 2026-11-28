# Veritas User Portal

This is a standalone React app; it is not mounted inside the admin client. It uses the Veritas FastAPI bridge and the same `server/veritas.sqlite3` database.

## Run

Start the Veritas broker and bridge as usual, then from this folder run:

```bash
npm install
npm run dev
```

Open `http://<server-ip>:5174`. The Vite server proxies `/api` requests to the FastAPI bridge on port 8000.

On its first start, the bridge creates `user_portal_users`, `user_portal_sessions`, and `user_portal_vehicles` tables in the existing SQLite database. Portal accounts are separate from the admin dashboard; passwords are salted and hashed, and sessions are stored as hashes.

Register a vehicle by plate number. The portal compares a normalized plate value against approved Leanbot records and shows only matching records for vehicles registered to the signed-in account.

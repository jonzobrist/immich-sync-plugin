"""Additive album reconciliation with account-scoped SQLite recovery state."""

from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


@contextmanager
def _run_lock(db):
    # Serialize runs across pairs too: two pairs can share a library asset.
    filename = db.execute("PRAGMA database_list").fetchone()[2]
    if filename:
        with open(filename, "rb") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
    else:
        yield


def _initialize(db):
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS sync_upload (
                source TEXT NOT NULL, asset TEXT NOT NULL, destination TEXT NOT NULL,
                operation TEXT NOT NULL, remote TEXT,
                PRIMARY KEY (source, asset, destination)
            )""")
        db.execute("""
            CREATE INDEX IF NOT EXISTS sync_reverse
            ON sync_upload (destination, remote, source)""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS sync_seen (
                pair TEXT NOT NULL, endpoint TEXT NOT NULL, asset TEXT NOT NULL,
                PRIMARY KEY (pair, endpoint, asset)
            )""")


def _matches(db, source, asset, destination):
    return db.execute("""
        SELECT remote FROM sync_upload WHERE source=? AND asset=? AND destination=?
        UNION
        SELECT asset FROM sync_upload WHERE destination=? AND remote=? AND source=?
    """, (source, asset, destination, source, asset, destination)).fetchall()


def _remember(db, pair, endpoint, assets):
    db.executemany("INSERT OR IGNORE INTO sync_seen VALUES (?, ?, ?)",
                   ((pair, endpoint, asset) for asset in assets))


def sync(db, left, left_album, right, right_album, direction, apply=False):
    """Inventory a pair and optionally apply additions. Listing failures abort the run.

    The caller owns an idle sqlite3 connection. Providers must return a complete
    membership listing or raise, and their attach operation must be idempotent.
    """
    if direction not in ("export", "import", "both"):
        raise ValueError("direction must be export, import, or both")
    if not left_album or not right_album or left.endpoint_id == right.endpoint_id:
        raise ValueError("select two albums on distinct endpoints")
    if db.in_transaction:
        raise ValueError("sync requires a connection without an open transaction")

    pair = json.dumps(sorted([(left.endpoint_id, left_album),
                              (right.endpoint_id, right_album)]))
    actions = []
    with _run_lock(db):
        _initialize(db)
        left_items = dict(left.list_members(left_album))
        right_items = dict(right.list_members(right_album))
        seen = {}
        for provider, members in ((left, left_items), (right, right_items)):
            endpoint = provider.endpoint_id
            seen[endpoint] = {row[0] for row in db.execute(
                "SELECT asset FROM sync_seen WHERE pair=? AND endpoint=?", (pair, endpoint))}
            if apply:
                with db:
                    _remember(db, pair, endpoint, members)
        directions = [
            ("export", left, left_items, right, right_items, right_album),
            ("import", right, right_items, left, left_items, left_album),
        ]
        reported_removals = set()
        for name, source, items, target, members, album in directions:
            if direction not in (name, "both"):
                continue
            for asset, filename in sorted(items.items()):
                row = dict(direction=name, source_asset=asset, destination_album=album,
                           destination_endpoint=target.endpoint_id)
                matches = _matches(db, source.endpoint_id, asset, target.endpoint_id)
                if len(matches) > 1 or (matches and matches[0][0] is None):
                    reason = "ambiguous_identity" if len(matches) > 1 else "unconfirmed_upload"
                    actions.append(dict(row, action="review", status="review", reason=reason))
                    continue
                remote = matches[0][0] if matches else None
                if remote in members:
                    continue
                if remote in seen[target.endpoint_id]:
                    reported_removals.add((target.endpoint_id, remote))
                    actions.append(dict(row, action="review", status="review",
                                        reason="membership_removed", destination_asset=remote))
                    continue
                if remote is None and Path(filename).suffix.lower() not in (".jpg", ".jpeg", ".mp4"):
                    actions.append(dict(row, action="unsupported", status="unsupported",
                                        reason="unsupported_format"))
                    continue
                action = "attach" if remote is not None else "upload"
                if not apply:
                    actions.append(dict(row, action=action, status="planned"))
                    continue
                if remote is None:
                    with TemporaryDirectory() as scratch:
                        path = Path(scratch) / "asset"
                        try:
                            source.download(asset, path)
                        except Exception:
                            actions.append(dict(row, action="error", status="error",
                                                reason="download_failed"))
                            continue
                        operation = str(uuid4())
                        with db:
                            db.execute("INSERT INTO sync_upload VALUES (?, ?, ?, ?, NULL)",
                                       (source.endpoint_id, asset, target.endpoint_id, operation))
                        try:
                            remote = target.upload(path, filename, operation)
                            if not isinstance(remote, str) or not remote:
                                raise ValueError("empty or invalid asset ID")
                        except Exception:
                            actions.append(dict(row, action="review", status="review",
                                                reason="unconfirmed_upload"))
                            continue
                        with db:
                            db.execute("""UPDATE sync_upload SET remote=?
                                WHERE source=? AND asset=? AND destination=?""",
                                       (remote, source.endpoint_id, asset, target.endpoint_id))
                if remote not in members:
                    if remote in seen[target.endpoint_id]:
                        actions.append(dict(row, action="review", status="review",
                                            reason="membership_removed", destination_asset=remote))
                        continue
                    try:
                        target.attach(album, remote)
                    except Exception:
                        actions.append(dict(row, action="error", status="error",
                                            reason="attachment_unconfirmed", destination_asset=remote))
                        continue
                    members[remote] = filename
                with db:
                    _remember(db, pair, target.endpoint_id, [remote])
                actions.append(dict(row, action=action, status="done", destination_asset=remote))
        for name, source, items, target, _, album in directions:
            for asset in sorted(seen[source.endpoint_id] - items.keys()):
                if (source.endpoint_id, asset) not in reported_removals:
                    actions.append(dict(direction=name, source_asset=asset, destination_album=album,
                                        destination_endpoint=target.endpoint_id, action="review",
                                        status="review", reason="source_membership_removed"))
    return actions

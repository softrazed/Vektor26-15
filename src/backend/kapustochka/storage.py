from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .models import MODELS


def records_for(conn, account_id):
    records = {kind: [] for kind in MODELS}
    for row in conn.execute(
        "SELECT kind, id, data FROM farm_records WHERE account_id = %s ORDER BY id", (account_id,)
    ):
        records[row["kind"]].append({"id": row["id"], **row["data"]})
    return records


def get_record(conn, account_id, kind, record_id):
    row = conn.execute(
        "SELECT data FROM farm_records WHERE account_id = %s AND kind = %s AND id = %s",
        (account_id, kind, record_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Запись не найдена.")
    return row["data"]


def insert_record(conn, account_id, kind, data, record_id=None):
    record_id = record_id or str(uuid4())
    conn.execute(
        "INSERT INTO farm_records (account_id, kind, id, data) VALUES (%s, %s, %s, %s)",
        (account_id, kind, record_id, Jsonb(data)),
    )
    return {"id": record_id, **data}


def replace_record(conn, account_id, kind, record_id, data):
    conn.execute(
        "UPDATE farm_records SET data = %s WHERE account_id = %s AND kind = %s AND id = %s",
        (Jsonb(data), account_id, kind, record_id),
    )
    return {"id": record_id, **data}


def lock_account(conn, account_id):
    conn.execute("SELECT id FROM farm_accounts WHERE id = %s FOR UPDATE", (account_id,))


def excluded_actions(conn, account_id):
    return {
        row["action_id"]
        for row in conn.execute(
            "SELECT action_id FROM action_journal WHERE account_id = %s AND restored_at IS NULL",
            (account_id,),
        )
    }


def has_dismissed_actions(conn, account_id):
    return conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM action_journal
            WHERE account_id = %s AND status = 'dismissed' AND restored_at IS NULL
        ) AS present
        """,
        (account_id,),
    ).fetchone()["present"]


def journal_for(conn, account_id):
    return conn.execute(
        """
        SELECT entry_id, action_id, action, status, feedback, created_at, restored_at,
               before_state, after_state
        FROM action_journal WHERE account_id = %s
        ORDER BY created_at DESC, entry_id DESC LIMIT 100
        """,
        (account_id,),
    ).fetchall()


def chat_for(conn, account_id, limit=50):
    rows = conn.execute(
        """
        SELECT id, role, content, action_id, created_at
        FROM chat_messages WHERE account_id = %s ORDER BY id DESC LIMIT %s
        """,
        (account_id, limit),
    ).fetchall()
    return rows[::-1]

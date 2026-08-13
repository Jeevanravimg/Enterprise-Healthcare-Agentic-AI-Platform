import time
import uuid

from databricks.sdk.service.sql import StatementState

_w = None


def _get_workspace_client():
    global _w
    if _w is None:
        from databricks.sdk import WorkspaceClient
        _w = WorkspaceClient()
    return _w


CATALOG = "aienterprise"
SCHEMA = "default"
CONVERSATION_TABLE = f"{CATALOG}.{SCHEMA}.chat_conversations"
MESSAGE_TABLE = f"{CATALOG}.{SCHEMA}.chat_messages"
WAREHOUSE_ID = "dfbcf4b12381c175"


def _escape(value):
    return value.replace("'", "''")


def execute_query(query):
    response = _get_workspace_client().statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=query,
        wait_timeout="30s",
    )

    while True:
        result = _get_workspace_client().statement_execution.get_statement(response.statement_id)
        state = result.status.state

        if state == StatementState.SUCCEEDED:
            return result.result.data_array or []

        if state in (StatementState.FAILED, StatementState.CANCELED):
            raise Exception(result.status.error.message)

        time.sleep(1)


def execute_non_query(query):
    response = _get_workspace_client().statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=query,
        wait_timeout="30s",
    )

    while True:
        result = _get_workspace_client().statement_execution.get_statement(response.statement_id)
        state = result.status.state

        if state == StatementState.SUCCEEDED:
            return True

        if state in (StatementState.FAILED, StatementState.CANCELED):
            raise Exception(result.status.error.message)

        time.sleep(1)


def create_conversation(username, role, conversation_id=None):
    if conversation_id is None:
        conversation_id = str(uuid.uuid4())

    query = f"""
    INSERT INTO {CONVERSATION_TABLE}
    VALUES(
        '{conversation_id}',
        '{_escape(username)}',
        '{_escape(role)}',
        'New Chat',
        'ACTIVE',
        current_timestamp(),
        current_timestamp()
    )
    """

    execute_non_query(query)
    return conversation_id


def _touch_conversation(conversation_id):
    query = f"""
    UPDATE {CONVERSATION_TABLE}
    SET updated_at = current_timestamp()
    WHERE conversation_id = '{conversation_id}'
    """
    execute_non_query(query)


def save_message(conversation_id, sender, message):
    result = execute_query(f"""
        SELECT COALESCE(MAX(sequence_no), 0) + 1
        FROM {MESSAGE_TABLE}
        WHERE conversation_id = '{conversation_id}'
    """)

    sequence_no = int(result[0][0])
    safe_message = _escape(message)

    query = f"""
    INSERT INTO {MESSAGE_TABLE}
    VALUES(
        '{uuid.uuid4()}',
        '{conversation_id}',
        {sequence_no},
        '{sender}',
        '{safe_message}',
        current_timestamp()
    )
    """

    execute_non_query(query)
    _touch_conversation(conversation_id)


def load_conversations(username):
    query = f"""
    SELECT
        conversation_id,
        title,
        updated_at
    FROM {CONVERSATION_TABLE}
    WHERE username = '{_escape(username)}'
      AND status = 'ACTIVE'
    ORDER BY updated_at DESC
    """

    rows = execute_query(query)
    seen = set()
    conversations = []

    for row in rows:
        if len(row) < 3:
            continue

        conversation_id = row[0]
        if conversation_id in seen:
            continue

        seen.add(conversation_id)
        conversations.append(
            {
                "conversation_id": conversation_id,
                "title": row[1],
                "updated_at": row[2],
            }
        )

    return conversations


def load_messages(conversation_id):
    query = f"""
    SELECT
        sender,
        message
    FROM {MESSAGE_TABLE}
    WHERE conversation_id = '{conversation_id}'
    ORDER BY sequence_no
    """

    rows = execute_query(query)
    messages = []

    for row in rows:
        if len(row) < 2:
            continue

        sender = row[0]
        role = "assistant" if sender == "assistant" else "user"
        messages.append({"role": role, "content": row[1]})

    return messages


def get_conversation_title(conversation_id):
    query = f"""
    SELECT title
    FROM {CONVERSATION_TABLE}
    WHERE conversation_id = '{conversation_id}'
    LIMIT 1
    """

    rows = execute_query(query)
    if not rows:
        return None

    return rows[0][0]


def update_title(conversation_id, title):
    safe_title = _escape(title[:40])

    query = f"""
    UPDATE {CONVERSATION_TABLE}
    SET
        title = '{safe_title}',
        updated_at = current_timestamp()
    WHERE conversation_id = '{conversation_id}'
    """

    execute_non_query(query)

def save_summary(conversation_id, summary):

    summary = summary.replace("'", "''")

    rows = execute_query(f"""
        SELECT COUNT(*)
        FROM aienterprise.default.chat_memory
        WHERE conversation_id='{conversation_id}'
    """)

    exists = int(rows[0][0])

    if exists == 0:

        execute_non_query(f"""
        INSERT INTO aienterprise.default.chat_memory
        VALUES(
            '{conversation_id}',
            '{summary}',
            current_timestamp()
        )
        """)

    else:

        execute_non_query(f"""
        UPDATE aienterprise.default.chat_memory
        SET
            summary='{summary}',
            updated_at=current_timestamp()
        WHERE conversation_id='{conversation_id}'
        """)

def load_summary(conversation_id):

    rows = execute_query(f"""
    SELECT summary
    FROM aienterprise.default.chat_memory
    WHERE conversation_id='{conversation_id}'
    """)

    if not rows:
        return ""

    return rows[0][0]        

def total_messages(conversation_id):

    rows = execute_query(f"""
    SELECT COUNT(*)
    FROM aienterprise.default.chat_messages
    WHERE conversation_id='{conversation_id}'
    """)

    return int(rows[0][0])    


def load_user_memory(username):
    query = f"""
    SELECT summary
    FROM aienterprise.default.user_memory
    WHERE username = '{username}'
    LIMIT 1
    """
    result = execute_query(query)
    return result[0][0] if result else ""


def save_user_memory(username, summary):
    query = f"""
    MERGE INTO aienterprise.default.user_memory t
    USING (
        SELECT
            '{username}' AS username,
            '{summary.replace("'", "''")}' AS summary,
            current_timestamp() AS updated_at
    ) s
    ON t.username = s.username
    WHEN MATCHED THEN
        UPDATE SET
            summary = s.summary,
            updated_at = s.updated_at
    WHEN NOT MATCHED THEN
        INSERT (username, summary, updated_at)
        VALUES (s.username, s.summary, s.updated_at)
    """
    execute_non_query(query)
    print(f"[user_memory] MERGE executed for username='{username}'")
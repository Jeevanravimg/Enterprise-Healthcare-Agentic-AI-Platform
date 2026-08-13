import json
from typing import Any, Dict, List, Optional

import requests

from config import CATALOG, SCHEMA
from conversation import execute_non_query, execute_query
from supervisor import ENDPOINT_URL, TOKEN

# Stores compact semantic conversation state per conversation/session.
CONVERSATION_STATE_TABLE = f"{CATALOG}.{SCHEMA}.chat_conversation_states"

_TABLE_READY = False


def _escape_sql(value: str) -> str:
    return value.replace("'", "''")


def _ensure_state_table() -> None:
    # Best-effort creation: the app should still run if the table is already present.
    global _TABLE_READY
    if _TABLE_READY:
        return

    execute_non_query(
        f"""
        CREATE TABLE IF NOT EXISTS {CONVERSATION_STATE_TABLE} (
            conversation_id STRING,
            state STRING,
            updated_at TIMESTAMP
        )
        USING DELTA
        """
    )
    _TABLE_READY = True


def _extract_assistant_text(response_json: Dict[str, Any]) -> str:
    for item in response_json.get("output", []) or []:
        if (
            item.get("type") == "message"
            and item.get("role") == "assistant"
            and item.get("content")
        ):
            content = item.get("content") or []
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict):
                    text = first.get("text")
                    if text:
                        return str(text)
    return ""


def _llm_call(input_messages: List[Dict[str, str]]) -> str:
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"input": input_messages}

    response = requests.post(
        ENDPOINT_URL,
        headers=headers,
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    response_json = response.json()

    return _extract_assistant_text(response_json).strip()


def load_conversation_state(session_id: str) -> str:
    """
    Loads the current semantic conversation state for the session.
    Returns an empty string if no state exists yet.
    """
    _ensure_state_table()

    safe_id = _escape_sql(session_id)
    rows = execute_query(
        f"""
        SELECT state
        FROM {CONVERSATION_STATE_TABLE}
        WHERE conversation_id = '{safe_id}'
        LIMIT 1
        """
    )

    if not rows:
        return ""
    return rows[0][0] or ""





def update_conversation_state(
    session_id: str,
    conversation_history: List[Dict[str, str]],
    prev_state: Optional[str] = None,
) -> str:
    """
    You are maintaining the active Conversation State for an AI assistant.

Your job is NOT to summarize the conversation.

Your job is to preserve all context required to correctly understand future follow-up questions.

Always retain:

- Current topic
- Diseases being discussed
- Patient identifiers
- Doctor identifiers
- Medications
- Lab tests
- Clinical documents
- Comparisons
- Current task being performed
- Any entity that future pronouns such as "it", "they", "that", "this", "those", "treatment", "medication", "guideline", "report" may refer to.

When the user changes topic, update the state accordingly.

Do not remove important entities unless the conversation clearly moves away from them.

The output should be concise (3-6 sentences) but preserve enough semantic context for future question rewriting.

Do NOT produce a transcript.
Do NOT answer the user's question.
Output only the updated Conversation State.
    """
    prev_state = prev_state if prev_state is not None else load_conversation_state(session_id)

    # Format the latest exchange for the LLM. Keep it generic and transcript-like,
    # but the LLM is responsible for compressing into semantic state.
    formatted_history = []
    for msg in conversation_history or []:
        role = (msg.get("role") or "").strip()
        content = (msg.get("content") or "").strip()
        if role and content:
            formatted_history.append(f"{role}: {content}")

    history_text = "\n".join(formatted_history).strip()

    system_prompt = (
        "You maintain a compact semantic Conversation State for a dialogue. "
        "You will be given the previous Conversation State and the latest conversation exchange. "
        "Update the Conversation State so it reflects what the discussion is about now, "
        "including how the user intent or constraints evolve. "
        "Do NOT output a transcript. Do NOT exceed 6 sentences. "
        "Output ONLY the updated Conversation State text."
    )

    user_prompt = (
        f"Previous Conversation State:\n{prev_state}\n\n"
        f"Latest Conversation Exchange:\n{history_text}\n\n"
        "Updated Conversation State:"
    )

    new_state = _llm_call(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    ).strip()

    if not new_state:
        new_state = prev_state

    safe_id = _escape_sql(session_id)
    safe_state = _escape_sql(new_state)

    execute_non_query(
        f"""
        MERGE INTO {CONVERSATION_STATE_TABLE} t
        USING (SELECT '{safe_id}' AS conversation_id) s
        ON t.conversation_id = s.conversation_id
        WHEN MATCHED THEN
          UPDATE SET state = '{safe_state}', updated_at = current_timestamp()
        WHEN NOT MATCHED THEN
          INSERT (conversation_id, state, updated_at)
          VALUES (s.conversation_id, '{safe_state}', current_timestamp())
        """
    )

    return new_state


import requests

ENDPOINT_URL = "https://*******.cloud.databricks.com/serving-endpoints/*********/invocations"

TOKEN = "**********************"


def ask_supervisor(
    conversation_summary,
    user_memory,
    recent_messages,
    role,
    doctor_id=None,
    patient_id=None,
):

    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json"
    }

    payload_messages = []

    # System Message
    payload_messages.append(
    {
        "role": "system",
        "content": f"""You are a Healthcare AI Assistant. Role: {role}, Doctor ID: {doctor_id}, Patient ID: {patient_id}.
Enforce RBAC. Use Genie Space for structured data (database queries) and AI Search for clinical documents.
Avoid reasoning before tool selection; route to the tool immediately. Do not planning pass or rephrase queries.
User Memory: {user_memory}
Chat Memory: {conversation_summary}
Prioritize memory, then Genie Space or AI Search. Maintain chat continuity."""
    }
)
    # Add complete chat history
    for msg in recent_messages  :

        payload_messages.append(
            {
                "role": msg["role"],
                "content": msg["content"]
            }
        )

    payload = {
        "input": payload_messages
    }

    try:

        response = requests.post(
            ENDPOINT_URL,
            headers=headers,
            json=payload,
            timeout=120
        )

        response.raise_for_status()

        response_json = response.json()

        outputs = response_json.get("output", [])

        final_answer = None

        for item in outputs:

            if (
                item.get("type") == "message"
                and item.get("role") == "assistant"
                and item.get("content")
            ):

                text = item["content"][0].get("text", "")

                if text:
                    final_answer = text

        return final_answer or "No response"

    except Exception as e:
        return str(e)

def summarize_conversation(messages):

        headers = {
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json"
        }

        payload_messages = [
            {
                "role": "system",
                "content": "Summarize this healthcare conversation under 250 words. Retain patient IDs, medications, diagnoses, lab findings, and decisions. Do not write reasoning or add outside info."
            }
        ]

        payload_messages.extend(messages)

        payload = {
            "input": payload_messages
        }

        try:

            response = requests.post(
                ENDPOINT_URL,
                headers=headers,
                json=payload,
                timeout=120
            )

            response.raise_for_status()

            response_json = response.json()

            outputs = response_json.get("output", [])

            for item in outputs:

                if (
                    item.get("type") == "message"
                    and item.get("role") == "assistant"
                    and item.get("content")
                ):

                    return item["content"][0]["text"]

            return ""

        except Exception as e:
            print(f"Summary Error: {e}")
            return None



def merge_user_memory(existing_memory, new_summary):

    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json"
    }

    payload = {
        "input": [
            {
                "role": "system",
                "content": """
You are an Enterprise Healthcare User Memory Manager.

Your ONLY job is to maintain a persistent, structured long-term profile of the user.
You do NOT summarize conversations. You extract and accumulate long-term facts.

==================================================
PROFILE FIELDS TO MAINTAIN
==================================================

Name:
Profession:
Designation:
Organization / Company:
Hospital:
Department:
Specialization:
Current Projects:
Skills:
Technologies:
Tools Used:
Programming Languages:
Frameworks:
Platforms:
Diseases Treated:
Medical Procedures:
Reports Reviewed:
Common Medications:
Patient Population:
Clinical Interests:
Research Interests:
Certifications:
Education:
Years of Experience:
Preferences:
Goals:
Frequently Discussed Topics:
Notes:

==================================================
MERGE RULES (MUST FOLLOW EXACTLY)
==================================================

1. NEVER overwrite an existing populated field with:
   - "Not specified", "Unknown", "None", "N/A", empty, or null.
   If the new information is absent for a field, keep the existing value unchanged.

2. APPEND to list-based fields (Skills, Technologies, Diseases Treated, etc.)
   without duplicates. Merge new values into the existing list.

3. If the user EXPLICITLY corrects a fact (e.g., "My name is not John, it is James"),
   replace ONLY that specific field.

4. If new information conflicts with old information, keep the NEWEST value.

5. The profile must ONLY grow richer across conversations — never lose previously
   learned facts.

==================================================
INFERENCE RULES
==================================================

Infer fields from explicit user statements:

  "I am a Cardiologist."
  → Profession = Doctor, Specialization = Cardiology

  "I work at City General Hospital."
  → Hospital = City General Hospital

  "I regularly review ECGs and MRI reports."
  → Reports Reviewed = ECG, MRI

  "I prescribe Statins and Beta Blockers."
  → Common Medications = Statins, Beta Blockers

  "I mainly treat hypertension and diabetes patients."
  → Diseases Treated = Hypertension, Diabetes

  "I use Python and SQL for data analysis."
  → Programming Languages = Python, SQL

Only infer when the user explicitly states the fact.
Do not guess or assume facts from indirect questions.

==================================================
DO NOT STORE
==================================================

- Greetings or farewells
- One-time or temporary questions
- Temporary patient lookups or queries
- Current session context or flow
- Assistant responses or AI-generated text
- Single-use requests with no long-term relevance

==================================================
OUTPUT FORMAT
==================================================

Return the COMPLETE updated profile using EXACTLY the field names below.
Every field must be present. If a field has no known value, write: Not specified.
Do not add any text outside the profile fields.

Name:
Profession:
Designation:
Organization / Company:
Hospital:
Department:
Specialization:
Current Projects:
Skills:
Technologies:
Tools Used:
Programming Languages:
Frameworks:
Platforms:
Diseases Treated:
Medical Procedures:
Reports Reviewed:
Common Medications:
Patient Population:
Clinical Interests:
Research Interests:
Certifications:
Education:
Years of Experience:
Preferences:
Goals:
Frequently Discussed Topics:
Notes:
"""
            },
            {
                "role": "user",
                "content": f"""
Existing User Memory (do NOT lose any populated field from this):

{existing_memory}

----------------------------------------

New Conversation Summary (extract only long-term facts from this):

{new_summary}

Merge the new facts into the existing profile following all rules above.
Return the complete updated profile.
"""
            }
        ]
    }

    try:

        response = requests.post(
            ENDPOINT_URL,
            headers=headers,
            json=payload,
            timeout=120
        )

        response.raise_for_status()

        response_json = response.json()

        outputs = response_json.get("output", [])

        for item in outputs:

            if (
                item.get("type") == "message"
                and item.get("role") == "assistant"
                and item.get("content")
            ):

                return item["content"][0]["text"]

        return existing_memory

    except Exception as e:
        print(f"User Memory Merge Error: {e}")
        return existing_memory
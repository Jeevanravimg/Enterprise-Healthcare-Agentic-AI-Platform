import streamlit as st
import concurrent.futures
import threading
import time
from streamlit.runtime.scriptrunner import get_script_run_ctx, add_script_run_ctx
from context_resolver import resolve_context
from conversation_state_manager import (
    load_conversation_state,
    update_conversation_state,
)
from rbac import authorize
from conversation import (
    create_conversation,
    save_message,
    load_conversations,
    load_messages,
    update_title,
    load_summary,
    load_user_memory,
    save_user_memory,
    get_conversation_title,
    total_messages,
    save_summary,
)
from supervisor import (
    ask_supervisor,
    summarize_conversation,
    merge_user_memory,
)

# Async thread pool executor for background operations
_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)

def _execute_post_response_tasks(conversation_id, answer, messages_snapshot, prev_state, username, user_memory):
    # 1. Asynchronously persist assistant message to DB
    try:
        save_message(conversation_id, "assistant", answer)
    except Exception as e:
        print(f"[Async DB Save Error]: {e}")

    # 2. Asynchronously update conversation state
    try:
        new_state = update_conversation_state(
            conversation_id,
            messages_snapshot[-6:],
            prev_state=prev_state,
        )
        if new_state:
            st.session_state.conversation_state = new_state
            st.session_state.conversation_state_id = conversation_id
    except Exception as e:
        print(f"[Async State Update Error]: {e}")

    # 3. Asynchronously update summaries & user memory
    try:
        message_count = total_messages(conversation_id)
        if message_count > 0 and message_count % 20 == 0:
            summary = summarize_conversation(messages_snapshot)
            if summary:
                save_summary(conversation_id, summary)
                st.session_state.conversation_summary = summary
                
                updated_user_memory = merge_user_memory(user_memory, summary)
                if updated_user_memory:
                    save_user_memory(username, updated_user_memory)
                    st.session_state.user_memory = updated_user_memory
    except Exception as e:
        print(f"[Async Summary/Memory Update Error]: {e}")

MENU_HOME = "🏠 Home"
MENU_AI = "🤖 AI Assistant"
MENU_PROFILE = "👤 Profile"
MENU_OPTIONS = [MENU_HOME, MENU_AI, MENU_PROFILE]


def _init_chat_state():
    if "conversation_id" not in st.session_state:
        st.session_state.conversation_id = None

    if "selected_chat" not in st.session_state:
        st.session_state.selected_chat = None

    if "messages" not in st.session_state:
        st.session_state.messages = []

    if "active_menu" not in st.session_state:
        st.session_state.active_menu = MENU_HOME

    if "conversation_state" not in st.session_state:
        st.session_state.conversation_state = ""

    if "conversation_state_id" not in st.session_state:
        st.session_state.conversation_state_id = None

    if "conversation_summary" not in st.session_state:
        st.session_state.conversation_summary = ""

    if "summary_id" not in st.session_state:
        st.session_state.summary_id = None

    if "user_memory" not in st.session_state:
        st.session_state.user_memory = ""

    if "memory_user" not in st.session_state:
        st.session_state.memory_user = None

    # Defer query caches to st.session_state
    if "conversations" not in st.session_state:
        st.session_state.conversations = None

    if "messages_cache" not in st.session_state:
        st.session_state.messages_cache = {}

    if "conversation_persisted" not in st.session_state:
        st.session_state.conversation_persisted = True

def _format_conversation_label(conversation):
    title = conversation["title"]
    if title != "New Chat":
        return title

    updated_at = conversation.get("updated_at")
    if updated_at:
        return f"New Chat · {str(updated_at)[:16]}"
    return title


def _switch_conversation(conversation_id):
    st.session_state.conversation_id = conversation_id
    st.session_state.selected_chat = conversation_id
    
    # 0ms cached message loading to bypass SQL statements executions
    if "messages_cache" not in st.session_state:
        st.session_state.messages_cache = {}
    if conversation_id not in st.session_state.messages_cache:
        st.session_state.messages_cache[conversation_id] = load_messages(conversation_id)
    
    st.session_state.messages = st.session_state.messages_cache[conversation_id]
    st.session_state.conversation_state = ""
    st.session_state.conversation_state_id = None

    st.session_state.conversation_summary = ""
    st.session_state.summary_id = None

    st.session_state.user_memory = ""
    st.session_state.memory_user = None
    st.session_state.conversation_persisted = True
    st.session_state.active_menu = MENU_AI


def _start_new_chat(username, role):
    import uuid
    conversation_id = str(uuid.uuid4())
    st.session_state.conversation_id = conversation_id
    st.session_state.selected_chat = conversation_id
    st.session_state.messages = []
    
    if "messages_cache" not in st.session_state:
        st.session_state.messages_cache = {}
    st.session_state.messages_cache[conversation_id] = []
    
    st.session_state.conversation_state = ""
    st.session_state.conversation_state_id = conversation_id

    st.session_state.conversation_summary = ""
    st.session_state.summary_id = conversation_id

    st.session_state.conversation_persisted = False
    st.session_state.active_menu = MENU_AI


def _ensure_conversation(username, role):
    if st.session_state.conversation_id is None:
        import uuid
        conversation_id = str(uuid.uuid4())
        st.session_state.conversation_id = conversation_id
        st.session_state.selected_chat = conversation_id
        st.session_state.conversation_persisted = False


def _maybe_update_title(conversation_id, prompt):
    current_title = get_conversation_title(conversation_id)
    if current_title == "New Chat":
        update_title(conversation_id, prompt[:40])
        st.session_state.conversations = None  # Invalidate sidebar title label cache


def _render_sidebar_header():
    st.sidebar.image(
        "https://img.icons8.com/color/96/hospital-3.png",
        width=70,
    )
    st.sidebar.title("Healthcare AI")


def _render_chat_sidebar(username, role):
    st.sidebar.markdown("## 💬 Chats")

    if st.sidebar.button("➕ New Chat", use_container_width=True, key="new_chat"):
        _start_new_chat(username, role)
        st.rerun()

    st.sidebar.markdown("---")

    # Only load conversations if we are on the AI Assistant menu tab to avoid WorkspaceClient lag on login (Home menu tab)
    if st.session_state.active_menu == MENU_AI:
        conversations = load_conversations(username)
        if not conversations:
            st.sidebar.caption("No previous conversations yet.")
            return

        for conversation in conversations:
            conversation_id = conversation["conversation_id"]
            label = _format_conversation_label(conversation)

            if conversation_id == st.session_state.conversation_id:
                label = f"▸ {label}"

            if st.sidebar.button(
                label,
                key=f"chat_{conversation_id}",
                use_container_width=True,
            ):
                _switch_conversation(conversation_id)
                st.rerun()
    else:
        st.sidebar.caption("Navigate to AI Assistant to load chats.")


def _render_sidebar_user(user):
    st.sidebar.markdown("---")
    st.sidebar.markdown(f"""
    ### 👤 {st.session_state.username}

    **Role:** {user['role']}

    🟢 Online
    """)


def _render_sidebar_navigation():
    st.sidebar.markdown("---")

    menu = st.sidebar.radio(
        "Navigation",
        MENU_OPTIONS,
        key="active_menu",
    )
    return menu


def _render_sidebar_actions():
    st.sidebar.markdown("---")
    st.sidebar.markdown("### ⚙ Actions")

    if st.sidebar.button("🗑 Clear Chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    if st.sidebar.button("🚪 Logout", use_container_width=True):
        st.session_state.clear()
        st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.caption("Healthcare AI Platform\n\nVersion 1.0")


def _render_home(user):
    st.title("🏥 Healthcare AI Platform")

    st.markdown(f"""
    ### 👋 Welcome, **{st.session_state.username}**

    Your secure AI-powered healthcare assistant built on **Databricks**, **Supervisor Agents**, **Genie Space**, and **AI Search**.
    """)

    st.markdown("---")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("👤 User", st.session_state.username)

    with col2:
        st.metric("🛡 Role", user["role"])

    with col3:
        st.metric("🟢 Status", "Online")

    st.markdown("---")
    st.subheader("🚀 Quick Actions")

    col1, col2 = st.columns(2)

    with col1:
        with st.container(border=True):
            st.markdown("## 🤖 AI Assistant")
            st.write("Ask healthcare questions using AI.")
            st.button("Open AI Assistant", disabled=True)

        with st.container(border=True):
            st.markdown("## 💊 Medications")
            st.write("View medication information and prescriptions.")

    with col2:
        with st.container(border=True):
            st.markdown("## 🧪 Lab Reports")
            st.write("Access laboratory reports and test results.")

        with st.container(border=True):
            st.markdown("## 📄 Clinical Documents")
            st.write("Search clinical guidelines and hospital policies.")

            st.markdown("---")
            if user["role"] == "Admin":
                st.markdown("---")
                st.subheader("🛡 Administrator Dashboard")

                col1, col2 = st.columns(2)

                with col1:
                    st.success("""
                ### 👥 User Management

                ✔ Manage Users

                ✔ Full Patient Access

                ✔ Full Medication Access
                """)

                with col2:
                    st.success("""
                ### 🤖 AI Services

                ✔ Supervisor Agent

                ✔ Genie Space

                ✔ AI Search

                ✔ RBAC Enabled
                """)
            elif user["role"] == "Doctor":
                st.markdown("---")
                st.subheader("👨‍⚕️ Doctor Dashboard")

                col1, col2 = st.columns(2)

                with col1:
                    st.info("""
                ### 🩺 Clinical Access

                ✔ Assigned Patients

                ✔ Medications

                ✔ Lab Reports
                """)

                with col2:
                    st.info("""
                ### 🤖 AI Features

                ✔ Clinical Guidelines

                ✔ AI Assistant

                ✔ Secure Access
                """)
            elif user["role"] == "Patient":
                st.markdown("---")
                st.subheader("🧑 Patient Dashboard")

                col1, col2 = st.columns(2)

                with col1:
                    st.warning("""
                ### 📄 My Health

                ✔ My Records

                ✔ My Medications

                ✔ My Lab Reports
                """)

                with col2:
                    st.warning("""
                ### 🤖 AI Support

                ✔ Clinical Documents

                ✔ Drug Information

                ✔ AI Assistant
                """)
            elif user["role"] == "Pharmacist":
                st.markdown("---")
                st.subheader("💊 Pharmacist Dashboard")

                st.info("""
                ✔ Medication Records

                ✔ Drug Information

                ✔ Prescription Support

                ✔ AI Assistant
                """)
            elif user["role"] == "LabTechnician":
                st.markdown("---")
                st.subheader("🧪 Laboratory Dashboard")

                st.info("""
                ✔ Laboratory Reports

                ✔ Blood Tests

                ✔ Test Results

                ✔ AI Assistant
                """)

            st.success("✅ System Status: All services are operational")

            st.caption(
                "Healthcare AI Platform | Powered by Databricks Apps • Supervisor Agents • Genie Space • AI Search"
            )


def _render_welcome_banner(user):
    if st.session_state.messages:
        return

    st.info(
        f"""
        ### 👋 Welcome {st.session_state.username}

        I'm your Healthcare AI Assistant.

        Your current role is **{user['role']}**.

        I will answer questions based on your permissions.

        Ask me anything related to:

        • 👤 Patient Records

        • 💊 Medications

        • 🧪 Laboratory Reports

        • 📄 Clinical Guidelines

        • 🏥 Hospital Policies
        """
    )
    st.subheader("💡 Suggested Questions")


def _handle_chat_input(user):
    import time
    t_start = time.time()

    if not (prompt := st.chat_input("Ask your healthcare question...")):
        return

    print(f"\n[TIMING] --- 1. Prompt received: '{prompt[:45]}...' ---")

    _ensure_conversation(st.session_state.username, user["role"])
    conversation_id = st.session_state.conversation_id

    st.session_state.messages.append({"role": "user", "content": prompt})
    if "messages_cache" not in st.session_state:
        st.session_state.messages_cache = {}
    if conversation_id not in st.session_state.messages_cache:
        st.session_state.messages_cache[conversation_id] = []
    st.session_state.messages_cache[conversation_id].append({"role": "user", "content": prompt})

    with st.chat_message("user"):
        st.markdown(prompt)

    # 2. RBAC Validation Timing
    t_rbac_start = time.time()
    allowed, message = authorize(user, prompt)
    t_rbac_end = time.time()
    print(f"[TIMING] 2. RBAC validation duration: {t_rbac_end - t_rbac_start:.4f}s")

    if not allowed:
        answer = message
        with st.chat_message("assistant"):
            st.markdown(answer)
        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.session_state.messages_cache[conversation_id].append({"role": "assistant", "content": answer})
        
        # Async dispatch for unauthorized message save
        ctx = get_script_run_ctx()
        def save_unauthorized_helper():
            add_script_run_ctx(threading.current_thread(), ctx)
            if not st.session_state.conversation_persisted:
                from conversation import create_conversation
                create_conversation(st.session_state.username, user["role"], conversation_id=conversation_id)
                st.session_state.conversation_persisted = True
                st.session_state.conversations = None
            save_message(conversation_id, "user", prompt)
            save_message(conversation_id, "assistant", answer)
        _executor.submit(save_unauthorized_helper)
        
        t_end = time.time()
        print(f"[TIMING] 8. Total end-to-end request duration (Unauthorized): {t_end - t_start:.4f}s")
        return

    # Defer write operations to background (0ms synchronous block)
    t_write_dispatch_start = time.time()
    ctx = get_script_run_ctx()
    conversation_needs_creation = not st.session_state.conversation_persisted
    st.session_state.conversation_persisted = True
    
    def save_user_prompt_background():
        add_script_run_ctx(threading.current_thread(), ctx)
        if conversation_needs_creation:
            from conversation import create_conversation
            create_conversation(st.session_state.username, user["role"], conversation_id=conversation_id)
            st.session_state.conversations = None
        _maybe_update_title(conversation_id, prompt)
        save_message(conversation_id, "user", prompt)

    _executor.submit(save_user_prompt_background)
    t_write_dispatch_end = time.time()
    print(f"[TIMING] 6. SQL writes asynchronous dispatch duration (User msg): {t_write_dispatch_end - t_write_dispatch_start:.4f}s")

    # 3. Memory Loading / SQL Reads Check Timing
    t_reads_start = time.time()
    with st.chat_message("assistant"):
        with st.spinner("🔍 Searching healthcare records..."):
            if (
                "conversation_state" not in st.session_state
                or st.session_state.get("conversation_state_id") != conversation_id
            ):
                st.session_state.conversation_state = load_conversation_state(conversation_id)
                st.session_state.conversation_state_id = conversation_id

            if (
                "conversation_summary" not in st.session_state
                or st.session_state.get("summary_id") != conversation_id
            ):
                st.session_state.conversation_summary = load_summary(conversation_id)
                st.session_state.summary_id = conversation_id

            if (
                "user_memory" not in st.session_state
                or st.session_state.get("memory_user") != st.session_state.username
            ):
                st.session_state.user_memory = load_user_memory(st.session_state.username)
                st.session_state.memory_user = st.session_state.username

            t_reads_end = time.time()
            print(f"[TIMING] 3. Memory loading / SQL reads check duration: {t_reads_end - t_reads_start:.4f}s")

            conversation_summary = st.session_state.conversation_summary
            user_memory = st.session_state.user_memory
            question = resolve_context(prompt)

            t_pre_supe = time.time()
            print(f"[TIMING] 9. Time before Supervisor call: {t_pre_supe - t_start:.4f}s")

            # 4. Supervisor API Request Timing
            t_supe_start = time.time()
            try:
                recent_messages = st.session_state.messages[-10:]
                if recent_messages:
                    recent_messages = list(recent_messages)
                    recent_messages[-1] = {
                        "role": "user",
                        "content": question,
                    }
                answer = ask_supervisor(
                    conversation_summary,
                    user_memory,
                    recent_messages,
                    user["role"],
                    user.get("doctor_id"),
                    user.get("patient_id"),
                )
            except Exception as e:
                st.error(f"Supervisor Error: {e}")
                raise
            t_supe_end = time.time()
            print(f"[TIMING] 4. Supervisor API request duration: {t_supe_end - t_supe_start:.4f}s")

            # 5. Supervisor response rendering duration
            t_render_start = time.time()
            st.markdown(answer)
            t_render_end = time.time()
            print(f"[TIMING] 5. Supervisor response rendering duration: {t_render_end - t_render_start:.4f}s")

    st.session_state.messages.append({"role": "assistant", "content": answer})
    st.session_state.messages_cache[conversation_id].append({"role": "assistant", "content": answer})

    # 7. Asynchronous memory / updates dispatch timing
    t_post_dispatch_start = time.time()
    def wrapper():
        add_script_run_ctx(threading.current_thread(), ctx)
        _execute_post_response_tasks(
            conversation_id,
            answer,
            list(st.session_state.messages),
            st.session_state.conversation_state,
            st.session_state.username,
            st.session_state.user_memory
        )
    _executor.submit(wrapper)
    t_post_dispatch_end = time.time()
    print(f"[TIMING] 7. Memory updates / post-response tasks dispatch duration: {t_post_dispatch_end - t_post_dispatch_start:.4f}s")

    t_end = time.time()
    print(f"[TIMING] 10. Time after Supervisor response: {t_end - t_supe_end:.4f}s")
    print(f"[TIMING] 8. Total end-to-end request duration: {t_end - t_start:.4f}s\n")
        
def _render_ai_assistant(user):
    st.title("🤖 Healthcare AI Assistant")

    st.caption(
        "Secure AI assistant powered by Databricks Supervisor Agent, Genie Space and AI Search."
    )

    st.markdown("---")
    st.subheader("📊 Session Information")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("💬 Messages", len(st.session_state.messages))

    with col2:
        st.metric("🛡 Role", user["role"])

    with col3:
        st.metric("🔒 Security", "RBAC Enabled")

    st.markdown("---")

    _render_welcome_banner(user)

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    _handle_chat_input(user)

    st.markdown("---")
    st.caption(
        "Healthcare AI Assistant | Powered by Databricks Supervisor Agent • Genie Space • AI Search"
    )


def _render_profile(user):
    st.title("👤 User Profile")

    st.markdown("View your account information and access details.")
    st.markdown("---")

    col1, col2 = st.columns([1, 2])

    with col1:
        st.markdown("## 👤")
        st.success(user["role"])
        st.write("**Account Status**")
        st.success("🟢 Active")

    with col2:
        st.subheader("Account Information")

        st.text_input(
            "Username",
            value=st.session_state.username,
            disabled=True,
        )

        st.text_input(
            "Role",
            value=user["role"],
            disabled=True,
        )

        st.text_input(
            "Doctor ID",
            value=user["doctor_id"] if user["doctor_id"] else "Not Applicable",
            disabled=True,
        )

        st.text_input(
            "Patient ID",
            value=user["patient_id"] if user["patient_id"] else "Not Applicable",
            disabled=True,
        )

    st.markdown("---")
    st.subheader("🔐 Permissions")

    if user["role"] == "Admin":
        st.success("""
    ✅ Full system access

    • Patient Records

    • Medications

    • Lab Reports

    • Clinical Documents

    • AI Assistant
    """)
    elif user["role"] == "Doctor":
        st.info("""
    ✅ Assigned Patients

    • Patient Records

    • Medications

    • Lab Reports

    • Clinical Documents

    • AI Assistant
    """)
    elif user["role"] == "Patient":
        st.warning("""
    ✅ Your Own Records Only

    • My Profile

    • My Medications

    • My Lab Reports

    • Clinical Documents

    • AI Assistant
    """)
    elif user["role"] == "Pharmacist":
        st.info("""
    ✅ Medication Access

    • Medication Records

    • Drug Information

    • AI Assistant
    """)
    elif user["role"] == "LabTechnician":
        st.info("""
    ✅ Laboratory Access

    • Lab Reports

    • Test Results

    • AI Assistant
    """)

    st.markdown("---")
    st.caption("Healthcare AI Platform | Secure Role-Based Access Control Enabled")


def show_dashboard():
    # Inject CSS overrides to prevent graying-out, blurring, or disabling chat container inputs during request runs
    st.markdown("""
        <style>
        /* Keep main container fully opaque and visible when Running */
        div[data-testid="stAppViewBlockContainer"] {
            opacity: 1 !important;
        }
        .stApp [data-testid="stHeader"], 
        .stApp [data-testid="stSidebar"] {
            opacity: 1 !important;
        }
        /* Ensure Chat Input components do not blur or become unresponsive */
        div[data-testid="stChatInput"] textarea,
        div[data-testid="stChatInput"] button,
        div[data-testid="stChatInput"] fieldset {
            opacity: 1 !important;
            pointer-events: auto !important;
            cursor: auto !important;
        }
        </style>
    """, unsafe_allow_html=True)

    user = st.session_state.user
 
    _init_chat_state()

    _render_sidebar_header()
    _render_chat_sidebar(st.session_state.username, user["role"])
    _render_sidebar_user(user)
    menu = _render_sidebar_navigation()
    _render_sidebar_actions()

    if menu == MENU_HOME:
        _render_home(user)
    elif menu == MENU_AI:
        _render_ai_assistant(user)
    elif menu == MENU_PROFILE:
        _render_profile(user)

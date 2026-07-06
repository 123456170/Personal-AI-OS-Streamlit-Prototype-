import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sqlite3
import json
from dataclasses import dataclass, asdict

# -----------------------------
# Page Config
# -----------------------------
st.set_page_config(
    page_title="Personal AI OS - Prototype",
    page_icon="🧠",
    layout="wide"
)

st.title("🧠 Personal AI OS (Streamlit Prototype)")
st.caption("Inbox triage • Calendar conflict detection • Task extraction • Priority scoring • Human approval • Explainable audit log")

# -----------------------------
# Lightweight DB (SQLite demo)
# -----------------------------
@st.cache_resource
def init_db():
    conn = sqlite3.connect("personal_ai_os.db", check_same_thread=False)
    cur = conn.cursor()

    # Inbox items
    cur.execute("""
    CREATE TABLE IF NOT EXISTS inbox_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT,
        sender TEXT,
        subject TEXT,
        body TEXT,
        received_at TEXT,
        urgency INTEGER,
        impact INTEGER,
        deadline_confidence REAL,
        extracted_tasks TEXT,
        status TEXT
    )
    """)

    # Actions awaiting approval / executed
    cur.execute("""
    CREATE TABLE IF NOT EXISTS agent_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        inbox_id INTEGER,
        action_type TEXT,
        action_payload TEXT,
        score REAL,
        approval_status TEXT,
        created_at TEXT
    )
    """)

    # Explainability + audit
    cur.execute("""
    CREATE TABLE IF NOT EXISTS decision_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_type TEXT,
        item_id INTEGER,
        decision TEXT,
        rationale TEXT,
        model_inputs TEXT,
        model_output REAL,
        created_at TEXT
    )
    """)

    conn.commit()
    return conn

conn = init_db()

# -----------------------------
# Data Classes
# -----------------------------
@dataclass
class PriorityInput:
    urgency: int                # 1-5
    impact: int                 # 1-5
    deadline_confidence: float  # 0.0-1.0

def priority_score(inp: PriorityInput) -> float:
    # Priority scoring model: urgency × impact × deadline confidence
    return float(inp.urgency * inp.impact * inp.deadline_confidence)

def extract_tasks(text: str):
    """
    Naive task extraction demo:
    - captures lines with verbs / action hints.
    """
    hints = ["please", "todo", "action", "follow up", "schedule", "send", "review", "complete", "finish", "prepare"]
    lines = [x.strip("-• ").strip() for x in text.split("\n") if x.strip()]
    tasks = []
    for line in lines:
        l = line.lower()
        if any(h in l for h in hints):
            tasks.append(line)
    if not tasks and len(text.split(".")) > 1:
        # fallback: sentence-level extraction
        tasks = [s.strip() for s in text.split(".") if any(h in s.lower() for h in hints)]
    return tasks[:5]

def add_decision_log(item_type, item_id, decision, rationale, model_inputs, model_output):
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO decision_logs (item_type, item_id, decision, rationale, model_inputs, model_output, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        item_type,
        item_id,
        decision,
        rationale,
        json.dumps(model_inputs),
        model_output,
        datetime.utcnow().isoformat()
    ))
    conn.commit()

# -----------------------------
# Sidebar: Architecture Snapshot
# -----------------------------
with st.sidebar:
    st.header("🏗️ Architecture Snapshot")
    st.markdown("""
**Microservices (target state)**
1. **Inbox Service** (Gmail/Outlook connectors)
2. **Calendar Service** (availability + conflict engine)
3. **Task Intelligence Service** (NLP extraction + scoring)
4. **Agent Orchestrator** (approval workflow)
5. **Memory Service**  
   - Relational store: Postgres  
   - Vector store: pgvector / FAISS
6. **Audit Service** (explainability + immutable logs)
7. **API Gateway + Auth**
8. **Worker Queue** (Redis + background workers)
    """)

    st.markdown("**Suggested Stack:** React + Node/Python + Postgres + Redis + Docker + CI/CD + OpenTelemetry")

# -----------------------------
# Tabs
# -----------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📥 Inbox Triage",
    "📅 Calendar Conflicts",
    "✅ Agent Actions (Approval)",
    "🧾 Explainability & Audit",
    "🗺️ Milestones + API + Schema"
])

# -----------------------------
# TAB 1: Inbox Triage
# -----------------------------
with tab1:
    st.subheader("Inbox Triage (Gmail/Outlook Simulation)")
    colA, colB = st.columns(2)

    with colA:
        source = st.selectbox("Source", ["Gmail", "Outlook"])
        sender = st.text_input("Sender", "manager@company.com")
        subject = st.text_input("Subject", "Please review Q3 launch plan by Friday")
        body = st.text_area(
            "Email Body",
            """Hi team,
Please review the launch plan.
Action: prepare revised budget.
Follow up with design and schedule stakeholder call by Thursday.
Thanks."""
        )

    with colB:
        received_at = st.datetime_input("Received At", datetime.now())
        urgency = st.slider("Urgency (1-5)", 1, 5, 4)
        impact = st.slider("Impact (1-5)", 1, 5, 5)
        deadline_conf = st.slider("Deadline Confidence (0-1)", 0.0, 1.0, 0.8, 0.05)

    if st.button("Run Triage + Extract Tasks + Score Priority", type="primary"):
        tasks = extract_tasks(body)
        score = priority_score(PriorityInput(urgency, impact, deadline_conf))

        cur = conn.cursor()
        cur.execute("""
            INSERT INTO inbox_items
            (source, sender, subject, body, received_at, urgency, impact, deadline_confidence, extracted_tasks, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            source, sender, subject, body, received_at.isoformat(),
            urgency, impact, deadline_conf, json.dumps(tasks), "triaged"
        ))
        inbox_id = cur.lastrowid
        conn.commit()

        rationale = (
            f"Score = urgency({urgency}) × impact({impact}) × deadline_confidence({deadline_conf:.2f}) = {score:.2f}. "
            f"Extracted {len(tasks)} task(s)."
        )
        add_decision_log(
            "inbox_item",
            inbox_id,
            "triage_completed",
            rationale,
            {"urgency": urgency, "impact": impact, "deadline_confidence": deadline_conf, "tasks": tasks},
            score
        )

        st.success(f"Triage complete. Priority Score: {score:.2f}")
        st.write("**Extracted Tasks:**", tasks if tasks else "No clear tasks found.")

    st.divider()
    st.subheader("Triaged Inbox Items")
    df_inbox = pd.read_sql_query("SELECT * FROM inbox_items ORDER BY id DESC", conn)
    st.dataframe(df_inbox, use_container_width=True)

# -----------------------------
# TAB 2: Calendar Conflicts
# -----------------------------
with tab2:
    st.subheader("Calendar Conflict Resolution (Simulation)")
    st.write("Add events and detect overlaps. In production, this syncs Google/Microsoft calendars.")

    if "events" not in st.session_state:
        st.session_state.events = [
            {"title": "Daily Standup", "start": datetime.now().replace(hour=9, minute=0), "end": datetime.now().replace(hour=9, minute=30)},
            {"title": "Product Review", "start": datetime.now().replace(hour=9, minute=15), "end": datetime.now().replace(hour=10, minute=0)},
        ]

    c1, c2, c3 = st.columns(3)
    with c1:
        evt_title = st.text_input("Event Title", "1:1 with Manager")
    with c2:
        evt_start = st.datetime_input("Start", datetime.now() + timedelta(hours=2))
    with c3:
        evt_end = st.datetime_input("End", datetime.now() + timedelta(hours=3))

    if st.button("Add Event"):
        if evt_end <= evt_start:
            st.error("End time must be after start time.")
        else:
            st.session_state.events.append({"title": evt_title, "start": evt_start, "end": evt_end})
            st.success("Event added.")

    def detect_conflicts(events):
        conflicts = []
        for i in range(len(events)):
            for j in range(i + 1, len(events)):
                a, b = events[i], events[j]
                if a["start"] < b["end"] and b["start"] < a["end"]:
                    conflicts.append((a["title"], b["title"]))
        return conflicts

    events_df = pd.DataFrame([{
        "title": e["title"],
        "start": e["start"].isoformat(sep=" ", timespec="minutes"),
        "end": e["end"].isoformat(sep=" ", timespec="minutes")
    } for e in st.session_state.events])

    st.dataframe(events_df, use_container_width=True)

    conflicts = detect_conflicts(st.session_state.events)
    if conflicts:
        st.warning("Conflicts detected:")
        for c in conflicts:
            st.write(f"- **{c[0]}** overlaps with **{c[1]}**")
    else:
        st.success("No conflicts found.")

# -----------------------------
# TAB 3: Agent Actions with Human Approval
# -----------------------------
with tab3:
    st.subheader("Agent Actions with Human Approval Workflow")

    df_items = pd.read_sql_query("SELECT * FROM inbox_items ORDER BY id DESC", conn)
    if df_items.empty:
        st.info("No inbox items available. Create one in Inbox Triage first.")
    else:
        selected_id = st.selectbox("Select Inbox Item ID", df_items["id"].tolist())
        selected = df_items[df_items["id"] == selected_id].iloc[0]

        st.write("**Subject:**", selected["subject"])
        st.write("**Extracted Tasks:**", json.loads(selected["extracted_tasks"] or "[]"))

        proposed_action = st.selectbox("Proposed Action", [
            "Create task in task manager",
            "Send draft reply email",
            "Reschedule conflicting meeting",
            "Escalate to manager"
        ])
        payload = st.text_area("Action Payload (JSON/text)", '{"note":"auto-generated action proposal"}')

        score = float(selected["urgency"] * selected["impact"] * selected["deadline_confidence"])
        st.metric("Priority Score", f"{score:.2f}")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("Submit for Approval", type="primary"):
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO agent_actions (inbox_id, action_type, action_payload, score, approval_status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (int(selected_id), proposed_action, payload, score, "pending", datetime.utcnow().isoformat()))
                action_id = cur.lastrowid
                conn.commit()

                add_decision_log(
                    "agent_action",
                    action_id,
                    "action_submitted_for_approval",
                    f"Action '{proposed_action}' created and set to pending approval.",
                    {"inbox_id": int(selected_id), "payload": payload},
                    score
                )
                st.success(f"Action #{action_id} submitted for approval.")

        with col2:
            st.write("Approval Queue")
            df_actions = pd.read_sql_query("SELECT * FROM agent_actions ORDER BY id DESC", conn)
            st.dataframe(df_actions, use_container_width=True)

            if not df_actions.empty:
                action_pick = st.selectbox("Action ID", df_actions["id"].tolist())
                a_col1, a_col2 = st.columns(2)
                with a_col1:
                    if st.button("Approve ✅"):
                        cur = conn.cursor()
                        cur.execute("UPDATE agent_actions SET approval_status='approved' WHERE id=?", (int(action_pick),))
                        conn.commit()
                        add_decision_log(
                            "agent_action", int(action_pick),
                            "approved",
                            "Human approved action.",
                            {"action_id": int(action_pick)},
                            1.0
                        )
                        st.success(f"Action #{action_pick} approved.")
                with a_col2:
                    if st.button("Reject ❌"):
                        cur = conn.cursor()
                        cur.execute("UPDATE agent_actions SET approval_status='rejected' WHERE id=?", (int(action_pick),))
                        conn.commit()
                        add_decision_log(
                            "agent_action", int(action_pick),
                            "rejected",
                            "Human rejected action.",
                            {"action_id": int(action_pick)},
                            0.0
                        )
                        st.warning(f"Action #{action_pick} rejected.")

# -----------------------------
# TAB 4: Explainability & Audit Trail
# -----------------------------
with tab4:
    st.subheader("Explainable Decisions Log & Audit Trail")
    st.write("Every automated decision is logged with rationale and model inputs.")

    df_logs = pd.read_sql_query("SELECT * FROM decision_logs ORDER BY id DESC", conn)
    st.dataframe(df_logs, use_container_width=True)

    if not df_logs.empty:
        log_id = st.selectbox("Inspect Log ID", df_logs["id"].tolist())
        row = df_logs[df_logs["id"] == log_id].iloc[0]

        st.markdown("### Decision Detail")
        st.write("**Item Type:**", row["item_type"])
        st.write("**Item ID:**", row["item_id"])
        st.write("**Decision:**", row["decision"])
        st.write("**Rationale:**", row["rationale"])
        st.write("**Model Output:**", row["model_output"])

        try:
            st.json(json.loads(row["model_inputs"]))
        except Exception:
            st.code(str(row["model_inputs"]))

# -----------------------------
# TAB 5: Architecture, DB Schema, API Contracts, Milestones
# -----------------------------
with tab5:
    st.subheader("Architecture + DB Schema + API Contracts + Iterative Milestones")

    st.markdown("## 1) Reference Architecture")
    st.markdown("""
- **Frontend:** React dashboard (inbox, calendar, approvals, explainability)
- **API Gateway:** Auth, routing, rate limiting
- **Services:**
  - Inbox Connector Service (Gmail/Outlook sync)
  - Calendar Intelligence Service (conflict detection + suggestions)
  - Task Intelligence Service (NLP extraction + priority scoring)
  - Agent Workflow Service (proposal → human approval → execution)
  - Memory Service (vector retrieval + relational context)
  - Audit/Explainability Service (decision provenance)
- **Data Layer:**
  - Postgres (system of record)
  - Redis (queues, caching, locks)
  - Vector index (pgvector/FAISS)
- **Workers:** Background processing (sync, extraction, reminders)
- **Observability:** OpenTelemetry + Prometheus + Grafana + structured logs
- **Delivery:** Docker Compose (dev), Kubernetes (prod), CI/CD pipeline
    """)

    st.markdown("## 2) Core Relational Schema (Postgres)")
    st.code("""
-- users
CREATE TABLE users (
  id BIGSERIAL PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  full_name TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- connected accounts
CREATE TABLE connected_accounts (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  provider TEXT NOT NULL, -- gmail|outlook|gcal|mscal
  external_account_id TEXT NOT NULL,
  access_token_encrypted TEXT,
  refresh_token_encrypted TEXT,
  token_expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- inbox items
CREATE TABLE inbox_items (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  provider TEXT NOT NULL,
  external_message_id TEXT,
  sender TEXT,
  subject TEXT,
  body TEXT,
  received_at TIMESTAMPTZ,
  urgency INT CHECK (urgency BETWEEN 1 AND 5),
  impact INT CHECK (impact BETWEEN 1 AND 5),
  deadline_confidence NUMERIC(4,3),
  priority_score NUMERIC(10,3),
  status TEXT DEFAULT 'triaged',
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- extracted tasks
CREATE TABLE tasks (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  inbox_item_id BIGINT REFERENCES inbox_items(id),
  title TEXT NOT NULL,
  description TEXT,
  due_at TIMESTAMPTZ,
  priority_score NUMERIC(10,3),
  state TEXT DEFAULT 'open',
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- agent actions
CREATE TABLE agent_actions (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  source_type TEXT, -- inbox|task|calendar
  source_id BIGINT,
  action_type TEXT,
  action_payload JSONB,
  approval_status TEXT DEFAULT 'pending', -- pending|approved|rejected|executed
  created_at TIMESTAMPTZ DEFAULT NOW(),
  approved_by BIGINT,
  approved_at TIMESTAMPTZ
);

-- explainability logs
CREATE TABLE decision_logs (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  entity_type TEXT,
  entity_id BIGINT,
  decision TEXT,
  rationale TEXT,
  model_inputs JSONB,
  model_output JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- audit trail
CREATE TABLE audit_events (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(id),
  actor_type TEXT, -- system|user|agent
  actor_id TEXT,
  event_type TEXT,
  entity_type TEXT,
  entity_id TEXT,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
    """, language="sql")

    st.markdown("## 3) API Contracts (Sample)")
    st.code("""
POST /api/v1/inbox/sync
GET  /api/v1/inbox/items?status=triaged
POST /api/v1/inbox/items/{id}/extract-tasks
POST /api/v1/priority/score
POST /api/v1/calendar/conflicts/detect
POST /api/v1/agent/actions/propose
POST /api/v1/agent/actions/{id}/approve
POST /api/v1/agent/actions/{id}/reject
GET  /api/v1/decision-logs?entity_type=inbox_item&entity_id=123
GET  /api/v1/audit-events?entity_type=agent_action&entity_id=456
    """, language="bash")

    st.markdown("### Priority Score Contract")
    st.code("""
Request:
{
  "urgency": 4,
  "impact": 5,
  "deadline_confidence": 0.8
}

Response:
{
  "priority_score": 16.0,
  "formula": "urgency * impact * deadline_confidence",
  "explanation": "4 * 5 * 0.8 = 16.0"
}
    """, language="json")

    st.markdown("## 4) Iterative Milestone Plan")
    milestones = [
        ("M1 - Foundations (Week 1-2)", "Repo scaffolding, auth, connector mocks, Postgres schema, Redis queue, local Docker Compose."),
        ("M2 - Inbox + Task Intelligence (Week 3-4)", "Gmail/Outlook sync, task extraction baseline NLP, priority scoring v1, triage UI."),
        ("M3 - Calendar Intelligence (Week 5)", "Conflict detection, schedule suggestions, merged timeline UI."),
        ("M4 - Agent Workflow + Human Approval (Week 6)", "Action proposal engine, approval inbox, execution adapters, rollback handling."),
        ("M5 - Memory Layer (Week 7)", "Vector embeddings, semantic retrieval, context ranking, long-term user memory."),
        ("M6 - Explainability + Audit (Week 8)", "Decision provenance, audit events, compliance export endpoints."),
        ("M7 - Hardening (Week 9-10)", "Tests (unit/integration/e2e), observability, SLOs, CI/CD, production deployment.")
    ]
    for m, d in milestones:
        st.markdown(f"- **{m}:** {d}")

st.divider()
st.caption("Prototype note: this Streamlit app is an offline functional blueprint and simulation. Production would split into Dockerized microservices with secure OAuth + queues + observability.")
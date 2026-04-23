"""Streamlit UI for the pharma insights agent."""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

from runtime import DEFAULT_DB_PATH, create_pharma_agent, new_session_id, run_turn

st.set_page_config(page_title="DataIQ", page_icon="DI", layout="wide")

DB_PATH = DEFAULT_DB_PATH.resolve()
THEME_OPTIONS = {"Light": "light", "Dark": "dark"}
THEME_TOKENS = {
    "light": {
        "bg": "#f3f6fb",
        "bg_secondary": "radial-gradient(circle at top left, rgba(36, 99, 235, 0.12), transparent 30%), linear-gradient(180deg, #f8fbff 0%, #eef3f9 100%)",
        "surface": "rgba(255, 255, 255, 0.82)",
        "surface_strong": "#ffffff",
        "border": "rgba(15, 23, 42, 0.08)",
        "text": "#0f172a",
        "muted": "#526079",
        "accent": "#2563eb",
        "accent_soft": "rgba(37, 99, 235, 0.10)",
        "status_bg": "rgba(37, 99, 235, 0.10)",
        "status_border": "rgba(37, 99, 235, 0.20)",
        "input_bg": "rgba(255, 255, 255, 0.88)",
        "shadow": "0 24px 60px rgba(15, 23, 42, 0.08)",
        "timeline_bg": "rgba(255, 255, 255, 0.72)",
    },
    "dark": {
        "bg": "#09111f",
        "bg_secondary": "radial-gradient(circle at top left, rgba(56, 189, 248, 0.18), transparent 25%), linear-gradient(180deg, #08111f 0%, #0f1b2d 100%)",
        "surface": "rgba(10, 18, 34, 0.82)",
        "surface_strong": "#101b2d",
        "border": "rgba(148, 163, 184, 0.18)",
        "text": "#e5eefb",
        "muted": "#9db0cb",
        "accent": "#38bdf8",
        "accent_soft": "rgba(56, 189, 248, 0.12)",
        "status_bg": "rgba(56, 189, 248, 0.12)",
        "status_border": "rgba(56, 189, 248, 0.22)",
        "input_bg": "rgba(15, 27, 45, 0.92)",
        "shadow": "0 28px 70px rgba(2, 8, 23, 0.42)",
        "timeline_bg": "rgba(15, 27, 45, 0.88)",
    },
}


@st.cache_resource
def get_cached_agent(db_path_str: str):
    return create_pharma_agent(db_path=Path(db_path_str))


def reset_chat() -> None:
    for key in ("session_id", "turn_number", "messages", "execution_history"):
        st.session_state.pop(key, None)


def inject_theme(theme_name: str) -> None:
    tokens = THEME_TOKENS[theme_name]
    st.markdown(
        f"""
        <style>
          :root {{
            --diq-bg: {tokens['bg']};
            --diq-bg-secondary: {tokens['bg_secondary']};
            --diq-surface: {tokens['surface']};
            --diq-surface-strong: {tokens['surface_strong']};
            --diq-border: {tokens['border']};
            --diq-text: {tokens['text']};
            --diq-muted: {tokens['muted']};
            --diq-accent: {tokens['accent']};
            --diq-accent-soft: {tokens['accent_soft']};
            --diq-status-bg: {tokens['status_bg']};
            --diq-status-border: {tokens['status_border']};
            --diq-input-bg: {tokens['input_bg']};
            --diq-shadow: {tokens['shadow']};
            --diq-timeline-bg: {tokens['timeline_bg']};
          }}

          .stApp {{
            background: var(--diq-bg-secondary);
            color: var(--diq-text);
          }}

          [data-testid="stHeader"] {{
            background: transparent;
          }}

          [data-testid="stAppViewContainer"] > .main {{
            background: transparent;
          }}

          [data-testid="stMainBlockContainer"] {{
            max-width: 1180px;
            padding-top: 2.25rem;
            padding-bottom: 2.5rem;
          }}

          .diq-shell {{
            border: 1px solid var(--diq-border);
            border-radius: 28px;
            background: var(--diq-surface);
            backdrop-filter: blur(18px);
            box-shadow: var(--diq-shadow);
            padding: 1.4rem 1.4rem 1rem 1.4rem;
            margin-bottom: 1.25rem;
          }}

          .diq-header {{
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
          }}

          .diq-kicker {{
            display: inline-flex;
            width: fit-content;
            align-items: center;
            gap: 0.4rem;
            padding: 0.35rem 0.7rem;
            border-radius: 999px;
            background: var(--diq-accent-soft);
            color: var(--diq-accent);
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
          }}

          .diq-title {{
            margin: 0;
            font-size: 2.35rem;
            line-height: 1.02;
            font-weight: 800;
            color: var(--diq-text);
          }}

          .diq-subtitle {{
            margin: 0;
            max-width: 720px;
            color: var(--diq-muted);
            font-size: 1rem;
            line-height: 1.6;
          }}

          .diq-live-bubble {{
            display: flex;
            flex-direction: column;
            gap: 0.65rem;
            width: 100%;
            box-sizing: border-box;
            padding: 0.95rem 1rem;
            border-radius: 18px;
            border: 1px solid var(--diq-border);
            background: var(--diq-surface-strong);
            box-shadow: 0 10px 24px rgba(15, 23, 42, 0.08);
          }}

          .diq-live-label {{
            font-size: 0.76rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: var(--diq-muted);
          }}

          .diq-status {{
            display: inline-flex;
            align-items: center;
            gap: 0.55rem;
            width: fit-content;
            padding: 0.8rem 1rem;
            border-radius: 16px;
            border: 1px solid var(--diq-status-border);
            background: var(--diq-status-bg);
            color: var(--diq-text);
            font-weight: 600;
            margin: 0;
          }}

          .diq-status-detail {{
            color: var(--diq-muted);
            font-size: 0.96rem;
            line-height: 1.5;
          }}

          .diq-status-dot {{
            width: 0.6rem;
            height: 0.6rem;
            border-radius: 999px;
            background: var(--diq-accent);
            box-shadow: 0 0 0 0.28rem var(--diq-accent-soft);
          }}

          .diq-timeline {{
            display: flex;
            flex-direction: column;
            gap: 0.65rem;
            margin-top: 0.35rem;
          }}

          .diq-timeline-item {{
            border: 1px solid var(--diq-border);
            background: var(--diq-timeline-bg);
            border-radius: 14px;
            padding: 0.85rem 0.95rem;
            color: var(--diq-text);
            font-family: ui-monospace, SFMono-Regular, SFMono-Regular, Menlo, Monaco, Consolas, Liberation Mono, Courier New, monospace;
            font-size: 0.84rem;
            line-height: 1.5;
            white-space: pre-wrap;
            word-break: break-word;
          }}

          .diq-empty {{
            border: 1px dashed var(--diq-border);
            border-radius: 22px;
            padding: 1.2rem 1.25rem;
            color: var(--diq-muted);
            background: var(--diq-surface);
            margin: 0.35rem 0 1rem 0;
          }}

          [data-testid="stChatMessage"] {{
            border: 1px solid var(--diq-border);
            border-radius: 22px;
            background: var(--diq-surface);
            padding: 0.35rem 0.45rem;
            box-shadow: 0 12px 28px rgba(15, 23, 42, 0.06);
          }}

          [data-testid="stChatMessageContent"],
          [data-testid="stChatMessageContent"] *,
          [data-testid="stMarkdownContainer"],
          [data-testid="stMarkdownContainer"] * {{
            color: var(--diq-text);
          }}

          [data-testid="stChatMessageContent"] a,
          [data-testid="stMarkdownContainer"] a {{
            color: var(--diq-accent);
          }}

          [data-testid="stChatMessageContent"] code,
          [data-testid="stMarkdownContainer"] code {{
            color: var(--diq-text);
            background: var(--diq-accent-soft);
            border-radius: 8px;
            padding: 0.08rem 0.32rem;
          }}

          [data-testid="stExpander"] {{
            border: 1px solid var(--diq-border);
            border-radius: 18px;
            background: var(--diq-surface);
          }}

          [data-testid="stChatInputTextArea"] textarea {{
            background: var(--diq-input-bg) !important;
            color: var(--diq-text) !important;
            border-radius: 18px !important;
          }}

          .stButton > button,
          div[role="radiogroup"] label {{
            border-radius: 999px !important;
          }}

          .stButton > button {{
            border: 1px solid var(--diq-border);
            background: var(--diq-surface-strong);
            color: var(--diq-text);
            font-weight: 600;
            padding: 0.55rem 1rem;
          }}

          .stButton > button:hover {{
            border-color: var(--diq-accent);
            color: var(--diq-accent);
          }}

          div[role="radiogroup"] {{
            gap: 0.45rem;
          }}

          div[role="radiogroup"] label {{
            border: 1px solid var(--diq-border);
            background: var(--diq-surface-strong);
            padding: 0.25rem 0.7rem;
          }}

          @media (max-width: 900px) {{
            [data-testid="stMainBlockContainer"] {{
              padding-top: 1.4rem;
            }}

            .diq-shell {{
              padding: 1rem;
              border-radius: 22px;
            }}

            .diq-title {{
              font-size: 1.85rem;
            }}
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_header() -> None:
    st.markdown(
        """
        <div class="diq-shell">
          <div class="diq-header">
            <div class="diq-kicker">Commercial Analytics Workspace</div>
            <h1 class="diq-title">DataIQ</h1>
            <p class="diq-subtitle">Talk to your data and discover insights that drive your business</p>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state() -> None:
    st.markdown(
        """
        <div class="diq-empty">
          <strong>Sample questions</strong><br><br>
          1. Show Dexavir TRx trend in Q3 2025.<br>
          2. Compare Dexavir vs Nabinix calls for January 2025.<br>
          3. What data do you have access to?<br>
          4. What is the latest cycle available in call plan?<br>
          5. How did you arrive at this answer?
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status(message: str) -> None:
    st.markdown(
        f"""
        <div class="diq-live-bubble">
          <div class="diq-live-label">In progress</div>
          <div class="diq-status-detail">{escape(message)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_timeline(lines: list[str]) -> None:
    if not lines:
        st.write("(No execution events recorded.)")
        return
    items = "".join(
        f'<div class="diq-timeline-item">{escape(line)}</div>' for line in lines
    )
    st.markdown(f'<div class="diq-timeline">{items}</div>', unsafe_allow_html=True)


if "theme" not in st.session_state:
    st.session_state.theme = "dark"
if "session_id" not in st.session_state:
    st.session_state.session_id = new_session_id()
if "turn_number" not in st.session_state:
    st.session_state.turn_number = 1
if "messages" not in st.session_state:
    st.session_state.messages = []
if "execution_history" not in st.session_state:
    st.session_state.execution_history = []

header_cols = st.columns([5, 2])
with header_cols[1]:
    theme_label = st.radio(
        "Theme",
        options=list(THEME_OPTIONS.keys()),
        horizontal=True,
        key="theme_selector",
        label_visibility="collapsed",
        index=list(THEME_OPTIONS.values()).index(st.session_state.theme),
    )
    st.session_state.theme = THEME_OPTIONS[theme_label]

inject_theme(st.session_state.theme)
render_header()

control_cols = st.columns([5, 1])
with control_cols[1]:
    if st.button("New chat", use_container_width=True):
        reset_chat()
        st.rerun()

if not DB_PATH.exists():
    st.error(
        "Database not found. Run `python scripts/generate_dummy_data.py` and `python scripts/build_sqlite.py` before launching Streamlit."
    )
    st.stop()

try:
    agent = get_cached_agent(str(DB_PATH))
except Exception as exc:  # noqa: BLE001
    st.error(f"Failed to create agent: {exc}")
    st.stop()

if not st.session_state.messages:
    render_empty_state()

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message.get("error"):
            st.error(message["content"])
        else:
            st.markdown(message["content"])
        if message["role"] == "assistant":
            with st.expander("Execution details", expanded=False):
                render_timeline(message.get("events", []))

prompt = st.chat_input("Ask DataIQ a question")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    turn_number = st.session_state.turn_number
    with st.chat_message("assistant"):
        status_placeholder = st.empty()
        live_state = {"message": None}

        def on_event(event):
            message = event.status_bar_message
            if message and message != live_state["message"]:
                with status_placeholder.container():
                    render_status(message)
                live_state["message"] = message

        try:
            result = run_turn(
                agent=agent,
                question=prompt,
                session_id=st.session_state.session_id,
                turn_number=turn_number,
                visibility="standard",
                channel="local-streamlit",
                event_callback=on_event,
            )
            status_placeholder.empty()
            final_text = result.final_text.strip() or "(No final text returned.)"
            event_lines = [event.line for event in result.events]
            st.markdown(final_text)
            with st.expander("Execution details", expanded=False):
                render_timeline(event_lines)
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": final_text,
                    "events": event_lines,
                    "error": False,
                }
            )
            st.session_state.execution_history.append(
                {
                    "turn_number": turn_number,
                    "question": prompt,
                    "events": event_lines,
                    "final_text": final_text,
                    "error": False,
                }
            )
        except Exception as exc:  # noqa: BLE001
            status_placeholder.empty()
            error_text = f"Execution failed: {exc}"
            st.error(error_text)
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": error_text,
                    "events": [],
                    "error": True,
                }
            )
            st.session_state.execution_history.append(
                {
                    "turn_number": turn_number,
                    "question": prompt,
                    "events": [],
                    "final_text": error_text,
                    "error": True,
                }
            )
        finally:
            st.session_state.turn_number += 1

import datetime as dt
import io
import os
import sqlite3
import urllib.parse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

try:
    import qrcode
except Exception:
    qrcode = None


# ============================================================
# Konfiguration
# ============================================================

APP_TITLE = "Guess the Correlation – Live Quiz"
DEFAULT_SESSION_ID = "korrelation"
N_ROUNDS = 7
N_POINTS = 70
APP_SEED = 20260616

# Fairer Modus: mögliche Distanz zwischen zwei Korrelationen ist maximal 2.
# Wenn Sie strenger bewerten möchten: auf 1.0 setzen.
SCORING_DENOMINATOR = 2.0
MAX_POINTS_PER_ROUND = 100

DB_PATH = Path(os.environ.get("DB_PATH", "guess_corr_live.sqlite"))
def get_admin_pin() -> str:
    """Admin-PIN aus Streamlit-Secrets, Environment Variable oder lokalem Fallback lesen."""
    try:
        return str(st.secrets.get("ADMIN_PIN", os.environ.get("ADMIN_PIN", "admin")))
    except Exception:
        return os.environ.get("ADMIN_PIN", "admin")


# ============================================================
# Hilfsfunktionen: Datenbank
# ============================================================

def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def connect_db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA busy_timeout=5000;")
    return con


def init_db() -> None:
    with connect_db() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                current_round INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'waiting',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS responses (
                session_id TEXT NOT NULL,
                round_id INTEGER NOT NULL,
                participant TEXT NOT NULL,
                guess REAL NOT NULL,
                true_r REAL NOT NULL,
                distance REAL NOT NULL,
                points INTEGER NOT NULL,
                submitted_at TEXT NOT NULL,
                PRIMARY KEY (session_id, round_id, participant)
            )
            """
        )


def ensure_session(session_id: str) -> None:
    with connect_db() as con:
        con.execute(
            """
            INSERT OR IGNORE INTO sessions
            (session_id, current_round, status, created_at, updated_at)
            VALUES (?, 1, 'waiting', ?, ?)
            """,
            (session_id, now_iso(), now_iso()),
        )


def session_exists(session_id: str) -> bool:
    with connect_db() as con:
        row = con.execute(
            "SELECT 1 FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return row is not None


def get_session(session_id: str) -> dict:
    ensure_session(session_id)
    with connect_db() as con:
        row = con.execute(
            "SELECT * FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return dict(row)


def update_session(session_id: str, *, current_round: int | None = None, status: str | None = None) -> None:
    session = get_session(session_id)
    new_round = current_round if current_round is not None else session["current_round"]
    new_status = status if status is not None else session["status"]

    new_round = max(1, min(N_ROUNDS, int(new_round)))
    allowed_status = {"waiting", "open", "closed", "reveal", "finished"}
    if new_status not in allowed_status:
        raise ValueError(f"Ungültiger Status: {new_status}")

    with connect_db() as con:
        con.execute(
            """
            UPDATE sessions
            SET current_round = ?, status = ?, updated_at = ?
            WHERE session_id = ?
            """,
            (new_round, new_status, now_iso(), session_id),
        )


def reset_session(session_id: str) -> None:
    ensure_session(session_id)
    with connect_db() as con:
        con.execute("DELETE FROM responses WHERE session_id = ?", (session_id,))
        con.execute(
            """
            UPDATE sessions
            SET current_round = 1, status = 'waiting', updated_at = ?
            WHERE session_id = ?
            """,
            (now_iso(), session_id),
        )


def delete_current_round_responses(session_id: str, round_id: int) -> None:
    with connect_db() as con:
        con.execute(
            "DELETE FROM responses WHERE session_id = ? AND round_id = ?",
            (session_id, round_id),
        )


def score_guess(guess: float, true_r: float) -> tuple[float, int]:
    distance = abs(float(guess) - float(true_r))
    raw = MAX_POINTS_PER_ROUND * (1 - distance / SCORING_DENOMINATOR)
    points = max(0, min(MAX_POINTS_PER_ROUND, round(raw)))
    return distance, points


def save_response(session_id: str, round_id: int, participant: str, guess: float, true_r: float) -> None:
    distance, points = score_guess(guess, true_r)
    participant = participant.strip()

    with connect_db() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO responses
            (session_id, round_id, participant, guess, true_r, distance, points, submitted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                int(round_id),
                participant,
                float(guess),
                float(true_r),
                float(distance),
                int(points),
                now_iso(),
            ),
        )


def get_response(session_id: str, round_id: int, participant: str) -> dict | None:
    with connect_db() as con:
        row = con.execute(
            """
            SELECT * FROM responses
            WHERE session_id = ? AND round_id = ? AND participant = ?
            """,
            (session_id, int(round_id), participant.strip()),
        ).fetchone()
    return dict(row) if row else None


def load_responses(session_id: str, round_id: int | None = None) -> pd.DataFrame:
    with connect_db() as con:
        if round_id is None:
            df = pd.read_sql_query(
                """
                SELECT * FROM responses
                WHERE session_id = ?
                ORDER BY round_id, submitted_at
                """,
                con,
                params=(session_id,),
            )
        else:
            df = pd.read_sql_query(
                """
                SELECT * FROM responses
                WHERE session_id = ? AND round_id = ?
                ORDER BY distance ASC, submitted_at ASC
                """,
                con,
                params=(session_id, int(round_id)),
            )
    return df


def make_leaderboard(session_id: str) -> pd.DataFrame:
    df = load_responses(session_id)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "Rang",
                "Name",
                "Punkte",
                "Antworten",
                "Mittlere Distanz",
                "Beste Distanz",
            ]
        )

    board = (
        df.groupby("participant", as_index=False)
        .agg(
            Punkte=("points", "sum"),
            Antworten=("round_id", "nunique"),
            Mittlere_Distanz=("distance", "mean"),
            Beste_Distanz=("distance", "min"),
        )
        .sort_values(["Punkte", "Mittlere_Distanz"], ascending=[False, True])
        .reset_index(drop=True)
    )
    board.insert(0, "Rang", np.arange(1, len(board) + 1))
    board = board.rename(
        columns={
            "participant": "Name",
            "Mittlere_Distanz": "Mittlere Distanz",
            "Beste_Distanz": "Beste Distanz",
        }
    )
    board["Mittlere Distanz"] = board["Mittlere Distanz"].round(3)
    board["Beste Distanz"] = board["Beste Distanz"].round(3)
    return board


# ============================================================
# Hilfsfunktionen: Plots
# ============================================================

def round_metadata() -> list[dict]:
    return [
        {"round_id": 1, "label": "Stark positiv", "kind": "normal", "rho": 0.83},
        {"round_id": 2, "label": "Mittel negativ", "kind": "normal", "rho": -0.58},
        {"round_id": 3, "label": "Schwach positiv", "kind": "normal", "rho": 0.28},
        {"round_id": 4, "label": "Fast kein linearer Zusammenhang", "kind": "normal", "rho": 0.02},
        {"round_id": 5, "label": "Stark negativ", "kind": "normal", "rho": -0.84},
        {"round_id": 6, "label": "Nichtlinearer Zusammenhang", "kind": "nonlinear", "rho": 0.00},
        {"round_id": 7, "label": "Ausreißer beeinflusst r", "kind": "outlier", "rho": 0.00},
    ]


@st.cache_data(show_spinner=False)
def generate_plot(round_id: int) -> dict:
    meta = round_metadata()[round_id - 1]
    rng = np.random.default_rng(APP_SEED + int(round_id))

    if meta["kind"] == "normal":
        rho = float(meta["rho"])
        cov = np.array([[1.0, rho], [rho, 1.0]])
        xy = rng.multivariate_normal(mean=[0.0, 0.0], cov=cov, size=N_POINTS)
        x = xy[:, 0]
        y = xy[:, 1]

    elif meta["kind"] == "nonlinear":
        # U-Form: deutlicher Zusammenhang, aber Pearson-r nahe 0.
        x = np.linspace(-2.4, 2.4, N_POINTS)
        rng.shuffle(x)
        y = x**2 + rng.normal(0, 0.55, N_POINTS)
        x = x + rng.normal(0, 0.04, N_POINTS)

    elif meta["kind"] == "outlier":
        # Hauptwolke nahezu unkorreliert, ein einzelner Punkt zieht r nach oben.
        x = rng.normal(0, 0.75, N_POINTS - 1)
        y = rng.normal(0, 0.75, N_POINTS - 1)
        x = np.append(x, 3.4)
        y = np.append(y, 3.7)

    else:
        raise ValueError(f"Unbekannter Plot-Typ: {meta['kind']}")

    true_r = float(np.corrcoef(x, y)[0, 1])
    return {
        "round_id": int(round_id),
        "x": x,
        "y": y,
        "true_r": true_r,
        "label": meta["label"],
        "kind": meta["kind"],
    }


def draw_scatter(plot: dict, *, reveal: bool = False, admin: bool = False) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 5.0))
    ax.scatter(plot["x"], plot["y"], alpha=0.78, s=42)

    if reveal:
        # Lineare Regressionslinie erst bei der Auflösung anzeigen.
        slope, intercept = np.polyfit(plot["x"], plot["y"], deg=1)
        x_line = np.linspace(np.min(plot["x"]), np.max(plot["x"]), 100)
        y_line = slope * x_line + intercept
        ax.plot(x_line, y_line, linewidth=2.8)
        ax.legend(frameon=False, loc="best")
        title = f"Plot {plot['round_id']} – wahres r = {plot['true_r']:.2f}"
    else:
        title = f"Plot {plot['round_id']}"

    ax.set_title(title, fontsize=16, pad=12)
    ax.set_xlabel("")
    ax.set_ylabel("")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines[["top", "right"]].set_visible(False)

    if admin:
        ax.text(
            0.02,
            0.98,
            f"Admin: {plot['label']}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=10,
            alpha=0.65,
        )

    st.pyplot(fig, clear_figure=True)


# ============================================================
# Hilfsfunktionen: UI
# ============================================================

def get_query_param(name: str, default: str = "") -> str:
    value = st.query_params.get(name, default)
    if isinstance(value, list):
        return value[0] if value else default
    return value


def set_query_params(view: str, session_id: str) -> None:
    st.query_params["view"] = view
    st.query_params["session"] = session_id


def maybe_autorefresh(key: str, interval_ms: int = 2500) -> None:
    if st_autorefresh is not None:
        st_autorefresh(interval=interval_ms, key=key)
    else:
        st.caption("Auto-Refresh ist nicht installiert. Nutzen Sie bei Bedarf den Button.")
        if st.button("Aktualisieren", key=f"refresh_{key}"):
            st.rerun()


def make_qr_png_bytes(text: str) -> bytes | None:
    if qrcode is None:
        return None
    img = qrcode.make(text)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


def status_label(status: str) -> str:
    labels = {
        "waiting": "Warten auf Start",
        "open": "Runde offen",
        "closed": "Runde geschlossen",
        "reveal": "Lösung sichtbar",
        "finished": "Quiz beendet",
    }
    return labels.get(status, status)


def format_score_info() -> str:
    return (
        f"Punkte = max(0, round({MAX_POINTS_PER_ROUND} × "
        f"(1 − |Guess − r| / {SCORING_DENOMINATOR:g})))."
    )


def inject_small_css() -> None:
    st.markdown(
        """
        <style>
        .big-number {
            font-size: 2rem;
            font-weight: 700;
            line-height: 1.1;
        }
        .muted {
            opacity: 0.75;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# Studierendenansicht
# ============================================================

def student_view() -> None:
    session_id = get_query_param("session", DEFAULT_SESSION_ID).strip() or DEFAULT_SESSION_ID

    st.title("📈 Guess the Correlation")
    st.write("Schätzen Sie die Pearson-Korrelation **r** für den aktuellen Scatterplot.")

    if not session_exists(session_id):
        st.warning("Diese Session existiert noch nicht. Prüfen Sie den QR-Code oder die Session-ID.")
        session_id_input = st.text_input("Session-ID", value=session_id)
        if st.button("Session öffnen"):
            set_query_params("play", session_id_input.strip())
            st.rerun()
        return

    session = get_session(session_id)
    current_round = int(session["current_round"])
    status = session["status"]

    with st.sidebar:
        st.subheader("Teilnahme")
        st.caption(f"Session: `{session_id}`")
        participant = st.text_input(
            "Name oder Alias",
            key="participant_name",
            placeholder="z. B. Alias, spitzname123",
        ).strip()
        st.caption(format_score_info())
        if st.button("Ansicht aktualisieren"):
            st.rerun()

    if not participant:
        st.info("Bitte geben Sie links einen Namen oder Alias ein.")
        return

    maybe_autorefresh("student_autorefresh", interval_ms=2500)

    session = get_session(session_id)
    current_round = int(session["current_round"])
    status = session["status"]

    col1, col2, col3 = st.columns(3)
    col1.metric("Runde", f"{current_round}/{N_ROUNDS}")
    col2.metric("Status", status_label(status))
    board = make_leaderboard(session_id)
    own_total = 0
    if not board.empty and participant in set(board["Name"]):
        own_total = int(board.loc[board["Name"] == participant, "Punkte"].iloc[0])
    col3.metric("Ihre Punkte", own_total)

    if status == "waiting":
        st.info("Das Quiz wurde noch nicht gestartet.")
        return

    if status == "finished":
        st.success("Das Quiz ist beendet.")
        st.subheader("Finales Leaderboard")
        st.dataframe(board, hide_index=True, use_container_width=True)
        return

    plot = generate_plot(current_round)
    reveal = status == "reveal"
    draw_scatter(plot, reveal=reveal)

    existing = get_response(session_id, current_round, participant)

    if status == "open":
        st.subheader("Ihr Guess")
        if existing:
            st.success(
                f"Sie haben für diese Runde bereits **{existing['guess']:.2f}** abgegeben. "
                "Solange die Runde offen ist, können Sie Ihre Antwort ändern."
            )
            initial_guess = float(existing["guess"])
        else:
            initial_guess = 0.0

        with st.form(f"guess_form_round_{current_round}"):
            guess = st.slider(
                "Korrelation r",
                min_value=-1.0,
                max_value=1.0,
                value=initial_guess,
                step=0.01,
                help="Wert zwischen -1 und +1.",
            )
            submitted = st.form_submit_button("Guess abgeben")

        if submitted:
            save_response(session_id, current_round, participant, guess, plot["true_r"])
            st.success("Abgabe gespeichert.")
            st.rerun()

    elif status == "closed":
        if existing:
            st.success(f"Ihre Antwort wurde gespeichert: **{existing['guess']:.2f}**.")
        else:
            st.warning("Diese Runde ist geschlossen. Es wurde keine Antwort von Ihnen gespeichert.")
        st.info("Warten auf die Auflösung.")

    elif status == "reveal":
        st.subheader("Auflösung")
        true_r = plot["true_r"]

        if existing:
            distance = abs(float(existing["guess"]) - true_r)
            points = int(existing["points"])
            c1, c2, c3 = st.columns(3)
            c1.metric("Ihr Guess", f"{existing['guess']:.2f}")
            c2.metric("Wahres r", f"{true_r:.2f}")
            c3.metric("Punkte", points)
            st.caption(f"Distanz: {distance:.3f}")
        else:
            st.warning("Sie haben in dieser Runde keine Antwort abgegeben.")
            st.metric("Wahres r", f"{true_r:.2f}")

        st.subheader("Zwischenstand")
        st.dataframe(board, hide_index=True, use_container_width=True)


# ============================================================
# Adminansicht
# ============================================================

def admin_login() -> bool:
    if st.session_state.get("admin_authenticated", False):
        return True

    st.title("🔐 Admin-Login")
    st.write("Geben Sie die Admin-PIN ein. Standard lokal: `admin`.")
    pin = st.text_input("Admin-PIN", type="password")
    if st.button("Einloggen"):
        if pin == get_admin_pin():
            st.session_state["admin_authenticated"] = True
            st.success("Eingeloggt.")
            st.rerun()
        else:
            st.error("Falsche PIN.")
    return False


def admin_view() -> None:
    if not admin_login():
        return

    session_id = get_query_param("session", DEFAULT_SESSION_ID).strip() or DEFAULT_SESSION_ID
    ensure_session(session_id)

    st.title("🎛️ Admin – Guess the Correlation")
    st.write("Hier steuern Sie die Live-Runden, QR-Code, Auflösung und Leaderboard.")

    with st.sidebar:
        st.subheader("Session")
        new_session_id = st.text_input("Session-ID", value=session_id)
        if st.button("Session öffnen/anlegen"):
            ensure_session(new_session_id.strip())
            set_query_params("admin", new_session_id.strip())
            st.rerun()

        st.divider()
        st.subheader("Navigation")
        if st.button("Zur Studierendenansicht wechseln"):
            set_query_params("play", session_id)
            st.rerun()

        if st.button("Admin-Logout"):
            st.session_state["admin_authenticated"] = False
            st.rerun()

        st.divider()
        st.caption(format_score_info())

    maybe_autorefresh("admin_autorefresh", interval_ms=3000)

    session = get_session(session_id)
    current_round = int(session["current_round"])
    status = session["status"]
    plot = generate_plot(current_round)

    st.subheader("Teilnahme-Link und QR-Code")
    default_base_url = os.environ.get("APP_BASE_URL", "http://localhost:8501")
    base_url = st.text_input(
        "Basis-URL der App",
        value=default_base_url,
        help="Lokal meist http://localhost:8501. Bei Cloud-Deployment die öffentliche App-URL eintragen.",
    )
    play_url = f"{base_url.rstrip('/')}/?view=play&session={urllib.parse.quote(session_id)}"

    link_col, qr_col = st.columns([2, 1])
    with link_col:
        st.code(play_url, language="text")
        st.link_button("Studierenden-Link öffnen", play_url)

    with qr_col:
        qr_bytes = make_qr_png_bytes(play_url)
        if qr_bytes:
            st.image(qr_bytes, caption="QR-Code für Studierende", width=220)
        else:
            st.caption("Installieren Sie `qrcode[pil]`, um einen QR-Code anzuzeigen.")

    st.divider()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Session", session_id)
    c2.metric("Runde", f"{current_round}/{N_ROUNDS}")
    c3.metric("Status", status_label(status))
    round_responses = load_responses(session_id, current_round)
    c4.metric("Antworten diese Runde", len(round_responses))

    st.subheader("Rundensteuerung")

    control_cols = st.columns(5)

    with control_cols[0]:
        if st.button("Runde öffnen", use_container_width=True):
            update_session(session_id, status="open")
            st.rerun()

    with control_cols[1]:
        if st.button("Runde schließen", use_container_width=True):
            update_session(session_id, status="closed")
            st.rerun()

    with control_cols[2]:
        if st.button("Lösung zeigen", use_container_width=True):
            update_session(session_id, status="reveal")
            st.rerun()

    with control_cols[3]:
        if st.button("Nächste Runde", use_container_width=True, disabled=current_round >= N_ROUNDS):
            update_session(session_id, current_round=current_round + 1, status="open")
            st.rerun()

    with control_cols[4]:
        if st.button("Quiz beenden", use_container_width=True):
            update_session(session_id, status="finished")
            st.rerun()

    more_cols = st.columns(4)
    with more_cols[0]:
        if st.button("Vorherige Runde", use_container_width=True, disabled=current_round <= 1):
            update_session(session_id, current_round=current_round - 1, status="reveal")
            st.rerun()
    with more_cols[1]:
        if st.button("Warten/Reset Status", use_container_width=True):
            update_session(session_id, status="waiting")
            st.rerun()
    with more_cols[2]:
        if st.button("Antworten aktueller Runde löschen", use_container_width=True):
            delete_current_round_responses(session_id, current_round)
            st.rerun()
    with more_cols[3]:
        confirm = st.checkbox("Reset bestätigen")
        if st.button("Ganzes Quiz zurücksetzen", use_container_width=True, disabled=not confirm):
            reset_session(session_id)
            st.rerun()

    st.divider()

    st.subheader("Aktueller Plot")
    reveal_plot = status == "reveal"
    draw_scatter(plot, reveal=reveal_plot, admin=True)

    with st.expander("Interne Lösung / Plot-Typ", expanded=False):
        st.write(f"**Plot-Typ:** {plot['label']}")
        st.write(f"**Wahres Pearson-r:** `{plot['true_r']:.4f}`")

    if status == "reveal":
        st.subheader("Beste Guesses dieser Runde")
        if round_responses.empty:
            st.info("Noch keine Antworten für diese Runde.")
        else:
            shown = round_responses.copy()
            shown = shown.rename(
                columns={
                    "participant": "Name",
                    "guess": "Guess",
                    "true_r": "Wahres r",
                    "distance": "Distanz",
                    "points": "Punkte",
                    "submitted_at": "Zeit",
                }
            )
            shown["Guess"] = shown["Guess"].round(2)
            shown["Wahres r"] = shown["Wahres r"].round(2)
            shown["Distanz"] = shown["Distanz"].round(3)
            st.dataframe(
                shown[["Name", "Guess", "Wahres r", "Distanz", "Punkte", "Zeit"]],
                hide_index=True,
                use_container_width=True,
            )

    st.subheader("Leaderboard")
    board = make_leaderboard(session_id)
    if board.empty:
        st.info("Noch keine Abgaben.")
    else:
        st.dataframe(board, hide_index=True, use_container_width=True)

    st.subheader("Export")
    all_responses = load_responses(session_id)
    if all_responses.empty:
        st.caption("Noch keine Daten zum Exportieren.")
    else:
        csv_bytes = all_responses.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Antworten als CSV herunterladen",
            data=csv_bytes,
            file_name=f"guess_corr_responses_{session_id}.csv",
            mime="text/csv",
        )


# ============================================================
# App Start
# ============================================================

def main() -> None:
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="📈",
        layout="centered",
        initial_sidebar_state="expanded",
    )
    inject_small_css()
    init_db()

    # Standard-Session anlegen, damit die App sofort ausprobiert werden kann.
    ensure_session(DEFAULT_SESSION_ID)

    view = get_query_param("view", "play").lower().strip()

    if view in {"admin", "presenter", "teacher"}:
        admin_view()
    else:
        student_view()


if __name__ == "__main__":
    main()

"""Letter Explainer: the app.

Start it from the project folder with:
    .venv\\Scripts\\python.exe -m streamlit run app.py

Everything runs on this computer: OCR with Tesseract, the LLM with Ollama.
Uploaded files are written to a temporary folder only while they are read,
then deleted. Streamlit's usage statistics are switched off in
.streamlit/config.toml, and the app only listens on this computer.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import tempfile
from pathlib import Path

import ollama
import streamlit as st

from letter_explainer import background, deadlines, ics, render, reply
from letter_explainer.config import LLM_MODEL
from letter_explainer.knowledge import KnowledgeBase, KnowledgeError
from letter_explainer.loading import IMAGE_SUFFIXES, PDF_SUFFIX
from letter_explainer.pipeline import Analysis, analyze_letter

DISCLAIMER = (
    "This tool explains what a letter says. It is **not legal advice** and it can make mistakes. "
    "Check every fact against the highlighted original. If you are unsure, ask the sender or an "
    "advice service, for example a Verbraucherzentrale or a migration advice centre."
)
URGENCY = {
    "high": (st.error, "🔴 Urgent", "a payment reminder or enforcement letter, or a deadline within 7 days"),
    "medium": (st.warning, "🟠 Action needed", "something to do, with time to do it"),
    "low": (st.success, "🟢 For your information", "nothing to do"),
}


def installed_models() -> list[str]:
    try:
        return sorted(m.model for m in ollama.list().models)
    except Exception:  # Ollama not running: the error is shown when explaining
        return []


def sidebar() -> tuple[str | None, dt.date | None, str]:
    with st.sidebar:
        st.header("Your details")
        state = st.selectbox(
            "Your federal state (Bundesland)",
            options=list(deadlines.STATES),
            format_func=deadlines.STATES.get,
            index=None,
            placeholder="Choose your state",
            help="Public holidays differ between states, and a deadline on a holiday moves to the next working day.",
        )
        received = st.date_input(
            "When did you receive the letter? (optional)",
            value=None,
            format="DD.MM.YYYY",
            help="Makes deadlines that start when you receive the letter more exact.",
        )
        with st.expander("Advanced"):
            models = installed_models() or [LLM_MODEL]
            model = st.selectbox("Model", models, index=models.index(LLM_MODEL) if LLM_MODEL in models else 0)
        st.caption("🔒 Everything runs on this computer. Your letter is never uploaded anywhere.")
    return state, received, model


def analyze_uploads(files: list, model: str) -> Analysis:
    """Write the uploads to a temporary folder, analyse them, delete the folder."""
    with tempfile.TemporaryDirectory() as folder:
        paths = []
        for number, upload in enumerate(files):
            path = Path(folder) / f"page{number:03d}{Path(upload.name).suffix.lower()}"
            path.write_bytes(upload.getvalue())
            paths.append(path)
        return analyze_letter(paths, model)


def evidence_note(analysis: Analysis, field: str) -> str:
    for ev in analysis.evidence:
        if ev.field == field:
            return render.EVIDENCE_STATUS[ev.status]
    return ""


def show_deadlines(analysis: Analysis, results: list[deadlines.DeadlineResult]) -> None:
    f = analysis.fields
    st.markdown("#### Deadlines")
    if not f.deadlines:
        st.write("No deadline in this letter.")
        return
    if not results:
        st.info("Choose your federal state in the sidebar to see the exact dates.")
        return
    for i, (deadline, result) in enumerate(zip(f.deadlines, results)):
        st.markdown(f"**{deadline.task}**")
        if result.problem:
            st.warning(result.problem)
        else:
            text = f"Act by **{deadlines.show(result.safe)}**"
            if result.due and result.due != result.safe:
                text += f" (the legal deadline is probably {deadlines.show(result.due)})"
            st.markdown(text)
            with st.expander("How was this worked out?"):
                for step in result.steps:
                    st.markdown(f"- {step}")
        st.caption(evidence_note(analysis, f"deadlines[{i}]"))
    add_to_calendar(analysis, results)


def add_to_calendar(analysis: Analysis, results: list[deadlines.DeadlineResult]) -> None:
    """Let the user pick deadlines and download them as one calendar file.

    Nothing is ticked at first: the tool sometimes lists dates that are not
    deadlines, so the user decides which ones belong in their calendar.
    """
    f = analysis.fields
    usable = [i for i, result in enumerate(results) if result.safe]
    if not usable:
        return
    st.markdown("##### Add to your calendar")
    chosen = st.multiselect(
        "Deadlines to add",
        options=usable,
        format_func=lambda i: f"{f.deadlines[i].task} (act by {deadlines.show(results[i].safe)})",
        placeholder="Tick the deadlines that are real",
    )
    st.download_button(
        "Download calendar file (.ics)",
        data=ics.calendar_file(ics.entries(analysis, results, chosen)),
        file_name="letter-deadlines.ics",
        mime="text/calendar",
        disabled=not chosen,
    )
    st.caption("Opens in Outlook, Apple Calendar or Google Calendar, with reminders 3 days and 1 day before. "
               "The file is made on this computer, but if your calendar syncs online, the deadline text goes there too.")


def show_facts(analysis: Analysis) -> None:
    f = analysis.fields
    st.markdown("#### What you need to do")
    if not f.action_needed:
        st.write("Nothing: this letter is for your information.")
    for i, action in enumerate(f.actions):
        st.markdown(f"- {action.value}  \n  <small>{evidence_note(analysis, f'actions[{i}]')}</small>", unsafe_allow_html=True)

    if f.amounts:
        st.markdown("#### Amounts")
        for i, amount in enumerate(f.amounts):
            st.markdown(
                f"- **{amount.amount}**: {render.AMOUNT_CATEGORIES[amount.category]}. {amount.meaning}  \n"
                f"  <small>{evidence_note(analysis, f'amounts[{i}]')}</small>",
                unsafe_allow_html=True,
            )

    if f.references or analysis.ibans:
        st.markdown("#### Reference numbers")
        st.caption("Quote these when you reply or pay.")
        for i, ref in enumerate(f.references):
            st.markdown(f"- {ref.label}: `{ref.value}`  \n  <small>{evidence_note(analysis, f'references[{i}]')}</small>", unsafe_allow_html=True)
        for iban in analysis.ibans:
            check = "✅ checksum correct" if iban.valid else "⚠️ checksum wrong: this IBAN was misread, check it on the letter"
            st.markdown(f"- IBAN: `{iban.iban}`  \n  <small>{check}</small>", unsafe_allow_html=True)


@st.cache_resource
def knowledge_base() -> KnowledgeBase:
    """The search index over the background pages, loaded once."""
    return KnowledgeBase.load()


def show_background(analysis: Analysis, model: str) -> None:
    """Related sentences from official pages, each with its source (RAG)."""
    st.markdown("#### Background from official pages")
    st.caption("Sentences from a small collection of official and consumer-advice pages, kept on this computer. "
               "The tool picks them itself, so not every one may apply to your letter. Check the date on the page.")
    key = reply.draft_key(analysis, "background", model)
    if st.button("Look up background"):
        try:
            kb = knowledge_base()
        except KnowledgeError as exc:
            st.info(str(exc))
            return
        with st.spinner("Searching the pages on this computer…"):
            try:
                result = background.explain_background(analysis, kb, model)
            except Exception as exc:  # show what went wrong instead of a crash page
                st.error(str(exc))
                return
        st.session_state["background"] = (key, result)
    stored = st.session_state.get("background")
    if not stored or stored[0] != key:
        return
    result = stored[1]
    if not result.points:
        st.write("No page in the collection fits this letter.")
    for point in result.points:
        st.markdown(f"- {point.point}  \n  <small>„{point.quote}“ · [{point.passage.title}]({point.passage.url})</small>",
                    unsafe_allow_html=True)


def show_reply(analysis: Analysis, model: str) -> None:
    """A German reply drafted on this computer, with an English translation."""
    f = analysis.fields
    st.markdown("#### Write a reply")
    st.caption("A short letter in German, drafted on this computer, with an English translation. You check it and send it yourself.")
    purpose = st.selectbox(
        "What do you want to say?",
        options=list(reply.PURPOSES),
        format_func=lambda key: reply.PURPOSES[key].label,
        index=None,
        placeholder="Choose",
    )
    if purpose is None:
        return
    chosen = reply.PURPOSES[purpose]
    note = st.text_area(
        "What should it say? In English" + ("" if chosen.needs_note else " (optional)"),
        placeholder="e.g. I lost my job last month and can pay by 15 January.",
    )
    picked = []
    if f.references:
        picked = st.multiselect(
            "Reference numbers for the subject line",
            options=list(range(len(f.references))),
            format_func=lambda i: f"{f.references[i].label}: {f.references[i].value}",
            placeholder="Tick the ones the letter asks you to quote",
        )
    references = [f.references[i] for i in picked]
    key = reply.draft_key(analysis, purpose, note, picked)
    if st.button("Write the draft"):
        if chosen.needs_note and not note.strip():
            st.warning("Please write what you want to say.")
            return
        with st.spinner("Writing the draft on this computer…"):
            try:
                draft = reply.write_reply(analysis, purpose, note, references, model=model)
            except Exception as exc:  # show what went wrong instead of a crash page
                st.error(str(exc))
                return
        st.session_state["reply"] = (key, draft)
    stored = st.session_state.get("reply")
    if not stored or stored[0] != key:
        return
    draft = stored[1]
    edited = st.text_area("Your letter in German (you can edit it here)", value=draft.letter, height=460)
    st.download_button("Download as a text file", data=edited.encode("utf-8"), file_name="reply.txt", mime="text/plain")
    st.markdown(f"**What it says, in English.** Subject: {draft.subject_english}.")
    st.write(draft.english)
    if draft.unchecked_numbers:
        st.warning("Check these numbers in the draft. They are not in your note: " + ", ".join(draft.unchecked_numbers))
    st.caption("Replace everything in [brackets]. Check every sentence before you send it: this is a draft, not legal advice. "
               "A Widerspruch must be signed and arrive before the deadline: send it by post and keep a copy.")


def show_letter(analysis: Analysis) -> None:
    st.markdown("#### The letter")
    found = [ev.field for ev in analysis.evidence if ev.match]
    choice = st.selectbox(
        "Highlight",
        ["all"] + found,
        format_func=lambda field: "All facts" if field == "all" else render.field_label(analysis, field),
    )
    st.caption(" · ".join(f"{name}: {render.KIND_NAMES[kind]}" for kind, (_, name) in render.COLORS.items()))
    for number, image in enumerate(render.highlighted_pages(analysis, None if choice == "all" else {choice}), 1):
        st.image(image, channels="BGR", caption=f"Page {number}", width="stretch")


def show_results(
    analysis: Analysis, state: str | None, received: dt.date | None, today: dt.date | None = None, model: str = LLM_MODEL
) -> None:
    f = analysis.fields
    today = today or dt.date.today()
    results = [deadlines.calculate(d, analysis.letter_date, f.sender_kind, state, received) for d in f.deadlines] if state else []
    level = deadlines.urgency(f.action_needed, analysis.is_reminder, [r.safe for r in results if r.safe], today)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader(f"{render.LETTER_TYPES[f.letter_type]}: {f.sender.value}")
        st.caption(f"Letter dated {analysis.letter_date:%d.%m.%Y}" if analysis.letter_date else "Letter date not recognised")
        show_box, title, reason = URGENCY[level]
        show_box(f"**{title}**: {reason}.")
        if analysis.is_reminder:
            st.markdown(f"This is a **payment reminder or enforcement letter** (the letter says: {', '.join(analysis.reminder_terms)}).")
        st.markdown("#### In short")
        st.write(f.summary)
        show_facts(analysis)
        show_deadlines(analysis, results)
        show_background(analysis, model)
        show_reply(analysis, model)
    with right:
        show_letter(analysis)
    st.divider()
    st.caption(DISCLAIMER)


def main() -> None:
    st.set_page_config(page_title="Letter Explainer", page_icon="✉️", layout="wide")
    st.title("✉️ Letter Explainer")
    st.write(
        "Upload a photo or PDF of an official German letter. You get a plain-English explanation, "
        "what you need to do, and by when, with every fact marked in the original."
    )
    state, received, model = sidebar()

    uploads = st.file_uploader(
        "The letter's pages (photos or a PDF)",
        type=[s.lstrip(".") for s in sorted(IMAGE_SUFFIXES | {PDF_SUFFIX})],
        accept_multiple_files=True,
        help="Several photos are read as pages of one letter, in file-name order.",
    )
    if not uploads:
        st.info(DISCLAIMER)
        return
    files = sorted(uploads, key=lambda upload: upload.name)
    if len(files) > 1:
        st.caption("Page order: " + " → ".join(upload.name for upload in files))

    key = hashlib.sha256(b"".join(upload.getvalue() for upload in files) + model.encode()).hexdigest()
    if st.button("Explain this letter", type="primary"):
        with st.status("Reading the pages and asking the local model…", expanded=True) as status:
            st.write("This usually takes 15 to 30 seconds.")
            try:
                analysis = analyze_uploads(files, model)
            except Exception as exc:  # show what went wrong instead of a crash page
                status.update(label="Something went wrong", state="error")
                st.error(str(exc))
                return
            status.update(label=f"Done in {sum(analysis.seconds.values()):.0f} seconds", state="complete", expanded=False)
        st.session_state["analysis"], st.session_state["key"] = analysis, key

    if st.session_state.get("key") == key:
        show_results(st.session_state["analysis"], state, received, model=model)


if __name__ == "__main__":
    main()

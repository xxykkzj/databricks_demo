"""Regulator notification letters (ARCHITECTURE.md section 6, slice: close & notify).

A letter template is filled with the event's key variables, rendered as a
letterhead PDF (fpdf2, core fonts), stored in Lakebase linked to the incident,
and the status that closes the event is saved in the same user action. The
letter is the attachment of record for the closure.

Deliberately stdlib + fpdf2 only, so the fill and render logic can be exercised
outside the deployed app.
"""

from __future__ import annotations

import re
from datetime import date
from uuid import UUID

from fpdf import FPDF

# --- the letter --------------------------------------------------------------

DEFAULT_TEMPLATE = """To {regulator},

Re: {incident_type} — {title} (event {event_id})

There was a {incident_type} on {event_date} at {place}, which has been actioned and is now closed on the incident register.

Impact: {impact}. Supporting documents on file: {docs_on_file} of {docs_expected}.

The incident record and supporting documents are available on request.

Regards,
{owner}
Network Operations, Torrens Gulf Water

{regulator} was notified on {regulator_notified_on}."""

VARIABLES: tuple[tuple[str, str], ...] = (
    ("incident_type", "Event type in plain words, e.g. 'major main break'"),
    ("event_id", "Register id, e.g. WM001672-20261111"),
    ("event_date", "Date of the event"),
    ("title", "Register title of the event"),
    ("place", "DMA, plant and region where it happened"),
    ("impact", "Headline number: customers affected, volume spilled, or level"),
    ("owner", "Owner recorded on the saved status"),
    ("regulator", "Regulator for this event type"),
    ("regulator_notified_on", "Date the regulator was notified"),
    ("docs_on_file", "Supporting documents on file"),
    ("docs_expected", "Supporting documents expected"),
)

_PATTERN = re.compile(r"\{(\w+)\}")

_INCIDENT_TYPE: dict[str, str] = {
    "major_break": "major main break",
    "overflow_storm": "storm overflow event",
    "low_chlorine": "low-chlorine case",
    "leak_alert": "leak alert",
}


class TemplateError(Exception):
    """The template mentions a variable the app cannot fill."""


# --- text helpers (shared shape with the UI's lib/desk.ts) --------------------


def _day(value: str | None) -> str:
    if not value:
        return "(not recorded)"
    return date.fromisoformat(value[:10]).strftime("%d %b %Y").lstrip("0")


def _impact(row: dict) -> str:
    value, unit = row.get("impact_value"), row.get("impact_unit")
    if value is None:
        return "no single headline number for this event type"
    if row["event_type"] == "major_break":
        return f"{value:,.0f} customers affected"
    if row["event_type"] == "overflow_storm":
        return f"{value:,.0f} kL spilled to the receiving water"
    if row["event_type"] == "low_chlorine":
        return f"{value:.2f} mg/L lowest free chlorine"
    return f"{value:.1f} ML estimated lost"


def build_variables(
    row: dict,
    *,
    owner: str | None,
    regulator: str | None,
    notified_on: date | None,
) -> dict[str, str]:
    """The values every letter template may draw on, from the register row and the save."""
    place = " · ".join(p for p in (row.get("dma_name"), row.get("plant_name"), row.get("region_name")) if p)
    return {
        "incident_type": _INCIDENT_TYPE.get(row["event_type"], row["event_type"]),
        "event_id": row["event_id"],
        "event_date": _day(row.get("event_date")),
        "title": row.get("title") or row["event_id"],
        "place": place or row["event_id"],
        "impact": _impact(row),
        "owner": (owner or "").strip() or "Network Operations",
        "regulator": regulator or "the regulator",
        "regulator_notified_on": _day(notified_on.isoformat() if notified_on else None),
        "docs_on_file": str(row.get("docs_on_file") or 0),
        "docs_expected": str(row.get("docs_expected") or 0),
    }


def fill(template: str, variables: dict[str, str]) -> str:
    """Replace every {variable}; unknown ones raise, so typos surface before a PDF exists."""
    unknown = sorted(set(_PATTERN.findall(template)) - set(variables))
    if unknown:
        raise TemplateError(", ".join(f"{{{u}}}" for u in unknown))
    return _PATTERN.sub(lambda m: variables[m.group(1)], template)


# --- PDF ----------------------------------------------------------------------

# Core-font PDFs are latin-1; map the typography the register uses, then replace.
_REPLACEMENTS = {
    "\u2014": "-",
    "\u2013": "-",
    "\u00b7": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00d7": "x",
    "\u2212": "-",
    "\u00a0": " ",
    "\u2264": "<=",
    "\u2265": ">=",
}


def _pdf_text(text: str) -> str:
    mapped = "".join(_REPLACEMENTS.get(ch, ch) for ch in text)
    return mapped.encode("latin-1", "replace").decode("latin-1")


def render_pdf(*, body: str, created_by: str, letter_id: UUID) -> bytes:
    """A one-page-plus letterhead A4 letter. The body carries To/Re and the wording."""
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_margins(20, 18, 20)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, "Torrens Gulf Water", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(96)
    pdf.cell(0, 5, "Network Operations - regulator notification", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.ln(3)
    pdf.set_draw_color(180)
    pdf.set_line_width(0.4)
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(6)

    for paragraph in body.split("\n\n"):
        pdf.set_font("Helvetica", "", 11)
        pdf.multi_cell(0, 6, _pdf_text(paragraph))
        pdf.ln(2)

    pdf.ln(4)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(120)
    pdf.multi_cell(0, 4, _pdf_text(f"Generated by {created_by} on {date.today().strftime('%d %b %Y')} - letter {letter_id}"))
    pdf.set_text_color(0)
    return bytes(pdf.output())

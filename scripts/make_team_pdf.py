# ruff: noqa: E702
"""Write docs/PranaSync_Team_Work_and_Roles.pdf: for each person, Name / Role / List of tasks / Details about them.   python scripts/make_team_pdf.py"""
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

sys.path.insert(0, str(Path(__file__).resolve().parent))
from team_data import PEOPLE  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "PranaSync_Team_Work_and_Roles.pdf"
INK, ACCENT, MUTED = colors.HexColor("#1d1633"), colors.HexColor("#5b2a9e"), colors.HexColor("#6b6480")
ss = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=22, textColor=INK, alignment=TA_LEFT, spaceAfter=4),
    "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=10, textColor=MUTED, spaceAfter=10, leading=14),
    "label": ParagraphStyle("l", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=ACCENT, spaceBefore=10, spaceAfter=2),
    "name": ParagraphStyle("n", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=17, textColor=INK, spaceAfter=2),
    "role": ParagraphStyle("r", parent=ss["Normal"], fontSize=10.5, textColor=MUTED, spaceAfter=6, leading=14),
    "body": ParagraphStyle("b", parent=ss["Normal"], fontSize=9.5, leading=13.5, textColor=INK),
    "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=INK, spaceBefore=10, spaceAfter=4),
    "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=8.8, leading=12, textColor=INK),
    "cellb": ParagraphStyle("cb", parent=ss["Normal"], fontName="Helvetica-Bold", fontSize=8.8, leading=12, textColor=INK),
}


def P(t, st="body"):
    return Paragraph(t, S[st])


def bullets(items):
    return ListFlowable([ListItem(P(i), leftIndent=10) for i in items], bulletType="bullet", bulletFontSize=6, leftIndent=12, bulletColor=ACCENT)


def tasks_table(rows):
    data = [[P("Task", "cellb"), P("Details", "cellb"), P("Status", "cellb")]] + [[P(a, "cellb"), P(b, "cell"), P(c, "cell")] for a, b, c in rows]
    t = Table(data, colWidths=[42 * mm, 105 * mm, 27 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe9fb")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9d3ea")),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def foot(c, d):
    c.saveState(); c.setFont("Helvetica", 8); c.setFillColor(MUTED)
    c.drawString(18 * mm, 10 * mm, "PranaSync, Team 8, COMP 8967. Team work and roles, 24 November 2026")
    c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {d.page}"); c.restoreState()


def main():
    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title="PranaSync team work and roles", author="PranaSync Team 8")
    st = [P("PranaSync: team work and roles", "title"), P("Team 8, COMP 8967, PranaChain x University of Windsor. 24 November 2026.", "sub"), HRFlowable(width="100%", color=ACCENT, thickness=1.2), Spacer(1, 6)]
    st += [P("How to read this", "h2"), bullets([
        "<b>Earlier</b> work comes from the GitHub history (October to early November).",
        "<b>Round 2</b> work was written in sessions with Claude and is <b>not yet committed</b>. It is listed as each person's ownership, so each can explain and present it. Read your own part first.",
        "<b>Status</b> is <b>Done</b>, or <b>Ready</b> with what it needs. Ready means everything software can do is done and tested and the kit is written; the rest needs a clinician, a GPU, a host or real people, and nothing here claims otherwise. Obstacles only a person knows are marked 'Confirm with' and left blank on purpose.",
        "Everyone must be able to explain every file they own. Nothing here has had clinical review."]), Spacer(1, 8)]
    roles = [[P("Name", "cellb"), P("Role", "cellb")]] + [[P(p["name"], "cell"), P(p["role"].split(".")[0], "cell")] for p in PEOPLE]
    t = Table(roles, colWidths=[62 * mm, 112 * mm]); t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efe9fb")), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9d3ea")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    st += [t]
    for p in PEOPLE:
        st += [PageBreak(), P("NAME", "label"), P(p["name"], "name"), P("ROLE", "label"), P(p["role"], "role"), P("TECHNOLOGIES", "label"), P(p["tools"]),
               P("LIST OF TASKS, WITH DETAILS", "label"), Spacer(1, 2), tasks_table(p["tasks"]), P("HURDLES FACED", "label"), bullets(p["hurdles"])]
    st += [PageBreak(), P("Together", "h2"), bullets([
        "<b>Order:</b> Uday's key, security and privacy decisions, and Sindhu's clinical review come first. They decide whether this could ever be shown to real patients.",
        "<b>Before the client demo:</b> Sneha updates the slides and script, Tanusree runs the user test, and the team does one full run-through (upload, review, Home, Outlook, clinical view, Architecture).",
        "<b>Definition of done:</b> a test or written check, a green suite, and a named reviewer for anything touching patient data.",
        "<b>Housekeeping:</b> revoke or rotate keys and tokens pasted into chats, and the local PostgreSQL password that appeared once in command output."])]
    doc.build(st, onFirstPage=foot, onLaterPages=foot)
    print("wrote", OUT)


if __name__ == "__main__":
    main()

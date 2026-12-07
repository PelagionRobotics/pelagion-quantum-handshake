"""Render a saved edge report as a portable single-page PDF."""
from pathlib import Path
from xml.sax.saxutils import escape
import json
import sys
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def render(data, output):
    styles = getSampleStyleSheet()
    def p(value, kind="BodyText"):
        return Paragraph(escape(str(value)), styles[kind])
    story = [p("TLS edge evidence", "Title"), p(data["provenance"] + " / " + data["profile"]),
             p(data["origin"], "Heading2"), p(data["scope"]), p("Peer: " + str(data["peer_ip"])),
             p(data["completed_utc"]), Spacer(1, 16),
             p("Expected behavior: " + data["expectation"] + "   |   Verdict: " + data["verdict"], "Heading3")]
    rows = [["Client offer", "Outcome", "Negotiated group", "Reason"]]
    for row in data["offers"]:
        rows.append([row["offer"], row["outcome"], row.get("group", "–"), row.get("reason", "–")])
    table = Table([[p(cell) for cell in row] for row in rows], colWidths=[95,76,145,160], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#dcebe6")),
                               ("LINEBELOW",(0,0),(-1,-1),.6,colors.HexColor("#b2c4bf")),
                               ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
    story.extend([table,Spacer(1,12),p(data["server_identity_on_success"] + ". Each offer used a fresh TLS 1.3 connection to the same IP."),
                  p("A rejection records an alert for that offer. Timeouts and certificate errors are inconclusive."),
                  p("Provider log evidence: " + data["provider_log_evidence"] + ". Backend TLS and other addresses are outside this sample.")])
    SimpleDocTemplate(str(output), pagesize=A4,leftMargin=48,rightMargin=48,title="TLS edge evidence").build(story)


if __name__ == "__main__":
    src, dest = map(Path, sys.argv[1:])
    if dest.exists():
        raise SystemExit("choose a new PDF filename")
    render(json.loads(src.read_text(encoding="utf-8")), dest)

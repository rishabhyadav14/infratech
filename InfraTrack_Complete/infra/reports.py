from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from io import BytesIO
from datetime import datetime

def make_pdf(project,progress,updates):
    buff=BytesIO()
    doc=SimpleDocTemplate(buff,pagesize=landscape(A4),rightMargin=12*mm,leftMargin=12*mm,topMargin=12*mm,bottomMargin=12*mm)
    styles=getSampleStyleSheet()
    story=[Paragraph("Infrastructure Project Progress Report",styles["Title"]),Spacer(1,5*mm),
           Paragraph(f"<b>Project:</b> {project['name']} &nbsp;&nbsp; <b>Code:</b> {project['project_code']} &nbsp;&nbsp; <b>Location:</b> {project['location']}",styles["Normal"]),
           Paragraph(f"Generated: {datetime.now().strftime('%d %b %Y %H:%M')}",styles["Normal"]),Spacer(1,6*mm)]
    headers=["Activity","Start","Finish","Plan Qty","Actual Qty","Plan %","Actual %","Variance"]
    data=[headers]
    for _,r in progress.iterrows():
        data.append([str(r.task_name)[:28],str(r.start_date),str(r.end_date),f"{r.planned_quantity:g} {r.unit}",
                     f"{r.actual_qty:g}",f"{r.planned_pct:.1f}",f"{r.actual_pct:.1f}",f"{r.variance:+.1f}"])
    table=Table(data,repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#243b53")),("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("GRID",(0,0),(-1,-1),.35,colors.HexColor("#cbd5e1")),("FONTSIZE",(0,0),(-1,-1),7),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f1f5f9")]),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)
    ]))
    story += [Paragraph("Activity performance",styles["Heading2"]),table,Spacer(1,5*mm),
              Paragraph(f"Captured site updates: {len(updates)}",styles["Normal"]),
              Paragraph("Calculation note: actual progress is cumulative reported quantity divided by planned quantity. Planned progress is linear time-phased progress between baseline dates. Variance is actual minus planned, in percentage points. Qualitative risk analysis is generated separately by the AI Project Analyst.",styles["Italic"])]
    doc.build(story)
    return buff.getvalue()

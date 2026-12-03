import streamlit as st
from infra.db import init_db, seed_demo, query_df, execute
from infra.logic import build_progress
from infra.reports import make_pdf
from infra.auth import login_panel
from infra.agent import AgentError, AgentToolError, apply_site_update, run_react_agent
from infra.ollama_client import OllamaError, ollama_settings
from infra.rag import RagError, index_evidence_file
from datetime import date, datetime, timedelta
import pandas as pd
import plotly.express as px
from pathlib import Path
import uuid

st.set_page_config(page_title="InfraTrack Pro", page_icon="🏗️", layout="wide")
ROOT = Path(__file__).parent
UPLOAD_DIR = ROOT / "evidence"
UPLOAD_DIR.mkdir(exist_ok=True)

init_db()
seed_demo()

st.markdown("""
<style>
.block-container {padding-top:1.4rem; padding-bottom:2rem}
[data-testid="stMetric"] {background:#f7f9fc;padding:14px;border-radius:12px;border:1px solid #e8edf4}
div[data-testid="stSidebar"] {background:#f7f9fc}
.small-muted {color:#64748b;font-size:0.88rem}
</style>
""", unsafe_allow_html=True)

if "user" not in st.session_state:
    st.session_state.user = None
if not st.session_state.user:
    st.title("🏗️ InfraTrack Pro")
    st.caption("Infrastructure project execution intelligence")
    login_panel()
    st.stop()

user = st.session_state.user
with st.sidebar:
    st.title("🏗️ InfraTrack Pro")
    st.caption(f"Signed in as **{user['name']}** · {user['role']}")
    pages = ["Executive Dashboard","Project & Schedule","Daily Site Capture","Evidence & Documents",
             "Dependencies & Gantt","AI Project Analyst","Reports & Exports","Administration"]
    page = st.radio("Workspace", pages)
    st.divider()
    if st.button("Sign out", width="stretch"):
        st.session_state.user = None
        st.rerun()
    st.caption("Academic demonstration system · Local SQLite")

projects = query_df("SELECT * FROM projects ORDER BY id")
if projects.empty:
    st.warning("No project exists. Ask an administrator to create one.")
    st.stop()
project_map = {f"{r['project_code']} — {r['name']}": int(r["id"]) for _,r in projects.iterrows()}
with st.sidebar:
    selected_project = st.selectbox("Active project", list(project_map.keys()))
project_id = project_map[selected_project]
project = projects[projects.id == project_id].iloc[0]

tasks = query_df("SELECT * FROM tasks WHERE project_id=? ORDER BY start_date", (project_id,))
updates = query_df("""SELECT u.*,t.task_name,t.unit FROM updates u JOIN tasks t ON t.id=u.task_id
                      WHERE t.project_id=? ORDER BY u.update_date DESC,u.id DESC""", (project_id,))
progress = build_progress(tasks, updates, date.today())

def can_edit():
    return user["role"] in ("Admin","Project Manager","Site Engineer")

def refresh():
    st.rerun()

st.title(page)
st.caption(f"{project['name']} · {project['location']} · Status: {project['status']}")

if page == "Executive Dashboard":
    if progress.empty:
        st.info("Add activities under Project & Schedule to begin.")
    else:
        weighted_actual = (progress.actual_pct * progress.weight).sum()/max(progress.weight.sum(),0.001)
        weighted_plan = (progress.planned_pct * progress.weight).sum()/max(progress.weight.sum(),0.001)
        cols=st.columns(4)
        cols[0].metric("Activities",len(progress))
        cols[1].metric("Actual progress",f"{weighted_actual:.1f}%",f"{weighted_actual-weighted_plan:+.1f} pp vs plan")
        cols[2].metric("Below planned progress",int((progress.variance<0).sum()))
        cols[3].metric("Site updates",len(updates))
        a,b=st.columns([1.5,1])
        with a:
            st.subheader("Planned vs actual progress")
            melt=progress.melt(id_vars="task_name",value_vars=["planned_pct","actual_pct"],var_name="series",value_name="percent")
            melt["series"]=melt.series.map({"planned_pct":"Planned","actual_pct":"Actual"})
            fig=px.bar(melt,x="task_name",y="percent",color="series",barmode="group",range_y=[0,100],
                       labels={"task_name":"Activity","percent":"Completion (%)","series":""})
            fig.update_layout(height=370)
            st.plotly_chart(fig,width="stretch",alt="Planned and actual completion percentages by activity")
        with b:
            st.subheader("Schedule variance")
            variance=progress.sort_values("variance")
            fig=px.bar(variance,x="variance",y="task_name",orientation="h",
                       labels={"task_name":"Activity","variance":"Variance (percentage points)"},
                       color="variance",color_continuous_scale="RdYlGn")
            fig.update_layout(height=max(370,35*len(variance)))
            st.plotly_chart(fig,width="stretch",alt="Schedule variance in percentage points by activity")
        st.subheader("Activities below planned progress")
        below_plan=progress[progress.variance<0].sort_values("variance")
        if below_plan.empty: st.info("No activities are currently below their planned progress.")
        else:
            st.dataframe(
                below_plan[["task_name","location","end_date","planned_pct","actual_pct","variance"]],
                width="stretch",
                hide_index=True,
                alt="Activities with actual progress below planned progress",
            )
        st.subheader("Latest site updates")
        st.dataframe(updates.head(8),width="stretch",hide_index=True,alt="Latest site updates")

elif page == "Project & Schedule":
    st.subheader("Project profile")
    st.write(f"**Project code:** {project['project_code']}  ·  **Manager:** {project['manager']}  ·  **Baseline start:** {project['start_date']}")
    if can_edit():
        with st.expander("＋ Add activity to schedule"):
            with st.form("addtask"):
                c=st.columns(3)
                name=c[0].text_input("Activity name *")
                package=c[1].text_input("Work package")
                loc=c[2].text_input("Location / chainage")
                c=st.columns(3)
                start=c[0].date_input("Planned start",date.today())
                end=c[1].date_input("Planned finish",date.today()+timedelta(days=14))
                qty=c[2].number_input("Planned quantity",min_value=.01,value=100.)
                c=st.columns(3)
                unit=c[0].selectbox("Unit",["m","m²","m³","kg","tonnes","nos","hours"])
                weight=c[1].number_input("Activity weight",min_value=.1,value=1.)
                owner=c[2].text_input("Responsible team","Site Team")
                submit=st.form_submit_button("Save activity",type="primary")
                if submit:
                    if not name.strip() or end<=start: st.error("Enter an activity name and a finish date after start.")
                    else:
                        execute("""INSERT INTO tasks(project_id,task_name,work_package,location,start_date,end_date,planned_quantity,unit,weight,assigned_to)
                        VALUES(?,?,?,?,?,?,?,?,?,?)""",(project_id,name,package,loc,start.isoformat(),end.isoformat(),qty,unit,weight,owner))
                        st.success("Activity added."); refresh()
    if not progress.empty:
        st.subheader("Schedule baseline and numeric progress")
        st.dataframe(
            progress[["id","task_name","work_package","location","start_date","end_date","planned_quantity","unit","actual_qty","planned_pct","actual_pct","variance"]],
            width="stretch",
            hide_index=True,
            alt="Schedule baseline and numeric progress by activity",
        )
    if can_edit() and not tasks.empty:
        with st.expander("Edit or remove an activity"):
            chosen=st.selectbox("Activity",tasks.id.tolist(),format_func=lambda x: f"#{x} — {tasks[tasks.id==x].iloc[0].task_name}")
            row=tasks[tasks.id==chosen].iloc[0]
            with st.form("edittask"):
                new_name=st.text_input("Activity name",row.task_name)
                new_finish=st.date_input("Planned finish",date.fromisoformat(row.end_date))
                new_qty=st.number_input("Planned quantity",min_value=.01,value=float(row.planned_quantity))
                save=st.form_submit_button("Update activity")
                if save:
                    execute("UPDATE tasks SET task_name=?,end_date=?,planned_quantity=? WHERE id=?",
                            (new_name,new_finish.isoformat(),new_qty,int(chosen)))
                    st.success("Schedule updated."); refresh()
            if st.button("Delete selected activity",type="secondary"):
                execute("DELETE FROM updates WHERE task_id=?",(int(chosen),))
                execute("DELETE FROM dependencies WHERE predecessor_id=? OR successor_id=?",(int(chosen),int(chosen)))
                execute("DELETE FROM tasks WHERE id=?",(int(chosen),))
                st.warning("Activity and linked records deleted."); refresh()

elif page == "Daily Site Capture":
    st.write("Capture completed quantities against the baseline activity. The activity ID links field progress to the schedule.")
    if not can_edit(): st.warning("Your role has read-only access.")
    elif tasks.empty: st.info("Create a schedule activity first.")
    else:
        labels={f"#{int(r.id)} · {r.task_name} — {r.location}":int(r.id) for _,r in tasks.iterrows()}
        with st.form("siteupdate"):
            label=st.selectbox("Scheduled activity",list(labels))
            c=st.columns(2)
            when=c[0].date_input("Work date",date.today())
            reporter=c[1].text_input("Reported by",user["name"])
            qty=st.number_input("Quantity completed in this report",min_value=0.0,value=10.0)
            notes=st.text_area("Work description, blockers and remarks")
            save=st.form_submit_button("Submit site progress",type="primary")
            if save:
                tid=labels[label]
                planned=float(tasks[tasks.id==tid].iloc[0].planned_quantity)
                already=float(updates[updates.task_id==tid].quantity_completed.sum()) if not updates.empty else 0
                if qty<=0: st.error("Quantity must be greater than zero.")
                elif already+qty>planned*1.5: st.error("Reported quantity exceeds 150% of planned quantity. Verify before submission.")
                else:
                    execute("INSERT INTO updates(task_id,update_date,quantity_completed,notes,reported_by) VALUES(?,?,?,?,?)",
                            (tid,when.isoformat(),qty,notes,reporter))
                    st.success("Site update saved and linked to the selected schedule activity."); refresh()
    st.subheader("Field update history")
    if updates.empty: st.info("No field updates yet.")
    else: st.dataframe(updates,width="stretch",hide_index=True,alt="Daily site update history")

elif page == "Evidence & Documents":
    st.write("Attach site photographs, scanned documents, delivery notes or inspection evidence to a scheduled activity.")
    if tasks.empty: st.info("Create an activity first.")
    elif can_edit():
        labels={f"#{int(r.id)} · {r.task_name}":int(r.id) for _,r in tasks.iterrows()}
        with st.form("evidenceform"):
            label=st.selectbox("Link evidence to activity",list(labels))
            uploaded=st.file_uploader("Choose evidence file",type=["png","jpg","jpeg","pdf","txt","csv","docx"])
            description=st.text_input("Evidence description")
            submitted=st.form_submit_button("Save evidence")
            if submitted:
                if not uploaded: st.error("Choose a file.")
                else:
                    safe=f"{uuid.uuid4().hex}_{Path(uploaded.name).name}"
                    (UPLOAD_DIR/safe).write_bytes(uploaded.getvalue())
                    execute("INSERT INTO evidence(task_id,file_name,stored_name,description,uploaded_by,uploaded_at) VALUES(?,?,?,?,?,?)",
                            (labels[label],uploaded.name,safe,description,user["name"],datetime.now().isoformat(timespec="seconds")))
                    st.success("Evidence stored and linked."); refresh()
    ev=query_df("""SELECT e.*,t.task_name,COUNT(ec.id) AS indexed_chunks
                   FROM evidence e JOIN tasks t ON t.id=e.task_id
                   LEFT JOIN evidence_chunks ec ON ec.evidence_id=e.id
                   WHERE t.project_id=? GROUP BY e.id ORDER BY e.id DESC""",(project_id,))
    st.subheader("Evidence register")
    if ev.empty: st.info("No evidence uploaded.")
    else:
        for _,r in ev.iterrows():
            c1,c2,c3=st.columns([3,3,1])
            c1.write(f"**{r.file_name}**")
            c2.caption(f"{r.task_name} · {r.uploaded_by} · {r.uploaded_at}")
            path=UPLOAD_DIR/r.stored_name
            if path.exists():
                c3.download_button("Download",path.read_bytes(),file_name=r.file_name,key=f"ev{r.id}")
                if Path(r.file_name).suffix.lower() in {".pdf",".txt"}:
                    c3.caption(f"AI chunks: {int(r.indexed_chunks)}")
                    label="Re-index for AI" if int(r.indexed_chunks) else "Index for AI"
                    if c3.button(label,key=f"index_ev_{r.id}"):
                        try:
                            with st.spinner("Extracting text and creating local embeddings..."):
                                chunk_count=index_evidence_file(int(r.id),project_id,UPLOAD_DIR)
                        except (RagError,OllamaError) as ex:
                            st.error(f"Evidence could not be indexed: {ex}")
                        else:
                            st.success(f"Indexed {chunk_count} text chunks for this project.")
                            refresh()

elif page == "Dependencies & Gantt":
    st.write("Define predecessor relationships and view the schedule timeline. A predecessor must finish before its successor starts.")
    if can_edit() and len(tasks)>1:
        with st.expander("＋ Add task dependency"):
            opts={f"#{int(r.id)} — {r.task_name}":int(r.id) for _,r in tasks.iterrows()}
            with st.form("depform"):
                pred=st.selectbox("Predecessor",list(opts),key="pred")
                succ=st.selectbox("Successor",list(opts),key="succ")
                submit=st.form_submit_button("Save dependency")
                if submit:
                    p,s=opts[pred],opts[succ]
                    if p==s: st.error("An activity cannot depend on itself.")
                    else:
                        try:
                            execute("INSERT INTO dependencies(predecessor_id,successor_id) VALUES(?,?)",(p,s))
                            st.success("Dependency saved."); refresh()
                        except Exception: st.error("This dependency already exists.")
    deps=query_df("""SELECT d.id,p.task_name AS predecessor,s.task_name AS successor
                     FROM dependencies d JOIN tasks p ON p.id=d.predecessor_id JOIN tasks s ON s.id=d.successor_id
                     WHERE p.project_id=?""",(project_id,))
    st.subheader("Dependency register")
    if deps.empty: st.caption("No dependencies defined.")
    else: st.dataframe(deps.drop(columns="id"),width="stretch",hide_index=True,alt="Activity dependency register")
    st.subheader("Schedule Gantt chart")
    if not tasks.empty:
        gantt=tasks.copy()
        gantt["Start"]=pd.to_datetime(gantt.start_date)
        gantt["Finish"]=pd.to_datetime(gantt.end_date)
        fig=px.timeline(gantt,x_start="Start",x_end="Finish",y="task_name",color="work_package",
                        hover_data=["assigned_to","location","planned_quantity","unit"])
        fig.update_yaxes(autorange="reversed")
        fig.update_layout(height=max(350,45*len(gantt)))
        st.plotly_chart(fig,width="stretch",alt="Project activity schedule Gantt chart")

elif page == "AI Project Analyst":
    st.write("Ask for project analysis grounded in live schedule data and retrieved PDF/text evidence.")
    settings=ollama_settings()
    st.caption(f"Local Ollama model: `{settings['chat_model']}` · Embedding model: `{settings['embedding_model']}`")
    st.info("Start Ollama and pull both models before using the agent. See the README for setup commands.")
    st.caption("Evidence retrieval uses files indexed from Evidence & Documents. The agent can propose site updates, but a user must review and confirm each write.")

    history_key=f"ai_messages_{project_id}"
    proposals_key=f"ai_proposals_{project_id}"
    st.session_state.setdefault(history_key,[])
    st.session_state.setdefault(proposals_key,[])
    if "ai_action_notice" in st.session_state:
        st.success(st.session_state.pop("ai_action_notice"))
    if st.button("Clear conversation",key=f"clear_ai_{project_id}"):
        st.session_state[history_key]=[]
        st.rerun()

    for message in st.session_state[history_key]:
        with st.chat_message(message["role"]):
            if message.get("is_error"):
                st.error(message["content"])
            else:
                st.markdown(message["content"])
                if message.get("tools_used"):
                    st.caption("Tools used: "+", ".join(message["tools_used"]))

    prompt=st.chat_input(
        "Ask about schedule risk, delays, evidence, or next actions",
        key=f"ai_prompt_{project_id}",
        max_chars=4000,
        submit_mode="disable",
    )
    if prompt:
        history=st.session_state[history_key]
        history.append({"role":"user","content":prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            error_message=None
            with st.status("Running local ReAct agent",expanded=False) as status:
                try:
                    result=run_react_agent(
                        prompt,
                        project_id,
                        user["name"],
                        history[:-1],
                        can_edit=user["role"] in ("Admin","Project Manager","Site Engineer"),
                    )
                except (AgentError,AgentToolError,OllamaError,RagError) as ex:
                    status.update(label="Agent could not complete the request",state="error")
                    error_message=str(ex)
                    history.append({"role":"assistant","content":str(ex),"is_error":True})
                else:
                    status.update(label="Analysis complete",state="complete")
                    st.markdown(result.answer)
                    if result.tools_used:
                        st.caption("Tools used: "+", ".join(result.tools_used))
                    for tool_error in result.tool_errors:
                        st.warning(tool_error)
                    history.append(
                        {
                            "role":"assistant",
                            "content":result.answer,
                            "tools_used":result.tools_used,
                        }
                    )
                    st.session_state[proposals_key].extend(result.proposed_updates)
            if error_message:
                st.error(error_message)

    pending=st.session_state[proposals_key]
    if pending and user["role"] in ("Admin","Project Manager","Site Engineer"):
        st.subheader("Site updates awaiting your approval")
        for proposal in pending:
            with st.container(border=True):
                st.markdown(
                    f"**{proposal['task_name']}** · {proposal['work_date']} · "
                    f"{proposal['quantity_completed']:g} units · reported by {proposal['reported_by']}"
                )
                if proposal["notes"]:
                    st.write(proposal["notes"])
                with st.form(f"apply_agent_update_{proposal['id']}"):
                    reviewed=st.checkbox("I have verified the activity, date, and quantity.")
                    submitted=st.form_submit_button("Apply site update",type="primary")
                    if submitted:
                        if not reviewed:
                            st.error("Review and confirm the proposed values before applying them.")
                        else:
                            try:
                                apply_site_update(proposal,project_id,user["name"])
                            except AgentToolError as ex:
                                st.error(f"Update was not applied: {ex}")
                            else:
                                st.session_state[proposals_key]=[
                                    item for item in pending if item["id"]!=proposal["id"]
                                ]
                                st.session_state["ai_action_notice"]="The approved site update was saved."
                                refresh()

elif page == "Reports & Exports":
    st.write("Generate a PDF snapshot and export project schedule, site updates and performance data.")
    if not progress.empty:
        report=progress[["id","task_name","work_package","location","start_date","end_date","planned_quantity","unit","actual_qty","planned_pct","actual_pct","variance"]]
        csv=report.to_csv(index=False).encode()
        st.download_button("⬇ Download progress CSV",csv,"infratrack_progress.csv","text/csv",type="primary")
        if not updates.empty:
            st.download_button("⬇ Download site update log",updates.to_csv(index=False).encode(),"site_updates.csv","text/csv")
        pdf=make_pdf(project,progress,updates)
        st.download_button("⬇ Download PDF progress report",pdf,"infrastructure_progress_report.pdf","application/pdf")
    else: st.info("Add activities to generate reports.")
    st.subheader("Import schedule from CSV")
    st.caption("Required columns: task_name,start_date,end_date,planned_quantity,unit. Dates use YYYY-MM-DD.")
    if can_edit():
        upload=st.file_uploader("Upload CSV schedule",type=["csv"])
        if upload:
            try:
                incoming=pd.read_csv(upload)
                required={"task_name","start_date","end_date","planned_quantity","unit"}
                missing=required-set(incoming.columns)
                if missing: st.error("Missing: "+", ".join(sorted(missing)))
                else:
                    st.dataframe(incoming.head(),width="stretch",alt="Preview of schedule rows to import")
                    if st.button("Import schedule rows"):
                        for _,r in incoming.iterrows():
                            execute("""INSERT INTO tasks(project_id,task_name,work_package,location,start_date,end_date,planned_quantity,unit,weight,assigned_to)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",(project_id,str(r.task_name),str(r.get("work_package","")),str(r.get("location","")),
                            str(r.start_date),str(r.end_date),float(r.planned_quantity),str(r.unit),float(r.get("weight",1)),str(r.get("assigned_to","Imported"))))
                        st.success(f"Imported {len(incoming)} rows."); refresh()
            except Exception as ex: st.error(f"CSV could not be read: {ex}")

elif page == "Administration":
    st.write("Demo accounts are seeded locally. Change passwords before any real deployment.")
    users=query_df("SELECT username,full_name,role FROM users ORDER BY username")
    st.dataframe(users,width="stretch",hide_index=True,alt="Registered demo user accounts")
    if user["role"]=="Admin":
        st.subheader("Create project")
        with st.form("newproject"):
            code=st.text_input("Project code")
            name=st.text_input("Project name")
            loc=st.text_input("Location")
            manager=st.text_input("Project manager")
            start=st.date_input("Start date",date.today())
            finish=st.date_input("Target finish",date.today()+timedelta(days=120))
            if st.form_submit_button("Create project"):
                if not code or not name or finish<=start: st.error("Enter code, name and valid dates.")
                else:
                    execute("INSERT INTO projects(project_code,name,location,manager,start_date,end_date,status) VALUES(?,?,?,?,?,?,?)",
                            (code,name,loc,manager,start.isoformat(),finish.isoformat(),"Active"))
                    st.success("Project created."); refresh()
    st.info("Roles: Admin and Project Manager can manage schedules; Site Engineer can submit updates and evidence; Viewer has read-only access.")

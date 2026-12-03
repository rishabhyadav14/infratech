from datetime import date, datetime
import pandas as pd

def build_progress(tasks,updates,as_of=None):
    as_of=as_of or date.today()
    if tasks.empty:
        return pd.DataFrame(columns=list(tasks.columns)+["actual_qty","planned_pct","actual_pct","variance","status"])
    sums=updates.groupby("task_id").quantity_completed.sum().to_dict() if not updates.empty else {}
    rows=[]
    for _,t in tasks.iterrows():
        start=date.fromisoformat(str(t.start_date))
        finish=date.fromisoformat(str(t.end_date))
        duration=max((finish-start).days,1)
        if as_of<start: planned=0.
        elif as_of>=finish: planned=100.
        else: planned=(as_of-start).days/duration*100
        actual_qty=float(sums.get(int(t.id),0))
        actual=min(100.,actual_qty/max(float(t.planned_quantity),.0001)*100)
        variance=actual-planned
        if actual>=99.99: status="Completed"
        elif as_of>finish: status="Overdue"
        elif variance < -10: status="Delayed"
        elif variance < -3: status="At Risk"
        else: status="On Track"
        rows.append({**t.to_dict(),"actual_qty":actual_qty,"planned_pct":planned,"actual_pct":actual,"variance":variance,"status":status})
    return pd.DataFrame(rows)

def risk_label(row):
    return row.status

def forecast_delay(row,updates):
    u=updates[updates.task_id==row.id].copy()
    if len(u)<2: return "Insufficient history for a production-rate forecast"
    u["update_date"]=pd.to_datetime(u.update_date)
    u=u.sort_values("update_date")
    days=(u.update_date.iloc[-1]-u.update_date.iloc[0]).days
    if days<=0: return "Insufficient date span for a rate forecast"
    rate=u.quantity_completed.sum()/days
    remaining=max(float(row.planned_quantity)-float(row.actual_qty),0)
    if rate<=0: return "No positive recent production rate"
    eta=remaining/rate
    return f"Estimated {eta:.0f} calendar days to finish at recorded average rate"

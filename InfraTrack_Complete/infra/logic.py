from datetime import date
import pandas as pd

def build_progress(tasks,updates,as_of=None):
    as_of=as_of or date.today()
    if tasks.empty:
        return pd.DataFrame(columns=list(tasks.columns)+["actual_qty","planned_pct","actual_pct","variance"])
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
        rows.append({**t.to_dict(),"actual_qty":actual_qty,"planned_pct":planned,"actual_pct":actual,"variance":variance})
    return pd.DataFrame(rows)

import pandas as pd
from datetime import date
from infra.logic import build_progress

def test_progress_calculation():
    tasks=pd.DataFrame([{"id":1,"task_name":"Test","start_date":"2026-01-01","end_date":"2026-01-11",
                         "planned_quantity":100,"weight":1,"unit":"m","project_id":1}])
    updates=pd.DataFrame([{"task_id":1,"quantity_completed":40}])
    result=build_progress(tasks,updates,date(2026,1,6)).iloc[0]
    assert result.actual_pct == 40
    assert result.planned_pct == 50
    assert result.variance == -10
    assert "status" not in result.index

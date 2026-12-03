import pandas as pd

from infra.reports import make_pdf


def test_progress_report_works_without_rule_based_status_fields():
    project = {
        "name": "Demo project",
        "project_code": "DEMO-1",
        "location": "Test location",
    }
    progress = pd.DataFrame(
        [
            {
                "task_name": "Drain installation",
                "start_date": "2026-01-01",
                "end_date": "2026-01-10",
                "planned_quantity": 100,
                "unit": "m",
                "actual_qty": 40,
                "planned_pct": 50,
                "actual_pct": 40,
                "variance": -10,
            }
        ]
    )

    report = make_pdf(project, progress, pd.DataFrame())

    assert report.startswith(b"%PDF")

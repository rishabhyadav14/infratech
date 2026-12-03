import sqlite3

import pytest

import pandas as pd

import infra.agent as agent
from infra.agent import apply_site_update, run_react_agent, validate_site_update


def test_site_update_accepts_exact_150_percent_limit():
    validate_site_update(
        quantity=50,
        work_date="2026-01-01",
        planned_quantity=100,
        accepted_quantity=100,
    )


def test_site_update_rejects_quantity_above_limit_including_pending_proposals():
    with pytest.raises(ValueError, match="150%"):
        validate_site_update(
            quantity=1,
            work_date="2026-01-01",
            planned_quantity=100,
            accepted_quantity=149,
            pending_quantity=1,
        )


def test_site_update_rejects_invalid_work_date():
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        validate_site_update(
            quantity=1,
            work_date="tomorrow",
            planned_quantity=100,
            accepted_quantity=0,
        )


def test_site_update_rejects_non_finite_quantities():
    with pytest.raises(ValueError, match="finite"):
        validate_site_update(
            quantity=float("inf"),
            work_date="2026-01-01",
            planned_quantity=100,
            accepted_quantity=0,
        )


def test_react_agent_uses_project_tool_before_answering(monkeypatch):
    responses = [
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {"function": {"name": "get_project_snapshot", "arguments": {}}}
                ],
            }
        },
        {"message": {"content": "The project data shows one active activity.", "tool_calls": []}},
    ]
    requests = []

    def fake_chat(model, messages, tools):
        requests.append(messages)
        return responses.pop(0)

    monkeypatch.setattr(agent, "chat", fake_chat)
    monkeypatch.setattr(agent, "_project_snapshot", lambda project_id: {"activities": [{"id": 1}]})

    result = run_react_agent("Summarize this project.", 1, "Engineer")

    assert result.answer == "The project data shows one active activity."
    assert result.tools_used == ["Read live project data"]
    assert requests[1][-1]["role"] == "tool"


def test_react_agent_proposes_site_update_without_saving_it(monkeypatch):
    responses = [
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "propose_site_update",
                            "arguments": {
                                "task_id": 7,
                                "quantity_completed": 20,
                                "work_date": "2026-01-02",
                                "notes": "User-reported work.",
                            },
                        }
                    }
                ],
            }
        },
        {"message": {"content": "I prepared a proposal for review.", "tool_calls": []}},
    ]

    def fake_query_df(sql, params=()):
        if "SELECT id,task_name,planned_quantity" in sql:
            return pd.DataFrame([{"id": 7, "task_name": "Earthwork", "planned_quantity": 100}])
        return pd.DataFrame([{"quantity": 50}])

    monkeypatch.setattr(agent, "chat", lambda model, messages, tools: responses.pop(0))
    monkeypatch.setattr(agent, "query_df", fake_query_df)

    result = run_react_agent(
        "Record 20 cubic metres of work on 2026-01-02.",
        3,
        "Engineer",
        can_edit=True,
    )

    assert len(result.proposed_updates) == 1
    assert result.proposed_updates[0]["task_name"] == "Earthwork"
    assert result.proposed_updates[0]["quantity_completed"] == 20
    assert result.tools_used == ["Prepare a site-update proposal"]


def test_approved_site_update_is_saved_against_active_project(tmp_path, monkeypatch):
    database = tmp_path / "test.sqlite"
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """CREATE TABLE tasks(id INTEGER PRIMARY KEY,project_id INTEGER,planned_quantity REAL);
           CREATE TABLE updates(task_id INTEGER,quantity_completed REAL,update_date TEXT,notes TEXT,reported_by TEXT);
           INSERT INTO tasks VALUES(7,3,100);"""
    )
    connection.commit()
    connection.close()

    def connect_test_database():
        database_connection = sqlite3.connect(database)
        database_connection.row_factory = sqlite3.Row
        return database_connection

    monkeypatch.setattr(agent, "connect", connect_test_database)
    proposal = {
        "project_id": 3,
        "task_id": 7,
        "quantity_completed": 20,
        "work_date": "2026-01-02",
        "notes": "Verified site work.",
    }

    apply_site_update(proposal, project_id=3, reported_by="Admin")

    with sqlite3.connect(database) as saved:
        row = saved.execute(
            "SELECT quantity_completed,update_date,reported_by FROM updates"
        ).fetchone()
    assert row == (20.0, "2026-01-02", "Admin")

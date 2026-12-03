import sqlite3
from pathlib import Path
import hashlib, os
import streamlit as st

DB=Path(__file__).resolve().parent.parent/"infratrack.db"

def connect():
    c=sqlite3.connect(DB,check_same_thread=False)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,project_code TEXT UNIQUE,name TEXT,location TEXT,manager TEXT,start_date TEXT,end_date TEXT,status TEXT);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE,password_hash TEXT,full_name TEXT,role TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,task_name TEXT,work_package TEXT,location TEXT,start_date TEXT,end_date TEXT,planned_quantity REAL,unit TEXT,weight REAL DEFAULT 1,assigned_to TEXT);
        CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY,task_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,update_date TEXT,quantity_completed REAL,notes TEXT,reported_by TEXT);
        CREATE TABLE IF NOT EXISTS dependencies(id INTEGER PRIMARY KEY,predecessor_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,successor_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,UNIQUE(predecessor_id,successor_id));
        CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY,task_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,file_name TEXT,stored_name TEXT,description TEXT,uploaded_by TEXT,uploaded_at TEXT);
        CREATE TABLE IF NOT EXISTS evidence_chunks(
            id INTEGER PRIMARY KEY,
            evidence_id INTEGER NOT NULL REFERENCES evidence(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            chunk_text TEXT NOT NULL,
            embedding_json TEXT NOT NULL,
            embedding_model TEXT NOT NULL,
            UNIQUE(evidence_id,chunk_index)
        );
        """)
        c.commit()

def hash_pw(p): return hashlib.sha256(p.encode()).hexdigest()

def seed_demo():
    from datetime import date,timedelta
    with connect() as c:
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0]==0:
            for u,p,n,r in [
                ("admin","Admin123!","Project Administrator","Admin"),
                ("manager","Manager123!","Demo Project Manager","Project Manager"),
                ("engineer","Engineer123!","Site Engineer","Site Engineer"),
                ("viewer","Viewer123!","Read-only Viewer","Viewer")]:
                c.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,?)",(u,hash_pw(p),n,r))
        if c.execute("SELECT COUNT(*) FROM projects").fetchone()[0]==0:
            today=date.today()
            c.execute("INSERT INTO projects(project_code,name,location,manager,start_date,end_date,status) VALUES(?,?,?,?,?,?,?)",
                      ("INFRA-001","Highway Expansion Demonstration","Punjab, India","Demo Project Manager",today.isoformat(),(today+timedelta(days=90)).isoformat(),"Active"))
            pid=c.execute("SELECT id FROM projects LIMIT 1").fetchone()[0]
            data=[
            ("Site survey","Pre-construction","Chainage 0+000",today-timedelta(days=15),today-timedelta(days=8),100,"%",1,"Survey Team"),
            ("Earth excavation","Earthworks","Zone A",today-timedelta(days=8),today+timedelta(days=10),600,"m³",1.5,"Civil Team"),
            ("Sub-base preparation","Road works","Zone A",today+timedelta(days=5),today+timedelta(days=20),400,"m³",1.2,"Road Team"),
            ("Culvert construction","Structures","Zone B",today-timedelta(days=3),today+timedelta(days=25),3,"nos",2,"Structure Team"),
            ("Drain installation","Utilities","Zone C",today+timedelta(days=12),today+timedelta(days=35),250,"m",1,"Utility Team"),
            ("Asphalt laying","Road works","Zone A",today+timedelta(days=30),today+timedelta(days=50),1200,"tonnes",2,"Paving Team")]
            ids=[]
            for x in data:
                cur=c.execute("""INSERT INTO tasks(project_id,task_name,work_package,location,start_date,end_date,planned_quantity,unit,weight,assigned_to)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",(pid,x[0],x[1],x[2],x[3].isoformat(),x[4].isoformat(),x[5],x[6],x[7],x[8]))
                ids.append(cur.lastrowid)
            for tid,dt,q,n in [(ids[0],today-timedelta(days=12),40,"Survey completed in north segment"),
                               (ids[0],today-timedelta(days=9),60,"Survey completed in south segment"),
                               (ids[1],today-timedelta(days=5),80,"Initial excavation"),
                               (ids[1],today-timedelta(days=2),95,"Rocky soil slowed output"),
                               (ids[3],today-timedelta(days=1),0.5,"Rebar and shuttering progress")]:
                c.execute("INSERT INTO updates(task_id,update_date,quantity_completed,notes,reported_by) VALUES(?,?,?,?,?)",
                          (tid,dt.isoformat(),q,n,"Demo Site Engineer"))
            c.execute("INSERT INTO dependencies(predecessor_id,successor_id) VALUES(?,?)",(ids[1],ids[2]))
            c.execute("INSERT INTO dependencies(predecessor_id,successor_id) VALUES(?,?)",(ids[2],ids[5]))
        c.commit()

def query_df(sql,params=()):
    import pandas as pd
    with connect() as c: return pd.read_sql_query(sql,c,params=params)

def execute(sql,params=()):
    with connect() as c:
        cur=c.execute(sql,params); c.commit(); return cur.lastrowid

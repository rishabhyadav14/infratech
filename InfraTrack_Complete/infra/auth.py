import streamlit as st
from infra.db import connect, hash_pw

def login_panel():
    st.subheader("Sign in to the demo workspace")
    with st.form("login"):
        username=st.text_input("Username")
        password=st.text_input("Password",type="password")
        submitted=st.form_submit_button("Sign in",type="primary")
    if submitted:
        with connect() as c:
            row=c.execute("SELECT username,full_name,role FROM users WHERE username=? AND password_hash=?",
                          (username,hash_pw(password))).fetchone()
        if row:
            st.session_state.user={"username":row["username"],"name":row["full_name"],"role":row["role"]}
            st.rerun()
        else: st.error("Incorrect username or password.")
    st.info("Demo logins: admin / Admin123! · manager / Manager123! · engineer / Engineer123! · viewer / Viewer123!")

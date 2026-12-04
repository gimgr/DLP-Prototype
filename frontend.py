import streamlit as st
from userdatabase import create_user
from userdatabase import verify_user
from userdatabase import (
    get_all_users,
    update_user_role,
    delete_user)
import re
import eventlog as audit
import filestorage as files

# ---------------------
# Password requirements
# ---------------------
def validate_password(password):
    errors = []

    if len(password) < 12:
        errors.append("Password must be at least 12 characters long.")

    if not re.search(r"[A-Z]", password):
        errors.append("Password must contain at least one uppercase letter.")

    if not re.search(r"[a-z]", password):
        errors.append("Password must contain at least one lowercase letter.")

    if not re.search(r"\d", password):
        errors.append("Password must contain at least one number.")

    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        errors.append("Password must contain at least one special character.")

    return errors


# -------------
# Session State
# -------------
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if "username" not in st.session_state:
    st.session_state.username = ""

if "password" not in st.session_state:
    st.session_state.password = ""

if "current_user" not in st.session_state:
    st.session_state.current_user = ""

if "role" not in st.session_state:
    st.session_state.role = ""


# --------------
# Authentication
# --------------
def login():
    username = st.session_state.username
    role = verify_user(
        username,
        st.session_state.password
    )

    if role:
        st.session_state.logged_in = True
        st.session_state.role = role
        st.session_state.current_user = username
        audit.login(username, True, role=role)

        st.rerun()

    else:
        audit.login(username, False, reason="Invalid username or password")
        st.error("Invalid username or password.")


def logout():
    audit.logout(st.session_state.current_user, role=st.session_state.role)
    st.session_state.logged_in = False
    st.rerun()


# --------------
# Page Functions
# --------------
def home():
    st.title("Home")
    st.header("Welcome to the rough draft frontend. Things are a little rough but this serves as a stepping point")
    st.image(
        "logo.webp",
        width=500
    )

# Upload and interact with files based on user role
def labels():
    st.title("Sensitivity Labels")
    user = st.session_state.current_user
    role = st.session_state.role
    is_admin = role == "Administrator"

    with st.form("upload_form", clear_on_submit=True):
        uploads = st.file_uploader("Upload files", accept_multiple_files=True)
        submitted = st.form_submit_button("Upload")

    if submitted and uploads:
        for upload in uploads:
            files.add_file(upload.name, upload.getvalue(), user)
            audit.log_event(
                "FILE_UPLOAD", user, target=upload.name, role=role, sensitivity=files.DEFAULT)
        st.success(f"Uploaded {upload.name}.")
    st.divider()

    all_files = files.list_files()
    if not all_files:
        st.info("No files to show.")
        return

    if is_admin:
        st.caption("Change file sensitivities below.")
    else:
        st.caption("Files are shown based on your role.")

    h_name, h_label, *_ = st.columns([3, 2, 1, 1, 1, 1])
    h_name.write("File")
    h_label.write("Sensitivity")

    for f in all_files:
        file_id, name, label = f["id"], f["filename"], f["sensitivity"]
        allowed = files.allow_access(role, label)

        c_name, c_label, c_set, c_open, c_export, c_delete = st.columns([3, 2, 1, 1, 1, 1])
        c_name.write(name)

        if is_admin:
            options = files.ALL_LABELS
            new_label = c_label.selectbox(
                "Label",
                options,
                index=options.index(label) if label in options else 0,
                key = f"label_{file_id}",
                label_visibility = "collapsed"
            )
            if c_set.button("Set", key = f"set_{file_id}", disabled = (new_label == label)):
                files.set_sensitivity(file_id, new_label)
                audit.log_event(
                    "LABEL_CHANGE", user, target=name, role=role, sensitivity=new_label, details={"old label": label, "new label": new_label}
                )
                st.rerun()
        else:
            c_label.write(label)

        if c_open.button("Open", key = f"open_{file_id}"):
            audit.file_access(user, name, allowed=allowed, role=role, sensitivity=label)
            if allowed:
                data = files.read_file(file_id)
                try:
                    st.code(data.decode("utf-8")[:5000])
                except UnicodeDecodeError:
                    st.info("Preview not available.")
            else:
                st.error("Access Denied.")
        
        if c_delete.button("Delete", key = f"delete_{file_id}"):
            audit.file_delete(user, name, allowed=allowed, role=role, sensitivity=label)
            if allowed:
                files.delete_file(file_id)
                st.rerun()
            else:
                st.error("Access Denied.")

def roles():
    st.title("User Roles")

    # Only administrators may manage users
    if st.session_state.role != "Administrator":
        st.error("Access Denied")
        return

    users = get_all_users()

    for user in users:
        user_id, username, role = user
        col1, col2, col3, col4 = st.columns([3,2,2,1])

        with col1:
            st.write(username)

        with col2:
            new_role = st.selectbox(
                "Role",
                ["User", "Manager", "Administrator"],
                index=["User","Manager","Administrator"].index(role),
                key=f"role_{user_id}"
            )
        
        with col3:
            if st.button(
                "Update",
                key=f"update_{user_id}"
            ):
                update_user_role(user_id, new_role)
                audit.role_change(
                    st.session_state.current_user,
                    username,
                    role,
                    new_role,
                    role=st.session_state.role
                )
                st.rerun()

        with col4:
            # Prevent deleting yourself
            if username not in ("admin", st.session_state.username):
                if st.button(
                    "Delete",
                    key=f"delete_{user_id}"
                ):
                    delete_user(user_id)
                    audit.user_deleted(
                        st.session_state.current_user,
                        username,
                        role=st.session_state.role
                    )
                    st.rerun()

def assignments():
    st.title("Assignments")

def log():
    st.title("Activity Log")
    ok, bad_id = audit.verify_integrity()
    if ok:
        st.success("Integrity has been verified. Log has not been tampered with.")
    else:
        st.error(f"Event ID {bad_id} has been tampered with.")

    st.dataframe(audit.get_events(), use_container_width=True)

def settings():
    st.title("Settings")




if not st.session_state.logged_in:
# -----
# Login
# -----
    option = st.radio(
        "",
        ["Login", "Create Account"]
    )

    if option == "Login":

        st.text_input("Username", key="username")
        st.text_input("Password", type="password", key="password")

        st.button("Login", on_click=login)

    else:
# -----------------
# New user creation
#------------------
        new_username = st.text_input("Username")

        new_password = st.text_input(
            "Password",
            type="password"
        )

        confirm = st.text_input(
            "Confirm Password",
            type="password"
        )

        role = "User"

        if st.button("Create Account"):

            if new_password != confirm:
                st.error("Passwords do not match.")

            else:
                password_errors = validate_password(new_password)

                if password_errors:
                    for error in password_errors:
                        st.error(error)

                elif create_user(new_username, new_password, role):
                    audit.user_created(new_username, role=role)
                    st.success("Account created!")

                else:
                    st.error("Username already exists.")

else:
# -------------
# Sidebar pages
# -------------
    st.sidebar.title("Navigation")

    page = st.sidebar.radio(
        "Go to",
        [
            "Home",
            "Sensitivity Labels",
            "User Roles",
            "Assignment",
            "Activity Logs",
            "Settings",
        ],
    )

    st.sidebar.button("Log Out", on_click=logout)


# ----------------
# Function calling
# ----------------
    if page == "Home":
        home()

    elif page == "Sensitivity Labels":
        labels()

    elif page == "User Roles":
        roles()

    elif page == "Assignment":
        assignments()

    elif page == "Activity Logs":
        log()

    elif page == "Settings":
        settings()
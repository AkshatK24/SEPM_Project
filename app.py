from flask import Flask, render_template, request, redirect, flash, url_for, jsonify
import sqlite3
from datetime import datetime

app = Flask(__name__)
app.secret_key = "your-secret-key-here-change-in-production"

# ---------- DATABASE CONNECTION ----------
def get_db():
    conn = sqlite3.connect("database.db")
    conn.row_factory = sqlite3.Row
    return conn

# ---------- DASHBOARD ----------
@app.route("/")
def dashboard():
    conn = get_db()
    
    stats = {
        "projects": conn.execute("SELECT COUNT(*) as count FROM projects").fetchone()['count'],
        "requirements": conn.execute("SELECT COUNT(*) as count FROM requirements").fetchone()['count'],
        "tasks": conn.execute("SELECT COUNT(*) as count FROM tasks").fetchone()['count'],
        "tests": conn.execute("SELECT COUNT(*) as count FROM test_cases").fetchone()['count'],
        "defects": conn.execute("SELECT COUNT(*) as count FROM defects").fetchone()['count']
    }
    
    # Get recent projects
    recent_projects = conn.execute(
        "SELECT * FROM projects ORDER BY id DESC LIMIT 5"
    ).fetchall()
    
    # Get task status breakdown
    task_stats = conn.execute("""
        SELECT status, COUNT(*) as count 
        FROM tasks 
        GROUP BY status
    """).fetchall()
    
    # Get defect severity breakdown
    defect_stats = conn.execute("""
        SELECT severity, COUNT(*) as count 
        FROM defects 
        GROUP BY severity
    """).fetchall()
    
    conn.close()
    
    return render_template(
        "dashboard.html", 
        stats=stats,
        recent_projects=recent_projects,
        task_stats=task_stats,
        defect_stats=defect_stats
    )

# ---------- PROJECTS ----------
@app.route("/projects", methods=["GET", "POST"])
def projects():
    conn = get_db()
    
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        client_name = request.form.get("client_name", "").strip()
        
        if not name:
            flash("Project name is required!", "error")
        else:
            conn.execute(
                "INSERT INTO projects (name, description, client_name, created_at) VALUES (?, ?, ?, ?)",
                (name, description, client_name, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash(f"Project '{name}' created successfully!", "success")
        
        return redirect(url_for("projects"))
    
    projects = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
    
    # Get requirement count for each project
    project_data = []
    for project in projects:
        req_count = conn.execute(
            "SELECT COUNT(*) as count FROM requirements WHERE project_id=?", 
            (project['id'],)
        ).fetchone()['count']
        
        # Get completion status
        total_tests = conn.execute("""
            SELECT COUNT(*) as count FROM test_cases 
            WHERE requirement_id IN (SELECT id FROM requirements WHERE project_id=?)
        """, (project['id'],)).fetchone()['count']
        
        passed_tests = conn.execute("""
            SELECT COUNT(*) as count FROM test_cases 
            WHERE status='PASS' AND requirement_id IN (SELECT id FROM requirements WHERE project_id=?)
        """, (project['id'],)).fetchone()['count']
        
        pass_rate = round((passed_tests / total_tests * 100) if total_tests > 0 else 0, 1)
        
        project_data.append({
            'project': project,
            'req_count': req_count,
            'total_tests': total_tests,
            'passed_tests': passed_tests,
            'pass_rate': pass_rate
        })
    
    conn.close()
    
    return render_template("projects.html", project_data=project_data)

# ---------- DELETE PROJECT (CASCADE CLEANUP) ----------
@app.route("/delete/project/<int:pid>")
def delete_project(pid):
    conn = get_db()
    
    # Get project name for flash message
    project = conn.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
    
    if not project:
        flash("Project not found!", "error")
        return redirect(url_for("projects"))
    
    # Delete defects
    conn.execute("""
        DELETE FROM defects
        WHERE test_case_id IN (
            SELECT id FROM test_cases
            WHERE requirement_id IN (
                SELECT id FROM requirements WHERE project_id=?
            )
        )
    """, (pid,))

    # Delete test cases
    conn.execute("""
        DELETE FROM test_cases
        WHERE requirement_id IN (
            SELECT id FROM requirements WHERE project_id=?
        )
    """, (pid,))

    # Delete tasks
    conn.execute("""
        DELETE FROM tasks
        WHERE requirement_id IN (
            SELECT id FROM requirements WHERE project_id=?
        )
    """, (pid,))

    # Delete changes
    conn.execute("""
        DELETE FROM changes
        WHERE requirement_id IN (
            SELECT id FROM requirements WHERE project_id=?
        )
    """, (pid,))

    # Delete requirements
    conn.execute("DELETE FROM requirements WHERE project_id=?", (pid,))

    # Delete releases
    conn.execute("DELETE FROM releases WHERE project_id=?", (pid,))

    # Finally delete project
    conn.execute("DELETE FROM projects WHERE id=?", (pid,))

    conn.commit()
    conn.close()
    
    flash(f"Project '{project['name']}' deleted successfully!", "success")
    return redirect(url_for("projects"))

# ---------- REQUIREMENTS ----------
@app.route("/requirements/<int:pid>", methods=["GET", "POST"])
def requirements(pid):
    conn = get_db()
    
    # Get project info
    project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not project:
        flash("Project not found!", "error")
        return redirect(url_for("projects"))
    
    if request.method == "POST":
        description = request.form.get("description", "").strip()
        priority = request.form.get("priority", "Medium")
        
        if not description:
            flash("Requirement description is required!", "error")
        else:
            conn.execute(
                "INSERT INTO requirements (project_id, description, priority, created_at) VALUES (?, ?, ?, ?)",
                (pid, description, priority, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Requirement added successfully!", "success")
        
        return redirect(url_for("requirements", pid=pid))
    
    reqs = conn.execute(
        "SELECT * FROM requirements WHERE project_id=? ORDER BY id DESC", (pid,)
    ).fetchall()

    task_count = conn.execute("""
        SELECT COUNT(*) as count FROM tasks WHERE requirement_id IN
        (SELECT id FROM requirements WHERE project_id=?)
    """, (pid,)).fetchone()['count']

    test_count = conn.execute("""
        SELECT COUNT(*) as count FROM test_cases WHERE requirement_id IN
        (SELECT id FROM requirements WHERE project_id=?)
    """, (pid,)).fetchone()['count']

    defect_count = conn.execute("""
        SELECT COUNT(*) as count FROM defects WHERE test_case_id IN
        (SELECT id FROM test_cases WHERE requirement_id IN
        (SELECT id FROM requirements WHERE project_id=?))
    """, (pid,)).fetchone()['count']
    
    conn.close()

    return render_template(
        "requirements.html",
        project=project,
        reqs=reqs,
        pid=pid,
        req_count=len(reqs),
        task_count=task_count,
        test_count=test_count,
        defect_count=defect_count
    )

# ---------- DELETE REQUIREMENT ----------
@app.route("/delete/requirement/<int:rid>/<int:pid>")
def delete_requirement(rid, pid):
    conn = get_db()
    
    # Delete associated data first
    conn.execute("""
        DELETE FROM defects WHERE test_case_id IN 
        (SELECT id FROM test_cases WHERE requirement_id=?)
    """, (rid,))
    
    conn.execute("DELETE FROM test_cases WHERE requirement_id=?", (rid,))
    conn.execute("DELETE FROM tasks WHERE requirement_id=?", (rid,))
    conn.execute("DELETE FROM changes WHERE requirement_id=?", (rid,))
    conn.execute("DELETE FROM requirements WHERE id=?", (rid,))
    
    conn.commit()
    conn.close()
    
    flash("Requirement deleted successfully!", "success")
    return redirect(url_for("requirements", pid=pid))

# ---------- TASKS ----------
@app.route("/tasks/<int:rid>", methods=["GET", "POST"])
def tasks(rid):
    conn = get_db()
    
    # Get requirement and project info
    requirement = conn.execute(
        "SELECT r.*, p.name as project_name, p.id as project_id FROM requirements r JOIN projects p ON r.project_id = p.id WHERE r.id=?", 
        (rid,)
    ).fetchone()
    
    if not requirement:
        flash("Requirement not found!", "error")
        return redirect(url_for("projects"))
    
    if request.method == "POST":
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "To Do")
        assignee = request.form.get("assignee", "").strip()
        
        if not description:
            flash("Task description is required!", "error")
        else:
            conn.execute(
                "INSERT INTO tasks (requirement_id, description, status, assignee, created_at) VALUES (?, ?, ?, ?, ?)",
                (rid, description, status, assignee, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Task added successfully!", "success")
        
        return redirect(url_for("tasks", rid=rid))
    
    tasks = conn.execute(
        "SELECT * FROM tasks WHERE requirement_id=? ORDER BY id DESC", (rid,)
    ).fetchall()
    
    conn.close()

    return render_template("tasks.html", tasks=tasks, requirement=requirement, rid=rid)

# ---------- UPDATE TASK STATUS ----------
@app.route("/update/task/<int:tid>/<int:rid>", methods=["POST"])
def update_task_status(tid, rid):
    conn = get_db()
    status = request.form.get("status")
    
    conn.execute("UPDATE tasks SET status=? WHERE id=?", (status, tid))
    conn.commit()
    conn.close()
    
    flash("Task status updated!", "success")
    return redirect(url_for("tasks", rid=rid))

# ---------- DELETE TASK ----------
@app.route("/delete/task/<int:tid>/<int:rid>")
def delete_task(tid, rid):
    conn = get_db()
    conn.execute("DELETE FROM tasks WHERE id=?", (tid,))
    conn.commit()
    conn.close()
    
    flash("Task deleted successfully!", "success")
    return redirect(url_for("tasks", rid=rid))

# ---------- TEST CASES ----------
@app.route("/tests/<int:rid>", methods=["GET", "POST"])
def tests(rid):
    conn = get_db()
    
    # Get requirement and project info
    requirement = conn.execute(
        "SELECT r.*, p.name as project_name, p.id as project_id FROM requirements r JOIN projects p ON r.project_id = p.id WHERE r.id=?", 
        (rid,)
    ).fetchone()
    
    if not requirement:
        flash("Requirement not found!", "error")
        return redirect(url_for("projects"))

    # Add test
    if request.method == "POST" and "add_test" in request.form:
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "FAIL")
        
        if not description:
            flash("Test description is required!", "error")
        else:
            conn.execute(
                "INSERT INTO test_cases (requirement_id, description, status, created_at) VALUES (?, ?, ?, ?)",
                (rid, description, status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Test case added successfully!", "success")
        
        return redirect(url_for("tests", rid=rid))

    # Toggle test
    if request.method == "POST" and "toggle_test" in request.form:
        tid = request.form["test_id"]
        current = conn.execute(
            "SELECT status FROM test_cases WHERE id=?", (tid,)
        ).fetchone()['status']
        new_status = "PASS" if current == "FAIL" else "FAIL"
        conn.execute(
            "UPDATE test_cases SET status=? WHERE id=?",
            (new_status, tid)
        )
        conn.commit()
        flash("Test status toggled!", "success")
        return redirect(url_for("tests", rid=rid))

    tests = conn.execute(
        "SELECT * FROM test_cases WHERE requirement_id=? ORDER BY id DESC", (rid,)
    ).fetchall()
    
    # Get defect count for each test
    test_data = []
    for test in tests:
        defect_count = conn.execute(
            "SELECT COUNT(*) as count FROM defects WHERE test_case_id=?",
            (test['id'],)
        ).fetchone()['count']
        test_data.append({
            'test': test,
            'defect_count': defect_count
        })
    
    conn.close()

    return render_template("tests.html", test_data=test_data, requirement=requirement, rid=rid)

# ---------- DELETE TEST ----------
@app.route("/delete/test/<int:tid>/<int:rid>")
def delete_test(tid, rid):
    conn = get_db()
    
    # Delete associated defects first
    conn.execute("DELETE FROM defects WHERE test_case_id=?", (tid,))
    conn.execute("DELETE FROM test_cases WHERE id=?", (tid,))
    
    conn.commit()
    conn.close()
    
    flash("Test case deleted successfully!", "success")
    return redirect(url_for("tests", rid=rid))

# ---------- DEFECTS ----------
@app.route("/defects/<int:tid>", methods=["GET", "POST"])
def defects(tid):
    conn = get_db()
    
    # Get test case and related info
    test_case = conn.execute("""
        SELECT tc.*, r.description as req_description, p.name as project_name, p.id as project_id, r.id as requirement_id
        FROM test_cases tc
        JOIN requirements r ON tc.requirement_id = r.id
        JOIN projects p ON r.project_id = p.id
        WHERE tc.id=?
    """, (tid,)).fetchone()
    
    if not test_case:
        flash("Test case not found!", "error")
        return redirect(url_for("projects"))
    
    if request.method == "POST":
        description = request.form.get("description", "").strip()
        severity = request.form.get("severity", "Medium")
        status = request.form.get("status", "Open")
        
        if not description:
            flash("Defect description is required!", "error")
        else:
            conn.execute(
                "INSERT INTO defects (test_case_id, description, severity, status, created_at) VALUES (?, ?, ?, ?, ?)",
                (tid, description, severity, status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Defect logged successfully!", "success")
        
        return redirect(url_for("defects", tid=tid))
    
    defects = conn.execute(
        "SELECT * FROM defects WHERE test_case_id=? ORDER BY id DESC", (tid,)
    ).fetchall()
    
    conn.close()

    return render_template("defects.html", defects=defects, test_case=test_case, tid=tid)

# ---------- UPDATE DEFECT STATUS ----------
@app.route("/update/defect/<int:did>/<int:tid>", methods=["POST"])
def update_defect_status(did, tid):
    conn = get_db()
    status = request.form.get("status")
    
    conn.execute("UPDATE defects SET status=? WHERE id=?", (status, did))
    conn.commit()
    conn.close()
    
    flash("Defect status updated!", "success")
    return redirect(url_for("defects", tid=tid))

# ---------- DELETE DEFECT ----------
@app.route("/delete/defect/<int:did>/<int:tid>")
def delete_defect(did, tid):
    conn = get_db()
    conn.execute("DELETE FROM defects WHERE id=?", (did,))
    conn.commit()
    conn.close()
    
    flash("Defect deleted successfully!", "success")
    return redirect(url_for("defects", tid=tid))

# ---------- RELEASES ----------
@app.route("/releases/<int:pid>", methods=["GET", "POST"])
def releases(pid):
    conn = get_db()
    
    # Get project info
    project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not project:
        flash("Project not found!", "error")
        return redirect(url_for("projects"))
    
    if request.method == "POST":
        version = request.form.get("version", "").strip()
        release_date = request.form.get("release_date", "").strip()
        notes = request.form.get("notes", "").strip()
        
        if not version:
            flash("Version number is required!", "error")
        else:
            conn.execute(
                "INSERT INTO releases (project_id, version, release_date, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (pid, version, release_date, notes, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Release added successfully!", "success")
        
        return redirect(url_for("releases", pid=pid))
    
    releases = conn.execute(
        "SELECT * FROM releases WHERE project_id=? ORDER BY id DESC", (pid,)
    ).fetchall()
    
    conn.close()

    return render_template("releases.html", releases=releases, project=project, pid=pid)

# ---------- DELETE RELEASE ----------
@app.route("/delete/release/<int:rel_id>/<int:pid>")
def delete_release(rel_id, pid):
    conn = get_db()
    conn.execute("DELETE FROM releases WHERE id=?", (rel_id,))
    conn.commit()
    conn.close()
    
    flash("Release deleted successfully!", "success")
    return redirect(url_for("releases", pid=pid))

# ---------- CHANGES ----------
@app.route("/changes/<int:rid>", methods=["GET", "POST"])
def changes(rid):
    conn = get_db()
    
    # Get requirement and project info
    requirement = conn.execute(
        "SELECT r.*, p.name as project_name, p.id as project_id FROM requirements r JOIN projects p ON r.project_id = p.id WHERE r.id=?", 
        (rid,)
    ).fetchone()
    
    if not requirement:
        flash("Requirement not found!", "error")
        return redirect(url_for("projects"))
    
    if request.method == "POST":
        description = request.form.get("description", "").strip()
        impact = request.form.get("impact", "Low")
        status = request.form.get("status", "Pending")
        
        if not description:
            flash("Change description is required!", "error")
        else:
            conn.execute(
                "INSERT INTO changes (requirement_id, description, impact, status, created_at) VALUES (?, ?, ?, ?, ?)",
                (rid, description, impact, status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            )
            conn.commit()
            flash("Change request added successfully!", "success")
        
        return redirect(url_for("changes", rid=rid))
    
    changes = conn.execute(
        "SELECT * FROM changes WHERE requirement_id=? ORDER BY id DESC", (rid,)
    ).fetchall()
    
    conn.close()

    return render_template("changes.html", changes=changes, requirement=requirement, rid=rid)

# ---------- UPDATE CHANGE STATUS ----------
@app.route("/update/change/<int:cid>/<int:rid>", methods=["POST"])
def update_change_status(cid, rid):
    conn = get_db()
    status = request.form.get("status")
    
    conn.execute("UPDATE changes SET status=? WHERE id=?", (status, cid))
    conn.commit()
    conn.close()
    
    flash("Change status updated!", "success")
    return redirect(url_for("changes", rid=rid))

# ---------- DELETE CHANGE ----------
@app.route("/delete/change/<int:cid>/<int:rid>")
def delete_change(cid, rid):
    conn = get_db()
    conn.execute("DELETE FROM changes WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    
    flash("Change request deleted successfully!", "success")
    return redirect(url_for("changes", rid=rid))

# ---------- RUN ----------
if __name__ == "__main__":
    app.run(debug=True)
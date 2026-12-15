"""Enterprise HR Operations: Workforce Requests, Performance, Training, Lifecycle, Assets, Help Desk & Knowledge Base."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    AssetItem,
    Employee,
    EmployeeLifecycleEvent,
    HelpDeskTicket,
    KnowledgeArticle,
    PerformanceReview,
    TrainingAssignment,
    TrainingProgram,
    WorkforceRequest,
)
from app.time_utils import utc_now
from app.utils.audit_service import log_audit

enterprise_bp = Blueprint("enterprise", __name__, url_prefix="/enterprise")


def _current_employee():
    if not current_user.is_authenticated:
        return None
    return Employee.query.filter_by(user_id=current_user.id).first()


# ── 1. Workforce Requests (Overtime, WFH, Shift Swap, Timesheets) ────────────

@enterprise_bp.route("/workforce-requests", methods=["GET", "POST"])
@login_required
def workforce_requests():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin or current_user.is_supervisor

    if request.method == "POST":
        req_type = (request.form.get("request_type") or "overtime").strip().lower()
        if req_type not in ("overtime", "wfh", "shift_swap", "timesheet"):
            req_type = "overtime"
        req_date_str = (request.form.get("request_date") or "").strip()
        try:
            req_date = date.fromisoformat(req_date_str) if req_date_str else date.today()
        except ValueError:
            req_date = date.today()
        try:
            hours = max(0.0, min(24.0, float(request.form.get("hours") or 0)))
        except (TypeError, ValueError):
            hours = 0.0
        details = (request.form.get("details") or "").strip()

        target_emp_id = request.form.get("employee_id", type=int)
        if not is_mgr or not target_emp_id:
            target_emp_id = emp.id if emp else None

        if not target_emp_id or not details:
            flash("Employee and request details are required.", "danger")
            return redirect(url_for("enterprise.workforce_requests"))

        item = WorkforceRequest(
            employee_id=target_emp_id,
            request_type=req_type,
            request_date=req_date,
            hours=hours,
            details=details,
            status="Pending",
        )
        db.session.add(item)
        db.session.commit()
        log_audit("Create", "Workforce Request", f"Submitted {req_type} request for {req_date}", affected_record_id=item.id)
        flash("Workforce request submitted.", "success")
        return redirect(url_for("enterprise.workforce_requests"))

    if is_mgr:
        items = WorkforceRequest.query.order_by(WorkforceRequest.created_at.desc()).limit(100).all()
    elif emp:
        items = WorkforceRequest.query.filter_by(employee_id=emp.id).order_by(WorkforceRequest.created_at.desc()).all()
    else:
        items = []

    employees = Employee.query.order_by(Employee.full_name.asc()).all() if is_mgr else ([emp] if emp else [])
    return render_template("enterprise/workforce_requests.html", items=items, employees=employees, is_mgr=is_mgr)


@enterprise_bp.route("/workforce-requests/<int:req_id>/review", methods=["POST"])
@login_required
def review_workforce_request(req_id):
    if not (current_user.is_hr_or_admin or current_user.is_supervisor):
        abort(403)
    item = db.session.get(WorkforceRequest, req_id)
    if not item:
        abort(404)
    decision = (request.form.get("decision") or "").strip().capitalize()
    if decision not in ("Approved", "Rejected"):
        flash("Invalid review decision.", "danger")
        return redirect(url_for("enterprise.workforce_requests"))
    item.status = decision
    item.reviewed_by = current_user.id
    item.review_note = (request.form.get("review_note") or "").strip()[:255] or None
    db.session.commit()
    log_audit(decision, "Workforce Request", f"{decision} {item.request_type} request #{item.id}", affected_record_id=item.id)
    flash(f"Request marked {decision}.", "success")
    return redirect(url_for("enterprise.workforce_requests"))


# ── 2. Performance Reviews & Goals ───────────────────────────────────────────

@enterprise_bp.route("/performance", methods=["GET", "POST"])
@login_required
def performance_list():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin or current_user.is_supervisor

    if request.method == "POST":
        if not is_mgr:
            abort(403)
        target_emp_id = request.form.get("employee_id", type=int)
        period = (request.form.get("review_period") or "").strip()
        goal = (request.form.get("goal_title") or "").strip()
        try:
            kpi_score = max(0.0, min(100.0, float(request.form.get("kpi_score") or 0)))
        except (TypeError, ValueError):
            kpi_score = 0.0
        try:
            rating = max(1, min(5, int(request.form.get("rating") or 3)))
        except (TypeError, ValueError):
            rating = 3
        feedback = (request.form.get("feedback") or "").strip()

        if not target_emp_id or not period or not goal:
            flash("Employee, review period, and goal title are required.", "danger")
            return redirect(url_for("enterprise.performance_list"))

        rev = PerformanceReview(
            employee_id=target_emp_id,
            reviewer_id=current_user.id,
            review_period=period[:60],
            goal_title=goal[:200],
            kpi_score=kpi_score,
            rating=rating,
            feedback=feedback,
            status="In Review",
        )
        db.session.add(rev)
        db.session.commit()
        log_audit("Create", "Performance", f"Created review '{goal}' for employee #{target_emp_id}", affected_record_id=rev.id)
        flash("Performance goal/review saved.", "success")
        return redirect(url_for("enterprise.performance_list"))

    if is_mgr:
        reviews = PerformanceReview.query.order_by(PerformanceReview.created_at.desc()).limit(100).all()
    elif emp:
        reviews = PerformanceReview.query.filter_by(employee_id=emp.id).order_by(PerformanceReview.created_at.desc()).all()
    else:
        reviews = []
    employees = Employee.query.order_by(Employee.full_name.asc()).all() if is_mgr else []
    return render_template("enterprise/performance.html", reviews=reviews, employees=employees, is_mgr=is_mgr)


@enterprise_bp.route("/performance/<int:rev_id>/status", methods=["POST"])
@login_required
def update_performance_status(rev_id):
    if not (current_user.is_hr_or_admin or current_user.is_supervisor):
        abort(403)
    rev = db.session.get(PerformanceReview, rev_id)
    if not rev:
        abort(404)
    new_status = (request.form.get("status") or "Completed").strip()
    if new_status not in ("Draft", "In Review", "Completed"):
        new_status = "Completed"
    rev.status = new_status
    db.session.commit()
    log_audit("Update", "Performance", f"Updated review #{rev.id} status to {new_status}", affected_record_id=rev.id)
    flash(f"Review marked {new_status}.", "success")
    return redirect(url_for("enterprise.performance_list"))


# ── 3. Training & Certifications ─────────────────────────────────────────────

@enterprise_bp.route("/training", methods=["GET", "POST"])
@login_required
def training_list():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin

    if request.method == "POST":
        if not is_mgr:
            abort(403)
        title = (request.form.get("title") or "").strip()
        trainer = (request.form.get("trainer_name") or "").strip()
        cert = (request.form.get("certification_name") or "").strip()
        desc = (request.form.get("description") or "").strip()
        if not title:
            flash("Program title is required.", "danger")
            return redirect(url_for("enterprise.training_list"))
        prog = TrainingProgram(
            title=title[:160],
            trainer_name=trainer[:120] or None,
            certification_name=cert[:160] or None,
            description=desc or None,
            created_by=current_user.id,
        )
        db.session.add(prog)
        db.session.commit()
        log_audit("Create", "Training", f"Created training program '{title}'", affected_record_id=prog.id)
        flash("Training program added.", "success")
        return redirect(url_for("enterprise.training_list"))

    programs = TrainingProgram.query.order_by(TrainingProgram.created_at.desc()).all()
    if is_mgr:
        assignments = TrainingAssignment.query.order_by(TrainingAssignment.created_at.desc()).limit(100).all()
    elif emp:
        assignments = TrainingAssignment.query.filter_by(employee_id=emp.id).order_by(TrainingAssignment.created_at.desc()).all()
    else:
        assignments = []
    employees = Employee.query.order_by(Employee.full_name.asc()).all() if is_mgr else []
    return render_template("enterprise/training.html", programs=programs, assignments=assignments, employees=employees, is_mgr=is_mgr)


@enterprise_bp.route("/training/assign", methods=["POST"])
@login_required
def assign_training():
    if not current_user.is_hr_or_admin:
        abort(403)
    prog_id = request.form.get("program_id", type=int)
    emp_id = request.form.get("employee_id", type=int)
    if not prog_id or not emp_id:
        flash("Program and employee are required.", "danger")
        return redirect(url_for("enterprise.training_list"))
    existing = TrainingAssignment.query.filter_by(program_id=prog_id, employee_id=emp_id).first()
    if existing:
        flash("Employee is already assigned to this training program.", "info")
        return redirect(url_for("enterprise.training_list"))
    item = TrainingAssignment(program_id=prog_id, employee_id=emp_id, status="Assigned")
    db.session.add(item)
    db.session.commit()
    log_audit("Assign", "Training", f"Assigned program #{prog_id} to employee #{emp_id}", affected_record_id=item.id)
    flash("Training assigned.", "success")
    return redirect(url_for("enterprise.training_list"))


@enterprise_bp.route("/training/assignments/<int:assign_id>/complete", methods=["POST"])
@login_required
def complete_training(assign_id):
    item = db.session.get(TrainingAssignment, assign_id)
    if not item:
        abort(404)
    emp = _current_employee()
    if not current_user.is_hr_or_admin and (not emp or item.employee_id != emp.id):
        abort(403)
    item.status = "Completed"
    item.completed_at = utc_now()
    db.session.commit()
    log_audit("Complete", "Training", f"Completed training assignment #{item.id}", affected_record_id=item.id)
    flash("Training marked completed.", "success")
    return redirect(url_for("enterprise.training_list"))


# ── 4. Employee Lifecycle (Probation, Confirmation, Promotion, Exit) ─────────

@enterprise_bp.route("/lifecycle", methods=["GET", "POST"])
@login_required
def lifecycle_list():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin

    if request.method == "POST":
        ev_type = (request.form.get("event_type") or "Resignation").strip()
        allowed_types = ("Probation", "Confirmation", "Promotion", "Resignation", "Exit Interview", "Clearance", "Termination")
        if ev_type not in allowed_types:
            ev_type = "Probation"
        if not is_mgr and ev_type != "Resignation":
            abort(403)
        target_emp_id = request.form.get("employee_id", type=int) if is_mgr else (emp.id if emp else None)
        eff_str = (request.form.get("effective_date") or "").strip()
        try:
            eff_date = date.fromisoformat(eff_str) if eff_str else date.today()
        except ValueError:
            eff_date = date.today()
        new_role = (request.form.get("new_role") or "").strip()[:120] or None
        notes = (request.form.get("notes") or "").strip()

        target_emp = db.session.get(Employee, target_emp_id) if target_emp_id else None
        if not target_emp:
            flash("Valid employee is required.", "danger")
            return redirect(url_for("enterprise.lifecycle_list"))

        ev = EmployeeLifecycleEvent(
            employee_id=target_emp.id,
            event_type=ev_type,
            effective_date=eff_date,
            previous_role=target_emp.designation,
            new_role=new_role,
            notes=notes,
            status="Pending",
        )
        db.session.add(ev)
        db.session.commit()
        log_audit("Create", "Employee Lifecycle", f"Recorded {ev_type} for {target_emp.full_name}", affected_record_id=ev.id)
        flash(f"{ev_type} record created.", "success")
        return redirect(url_for("enterprise.lifecycle_list"))

    if is_mgr:
        events = EmployeeLifecycleEvent.query.order_by(EmployeeLifecycleEvent.created_at.desc()).limit(100).all()
    elif emp:
        events = EmployeeLifecycleEvent.query.filter_by(employee_id=emp.id).order_by(EmployeeLifecycleEvent.created_at.desc()).all()
    else:
        events = []
    employees = Employee.query.order_by(Employee.full_name.asc()).all() if is_mgr else []
    return render_template("enterprise/lifecycle.html", events=events, employees=employees, is_mgr=is_mgr)


@enterprise_bp.route("/lifecycle/<int:ev_id>/status", methods=["POST"])
@login_required
def update_lifecycle_status(ev_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    ev = db.session.get(EmployeeLifecycleEvent, ev_id)
    if not ev:
        abort(404)
    new_status = (request.form.get("status") or "Approved").strip()
    if new_status not in ("Pending", "Approved", "Completed"):
        new_status = "Approved"
    ev.status = new_status
    ev.approved_by = current_user.id
    if new_status in ("Approved", "Completed") and ev.event_type == "Promotion" and ev.new_role and ev.employee:
        ev.employee.designation = ev.new_role
    db.session.commit()
    log_audit("Update", "Employee Lifecycle", f"Updated {ev.event_type} #{ev.id} to {new_status}", affected_record_id=ev.id)
    flash(f"Lifecycle event marked {new_status}.", "success")
    return redirect(url_for("enterprise.lifecycle_list"))


# ── 5. Asset Management ──────────────────────────────────────────────────────

@enterprise_bp.route("/assets", methods=["GET", "POST"])
@login_required
def assets_list():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin

    if request.method == "POST":
        if not is_mgr:
            abort(403)
        tag = (request.form.get("asset_tag") or "").strip() or f"AST-{uuid.uuid4().hex[:6].upper()}"
        name = (request.form.get("name") or "").strip()
        cat = (request.form.get("category") or "Laptop").strip()
        serial = (request.form.get("serial_number") or "").strip()
        if not name:
            flash("Asset name is required.", "danger")
            return redirect(url_for("enterprise.assets_list"))
        if AssetItem.query.filter_by(asset_tag=tag).first():
            flash("Asset tag already exists.", "danger")
            return redirect(url_for("enterprise.assets_list"))
        item = AssetItem(asset_tag=tag[:60], name=name[:140], category=cat[:80], serial_number=serial[:100] or None)
        db.session.add(item)
        db.session.commit()
        log_audit("Create", "Asset Management", f"Registered asset {tag} ({name})", affected_record_id=item.id)
        flash(f"Asset {tag} registered.", "success")
        return redirect(url_for("enterprise.assets_list"))

    if is_mgr:
        assets = AssetItem.query.order_by(AssetItem.created_at.desc()).all()
    elif emp:
        assets = AssetItem.query.filter_by(assigned_to_id=emp.id).order_by(AssetItem.created_at.desc()).all()
    else:
        assets = []
    employees = Employee.query.order_by(Employee.full_name.asc()).all() if is_mgr else []
    return render_template("enterprise/assets.html", assets=assets, employees=employees, is_mgr=is_mgr)


@enterprise_bp.route("/assets/<int:asset_id>/assign", methods=["POST"])
@login_required
def assign_asset(asset_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    item = db.session.get(AssetItem, asset_id)
    if not item:
        abort(404)
    emp_id = request.form.get("employee_id", type=int)
    if not emp_id:
        flash("Please select an employee.", "danger")
        return redirect(url_for("enterprise.assets_list"))
    item.assigned_to_id = emp_id
    item.assigned_at = utc_now()
    item.status = "Assigned"
    db.session.commit()
    log_audit("Assign", "Asset Management", f"Assigned asset {item.asset_tag} to employee #{emp_id}", affected_record_id=item.id)
    flash(f"Asset {item.asset_tag} assigned.", "success")
    return redirect(url_for("enterprise.assets_list"))


@enterprise_bp.route("/assets/<int:asset_id>/return", methods=["POST"])
@login_required
def return_asset(asset_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    item = db.session.get(AssetItem, asset_id)
    if not item:
        abort(404)
    item.assigned_to_id = None
    item.status = (request.form.get("status") or "Available").strip()
    if item.status not in ("Available", "Maintenance", "Retired"):
        item.status = "Available"
    db.session.commit()
    log_audit("Return", "Asset Management", f"Returned asset {item.asset_tag} ({item.status})", affected_record_id=item.id)
    flash(f"Asset {item.asset_tag} updated to {item.status}.", "success")
    return redirect(url_for("enterprise.assets_list"))


# ── 6. Help Desk Tickets ─────────────────────────────────────────────────────

@enterprise_bp.route("/helpdesk", methods=["GET", "POST"])
@login_required
def helpdesk_list():
    emp = _current_employee()
    is_mgr = current_user.is_hr_or_admin

    if request.method == "POST":
        if not emp:
            flash("An employee profile is required to open a ticket.", "danger")
            return redirect(url_for("enterprise.helpdesk_list"))
        cat = (request.form.get("category") or "HR Support").strip()[:60]
        subj = (request.form.get("subject") or "").strip()[:200]
        desc = (request.form.get("description") or "").strip()
        prio = (request.form.get("priority") or "Medium").strip()
        if prio not in ("Low", "Medium", "High", "Urgent"):
            prio = "Medium"
        if not subj or not desc:
            flash("Subject and description are required.", "danger")
            return redirect(url_for("enterprise.helpdesk_list"))
        tno = f"TKT-{uuid.uuid4().hex[:6].upper()}"
        tkt = HelpDeskTicket(
            ticket_number=tno,
            employee_id=emp.id,
            category=cat,
            subject=subj,
            description=desc,
            priority=prio,
            status="Open",
        )
        db.session.add(tkt)
        db.session.commit()
        log_audit("Create", "Help Desk", f"Opened ticket {tno}: {subj}", affected_record_id=tkt.id)
        flash(f"Ticket {tno} created.", "success")
        return redirect(url_for("enterprise.helpdesk_list"))

    if is_mgr:
        tickets = HelpDeskTicket.query.order_by(HelpDeskTicket.created_at.desc()).all()
    elif emp:
        tickets = HelpDeskTicket.query.filter_by(employee_id=emp.id).order_by(HelpDeskTicket.created_at.desc()).all()
    else:
        tickets = []
    return render_template("enterprise/helpdesk.html", tickets=tickets, is_mgr=is_mgr)


@enterprise_bp.route("/helpdesk/<int:ticket_id>/update", methods=["POST"])
@login_required
def update_helpdesk_ticket(ticket_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    tkt = db.session.get(HelpDeskTicket, ticket_id)
    if not tkt:
        abort(404)
    new_status = (request.form.get("status") or "Resolved").strip()
    if new_status not in ("Open", "In Progress", "Resolved", "Closed"):
        new_status = "Resolved"
    tkt.status = new_status
    tkt.assigned_to_id = current_user.id
    tkt.resolution_notes = (request.form.get("resolution_notes") or "").strip() or tkt.resolution_notes
    if new_status in ("Resolved", "Closed") and not tkt.resolved_at:
        tkt.resolved_at = utc_now()
    db.session.commit()
    log_audit("Update", "Help Desk", f"Ticket {tkt.ticket_number} -> {new_status}", affected_record_id=tkt.id)
    flash(f"Ticket {tkt.ticket_number} updated to {new_status}.", "success")
    return redirect(url_for("enterprise.helpdesk_list"))


# ── 7. Knowledge Base ────────────────────────────────────────────────────────

@enterprise_bp.route("/knowledge-base", methods=["GET", "POST"])
@login_required
def knowledge_base():
    is_mgr = current_user.is_hr_or_admin
    if request.method == "POST":
        if not is_mgr:
            abort(403)
        title = (request.form.get("title") or "").strip()[:200]
        cat = (request.form.get("category") or "General HR").strip()[:80]
        content = (request.form.get("content") or "").strip()
        vis = (request.form.get("visibility") or "all").strip()
        if vis not in ("all", "hr_admin"):
            vis = "all"
        if not title or not content:
            flash("Article title and content are required.", "danger")
            return redirect(url_for("enterprise.knowledge_base"))
        art = KnowledgeArticle(
            title=title,
            category=cat,
            content=content,
            visibility=vis,
            author_id=current_user.id,
        )
        db.session.add(art)
        db.session.commit()
        log_audit("Create", "Knowledge Base", f"Published article '{title}'", affected_record_id=art.id)
        flash("Knowledge Base article published.", "success")
        return redirect(url_for("enterprise.knowledge_base"))

    q = (request.args.get("q") or "").strip()
    query = KnowledgeArticle.query.filter_by(is_published=True)
    if not is_mgr:
        query = query.filter_by(visibility="all")
    if q:
        like_q = f"%{q}%"
        query = query.filter(db.or_(KnowledgeArticle.title.ilike(like_q), KnowledgeArticle.content.ilike(like_q)))
    articles = query.order_by(KnowledgeArticle.created_at.desc()).all()
    return render_template("enterprise/knowledge_base.html", articles=articles, q=q, is_mgr=is_mgr)

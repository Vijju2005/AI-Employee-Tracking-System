"""Tests for Expense 2-month date validation, Calendar Year matching, and Report year filters."""

import calendar
from datetime import date, timedelta
from werkzeug.security import generate_password_hash
from app.models import CalendarYear, Employee, Expense, ExpenseType, User, UserRole
from app.time_utils import get_current_session_cycle_id


def _login_session(client, user_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_expense_date_two_month_window_and_calendar_year_match(app, db):
    client = app.test_client()
    with app.app_context():
        emp_u = User.query.filter_by(username="exp_val_emp").first()
        if not emp_u:
            emp_u = User(
                username="exp_val_emp",
                email="exp_val@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_EXP_VAL",
                full_name="Expense Val Emp",
                email="exp_val@hrms360.com",
                user_id=emp_u.id,
            )
            db.session.add(emp)
        etype = ExpenseType.query.first()
        if not etype:
            etype = ExpenseType(name="Travel", category_slug="travel", is_active=True)
            db.session.add(etype)

        today = date.today()
        cy_curr = CalendarYear.query.filter(
            CalendarYear.start_date <= today,
            CalendarYear.end_date >= today,
        ).first()
        if not cy_curr:
            cy_curr = CalendarYear(
                name=f"CY {today.year}",
                start_date=date(today.year, 1, 1),
                end_date=date(today.year, 12, 31),
                is_active=True,
            )
            db.session.add(cy_curr)

        cy_future = CalendarYear.query.filter_by(name=f"CY {today.year + 2}").first()
        if not cy_future:
            cy_future = CalendarYear(
                name=f"CY {today.year + 2}",
                start_date=date(today.year + 2, 1, 1),
                end_date=date(today.year + 2, 12, 31),
                is_active=False,
            )
            db.session.add(cy_future)
        cy_future.is_active = True
        db.session.commit()
        uid, etype_id, cy_curr_id, cy_future_id = emp_u.id, etype.id, cy_curr.id, cy_future.id

    _login_session(client, uid)

    form_response = client.get("/expenses/submit")
    assert form_response.status_code == 200
    form_html = form_response.get_data(as_text=True)
    assert f'id="expenseCalendarYearHidden" value="{cy_curr_id}"' in form_html
    assert "function syncCalendarYear()" in form_html

    # 1. Future date rejected
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    r_fut = client.post("/expenses/submit", data={
        "expense_name": "Future Lunch",
        "expense_type_id": str(etype_id),
        "calendar_year_id": str(cy_curr_id),
        "amount": "250",
        "expense_date": tomorrow,
    }, follow_redirects=True)
    assert r_fut.status_code == 200
    assert b"within the previous two calendar months" in r_fut.data

    # 2. Older than 2 months rejected
    today = date.today()
    m = today.month - 2
    y = today.year
    if m <= 0:
        m += 12
        y -= 1
    max_day = calendar.monthrange(y, m)[1]
    too_old = (date(y, m, min(today.day, max_day)) - timedelta(days=1)).isoformat()
    r_old = client.post("/expenses/submit", data={
        "expense_name": "Old Lunch",
        "expense_type_id": str(etype_id),
        "calendar_year_id": str(cy_curr_id),
        "amount": "250",
        "expense_date": too_old,
    }, follow_redirects=True)
    assert r_old.status_code == 200
    assert b"within the previous two calendar months" in r_old.data

    # 3. Mismatched Calendar Year rejected
    r_mismatch = client.post("/expenses/submit", data={
        "expense_name": "Mismatch Lunch",
        "expense_type_id": str(etype_id),
        "calendar_year_id": str(cy_future_id),
        "amount": "250",
        "expense_date": today.isoformat(),
    }, follow_redirects=True)
    assert r_mismatch.status_code == 200
    assert b"does not match the Expense Date" in r_mismatch.data

    # 4. Today's date + matching Calendar Year succeeds
    r_ok = client.post("/expenses/submit", data={
        "expense_name": "Valid Today Lunch",
        "expense_type_id": str(etype_id),
        "calendar_year_id": str(cy_curr_id),
        "amount": "350",
        "expense_date": today.isoformat(),
    }, follow_redirects=True)
    assert r_ok.status_code == 200
    with app.app_context():
        saved = Expense.query.filter_by(expense_name="Valid Today Lunch").first()
        assert saved is not None
        assert saved.calendar_year_id == cy_curr_id

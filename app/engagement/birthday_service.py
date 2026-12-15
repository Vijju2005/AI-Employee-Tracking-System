"""Birthday detection service handling 3-calendar-month window and Dec->Jan wrap-around."""

import calendar
from datetime import date, timedelta
from app.models import Employee, EmployeeProfile, AccountStatus


def _add_months(ref_date: date, months: int) -> date:
    """Add calendar months to ref_date, clamping day to month length (handles Feb/leap years)."""
    total_months = ref_date.month - 1 + months
    year = ref_date.year + total_months // 12
    month = total_months % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(ref_date.day, max_day))


def _next_birthday(dob: date, ref_date: date) -> date:
    """Compute next occurrence of dob on or after ref_date (handles Feb 29 safely)."""
    year = ref_date.year
    for candidate_year in (year, year + 1):
        try:
            bday = date(candidate_year, dob.month, dob.day)
        except ValueError:
            bday = date(candidate_year, 2, 28)
        if bday >= ref_date:
            return bday
    return date(year + 1, dob.month, min(dob.day, 28))


def get_upcoming_birthdays(months: int = 3, days: int | None = None, ref_date: date | None = None):
    """Return active employees with birthdays within the next `months` calendar months."""
    today = ref_date or date.today()
    cutoff = today + timedelta(days=days) if days is not None else _add_months(today, months)

    rows = (
        Employee.query.join(EmployeeProfile, Employee.id == EmployeeProfile.employee_id)
        .filter(
            Employee.status == AccountStatus.ACTIVE,
            EmployeeProfile.date_of_birth.isnot(None),
        )
        .all()
    )

    upcoming = []
    for emp in rows:
        dob = emp.profile.date_of_birth if emp.profile else None
        if not dob:
            continue
        nxt = _next_birthday(dob, today)
        if today <= nxt <= cutoff:
            days_until = (nxt - today).days
            from app.utils.avatar_service import get_employee_avatar_url
            upcoming.append({
                "employee": emp,
                "birthday_date": nxt,
                "days_until": days_until,
                "avatar_url": get_employee_avatar_url(emp),
                "designation": emp.designation or "Team Member",
                "department": emp.department.name if emp.department else "General",
            })

    upcoming.sort(key=lambda x: (x["days_until"], x["employee"].full_name))
    return upcoming

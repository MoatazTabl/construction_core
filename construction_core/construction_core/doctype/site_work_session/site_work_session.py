from frappe.model.document import Document

from construction_core.attendance import require_attendance_write, validate_session


class SiteWorkSession(Document):
    def before_validate(self):
        # Guard writes even when another server operation skips validation.
        require_attendance_write()

    def validate(self):
        validate_session(self)

    def on_update(self):
        from construction_core.attendance_reviews import invalidate_session
        invalidate_session(self)

    def on_trash(self):
        require_attendance_write()
        from construction_core.attendance_reviews import invalidate_session
        invalidate_session(self, deleting=True)

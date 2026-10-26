from frappe.model.document import Document

from construction_core.attendance_reviews import require_review_write, validate_approval


class SiteAttendanceReview(Document):
    def before_validate(self):
        require_review_write()

    def before_submit(self):
        validate_approval(self)

    def before_cancel(self):
        require_review_write()

    def before_update_after_submit(self):
        require_review_write()

    def on_trash(self):
        require_review_write()

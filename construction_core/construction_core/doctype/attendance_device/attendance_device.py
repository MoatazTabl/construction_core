from frappe.model.document import Document

from construction_core.attendance import require_attendance_write


class AttendanceDevice(Document):
    def before_validate(self):
        require_attendance_write()

    def on_trash(self):
        require_attendance_write()

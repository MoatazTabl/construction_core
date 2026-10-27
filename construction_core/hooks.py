from frappe import N_

app_name = "construction_core"
app_title = N_("Construction Core")
app_publisher = "Dev"
app_description = N_("Construction Management")
app_email = "frappe@gmail.com"
app_license = "mit"

add_to_apps_screen = [
    {
        "name": app_name,
        "logo": "/assets/construction_core/images/malek-icon.webp",
        "title": N_("Construction Hub"),
        "route": "/desk/construction-management",
    }
]

fixtures = [
    {
        "dt": "Property Setter",
        "filters": [
            ["doc_type", "=", "Project"],
            ["property", "=", "quick_entry"]
        ]
    }
]


export_python_type_annotations = True

after_install = ["construction_core.units.install_units", "construction_core.setup.after_install"]
after_migrate = "construction_core.setup.after_install"

jinja = {"methods": ["construction_core.printing.construction_print_context"]}

update_website_context = "construction_core.branding.update_website_context"

doctype_list_js = {"UOM": "public/js/uom_list.js", "Employee": "public/js/employee_list.js"}

doctype_js = {
    "Employee": "public/js/employee.js",
    "Project": "public/js/project.js",
    "Purchase Order": "public/js/buying.js",
    "Purchase Invoice": "public/js/buying.js",
    "Salary Slip": "public/js/site_salary_slip.js",
    "Additional Salary": "public/js/site_additional_salary.js",
}

doc_events = {
    "Employee": {
        "before_validate": "construction_core.overrides.employee.protect_attendance_setup_flags",
        "before_insert": "construction_core.overrides.employee.enable_employee_user_creation",
        "validate": [
            "construction_core.overrides.employee.validate_site_pay",
            "construction_core.overrides.employee.validate_worker_certificates",
        ],
    },
    "Salary Slip": {
        "before_validate": ["construction_core.overrides.employee.guard_salary_setup", "construction_core.site_payroll.guard_slip"],
        "validate": "construction_core.site_payroll.validate_slip",
        "before_submit": "construction_core.site_payroll.before_submit",
        "before_cancel": "construction_core.site_payroll.before_cancel",
        "before_update_after_submit": ["construction_core.site_payroll.protect_submitted_slip", "construction_core.site_payments.protect_salary_link"],
        "on_trash": "construction_core.site_payroll.protect_payroll_trash",
    },
    "Additional Salary": {
        "before_validate": ["construction_core.site_payroll.guard_adjustment", "construction_core.site_payments.guard_accounting"],
        "before_cancel": "construction_core.site_payroll.guard_adjustment",
        "before_update_after_submit": "construction_core.site_payroll.guard_adjustment",
        "on_trash": "construction_core.site_payroll.protect_payroll_trash",
    },
    "Item": {
        "before_validate": "construction_core.overrides.item.force_non_stock",
    },
    "Project": {
        "validate": [
            "construction_core.attendance_shifts.protect_project_shift",
            "construction_core.site_qr.protect_attendance_company",
            "construction_core.site_qr.validate_site_location",
            "construction_core.overrides.project.setup_project_accounting_and_pricing",
        ],
    },
    "Purchase Order": {
        "validate": "construction_core.overrides.buying.validate_project_buying",
    },
    "Purchase Invoice": {
        "validate": "construction_core.overrides.buying.validate_project_buying",
    },
    "Expense Claim": {
        "before_validate": "construction_core.site_payments.guard_accounting",
        "before_submit": "construction_core.overrides.expense_claim.process_seamless_expense_claim",
    },
    "Journal Entry": {
        "before_validate": "construction_core.site_payments.guard_accounting",
        "before_update_after_submit": "construction_core.site_payments.guard_accounting",
        "before_cancel": "construction_core.site_payments.guard_accounting",
        "on_trash": "construction_core.site_payments.guard_accounting",
    },
    "Payment Entry": {
        "before_validate": "construction_core.site_payments.guard_accounting",
        "before_update_after_submit": "construction_core.site_payments.guard_accounting",
        "before_cancel": "construction_core.site_payments.guard_accounting",
    },
    "Employee Advance": {
        "before_validate": "construction_core.site_payments.guard_accounting",
        "before_update_after_submit": "construction_core.site_payments.guard_accounting",
        "before_cancel": "construction_core.site_payments.guard_accounting",
        "on_trash": "construction_core.site_payments.guard_accounting",
    },
    "Unreconcile Payment": {
        "before_submit": "construction_core.site_payments.guard_unreconcile",
    },
    "Auto Repeat": {
        "before_validate": "construction_core.site_payments.guard_accounting",
    },
}

permission_query_conditions = {
    "Site Work Session": "construction_core.attendance.session_query_conditions",
    "Site Attendance Review": "construction_core.attendance_reviews.review_query_conditions",
    "Salary Slip": "construction_core.site_payroll.slip_query_conditions",
    "Additional Salary": "construction_core.site_payroll.adjustment_query_conditions",
}
has_permission = {
    "Site Work Session": "construction_core.attendance.session_has_permission",
    "Site Attendance Review": "construction_core.attendance_reviews.review_has_permission",
    "Salary Slip": "construction_core.site_payroll.slip_has_permission",
    "Additional Salary": "construction_core.site_payroll.adjustment_has_permission",
}
scheduler_events = {"cron": {"0 9 * * *": [
    "construction_core.attendance_summaries.send_daily_summary",
    "construction_core.expiry_alerts.send_expiry_reminders",
]}}
# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "construction_core",
# 		"logo": "/assets/construction_core/logo.png",
# 		"title": "Construction Core",
# 		"route": "/construction_core",
# 		"has_permission": "construction_core.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `construction_core/dock/construction_core/construction_core.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# Version the stylesheet and scripts so browsers fetch the global brand palette on reload.
app_include_css = "/assets/construction_core/css/construction_core.css?v=20261024.2"
app_include_js = "/assets/construction_core/js/construction_core.js?v=20261024.1"

# include js, css files in header of web template
# web_include_css = "/assets/construction_core/css/construction_core.css"
# web_include_js = "/assets/construction_core/js/construction_core.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "construction_core/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "construction_core/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "construction_core.utils.jinja_methods",
# 	"filters": "construction_core.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "construction_core.install.before_install"
# after_install = "construction_core.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "construction_core.uninstall.before_uninstall"
# after_uninstall = "construction_core.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "construction_core.utils.before_app_install"
# after_app_install = "construction_core.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "construction_core.utils.before_app_uninstall"
# after_app_uninstall = "construction_core.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "construction_core.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "construction_core.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "construction_core.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["construction_core.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"construction_core.tasks.all"
# 	],
# 	"daily": [
# 		"construction_core.tasks.daily"
# 	],
# 	"hourly": [
# 		"construction_core.tasks.hourly"
# 	],
# 	"weekly": [
# 		"construction_core.tasks.weekly"
# 	],
# 	"monthly": [
# 		"construction_core.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "construction_core.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "construction_core.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "construction_core.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "construction_core.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["construction_core.utils.before_request"]
# after_request = ["construction_core.utils.after_request"]

# Job Events
# ----------
# before_job = ["construction_core.utils.before_job"]
# after_job = ["construction_core.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"construction_core.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


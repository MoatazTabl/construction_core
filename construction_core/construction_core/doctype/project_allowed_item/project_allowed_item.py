# Copyright (c) 2026, Dev and contributors
# For license information, please see license.txt

# import frappe
from frappe.model.document import Document


class ProjectAllowedItem(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		estimated_qty: DF.Float
		item_code: DF.Link
		item_name: DF.Data | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		rate: DF.Currency
		uom: DF.Link | None
	# end: auto-generated types

	pass

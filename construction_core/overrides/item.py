def force_non_stock(doc, method=None):
    """Guarantees every material created is Non-Stock so ERPNext never asks for a Warehouse."""
    doc.is_stock_item = 0
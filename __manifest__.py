# -*- coding: utf-8 -*-
{
    "name": "Stock Transfer Approval",
    "version": "17.0.2.0.0",
    "category": "Inventory/Inventory",
    "summary": "Approval workflow for inter-warehouse stock transfers",
    "description": """
Stock Transfer Approval
=======================
Manage inter-warehouse transfer requests with approval controls.

Main features:
- Transfer requests between warehouses
- Availability validation by source warehouse inventory officers
- Approval by transfer request managers and warehouse approvers
- Receipt validation by the destination requester
- Optional POS-driven replenishment requests
""",
    "author": "Jeremy Mumia (Fractal Solutions)",
    "depends": ["stock", "mail", "stock_account", "point_of_sale"],
    "data": [
        "security/stock_transfer_request_groups.xml",
        "security/ir.model.access.csv",
        "security/branch_inventory_rules.xml",
        "security/branch_inventory_rules_force_update.xml",
        "security/stock_transfer_request_rules.xml",
        "data/stock_transfer_request_sequence.xml",
        "data/pos_replenishment_cron.xml",
        "views/stock_warehouse_views.xml",
        "views/stock_location_views.xml",
        "views/stock_picking_views.xml",
        "views/res_users_views.xml",
        "views/stock_transfer_request_views.xml",
        "views/pos_replenishment_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}

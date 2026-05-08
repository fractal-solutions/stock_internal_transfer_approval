# -*- coding: utf-8 -*-

from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_round


class StockPosReplenishmentConfig(models.Model):
    _name = "stock.pos.replenishment.config"
    _description = "POS Replenishment Configuration"
    _order = "company_id, name"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    enabled = fields.Boolean(
        default=True,
        help="If disabled, this configuration is skipped by the cron.",
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    source_warehouse_id = fields.Many2one(
        "stock.warehouse",
        required=True,
        domain="[('company_id', '=', company_id)]",
    )
    dest_warehouse_id = fields.Many2one(
        "stock.warehouse",
        required=True,
        domain="[('company_id', '=', company_id)]",
    )
    pos_config_ids = fields.Many2many(
        "pos.config",
        "stock_pos_replenishment_config_pos_config_rel",
        "replenishment_config_id",
        "pos_config_id",
        string="POS Shops",
        domain="[('company_id', '=', company_id)]",
        help="Sales from these POS shops are used for replenishment demand.",
    )
    request_user_id = fields.Many2one(
        "res.users",
        string="Requester",
        required=True,
        default=lambda self: self.env.user,
        help="User assigned as requester on generated transfer requests.",
    )
    product_ids = fields.Many2many(
        "product.product",
        "stock_pos_replenishment_config_product_rel",
        "replenishment_config_id",
        "product_id",
        string="Allowed Products",
        domain="[('type', '=', 'product')]",
        help="If set, only these products are included. Leave empty to include all storable products sold in POS.",
    )
    replenishment_mode = fields.Selection(
        [
            ("exact", "Exactly Sold Quantity"),
            ("fixed_buffer", "Sold Quantity + Fixed Buffer"),
            ("percentage_buffer", "Sold Quantity + Percentage Buffer"),
        ],
        required=True,
        default="exact",
    )
    buffer_value = fields.Float(
        string="Buffer Value",
        help="Fixed quantity or percentage based on replenishment mode.",
    )
    min_line_qty = fields.Float(
        string="Minimum Line Quantity",
        default=0.0,
        help="Skip replenishment lines below this quantity.",
    )
    pending_request_policy = fields.Selection(
        [
            ("ignore", "Ignore This Run If Previous Is Pending"),
            ("cancel_previous", "Cancel Previous Pending Request Then Create New"),
            ("merge", "Merge New Quantities Into Pending Request"),
        ],
        required=True,
        default="merge",
    )
    auto_submit = fields.Boolean(
        default=True,
        help="If enabled, generated requests are auto-submitted for availability validation.",
    )
    run_monday = fields.Boolean(default=False)
    run_tuesday = fields.Boolean(default=False)
    run_wednesday = fields.Boolean(default=True)
    run_thursday = fields.Boolean(default=False)
    run_friday = fields.Boolean(default=False)
    run_saturday = fields.Boolean(default=False)
    run_sunday = fields.Boolean(default=True)
    last_run_at = fields.Datetime(readonly=True, copy=False)
    last_successful_run_at = fields.Datetime(readonly=True, copy=False)
    last_request_id = fields.Many2one(
        "stock.transfer.request",
        readonly=True,
        copy=False,
    )
    note = fields.Text()
    initial_lookback_days = fields.Integer(
        default=4,
        help="Used only on the first run when no successful run exists yet.",
    )

    _sql_constraints = [
        (
            "source_dest_different",
            "CHECK(source_warehouse_id IS NULL OR dest_warehouse_id IS NULL OR source_warehouse_id != dest_warehouse_id)",
            "Source and destination warehouses must be different.",
        ),
        (
            "initial_lookback_days_non_negative",
            "CHECK(initial_lookback_days >= 0)",
            "Initial lookback days must be zero or greater.",
        ),
    ]

    @api.constrains(
        "run_monday",
        "run_tuesday",
        "run_wednesday",
        "run_thursday",
        "run_friday",
        "run_saturday",
        "run_sunday",
    )
    def _check_run_days(self):
        for rec in self:
            if not any(
                [
                    rec.run_monday,
                    rec.run_tuesday,
                    rec.run_wednesday,
                    rec.run_thursday,
                    rec.run_friday,
                    rec.run_saturday,
                    rec.run_sunday,
                ]
            ):
                raise ValidationError(
                    _("Select at least one day to run POS replenishment.")
                )

    def _get_open_requests(self):
        self.ensure_one()
        return self.env["stock.transfer.request"].sudo().search(
            [
                ("pos_replenishment_config_id", "=", self.id),
                ("state", "not in", ("acknowledged", "cancelled")),
            ],
            order="id asc",
        )

    def _get_mergeable_open_request(self):
        self.ensure_one()
        return self.env["stock.transfer.request"].sudo().search(
            [
                ("pos_replenishment_config_id", "=", self.id),
                (
                    "state",
                    "in",
                    ("draft", "submitted", "availability_validated"),
                ),
            ],
            order="id asc",
            limit=1,
        )

    def _is_scheduled_for_today(self):
        self.ensure_one()
        day_code = fields.Datetime.context_timestamp(
            self, fields.Datetime.now()
        ).weekday()
        day_flags = {
            0: self.run_monday,
            1: self.run_tuesday,
            2: self.run_wednesday,
            3: self.run_thursday,
            4: self.run_friday,
            5: self.run_saturday,
            6: self.run_sunday,
        }
        return bool(day_flags.get(day_code))

    def _apply_buffer(self, qty):
        self.ensure_one()
        if qty <= 0:
            return 0.0
        if self.replenishment_mode == "fixed_buffer":
            return qty + max(self.buffer_value, 0.0)
        if self.replenishment_mode == "percentage_buffer":
            return qty * (1.0 + (max(self.buffer_value, 0.0) / 100.0))
        return qty

    def _get_replenishment_window(self):
        self.ensure_one()
        end_dt = fields.Datetime.now()
        start_dt = self.last_successful_run_at
        if not start_dt:
            start_dt = end_dt - timedelta(days=max(self.initial_lookback_days, 0))
        return start_dt, end_dt

    def _collect_sold_quantities(self, start_dt, end_dt):
        self.ensure_one()
        if not self.pos_config_ids:
            return {}

        domain = [
            ("order_id.config_id", "in", self.pos_config_ids.ids),
            ("order_id.company_id", "=", self.company_id.id),
            ("order_id.state", "in", ("paid", "done", "invoiced")),
            ("order_id.date_order", ">", start_dt),
            ("order_id.date_order", "<=", end_dt),
        ]
        if self.product_ids:
            domain.append(("product_id", "in", self.product_ids.ids))

        grouped = self.env["pos.order.line"].sudo().read_group(
            domain,
            fields=["qty:sum", "product_id"],
            groupby=["product_id"],
            lazy=False,
        )
        sold_map = {}
        Product = self.env["product.product"].sudo()
        for row in grouped:
            product_data = row.get("product_id")
            if not product_data:
                continue
            product = Product.browse(product_data[0])
            if product.type != "product":
                continue
            sold_qty = row.get("qty", 0.0) or 0.0
            if sold_qty <= 0:
                continue
            qty = self._apply_buffer(sold_qty)
            if qty <= max(self.min_line_qty, 0.0):
                continue
            sold_map[product.id] = qty
        return sold_map

    def _prepare_request_vals(self, demand_map, start_dt, end_dt):
        self.ensure_one()
        lines = []
        Product = self.env["product.product"].sudo()
        for product_id, qty in demand_map.items():
            product = Product.browse(product_id)
            rounded_qty = float_round(
                qty,
                precision_rounding=product.uom_id.rounding,
                rounding_method="UP",
            )
            if rounded_qty <= 0:
                continue
            lines.append(
                (
                    0,
                    0,
                    {
                        "product_id": product.id,
                        "product_uom_id": product.uom_id.id,
                        "product_qty": rounded_qty,
                    },
                )
            )
        return {
            "requested_by_id": self.request_user_id.id or self.env.user.id,
            "source_warehouse_id": self.source_warehouse_id.id,
            "dest_warehouse_id": self.dest_warehouse_id.id,
            "company_id": self.company_id.id,
            "line_ids": lines,
            "pos_replenishment_config_id": self.id,
            "replenishment_window_start": start_dt,
            "replenishment_window_end": end_dt,
        }

    def _merge_into_request(self, request, demand_map, end_dt):
        self.ensure_one()
        request = request.sudo()
        existing_by_product = {line.product_id.id: line for line in request.line_ids}
        for product_id, qty in demand_map.items():
            if product_id in existing_by_product:
                line = existing_by_product[product_id]
                rounded_qty = float_round(
                    qty,
                    precision_rounding=line.product_uom_id.rounding,
                    rounding_method="UP",
                )
                line.product_qty += rounded_qty
            else:
                product = self.env["product.product"].sudo().browse(product_id)
                rounded_qty = float_round(
                    qty,
                    precision_rounding=product.uom_id.rounding,
                    rounding_method="UP",
                )
                if rounded_qty <= 0:
                    continue
                self.env["stock.transfer.request.line"].sudo().create(
                    {
                        "request_id": request.id,
                        "product_id": product.id,
                        "product_uom_id": product.uom_id.id,
                        "product_qty": rounded_qty,
                    }
                )
        request.write({"replenishment_window_end": end_dt})
        request.message_post(
            body=_("POS replenishment merged with new demand window ending at %s.")
            % end_dt
        )
        return request

    def _cancel_open_requests(self, open_requests):
        for request in open_requests:
            if request.state in ("cancelled", "acknowledged"):
                continue
            request.sudo()._cancel_pickings()
            request.sudo().write({"state": "cancelled"})
            request.sudo()._clear_request_activities()

    def action_run_now(self):
        self._run_replenishment(force=True)
        return True

    def _run_replenishment(self, force=False):
        Request = self.env["stock.transfer.request"].sudo()
        for config in self:
            config = config.sudo()
            if not config.enabled:
                continue
            if not force and not config._is_scheduled_for_today():
                continue
            if not config.pos_config_ids:
                continue
            if config.source_warehouse_id == config.dest_warehouse_id:
                raise UserError(
                    _(
                        "Source and destination warehouses must be different on POS replenishment configuration '%s'."
                    )
                    % config.display_name
                )

            open_requests = config._get_open_requests()
            if open_requests and config.pending_request_policy == "ignore":
                config.write({"last_run_at": fields.Datetime.now()})
                continue

            start_dt, end_dt = config._get_replenishment_window()
            if open_requests and config.pending_request_policy == "cancel_previous":
                open_window_starts = [
                    dt for dt in open_requests.mapped("replenishment_window_start") if dt
                ]
                if open_window_starts:
                    start_dt = min(open_window_starts)
            demand_map = config._collect_sold_quantities(start_dt, end_dt)
            config.write({"last_run_at": fields.Datetime.now()})
            if not demand_map:
                config.write({"last_successful_run_at": end_dt})
                continue

            if open_requests and config.pending_request_policy == "cancel_previous":
                config._cancel_open_requests(open_requests)
                open_requests = config._get_open_requests()

            request = False
            if open_requests and config.pending_request_policy == "merge":
                merge_target = config._get_mergeable_open_request()
                if merge_target:
                    request = config._merge_into_request(merge_target, demand_map, end_dt)
            else:
                vals = config._prepare_request_vals(demand_map, start_dt, end_dt)
                if not vals.get("line_ids"):
                    config.write({"last_successful_run_at": end_dt})
                    continue
                request = Request.create(vals)
                if config.auto_submit:
                    request.action_submit()

            if not request and config.pending_request_policy == "merge":
                vals = config._prepare_request_vals(demand_map, start_dt, end_dt)
                if not vals.get("line_ids"):
                    config.write({"last_successful_run_at": end_dt})
                    continue
                request = Request.create(vals)
                if config.auto_submit:
                    request.action_submit()

            if request:
                config.write(
                    {
                        "last_request_id": request.id,
                        "last_successful_run_at": end_dt,
                    }
                )

    @api.model
    def cron_generate_pos_replenishment_requests(self):
        enabled = self.env["ir.config_parameter"].sudo().get_param(
            "stock_internal_transfer_approval.pos_replenishment_enabled",
            default="False",
        )
        if str(enabled).lower() not in ("1", "true", "yes", "on"):
            return
        configs = self.sudo().search([("active", "=", True), ("enabled", "=", True)])
        configs._run_replenishment(force=False)

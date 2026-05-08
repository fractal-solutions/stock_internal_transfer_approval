# Stock Internal Transfer Approval (Multi-Warehouse)

## Purpose
Enforces approvals for internal stock transfers between different warehouses in the same Odoo database.
Designed for **multi-warehouse** setups, not branch-based inventory.

## What It Changes
- Inter-warehouse pickings must be created from a **Transfer Request**.
- The request follows a two-step flow: **availability validation** by the source warehouse IO, then **approval** by a manager.
- Approval creates **both** pickings: outgoing (source -> transit) and incoming (transit -> destination).
- The **incoming receipt** must be validated by the original requester, who must be an Inventory Officer in the **destination** warehouse.

## Roles
- **Warehouse Inventory Officer** (IO)
- **Transfer Request Manager**
- **Inventory Manager** configured on each warehouse

## Setup
1. Configure users:
   - Set `Home Warehouse` for each user.
   - Set `Allowed Source Warehouses` for requesters.
   - Assign groups:
     - Requester: `Warehouse Inventory Officer`
     - Source IO: `Warehouse Inventory Officer`
     - Manager: `Transfer Request Manager`
2. Configure warehouses:
   - Open each warehouse and set `Inventory Manager`.
3. Configure transit locations:
   - Go to `Inventory -> Configuration -> Locations`.
   - Find or create the transit location used for inter-warehouse flows.
   - Set `Inter-warehouse Destination Warehouse` on that transit location.

## End-to-End Flow
1. The requester creates a Transfer Request.
2. The source warehouse IO validates availability.
3. A Transfer Request Manager approves the request.
4. Approval creates:
   - An outgoing picking from source -> transit and validates it.
   - An incoming picking from transit -> destination.
5. The requester opens the incoming receipt from the request.
6. The requester validates the incoming receipt.
7. The requester acknowledges receipt to complete the transfer.

## Approval Rules
- **Outgoing approval:** source warehouse Inventory Manager
- **Incoming approval:** destination warehouse Inventory Manager
- **Receipt validation:** original requester in the destination warehouse
- Same-warehouse transfers do not require this approval flow

## Common Problems
- **"Inter-warehouse transfers must be created from a Transfer Request."**
  - Create the transfer from the Transfer Request screen, not manually.
- **"No transit location configured for destination warehouse ..."**
  - Set `Inter-warehouse Destination Warehouse` on the transit location.
- **Approve buttons not visible**
  - Check user groups and warehouse assignments.
- **Request stuck on Approved**
  - Open the incoming receipt and validate it as the requester.

## Tests
Tests are in `tests/`.

Example:

```bash
./odoo-bin -d YOUR_DB -u stock_internal_transfer_approval --test-enable --stop-after-init
```

## POS Replenishment
This module can also create transfer requests from POS sales demand.

### Configuration
1. Enable `Enable POS Replenishment Requests` in Settings.
2. Open `Inventory -> POS Replenishment`.
3. Configure source and destination warehouses, POS shops, quantity rules, run days, and pending-request behavior.

### Run Modes
1. Daily scheduler, limited to the selected run days
2. Manual `Run Now` button on each replenishment configuration

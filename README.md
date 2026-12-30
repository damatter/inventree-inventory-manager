# InvenTree Inventory Manager

Inventory Manager adds calculated stock-level data to an InvenTree report
template. It provides:

- one combined row per active, non-virtual part;
- a configurable assumed minimum when `minimum_stock` is not configured;
- `critical`, `reorder`, `low_buffer`, and `healthy` classifications;
- healthy parts omitted from the actionable report;
- a configurable replenishment target;
- a responsive reporting dashboard with separate replenishment and stock-entry workflows;
- optional scheduled PDF and CSV delivery to multiple email recipients through
  InvenTree's background worker;
- manual date-window and repeating-interval stock-entry reports;
- daily or date-range PDF / CSV reports for normal manual stock removals;
- a durable accounting register with report delivery and acknowledgement records; and
- an authenticated native dashboard for compatible versions of the InvenTree
  mobile app, without passing the user's API token to a browser.

## Stock rules

| Status | Rule |
| --- | --- |
| Critical | Available quantity is zero or less |
| Reorder | Available quantity is greater than zero but below minimum |
| Low buffer | Available quantity is at least minimum but below the configured multiplier |
| Healthy | Available quantity is at or above the configured multiplier |

`Available` currently means the sum of all InvenTree stock items which match
InvenTree's built-in `IN_STOCK_FILTER`, grouped by their exact part. Stock held
against a parent template's variants is not counted twice.

## Install or update in InvenTree

Use this pinned source URL in the plugin installer:

```text
git+https://github.com/damatter/inventree-inventory-manager.git@0.9.0
```

The equivalent `plugins.txt` entry is:

```text
inventree-inventory-manager @ git+https://github.com/damatter/inventree-inventory-manager.git@0.9.0
```

Leave the separate version field blank because the Git tag pins the release.
For either a fresh installation or an upgrade from an earlier version:

1. Back up the InvenTree database and media using the deployment's normal
   backup procedure.
2. Replace the existing Inventory Manager package line with the pinned `0.9.0`
   line above, or enter that source URL in the plugin installer.
3. Run the normal `invoke update` workflow so the package and plugin migrations
   are applied.
4. Restart both the InvenTree server and worker containers.
5. In Admin Center > Plugins, confirm that **Inventory Manager 0.9.0** is enabled.

No force recreation is required. The `0.9.0` tag must exist in the GitHub
repository before the pinned remote URL can be installed. For local testing
before publication, build the wheel with `python -m build` and install that
wheel into the same Python environment as InvenTree, then run steps 3–5.

## Development

The pure calculation code has no InvenTree dependency, so its tests can run in
a normal Python environment:

```console
python -m unittest discover -s tests -v
```

To install the package in an InvenTree development environment:

```console
python -m pip install --editable .
```

The package exposes `InventoryManagerPlugin` through the required
`inventree_plugins` entry-point group. Version 0.9.0 runs on InvenTree
1.3.2 through 1.8.x and was checked on 1.3.5 and 1.8.0. Stock history moved to
InvenTree's audit log in 1.7.0; `stock_history.py` reads whichever one the
installed version has.

## InvenTree report setup

1. Install the package and restart both the InvenTree server and background
   worker.
2. Enable **Inventory Manager** in Admin Center > Plugins.
3. Create a report template targeting the **Part** model.
4. Name it exactly **Inventory Replenishment Report**, or place
   `[inventory-manager:replenishment]` in its description.
5. Upload
   `src/inventory_manager/templates/inventory_manager/replenishment_report.html`.
6. Leave **Merge** disabled. The selected part only acts as the report anchor;
   the plugin evaluates every active, non-virtual part.

The plugin only performs the inventory query for a report carrying the name or
description marker above, so ordinary InvenTree reports are unaffected.

Create a second report template targeting the **Part** model for stock inflows:

1. Name it exactly **Monthly Stock Entry Report**, or add
   `[inventory-manager:stock-entries]` to its description.
2. Upload `src/inventory_manager/templates/inventory_manager/stock_entry_report.html`.
3. Leave **Merge** disabled.

The stock-entry report uses InvenTree's dated stock-history records for manual
stock-item creation, manual additions, purchase-order receipts, and completed
build output. It deliberately excludes returns and stock counts. Install **Part
Pricing 0.7.0 or newer** before Inventory Manager 0.9.0. Material value is the
active material cost per unit multiplied by the quantity entered; lowest and
highest sale prices come from the actual active customer price breaks. The
companion plugin converts all figures to InvenTree's default currency. Missing
pricing or exchange rates leave explicit blanks instead of failing the report.

Create a third report template targeting the **Part** model for stock removals:

1. Name it exactly **Daily Stock Removal Report**, or add
   `[inventory-manager:stock-removals]` to its description.
2. Upload
   `src/inventory_manager/templates/inventory_manager/stock_removal_report.html`.
3. Leave **Merge** disabled and ensure the template is enabled.

When upgrading, edit or replace an existing template with the packaged `0.9.0`
file so its columns and context names match the plugin. InvenTree stores report
templates separately from the Python package, so upgrading the plugin does not
overwrite a template that you have customized.

The removal report reads InvenTree's own stock history and
includes only **Stock manually removed** events. A removal performed from a Part
page still adjusts one or more stock items, so it appears in this report. Sales
shipments, build consumption, stock counts, and customer assignments are not
included. The report keeps the part, timestamp, removed quantity, user, and
notes when InvenTree deletes a depleted stock item. Serial, batch, and location
can only be displayed while that stock item still exists; displayed locations
are current locations, not guaranteed historical locations.

## Inventory Manager screen

Enable InvenTree's **Plugin URL Integration**, **Plugin UI Integration**, and
**Plugin Schedule Integration**, then reload the plugins. An **Inventory
Manager** item will appear in the main navigation. The same page is available
directly at `/plugin/inventory-manager/`.

All three report workflows are available to authenticated users with permission
to view the Part model used as the report anchor. Administrators can
also change the replenishment policy and delivery interval, plus the independent
stock-entry recipients, subject, enabled state, and delivery interval.
Automatic reports are retained in the Recent Reports list on the same screen.

Because stock-entry exports contain both material costs and customer sale
prices, those PDF / CSV actions and their accounting register follow Part
Pricing's existing security boundary. A non-superuser needs membership in the
configured **Pricing access group** plus both purchase-order and sales-order
view roles. Replenishment reporting is unchanged. Scheduled stock-entry email
delivery remains an administrator-configured server task.

Plugin settings and generated report records use InvenTree's own database
models, so the normal `invoke backup`, `invoke restore`, and `invoke update`
workflows include them. Install the same plugin version before restoring an
InvenTree database onto another server.

Version 0.4.0 added the `StockEntryReportRun` plugin table. Version 0.6.1 adds a
normal database migration which expands the period key and recipient fields for
interval reports and multiple recipients. Install the current plugin before
running `invoke update`; existing run history is retained. Each run stores its
period, PDF job, recipient, delivery state, error, and optional accounting
acknowledgement.

Version 0.7.0 replaces StockItem purchase-price valuation with Part Pricing's
batched material and customer-price snapshot.

Version 0.7.3 restores the proven InvenTree 1.3.5 generation paths: replenishment
reports use InvenTree's native report queue, while manual stock-entry reports
render synchronously with the selected date and pricing context. Both forms post
directly to the plugin backend even when Reporting is opened from `/web/`.
An indeterminate loading screen is shown without intercepting the form request;
the status page checks queued work server-side, downloads the completed PDF
without opening a new tab, and then returns to Reporting automatically. CSV
generation remains unchanged.

Version 0.8.0 adds the **Stock removed** PDF / CSV workflow without changing the
existing PDF generation paths. It defaults both date fields to the current
InvenTree-local date and filters exclusively on manual stock-removal history.

Version 0.9.0:

- runs on InvenTree 1.8 as well as 1.3;
- emailed stock-entry PDFs contain their dates and rows again. In 0.8.0 the
  attached PDF was empty although the CSV next to it was complete;
- accepts report intervals over 22 days. Longer ones no longer stop the plugin
  from loading. The worker checks once a day whether a report is due;
- keeps a missed period: only a delivered or acknowledged report moves the next
  one forward, and saving unrelated settings no longer postpones it;
- checks Part view permission on the CSV downloads and the mobile dashboard;
- writes numbers in the CSV files without trailing zeros, and never lets a typed
  note run as a spreadsheet formula.

There is no new migration. Existing report templates keep working.

## Generate a daily stock-removal report

1. Open **Reporting** from InvenTree search/dashboard, or browse directly to
   `/plugin/inventory-manager/`.
2. Find the **Stock removed** card. Both date fields default to today.
3. Leave the dates unchanged for today's sign-out report, or choose an inclusive
   start and end date for historical reporting. The maximum range is one year.
4. Select **Generate PDF** for the editable formal report, or **Generate CSV**
   for spreadsheet/accounting work. The PDF downloads automatically when it is
   ready.

Dates use the timezone configured for InvenTree. If a removal near midnight
appears on the adjacent day, verify the InvenTree server timezone before changing
the report.

If the report is empty, confirm that the stock action appears in the item's
tracking history as **Stock manually removed**, that the selected dates include
the event in InvenTree's timezone, and that the removal was not a build
consumption or sales shipment. If PDF generation says the template is missing,
create or enable the **Daily Stock Removal Report** Part template described
above and upload the packaged HTML file again.

## Automatic email reporting

Before using email delivery, configure and verify InvenTree's outgoing email
settings. Then open the **Reporting** screen and:

1. Enter one or more comma-separated recipient email addresses and, optionally,
   customize the email subject.
2. Save the settings.
3. Select **Send test email** and confirm that the PDF and CSV arrive as email
   attachments.
4. Enable automatic reporting, choose the interval in days, and save the
   settings again.

Each scheduled job creates a new replenishment PDF, retains it in Recent
Reports, and emails it to the saved recipient as an attachment. The first run
is scheduled when the automation settings are saved; later runs repeat at the
configured interval.

Stock-entry delivery has its own recipients, subject, toggle, and interval in
days. Each scheduled report covers the complete period since the last successful
delivery, and its period key prevents a successful interval from being sent
twice. After the
recipient enters the totals in the accounting system, they return to Reporting
and use **Mark Recorded** with an accounting reference or note. Unacknowledged
periods stay visible in the register.

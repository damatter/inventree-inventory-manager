"""InvenTree plugin entry point."""

from datetime import date, timedelta

from plugin import InvenTreePlugin
from plugin.mixins import (
    AppMixin,
    ReportMixin,
    ScheduleMixin,
    SettingsMixin,
    UrlsMixin,
    UserInterfaceMixin,
)

from .automation import STOCK_ENTRY, STOCK_REMOVAL, take_prepared_context
from .csv_exports import replenishment_csv, stock_entry_csv
from .emailing import (
    DEFAULT_EMAIL_SUBJECT,
    generate_and_email_replenishment_report,
    send_stock_entry_report_email,
)
from .inventory import InventoryPolicy
from .mobile import MobileAppMixin
from .reports import (
    build_report_context,
    is_replenishment_report_template,
    is_stock_entry_report_template,
    is_stock_removal_report_template,
)
from .stock_entries import (
    build_stock_entry_context,
    previous_month_window,
    scheduled_stock_entry_window,
    user_can_view_stock_entry_pricing,
)
from .stock_removals import build_stock_removal_context


class InventoryManagerPlugin(
    MobileAppMixin,
    ReportMixin,
    SettingsMixin,
    ScheduleMixin,
    AppMixin,
    UrlsMixin,
    UserInterfaceMixin,
    InvenTreePlugin,
):
    """Provide replenishment reports, settings, and scheduled generation."""

    NAME = "InventoryManager"
    SLUG = "inventory-manager"
    TITLE = "Inventory Manager"
    DESCRIPTION = "Stock-level reporting and replenishment planning"
    VERSION = "0.9.0"
    AUTHOR = "Matt Dick"
    MIN_VERSION = "1.3.2"
    MAX_VERSION = "1.8.99"
    LICENSE = "MIT"

    MOBILE_APP_FEATURES = (
        {
            "feature_type": "dashboard",
            "key": "reporting-shortcut",
            "title": "Reporting",
            "renderer": "summary-list-v1",
            "endpoint": "/plugin/inventory-manager/mobile/dashboard/",
        },
    )

    SETTINGS = {
        "DEFAULT_MINIMUM_STOCK": {
            "name": "Default minimum stock",
            "description": (
                "Minimum used when a part does not have minimum stock configured"
            ),
            "default": 2,
            "validator": int,
        },
        "LOW_BUFFER_MULTIPLIER": {
            "name": "Low-buffer multiplier",
            "description": (
                "Stock below this multiple of the minimum is shown as low buffer"
            ),
            "default": 2.0,
            "validator": float,
        },
        "EMAIL_RECIPIENT": {
            "name": "Report recipients",
            "description": "Comma-separated email addresses that receive reports",
            "default": "",
            "validator": str,
        },
        "EMAIL_SUBJECT": {
            "name": "Email subject",
            "description": "Subject line used for replenishment report emails",
            "default": DEFAULT_EMAIL_SUBJECT,
            "validator": str,
        },
        "AUTOMATION_ENABLED": {
            "name": "Automatic reports",
            "description": "Generate and email a report on a repeating schedule",
            "default": False,
            "validator": bool,
        },
        "AUTOMATION_INTERVAL_DAYS": {
            "name": "Report interval",
            "description": "Number of days between automatic replenishment reports",
            "default": 7,
            "validator": int,
            "units": "days",
        },
        "MONTHLY_STOCK_REPORT_ENABLED": {
            "name": "Automatic stock-entry reports",
            "description": "Email inventory inflows on a repeating interval",
            "default": False,
            "validator": bool,
        },
        "STOCK_ENTRY_EMAIL_RECIPIENT": {
            "name": "Stock-entry report recipients",
            "description": (
                "Comma-separated addresses; blank uses the replenishment recipients"
            ),
            "default": "",
            "validator": str,
        },
        "STOCK_ENTRY_EMAIL_SUBJECT": {
            "name": "Stock-entry email subject",
            "description": "Subject used for inventory-inflow reports",
            "default": "DiCor Stock Entry Report",
            "validator": str,
        },
        "STOCK_ENTRY_AUTOMATION_INTERVAL_DAYS": {
            "name": "Stock-entry report interval",
            "description": "Number of days between automatic stock-entry reports",
            "default": 30,
            "validator": int,
            "units": "days",
        },
        "REPLENISHMENT_NEXT_DATE": {
            "name": "Next replenishment report",
            "description": "Date of the next automatic report (kept by the plugin)",
            "default": "",
            "validator": str,
            "hidden": True,
        },
        "STOCK_ENTRY_NEXT_DATE": {
            "name": "Next stock-entry report",
            "description": "Date of the next automatic report (kept by the plugin)",
            "default": "",
            "validator": str,
            "hidden": True,
        },
    }

    # Task name -> (method run by the worker, setting holding the next due date)
    AUTOMATIC_REPORTS = {
        "replenishment_report": ("run_scheduled_report", "REPLENISHMENT_NEXT_DATE"),
        "monthly_stock_entry_report": (
            "run_scheduled_stock_entry_report",
            "STOCK_ENTRY_NEXT_DATE",
        ),
    }

    @property
    def control_panel_url(self) -> str:
        """Return the plugin URL as a root-relative browser address."""

        return f"/{self.base_url.lstrip('/')}"

    def get_inventory_policy(self) -> InventoryPolicy:
        """Build the current report policy from persistent plugin settings."""

        return InventoryPolicy(
            assumed_minimum=self._setting("DEFAULT_MINIMUM_STOCK", 2),
            target_multiplier=self._setting("LOW_BUFFER_MULTIPLIER", 2),
        )

    def _setting(self, key: str, default: object) -> object:
        """Read a setting while remaining safe during early plugin startup."""

        try:
            value = self.get_setting(key, backup_value=default)
        except Exception:
            return default

        return default if value in (None, "") else value

    def automation_enabled(self) -> bool:
        """Return whether scheduled report generation is enabled."""

        value = self._setting("AUTOMATION_ENABLED", False)
        if isinstance(value, str):
            return value.strip().casefold() in {"1", "true", "yes", "on"}
        return bool(value)

    def automation_interval_days(self) -> int:
        """Return the validated automatic report interval."""

        try:
            value = int(self._setting("AUTOMATION_INTERVAL_DAYS", 7))
        except (TypeError, ValueError):
            value = 7
        return min(max(value, 1), 365)

    def email_recipient(self) -> str:
        """Return the configured automatic report recipient."""

        return str(self._setting("EMAIL_RECIPIENT", "") or "").strip()

    def email_subject(self) -> str:
        """Return the configured report email subject."""

        value = str(
            self._setting("EMAIL_SUBJECT", DEFAULT_EMAIL_SUBJECT) or ""
        ).strip()
        return value or DEFAULT_EMAIL_SUBJECT

    def monthly_stock_report_enabled(self) -> bool:
        value = self._setting("MONTHLY_STOCK_REPORT_ENABLED", False)
        if isinstance(value, str):
            return value.strip().casefold() in {"1", "true", "yes", "on"}
        return bool(value)

    def stock_entry_email_subject(self) -> str:
        return str(
            self._setting("STOCK_ENTRY_EMAIL_SUBJECT", "DiCor Stock Entry Report")
            or "DiCor Stock Entry Report"
        ).strip()

    def stock_entry_email_recipient(self) -> str:
        """Return the independently configurable stock-entry recipient."""

        value = str(self._setting("STOCK_ENTRY_EMAIL_RECIPIENT", "") or "").strip()
        return value or self.email_recipient()

    def stock_entry_automation_interval_days(self) -> int:
        """Return the validated stock-entry delivery interval."""

        try:
            value = int(self._setting("STOCK_ENTRY_AUTOMATION_INTERVAL_DAYS", 30))
        except (TypeError, ValueError):
            value = 30
        return min(max(value, 1), 365)

    def _report_schedule(self, task_key: str) -> tuple[bool, int]:
        """Return whether one automatic report is on, and its interval in days."""

        if task_key == "replenishment_report":
            return (
                self.automation_enabled() and bool(self.email_recipient()),
                self.automation_interval_days(),
            )
        return (
            self.monthly_stock_report_enabled()
            and bool(self.stock_entry_email_recipient()),
            self.stock_entry_automation_interval_days(),
        )

    def get_scheduled_tasks(self) -> dict[str, dict[str, object]]:
        """Register one daily check for each automatic report that is on.

        The interval itself can't be the schedule. InvenTree stores it in minutes in
        a small integer column, which overflows from 23 days and then stops the
        whole plugin from loading.
        """

        return {
            task_key: {"func": function, "schedule": "D", "repeats": -1}
            for task_key, (function, _setting) in self.AUTOMATIC_REPORTS.items()
            if self._report_schedule(task_key)[0]
        }

    def next_report_date(self, task_key: str) -> date | None:
        """Return the recorded due date of an automatic report, if there is one."""

        value = self._setting(self.AUTOMATIC_REPORTS[task_key][1], "")
        try:
            return date.fromisoformat(str(value).strip())
        except ValueError:
            return None

    def _set_next_report_date(self, task_key: str, value: date | None) -> None:
        self.set_setting(
            self.AUTOMATIC_REPORTS[task_key][1], value.isoformat() if value else ""
        )

    def report_is_due(self, task_key: str) -> bool:
        """Return whether the daily check should deliver this report today.

        With no recorded date the first check delivers. That is also what happens
        after upgrading, because the task keeps the run time it already had.
        """

        from django.utils import timezone

        due = self.next_report_date(task_key)
        return due is None or due <= timezone.localdate()

    def _schedule_following_report(self, task_key: str) -> None:
        """Record the next due date. Only called after a successful delivery."""

        from django.utils import timezone

        _enabled, days = self._report_schedule(task_key)
        self._set_next_report_date(
            task_key, timezone.localdate() + timedelta(days=days)
        )

    def refresh_automation_schedule(self) -> None:
        """Apply an automation setting change without requiring a plugin reload."""

        from django.utils import timezone
        from django_q.models import Schedule

        if self.get_scheduled_tasks():
            self.register_tasks()

        today = timezone.localdate()
        for task_key in self.AUTOMATIC_REPORTS:
            schedule = Schedule.objects.filter(name=self.get_task_name(task_key))
            enabled, days = self._report_schedule(task_key)
            if not enabled:
                schedule.delete()
                self._set_next_report_date(task_key, None)
                continue

            # Saving an unrelated setting must not push the next report back.
            latest = today + timedelta(days=days)
            current = self.next_report_date(task_key)
            if current is None or current > latest:
                self._set_next_report_date(task_key, latest)
            schedule.filter(next_run__lte=timezone.now()).update(
                next_run=timezone.now() + timedelta(days=1)
            )

    def send_configured_report_email(self):
        """Generate and email a report using the saved delivery settings."""

        context = build_report_context(policy=self.get_inventory_policy())
        return generate_and_email_replenishment_report(
            self.email_recipient(),
            self.email_subject(),
            replenishment_csv(context),
        )

    def run_scheduled_report(self) -> None:
        """Generate and email the configured automatic replenishment report."""

        task_key = "replenishment_report"
        if self._report_schedule(task_key)[0] and self.report_is_due(task_key):
            self.send_configured_report_email()
            self._schedule_following_report(task_key)

    def send_stock_entry_test_email(self):
        """Send the latest interval without adding it to the accounting register."""

        from django.utils import timezone

        from .automation import generate_stock_entry_report

        recipient = self.stock_entry_email_recipient()
        if not recipient:
            return None
        start, end = scheduled_stock_entry_window(
            timezone.localdate(), self.stock_entry_automation_interval_days()
        )
        context = build_stock_entry_context(start, end)
        output = generate_stock_entry_report(start, end, context=context)
        send_stock_entry_report_email(
            output,
            recipient,
            start,
            end,
            self.stock_entry_email_subject(),
            stock_entry_csv(context),
        )
        return output

    def run_scheduled_stock_entry_report(self, force: bool = False):
        """Generate, email, and retain one idempotent interval report."""

        recipient = self.stock_entry_email_recipient()
        if (not force and not self.monthly_stock_report_enabled()) or not recipient:
            return None

        task_key = "monthly_stock_entry_report"
        if not force and not self.report_is_due(task_key):
            return None

        from django.utils import timezone

        from .automation import generate_stock_entry_report
        from .models import StockEntryReportRun

        today = timezone.localdate()
        start, end = scheduled_stock_entry_window(
            today, self.stock_entry_automation_interval_days()
        )
        scheduled = StockEntryReportRun.objects.filter(
            kind__in=[
                StockEntryReportRun.Kind.SCHEDULED,
                StockEntryReportRun.Kind.MONTHLY,
            ]
        )
        # Only a report that was really sent moves the period on.
        latest = (
            scheduled.filter(
                status__in=[
                    StockEntryReportRun.Status.EMAILED,
                    StockEntryReportRun.Status.ACKNOWLEDGED,
                ]
            )
            .order_by("-period_end")
            .first()
        )
        if latest and latest.period_end >= end:
            self._schedule_following_report(task_key)
            return latest
        if latest and latest.period_end < end:
            candidate_start = latest.period_end + timedelta(days=1)
            if candidate_start <= end:
                start = candidate_start
        elif latest is None:
            # Nothing was ever delivered: keep covering the first failed attempt.
            first = scheduled.order_by("period_start").first()
            if first and first.period_start < start:
                start = first.period_start

        period_key = f"{start.isoformat()}:{end.isoformat()}"
        run, _ = StockEntryReportRun.objects.get_or_create(
            period_key=period_key,
            defaults={
                "kind": StockEntryReportRun.Kind.SCHEDULED,
                "period_start": start,
                "period_end": end,
                "recipient": recipient,
            },
        )
        if run.status in {
            StockEntryReportRun.Status.EMAILED,
            StockEntryReportRun.Status.ACKNOWLEDGED,
        }:
            self._schedule_following_report(task_key)
            return run

        try:
            stock_context = build_stock_entry_context(start, end)
            output = generate_stock_entry_report(start, end, context=stock_context)
            run.output_id = output.pk
            run.status = StockEntryReportRun.Status.GENERATED
            run.error = ""
            run.save(update_fields=["output_id", "status", "error"])
            send_stock_entry_report_email(
                output,
                recipient,
                start,
                end,
                self.stock_entry_email_subject(),
                stock_entry_csv(stock_context),
            )
            run.status = StockEntryReportRun.Status.EMAILED
            run.sent_at = timezone.now()
            run.save(update_fields=["status", "sent_at"])
        except Exception as error:
            run.status = StockEntryReportRun.Status.FAILED
            run.error = str(error)
            run.save(update_fields=["status", "error"])
            raise

        self._schedule_following_report(task_key)
        return run

    def run_monthly_stock_entry_report(self, force: bool = False):
        """Compatibility alias for installations with an older queued task."""

        return self.run_scheduled_stock_entry_report(force=force)

    def days_until_next_email(self, task_key: str) -> int | None:
        """Return the number of days until an automatic report is due."""

        import math

        from django.utils import timezone
        from django_q.models import Schedule

        schedule = Schedule.objects.filter(name=self.get_task_name(task_key)).first()
        if schedule is None or schedule.next_run is None:
            return None

        due = self.next_report_date(task_key)
        if due is not None:
            return max(0, (due - timezone.localdate()).days)
        seconds = (schedule.next_run - timezone.now()).total_seconds()
        return max(0, math.ceil(seconds / 86400))

    def setup_urls(self):
        """Expose the simple Inventory Manager control panel."""

        from django.urls import path
        from InvenTree.permissions import auth_exempt

        def authenticated_mobile_dashboard(request, *args, **kwargs):
            """Apply DRF token authentication without importing it at startup."""

            from rest_framework.decorators import api_view, permission_classes
            from rest_framework.permissions import IsAuthenticated

            @api_view(["GET"])
            @permission_classes([IsAuthenticated])
            def view(api_request):
                return self.mobile_dashboard_view(api_request)

            return view(request, *args, **kwargs)

        return [
            path(
                "reporting.js",
                auth_exempt(self.reporting_script_view),
                name="reporting-script",
            ),
            path(
                "mobile/dashboard/",
                authenticated_mobile_dashboard,
                name="mobile-dashboard",
            ),
            path("", self.control_panel_view, name="control-panel"),
            path(
                "report/<int:output_id>/",
                self.report_status_view,
                name="report-status",
            ),
        ]

    def control_panel_view(self, request):
        """Render the settings and manual report interface."""

        from .views import control_panel

        return control_panel(request, self)

    def report_status_view(self, request, output_id: int):
        """Show report progress and redirect to the completed PDF."""

        from .views import report_status

        return report_status(request, self, output_id)

    def reporting_script_view(self, request):
        """Serve the Reporting UI helper without relying on collectstatic."""

        from .views import reporting_script

        return reporting_script(request)

    def mobile_dashboard_view(self, request):
        """Return a native, token-authenticated replenishment summary."""

        from rest_framework.response import Response

        from .views import _require_part_access

        _require_part_access(request.user)

        context = build_report_context(policy=self.get_inventory_policy())
        summary = context["inventory_summary"]
        rows = context["replenishment_items"][:8]

        overview = [
            {"label": "Critical", "value": str(summary["critical_count"])},
            {"label": "Reorder", "value": str(summary["reorder_count"])},
            {"label": "Low buffer", "value": str(summary["low_buffer_count"])},
            {"label": "Parts evaluated", "value": str(summary["parts_evaluated"])},
        ]
        attention = [
            {
                "label": str(row["part_name"]),
                "value": str(row["status"]).replace("_", " ").title(),
                "detail": (
                    f"Available {row['available']} | "
                    f"Suggested order {row['suggested_order']}"
                ),
                "action": {
                    "type": "model_detail",
                    "model": "part",
                    "pk": row["part_id"],
                },
            }
            for row in rows
        ]

        sections = [{"title": "Stock overview", "items": overview}]
        if attention:
            sections.append({"title": "Needs attention", "items": attention})

        try:
            from .models import StockEntryReportRun

            latest = StockEntryReportRun.objects.first()
        except Exception:
            latest = None
        if latest:
            sections.append(
                {
                    "title": "Stock-entry accounting",
                    "items": [
                        {
                            "label": f"{latest.period_start} to {latest.period_end}",
                            "value": latest.get_status_display(),
                            "detail": latest.accounting_reference
                            or "Open the web Reporting page to record acknowledgement",
                        }
                    ],
                }
            )

        return Response(
            {
                "schema_version": self.MOBILE_APP_SCHEMA_VERSION,
                "title": "Reporting",
                "description": "Stock health and replenishment planning",
                "sections": sections,
            }
        )

    def get_ui_navigation_items(self, request, context, **kwargs):
        """Avoid InvenTree's SPA-only navigation tabs for this server page."""

        del request, context, kwargs
        return []

    def get_ui_spotlight_actions(self, request, context, **kwargs):
        """Provide a working Reporting command in InvenTree search."""

        del request, context, kwargs
        return [
            {
                "key": "open-reporting",
                "title": "Reporting",
                "description": "Open stock reports and replenishment settings",
                "icon": "ti:report-analytics",
                "source": f"{self.control_panel_url}reporting.js:openReporting?v={self.VERSION}",
            }
        ]

    def get_ui_dashboard_items(self, request, context, **kwargs):
        """Offer an optional one-click Reporting dashboard card."""

        del request, context, kwargs
        return [
            {
                "key": "reporting-shortcut",
                "title": "Reporting",
                "description": "Stock reports and replenishment settings",
                "source": (
                    f"{self.control_panel_url}reporting.js:renderReportingShortcut?v={self.VERSION}"
                ),
                "options": {
                    "width": 3,
                    "height": 2,
                    **self.mobile_app_options(
                        "summary-list-v1",
                        "/plugin/inventory-manager/mobile/dashboard/",
                    ),
                },
            }
        ]

    def add_report_context(
        self, report_instance, model_instance, requester, context
    ) -> None:
        """Inject this plugin's data while InvenTree renders one of its reports.

        ``requester`` is the request before InvenTree 1.4.0 and the user since then.
        """

        del model_instance

        if is_replenishment_report_template(report_instance):
            context.update(build_report_context(policy=self.get_inventory_policy()))
        elif is_stock_entry_report_template(report_instance):
            prepared = take_prepared_context(STOCK_ENTRY)
            if prepared is None:
                # Printed from InvenTree's own print menu: last month, and prices
                # only for someone who is known to have access to them.
                user = getattr(requester, "user", requester)
                prepared = build_stock_entry_context(
                    *previous_month_window(),
                    include_pricing=(
                        user is not None and user_can_view_stock_entry_pricing(user)
                    ),
                )
            context.update(prepared)
        elif is_stock_removal_report_template(report_instance):
            prepared = take_prepared_context(STOCK_REMOVAL)
            if prepared is None:
                from django.utils import timezone

                today = timezone.localdate()
                prepared = build_stock_removal_context(today, today)
            context.update(prepared)

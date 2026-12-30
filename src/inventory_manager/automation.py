"""Report generation helpers shared by manual and scheduled actions."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any
from urllib.parse import urlsplit

from .reports import (
    REPORT_DESCRIPTION_MARKER,
    REPORT_NAME,
    STOCK_ENTRY_DESCRIPTION_MARKER,
    STOCK_ENTRY_REPORT_NAME,
    STOCK_REMOVAL_DESCRIPTION_MARKER,
    STOCK_REMOVAL_REPORT_NAME,
)

PLUGIN_SLUG = "inventory-manager"
STOCK_ENTRY = "stock-entry"
STOCK_REMOVAL = "stock-removal"


# The report data prepared for the print that is running right now. InvenTree calls
# the plugin back while it renders, and since 1.4.0 it no longer passes the request
# along, so the data can't travel on the request.
_prepared_report: ContextVar[dict[str, Any] | None] = ContextVar(
    "inventory_manager_prepared_report", default=None
)


def take_prepared_context(kind: str) -> dict[str, Any] | None:
    """Return the data prepared for the running print, if it is of this kind."""

    prepared = _prepared_report.get()
    if prepared is None or prepared["kind"] != kind:
        return None
    prepared["used"] = True
    return prepared["context"]


class ReportSetupError(RuntimeError):
    """Raised when the replenishment report cannot be generated yet."""


def _background_report_request(user=None):
    """Return a real request rooted at InvenTree's configured public host."""

    from django.contrib.auth.models import AnonymousUser
    from django.test import RequestFactory
    from InvenTree.helpers_model import get_base_url

    configured_url = str(get_base_url() or "").strip()
    if not configured_url:
        configured_url = "http://localhost"
    elif "://" not in configured_url:
        # Django Sites commonly stores only a domain. InvenTree deployments are
        # HTTPS by default, while an explicit http:// URL remains respected.
        configured_url = f"https://{configured_url.lstrip('/')}"

    parsed_url = urlsplit(configured_url)
    host = parsed_url.netloc or "localhost"
    secure = parsed_url.scheme.casefold() == "https"

    request = RequestFactory().get(
        "/plugin/inventory-manager/",
        secure=secure,
        HTTP_HOST=host,
    )
    request.user = user if user is not None else AnonymousUser()
    return request


def find_replenishment_template():
    """Return the enabled report template configured for this plugin."""

    from report.models import ReportTemplate

    templates = ReportTemplate.objects.filter(enabled=True)
    template = templates.filter(name__iexact=REPORT_NAME).first()

    if template is None:
        template = templates.filter(
            description__icontains=REPORT_DESCRIPTION_MARKER
        ).first()

    if template is None:
        raise ReportSetupError(
            "No enabled Inventory Replenishment Report template was found."
        )

    return template


def find_stock_entry_template():
    """Return the enabled stock-entry report template configured for this plugin."""

    from report.models import ReportTemplate

    templates = ReportTemplate.objects.filter(enabled=True)
    template = templates.filter(name__iexact=STOCK_ENTRY_REPORT_NAME).first()
    if template is None:
        template = templates.filter(
            description__icontains=STOCK_ENTRY_DESCRIPTION_MARKER
        ).first()
    if template is None:
        raise ReportSetupError("No enabled Monthly Stock Entry Report template was found.")
    return template


def find_stock_removal_template():
    """Return the enabled manual stock-removal report template."""

    from report.models import ReportTemplate

    templates = ReportTemplate.objects.filter(enabled=True)
    template = templates.filter(name__iexact=STOCK_REMOVAL_REPORT_NAME).first()
    if template is None:
        template = templates.filter(
            description__icontains=STOCK_REMOVAL_DESCRIPTION_MARKER
        ).first()
    if template is None:
        raise ReportSetupError("No enabled Daily Stock Removal Report template was found.")
    return template


def report_anchor(template):
    """Return one model object used to anchor the inventory-wide report."""

    model = template.get_model()
    if model is None:
        raise ReportSetupError("The report template does not have a valid model type.")

    queryset = model.objects.all()
    filters = template.get_filters()
    if filters:
        queryset = queryset.filter(**filters)

    if model.__name__ == "Part":
        queryset = queryset.filter(active=True, virtual=False)

    anchor = queryset.order_by("pk").first()
    if anchor is None:
        raise ReportSetupError("No matching part is available to generate the report.")

    return anchor


def _check_report_permission(user: Any | None, template) -> None:
    """Apply the same model-view permission check as InvenTree report printing."""

    if not user or not getattr(user, "is_authenticated", False):
        return

    from django.core.exceptions import PermissionDenied
    from users.permissions import check_user_permission

    if not check_user_permission(user, template.get_model(), "view"):
        raise PermissionDenied(
            "You do not have permission to view the report template model."
        )


def _tag_output(output):
    """Mark a generated output as belonging to Inventory Manager."""

    output.plugin = PLUGIN_SLUG
    output.save(update_fields=["plugin"])
    return output


def queue_replenishment_report(request):
    """Queue a PDF through the native print path of the installed InvenTree."""

    from common.models import DataOutput
    from report.api import ReportPrint

    template = find_replenishment_template()
    anchor = report_anchor(template)
    _check_report_permission(getattr(request, "user", None), template)

    # Calling the installed ReportPrint implementation is important here. The
    # background task signature changed between supported InvenTree releases.
    response = ReportPrint().print(template, [anchor], request)
    output_id = response.data.get("pk")

    if not output_id:
        raise ReportSetupError("InvenTree did not return a report job identifier.")

    output = DataOutput.objects.get(pk=output_id)
    return _tag_output(output)


def generate_replenishment_report():
    """Generate a PDF synchronously from an existing scheduled worker task."""

    template = find_replenishment_template()
    anchor = report_anchor(template)
    output = template.print([anchor])

    if output is None:
        raise ReportSetupError("The scheduled report did not produce an output.")

    return _tag_output(output)


def _print_prepared_report(template, kind: str, context: dict[str, Any], request):
    """Print one inventory-wide report from data that was prepared beforehand."""

    user = getattr(request, "user", None)
    _check_report_permission(user, template)
    anchor = report_anchor(template)

    prepared = {"kind": kind, "context": context, "used": False}
    token = _prepared_report.set(prepared)
    try:
        # InvenTree before 1.4.0 reads "request", newer versions read "user", and
        # both ignore the other one.
        output = template.print(
            [anchor],
            request=request or _background_report_request(),
            user=user if getattr(user, "is_authenticated", False) else None,
        )
    finally:
        _prepared_report.reset(token)

    if output is None:
        raise ReportSetupError(f"The {kind} report did not produce an output.")
    if not prepared["used"]:
        # InvenTree logs plugin errors and carries on, which would leave a PDF that
        # wrongly says nothing happened in this period.
        raise ReportSetupError(
            f"InvenTree printed the {kind} report without its data, so it was discarded."
        )
    return _tag_output(output)


def generate_stock_entry_report(start, end, request=None, context=None):
    """Synchronously generate a stock-entry PDF for an explicit date window."""

    template = find_stock_entry_template()
    if context is None:
        from .stock_entries import build_stock_entry_context

        context = build_stock_entry_context(start, end)
    return _print_prepared_report(template, STOCK_ENTRY, context, request)


def generate_stock_removal_report(start, end, request=None, context=None):
    """Synchronously generate a manual-removal PDF for a date window."""

    template = find_stock_removal_template()
    if context is None:
        from .stock_removals import build_stock_removal_context

        context = build_stock_removal_context(start, end)
    return _print_prepared_report(template, STOCK_REMOVAL, context, request)

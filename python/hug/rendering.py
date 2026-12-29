"""Renderer API 1. Load optional hosts only when a specific capability is used."""

from importlib import import_module

API = 1
_EXPORTS = {
    "Directory": ("_flutter_project", "Directory"),
    "Form": ("_components", "Form"),
    "Library": ("_flutter_library", "Library"),
    "MAX_ITEMS": ("_native", "MAX_ITEMS"),
    "MAX_ROWS": ("_native", "MAX_ROWS"),
    "Navigation": ("_flutter_navigation", "Navigation"),
    "Page": ("_pages", "Page"),
    "PageAccount": ("_page_guard", "PageAccount"),
    "PageSession": ("_page_guard", "PageSession"),
    "PlanError": ("_native", "PlanError"),
    "Project": ("_flutter_project", "Project"),
    "ProjectionError": ("_projection", "ProjectionError"),
    "adaptive_select": ("_adaptive", "select"),
    "async_worker": ("_worker", "_async_worker"),
    "bindings": ("_registry", "bindings"),
    "capture_images": ("_image_proof", "capture_images"),
    "capture_table": ("_table_proof", "capture_table"),
    "catalog": ("_flutter_project", "catalog"),
    "check_route": ("_native", "check_route"),
    "compile_result": ("_projection", "compile_result"),
    "control": ("_invariants", "control"),
    "describe": ("_pages", "describe"),
    "desktop_form": ("_native", "desktop_form"),
    "desktop_images": ("_native", "desktop_images"),
    "destination_connect": ("_destination", "connect"),
    "destination_options": ("_destination", "options"),
    "field_widget": ("_desktop", "field_widget"),
    "form_widget": ("_desktop", "form_widget"),
    "guarantees": ("_postconditions", "guarantees"),
    "handler": ("_worker", "_handler"),
    "handshake": ("_worker", "_handshake"),
    "hide_default": ("_signatures", "_hide_default"),
    "identify": ("_providers", "identify"),
    "load": ("_worker", "_load"),
    "module_name": ("_flutter_project", "module_name"),
    "page_widget": ("_desktop", "page_widget"),
    "planning": ("_worker", "planning"),
    "prepare_site": ("_worker", "prepare_site"),
    "presentation": ("_native", "presentation"),
    "public_hints": ("_projection", "_public_hints"),
    "reading": ("_effects", "reading"),
    "record_describe": ("_records", "describe"),
    "record_hint": ("_diagnostics", "record_hint"),
    "registered": ("_worker", "registered"),
    "report_store_issue": ("_worker", "_report_store_issue"),
    "requirements": ("_invariants", "requirements"),
    "resolve": ("_surfaces", "resolve"),
    "resolved_signature": ("_worker", "resolved_signature"),
    "resources": ("_worker", "resources"),
    "reviewed_library": ("_flutter_project", "reviewed_library"),
    "scan": ("_surfaces", "scan"),
    "select_surface": ("_surfaces", "select"),
    "selected_signature": ("_worker", "selected_signature"),
    "shape": ("_worker", "shape"),
    "startup_hint": ("_diagnostics", "startup_hint"),
    "table": ("_components", "table"),
    "table_filters": ("_pages", "_table_filters"),
    "table_reader": ("_pages", "_table_reader"),
    "verify": ("_requirements", "verify"),
}


def __dir__():
    return sorted(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    source, attribute = _EXPORTS[name]
    value = getattr(import_module("." + source, "hug"), attribute)
    globals()[name] = value
    return value

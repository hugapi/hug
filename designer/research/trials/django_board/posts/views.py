from django.db import DatabaseError
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import render
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import Message
from .models import recent_posts


@require_http_methods(["GET", "POST"])
@never_cache
def home(request):
    cursor = request.GET.get("cursor")
    if cursor is not None:
        if not (
            cursor.isascii()
            and cursor.isdecimal()
            and len(cursor) <= 19
            and 0 < int(cursor) < 2**63
        ):
            return HttpResponseBadRequest("Invalid page.")
        cursor = int(cursor)
    fragment = request.method == "GET" and request.headers.get("X-Board") == "rows"
    context = {"cursor": cursor}
    if request.method == "POST":
        form = Message(request.POST)
        if form.is_valid():
            form.save()
            request.session["email"] = form.cleaned_data["email"]
            request.session["posted"] = True
            return HttpResponse(status=303, headers={"Location": "/"})
        context["form"] = form
    elif not fragment:
        context["form"] = Message(initial={"email": request.session.get("email", "")})
        if request.session.pop("posted", False):
            context["saved"] = True
            context["form"].fields["text"].widget.attrs["autofocus"] = True
    try:
        context.update(recent_posts(cursor, limit=20))
    except DatabaseError:
        context["unavailable"] = True
    return render(
        request,
        "rows.html" if fragment else "index.html",
        context,
        status=400 if request.method == "POST" else 200,
    )


urlpatterns = [path("", home)]

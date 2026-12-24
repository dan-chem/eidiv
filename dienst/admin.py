from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.urls import path, reverse
from django.utils.html import format_html
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string

from core.services.mail import send_mail_with_pdf_to_active
from core.services.nummern import stornieren, stornierung_aufheben
from core.utils.files import safe_filename

from .services import assign_running_number, render_html_to_pdf_bytes

from .models import (
    Dienst,
    DienstFahrzeug,
    DienstAbrollbehaelter,
    DienstAnhaenger,
    DienstTeilnahme,
)

# Inlines
class DienstFahrzeugInline(admin.TabularInline):
    model = DienstFahrzeug
    extra = 0
    # In der Neuanlage wird 'stunden' nicht mehr als Spalte gezeigt; Admin-Inline reduziert sich entsprechend
    fields = ("fahrzeug", "kilometer")
    # optional, wenn du viele Fahrzeuge hast: Autocomplete
    autocomplete_fields = ("fahrzeug",)

class DienstAbrollInline(admin.TabularInline):
    model = DienstAbrollbehaelter
    extra = 0
    # 'erforderlich' wird in der Dienst-Neuanlage nicht erfasst; Admin-Inline zeigt nur Behälter
    fields = ("abrollbehaelter",)
    autocomplete_fields = ("abrollbehaelter",)

class DienstAnhaengerInline(admin.TabularInline):
    model = DienstAnhaenger
    extra = 0
    fields = ("anhaenger", "kilometer")
    autocomplete_fields = ("anhaenger",)

class DienstTeilnahmeInline(admin.TabularInline):
    model = DienstTeilnahme
    extra = 0
    fields = ("mitglied", "fahrzeug", "geraetehaus", "gruppenfuehrer", "maschinist", "agt_minuten", "fahrzeug_funktion")
    autocomplete_fields = ("mitglied", "fahrzeug")

@admin.register(Dienst)
class DienstAdmin(admin.ModelAdmin):
    date_hierarchy = "start_dt"
    list_display = ("nummer_formatiert", "kennung", "storniert", "titel", "jugenddienst", "start_dt", "ende_dt", "obj_actions")
    search_fields = ("titel", "kennung")
    list_filter = ("storniert", "jugenddienst", "year")
    readonly_fields = ("year", "seq", "nummer_formatiert", "kennung", "storniert", "storniert_am", "created_at", "created_by", "dauer_stunden")

    fieldsets = (
        ("Allgemein", {"fields": ("titel", "jugenddienst", "start_dt", "ende_dt", "beschreibung")}),
        ("Nummer/Meta", {
            "fields": ("year", "seq", "nummer_formatiert", "kennung", "storniert", "storniert_am", "created_at", "created_by", "dauer_stunden"),
            "classes": ("collapse",),
        }),
    )

    inlines = [DienstFahrzeugInline, DienstAbrollInline, DienstAnhaengerInline, DienstTeilnahmeInline]

    # Objekt-Tools Spalte
    def obj_actions(self, obj):
        return format_html(
            '<a class="button" href="{}" target="_blank">PDF</a>&nbsp;'
            '<a class="button" href="{}">Mail erneut</a>',
            reverse('admin:dienst_dienst_pdf', args=[obj.pk]),
            reverse('admin:dienst_dienst_resend', args=[obj.pk]),
        )
    obj_actions.short_description = "Aktionen"

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path("<int:pk>/pdf/", self.admin_site.admin_view(self.view_pdf), name="dienst_dienst_pdf"),
            path("<int:pk>/resend/", self.admin_site.admin_view(self.resend_mail), name="dienst_dienst_resend"),
        ]
        return custom + urls

    def view_pdf(self, request, pk: int, *args, **kwargs):
        obj = get_object_or_404(Dienst, pk=pk)
        if not self.has_view_permission(request, obj):
            raise PermissionDenied
        # PDFs stornierter Berichte sind nur fuer Superuser zugaenglich
        if obj.storniert and not request.user.is_superuser:
            messages.error(request, f"Dienst {obj.kennung} ist storniert. Das PDF können nur Administratoren öffnen.")
            return HttpResponseRedirect(reverse("admin:dienst_dienst_change", args=[obj.pk]))
        html = render_to_string("dienst/pdf.html", {"obj": obj})
        pdf = render_html_to_pdf_bytes(html, base_url=request.build_absolute_uri("/"))
        resp = HttpResponse(pdf, content_type="application/pdf")
        safe_name = safe_filename(f"Dienst_{obj.nummer_formatiert}.pdf")  # <-- safe
        resp["Content-Disposition"] = f'inline; filename="{safe_name}"'
        return resp

    def resend_mail(self, request, pk: int, *args, **kwargs):
        obj = get_object_or_404(Dienst, pk=pk)
        if not self.has_change_permission(request, obj):
            raise PermissionDenied
        if obj.storniert:
            messages.error(request, f"Dienst {obj.kennung} ist storniert und wird nicht erneut versendet.")
            return HttpResponseRedirect(reverse("admin:dienst_dienst_change", args=[obj.pk]))
        html = render_to_string("dienst/pdf.html", {"obj": obj})
        pdf = render_html_to_pdf_bytes(html, base_url=request.build_absolute_uri("/"))
        sent = send_mail_with_pdf_to_active(
            subject="Neue Dienstliste eingegangen",
            body_text="Automatische Nachricht: Eine neue Dienstliste wurde erfasst.",
            pdf_bytes=pdf,
            filename=f"Dienst_{obj.nummer_formatiert}.pdf",
            fail_silently=False,  # im Admin Fehler anzeigen
        )
        messages.success(request, f"E-Mail für Dienst {obj.nummer_formatiert} erneut versendet ({sent} Empfänger).")
        return HttpResponseRedirect(reverse("admin:dienst_dienst_change", args=[obj.pk]))

    # Bulk-Action: Mails erneut senden
    @admin.action(description="PDF per Mail erneut senden", permissions=["change"])
    def action_resend_mail(self, request, queryset):
        total_sent = 0
        storniert = queryset.filter(storniert=True).count()
        if storniert:
            messages.warning(request, f"{storniert} stornierte(r) Bericht(e) übersprungen.")
        queryset = queryset.filter(storniert=False)
        for obj in queryset:
            html = render_to_string("dienst/pdf.html", {"obj": obj})
            pdf = render_html_to_pdf_bytes(html, base_url=request.build_absolute_uri("/"))
            total_sent += send_mail_with_pdf_to_active(
                subject="Neue Dienstliste eingegangen",
                body_text="Automatische Nachricht: Eine neue Dienstliste wurde erfasst.",
                pdf_bytes=pdf,
                filename=f"Dienst_{obj.nummer_formatiert}.pdf",
                fail_silently=False,
            )
        messages.success(request, f"E-Mails erneut versendet für {queryset.count()} Dienst(e) (Summe Empfänger: {total_sent}).")

    # Nummernvergabe auch bei Neuanlage im Admin (sonst NOT NULL-Fehler bei year/seq)
    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            assign_running_number(obj)
        super().save_model(request, obj, form, change)

    # Endgueltig loeschen nur fuer Superuser; alle anderen stornieren
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)

    @admin.action(description="Ausgewählte Dienste stornieren", permissions=["change"])
    def action_stornieren(self, request, queryset):
        anzahl = 0
        for obj in queryset.filter(storniert=False):
            stornieren(obj)
            anzahl += 1
        messages.success(request, f"{anzahl} Dienst-Bericht(e) storniert.")

    @admin.action(description="Stornierung aufheben", permissions=["change"])
    def action_stornierung_aufheben(self, request, queryset):
        anzahl = 0
        for obj in queryset.filter(storniert=True).order_by("year", "seq"):
            try:
                stornierung_aufheben(obj)
                anzahl += 1
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
        if anzahl:
            messages.success(request, f"Stornierung bei {anzahl} Dienst-Bericht(en) aufgehoben.")

    actions = ["action_resend_mail", "action_stornieren", "action_stornierung_aufheben"]

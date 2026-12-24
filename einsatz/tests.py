from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Einsatzmittel, Einsatzstichwort

from .models import Einsatz, EinsatzEinsatzmittel, EinsatzPerson


class StichwortOptionsTests(TestCase):
    def test_option_labels_are_html_escaped(self):
        user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(user)
        Einsatzstichwort.objects.create(
            code="<b>BR</b>",
            bezeichnung="<script>alert(1)</script>",
        )

        response = self.client.get(reverse("einsatz_stichwort_options"))
        content = response.content.decode()

        self.assertContains(response, "&lt;b&gt;BR&lt;/b&gt;", html=False)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;", html=False)
        self.assertNotIn("<script>", content)


class EinsatzDisplayTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        stichwort = Einsatzstichwort.objects.create(
            code="B1",
            bezeichnung="Brand Gartenhuette",
            kategorie=Einsatzstichwort.KAT_BRAND,
        )
        self.einsatz = Einsatz.objects.create(
            year=2026,
            seq=1,
            kennung="E-2026-0001",
            stichwort=stichwort,
            start_dt=datetime(2026, 5, 23, 10, 0, tzinfo=UTC),
            ende_dt=datetime(2026, 5, 23, 11, 0, tzinfo=UTC),
            einsatzleiter_text="Externe Einsatzleitung",
            objektname="Lagerhalle",
            einsatzmassnahmen="Wasserversorgung hergestellt",
        )
        EinsatzPerson.objects.create(
            einsatz=self.einsatz,
            typ="geschaedigter",
            name_vorname="Erika Beispiel",
        )
        mittel = Einsatzmittel.objects.create(typ="Schlauch")
        EinsatzEinsatzmittel.objects.create(
            einsatz=self.einsatz,
            einsatzmittel=mittel,
            anzahl=3,
        )

    def test_detail_shows_full_information(self):
        response = self.client.get(reverse("einsatz_detail", args=[self.einsatz.pk]))

        self.assertContains(response, "Angaben zur Person")
        self.assertContains(response, "Erika Beispiel")
        self.assertContains(response, "Wasserversorgung hergestellt")
        self.assertContains(response, "Schlauch")
        self.assertContains(response, "Zurück zur Startseite")
        self.assertContains(response, "PDF speichern")
        self.assertNotContains(response, "Im Admin öffnen")

    def test_start_page_shows_compact_information_for_recent_operation(self):
        response = self.client.get(reverse("index"))

        self.assertContains(response, "Brand Gartenhuette")
        self.assertContains(response, "Lagerhalle")
        self.assertNotContains(response, "Erika Beispiel")
        self.assertNotContains(response, "Wasserversorgung hergestellt")
        self.assertNotContains(response, "Einsatzmittel und Maßnahmen")

    def test_start_page_excludes_future_operations(self):
        Einsatz.objects.create(
            year=2099,
            seq=1,
            kennung="E-2099-0001",
            stichwort=self.einsatz.stichwort,
            start_dt=datetime(2099, 5, 23, 10, 0, tzinfo=UTC),
            ende_dt=datetime(2099, 5, 23, 11, 0, tzinfo=UTC),
            einsatzleiter_text="Zukuenftig",
            objektname="Noch nicht geschehen",
        )

        response = self.client.get(reverse("index"))

        self.assertNotContains(response, "Noch nicht geschehen")

    def test_new_form_contains_disabled_submit_loading_state(self):
        response = self.client.get(reverse("einsatz_neu"))

        self.assertContains(response, "data-disable-on-submit")
        self.assertContains(response, "data-saving-button")
        self.assertContains(response, "Wird gespeichert ...")
        self.assertContains(response, 'type="time"')
        self.assertNotContains(response, "data-datetime-date")

    def test_added_resource_rows_mark_exclusive_selects(self):
        endpoints = {
            "einsatz_htmx_add_fahrzeug": "fahrzeug",
            "einsatz_htmx_add_anhaenger": "anhaenger",
            "einsatz_htmx_add_abroll": "abrollbehaelter",
        }

        for url_name, group in endpoints.items():
            with self.subTest(group=group):
                response = self.client.get(reverse(url_name))
                self.assertContains(response, f'data-exclusive-select="{group}"')

    def test_pdf_template_uses_report_design(self):
        response = self.client.get(reverse("einsatz_pdf", args=[self.einsatz.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")


class KategorieFarbenTests(TestCase):
    def test_app_css_enthaelt_farben_aller_kategorien(self):
        # Die Klassen werden im Template zusammengesetzt und stehen deshalb in der safelist von Tailwind
        from django.conf import settings

        css = (settings.BASE_DIR / "static/css/app.css").read_text(encoding="utf-8")
        for kategorie, _ in Einsatzstichwort.KATEGORIE_CHOICES:
            self.assertIn(f".kat-{kategorie}{{", css)


class EinsatzNummernUndStornoTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username="admin", password="secret")
        self.client.force_login(self.admin)
        self.stichwort = Einsatzstichwort.objects.create(bezeichnung="THL Ölspur", kategorie=Einsatzstichwort.KAT_THL)

    def _neu_per_admin(self, objektname):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        request = RequestFactory().post("/")
        request.user = self.admin
        obj = Einsatz(
            stichwort=self.stichwort,
            start_dt=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
            ende_dt=datetime(2026, 6, 1, 11, 0, tzinfo=UTC),
            einsatzleiter_text="EL",
            objektname=objektname,
        )
        site._registry[Einsatz].save_model(request, obj, form=None, change=False)
        return obj

    def test_hinzufuegen_seite_im_admin_oeffnet(self):
        self.assertEqual(self.client.get(reverse("admin:einsatz_einsatz_add")).status_code, 200)

    def test_neuanlage_im_admin_vergibt_nummer(self):
        e = self._neu_per_admin("Kreuzung")
        self.assertEqual((e.nummer_formatiert, e.kennung), ("001/2026", "E-2026-0001"))

    def test_stornierte_einsaetze_ausserhalb_des_admins_ausgeblendet(self):
        from core.services.nummern import stornieren

        self._neu_per_admin("Sichtbarer Ort")
        storno = self._neu_per_admin("Stornierter Ort")
        stornieren(storno)

        response = self.client.get(reverse("einsatz_liste"))
        self.assertContains(response, "E-2026-0001")
        self.assertNotContains(response, "E-2026-0002")
        self.assertEqual(self.client.get(reverse("einsatz_detail", args=[storno.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("index") + "?e_year=2026").context["einsatz_count"], 1)

        # Im Admin bleiben stornierte sichtbar
        response = self.client.get(reverse("admin:einsatz_einsatz_changelist"))
        self.assertContains(response, "E-2026-0002")


class EinsatzNeuTests(TestCase):
    def setUp(self):
        from core.models import MailEmpfaenger

        self.user = get_user_model().objects.create_user(username="mannschaft", password="secret")
        self.client.force_login(self.user)
        self.stichwort = Einsatzstichwort.objects.create(bezeichnung="Fehlalarm BMA", kategorie=Einsatzstichwort.KAT_SONST)
        MailEmpfaenger.objects.create(email="fuehrung@example.org")

    def _post(self, felder=None, **person):
        from unittest import mock

        data = {
            "stichwort_kategorie": "sonstig",
            "stichwort": self.stichwort.pk,
            "start_dt_0": "2026-07-01", "start_dt_1": "10:00",
            "ende_dt_0": "2026-07-01", "ende_dt_1": "10:30",
            "einsatzleiter_text": "EL",
            "landkreis": "Mühldorf am Inn",
            "person-typ": "",
        }
        data.update({f"person-{k}": v for k, v in person.items()})
        for prefix in ("lw", "em", "vf", "ab", "an", "of", "zs", "tn"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        data.update(felder or {})
        with mock.patch("einsatz.views.render_html_to_pdf_bytes", return_value=b"%PDF-test"):
            return self.client.post(reverse("einsatz_neu"), data)

    def test_ohne_personenangaben_speicherbar(self):
        response = self._post()
        self.assertEqual(response.status_code, 302)
        e = Einsatz.objects.get()
        self.assertFalse(EinsatzPerson.objects.filter(einsatz=e).exists())
        self.assertEqual(e.created_by, self.user)

    def test_kostenbefreit_ohne_begruendung_erlaubt(self):
        response = self._post(name_vorname="Huber, Anna", kostenbefreit="on")
        self.assertEqual(response.status_code, 302)
        person = EinsatzPerson.objects.get()
        self.assertTrue(person.kostenbefreit)
        self.assertEqual(person.begruendung, "")

    def test_angelegt_von_nur_im_admin_sichtbar(self):
        self._post()
        e = Einsatz.objects.get()
        # Ein anderer Nutzer sieht auf der Detailseite weder Ersteller noch Erfassungszeitpunkt
        leser = get_user_model().objects.create_user(username="leser", password="secret")
        self.client.force_login(leser)
        response = self.client.get(reverse("einsatz_detail", args=[e.pk]))
        self.assertNotContains(response, "Angelegt von")
        self.assertNotContains(response, "Erfasst")
        self.assertNotContains(response, "mannschaft")

        admin = get_user_model().objects.create_superuser(username="admin", password="secret")
        self.client.force_login(admin)
        response = self.client.get(reverse("admin:einsatz_einsatz_change", args=[e.pk]))
        self.assertContains(response, "Angelegt von")
        self.assertContains(response, "mannschaft")

    def test_angaben_anderer_kategorie_gespeichert_aber_nicht_im_pdf(self):
        from django.template.loader import render_to_string

        from core.models import Brandumfang, Schadensereignis

        self.stichwort.kategorie = Einsatzstichwort.KAT_THL
        self.stichwort.save()
        e = Einsatz.objects.create(
            year=2026, seq=1, kennung="E-2026-0001", stichwort=self.stichwort,
            start_dt=datetime(2026, 5, 1, 10, 0, tzinfo=UTC), ende_dt=datetime(2026, 5, 1, 11, 0, tzinfo=UTC),
            brandumfang=Brandumfang.objects.create(typ="Großbrand"),
            schadensereignis=Schadensereignis.objects.create(typ="Verkehrsunfall"),
        )
        html = render_to_string("einsatz/pdf.html", {"obj": e})
        self.assertNotIn("Großbrand", html)
        self.assertIn("Verkehrsunfall", html)
        self.assertContains(self.client.get(reverse("einsatz_detail", args=[e.pk])), "Großbrand")

        self.stichwort.kategorie = Einsatzstichwort.KAT_BRAND
        html = render_to_string("einsatz/pdf.html", {"obj": e})
        self.assertIn("Großbrand", html)
        self.assertNotIn("Verkehrsunfall", html)

    def test_fehler_in_ausgeblendeter_tabelle_wird_erklaert(self):
        from core.models import MailEmpfaenger

        r = self.client.post(reverse("einsatz_neu"), {
            **{f"{p}-{k}_FORMS": "0" for p in ("em", "vf", "ab", "an", "of", "zs", "tn") for k in ("TOTAL", "INITIAL")},
            "lw-TOTAL_FORMS": "1", "lw-INITIAL_FORMS": "0", "lw-0-menge": "3",
        })
        self.assertContains(r, "Löschwasserentnahmestellen, Zeile 1", status_code=400)

        MailEmpfaenger.objects.all().delete()
        self.assertContains(self.client.get(self._post()["Location"]), "keine aktiven Mail-Empfänger")

    def test_admin_pdf_stornierter_einsaetze_nur_fuer_superuser(self):
        from django.contrib.auth.models import Permission

        from core.services.nummern import stornieren

        self._post()
        e = Einsatz.objects.get()
        stornieren(e)
        url = reverse("admin:einsatz_einsatz_pdf", args=[e.pk])
        staff = get_user_model().objects.create_user(username="staff", password="secret", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:einsatz_einsatz_resend", args=[e.pk])).status_code, 403)
        staff.user_permissions.add(Permission.objects.get(codename="view_einsatz"))
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(get_user_model().objects.create_superuser(username="admin", password="secret"))
        self.assertEqual(self.client.get(url)["Content-Type"], "application/pdf")

    def test_geloeschte_zeilen_bleiben_nach_formularfehler_geloescht(self):
        listen = ("lw", "em", "vf", "ab", "an", "of", "zs")
        data = {"tn-TOTAL_FORMS": "0", "tn-INITIAL_FORMS": "0"}  # Pflichtfelder fehlen
        for p in listen:
            data.update({f"{p}-TOTAL_FORMS": "1", f"{p}-INITIAL_FORMS": "0", f"{p}-0-DELETE": "on"})
        r = self.client.post(reverse("einsatz_neu"), data)
        self.assertContains(r, 'style="display:none"', count=len(listen), status_code=400)
        for p in listen:
            self.assertContains(r, f'<input type="hidden" name="{p}-0-DELETE" value="on">', status_code=400)

    def test_neue_zeile_ist_sichtbar(self):
        r = self.client.get(reverse("einsatz_htmx_add_fahrzeug"))
        self.assertNotContains(r, "display:none")
        self.assertNotContains(r, "-DELETE")

    def test_einteilung_und_agt_minuten_werden_gespeichert(self):
        from core.models import Fahrzeug, Mitglied

        from .models import EinsatzTeilnahme

        fahrzeug = Fahrzeug.objects.create(typ="MLF", funkrufname="FL Pürten 47/1")
        agt = Mitglied.objects.create(name="A", vorname="Anna", agt=True)
        ohne = Mitglied.objects.create(name="B", vorname="Bernd")
        felder = {"vf-TOTAL_FORMS": "1", "vf-0-fahrzeug": fahrzeug.pk, "tn-TOTAL_FORMS": "2"}
        for i, m in enumerate((agt, ohne)):
            felder.update({
                f"tn-{i}-mitglied_id": m.pk, f"tn-{i}-selected": "on", f"tn-{i}-fahrzeug": fahrzeug.pk,
                f"tn-{i}-maschinist": "on", f"tn-{i}-agt_minuten": "20",
            })
        self.assertEqual(self._post(felder=felder).status_code, 302)
        self.assertEqual(
            [(t.einteilung, t.agt_minuten) for t in EinsatzTeilnahme.objects.all()],
            [("47/1 M", 20), ("47/1 M", None)],
        )

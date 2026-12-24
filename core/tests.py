from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.forms import formset_factory
from django.test import TestCase
from django.urls import reverse

from eidiv.context_processors import git_tag

from .forms import TeilnahmeAlleMitgliederBaseFormSet, TeilnahmeAlleMitgliederForm
from .models import Mitglied


class VersionContextProcessorTests(TestCase):
    def test_default_version_matches_application_release(self):
        with patch.dict(
            "eidiv.context_processors.os.environ",
            {"GIT_TAG": "", "VERSION": ""},
        ):
            self.assertEqual(git_tag(None)["GIT_TAG"], "v1.4.2")

    def test_deployment_version_can_override_application_release(self):
        with patch.dict("eidiv.context_processors.os.environ", {"GIT_TAG": "v9.9"}):
            self.assertEqual(git_tag(None)["GIT_TAG"], "v9.9")


class MitgliedAgtApiTests(TestCase):
    def test_api_requires_login(self):
        response = self.client.get(reverse("api_mitglied_agt", args=[1]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_authenticated_user_can_read_agt_status(self):
        user = get_user_model().objects.create_user(username="user", password="secret")
        mitglied = Mitglied.objects.create(name="Muster", vorname="Max", agt=True)
        self.client.force_login(user)

        response = self.client.get(reverse("api_mitglied_agt", args=[mitglied.pk]))

        self.assertJSONEqual(response.content, {"agt": True})


class TeilnahmeAlleMitgliederFormSetTests(TestCase):
    def setUp(self):
        self.formset_cls = formset_factory(
            TeilnahmeAlleMitgliederForm,
            formset=TeilnahmeAlleMitgliederBaseFormSet,
            extra=0,
        )

    def test_unknown_member_id_is_rejected(self):
        formset = self.formset_cls(data={
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "1000",
            "form-0-mitglied_id": "9999",
            "form-0-selected": "on",
        })

        self.assertFalse(formset.is_valid())
        self.assertIn("nicht mehr verfügbares Mitglied", str(formset.non_form_errors()))

    def test_duplicate_member_id_is_rejected(self):
        mitglied = Mitglied.objects.create(name="Muster", vorname="Max")
        data = {
            "form-TOTAL_FORMS": "2",
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "1000",
            "form-0-mitglied_id": str(mitglied.pk),
            "form-1-mitglied_id": str(mitglied.pk),
        }

        formset = self.formset_cls(data=data)

        self.assertFalse(formset.is_valid())
        self.assertIn("nicht mehrfach", str(formset.non_form_errors()))


class ContentSecurityPolicyTests(TestCase):
    def test_html_seiten_haben_csp_ohne_inline_skripte(self):
        response = self.client.get(reverse("login"))
        csp = response["Content-Security-Policy"]
        script_src = csp.split("script-src")[1].split(";")[0]
        self.assertEqual(script_src.strip(), "'self'")

    def test_keine_externen_skripte_oder_inline_skripte_in_templates(self):
        from pathlib import Path
        from django.conf import settings

        for path in Path(settings.BASE_DIR).glob("**/templates/**/*.html"):
            if ".venv" in path.parts or "env" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("<script>", text, path)
            for host in ("cdn.tailwindcss.com", "unpkg.com", "cdn.jsdelivr.net"):
                self.assertNotIn(host, text, path)

    def test_pdf_antworten_ohne_csp(self):
        from django.http import HttpResponse
        from core.middleware import ContentSecurityPolicyMiddleware

        mw = ContentSecurityPolicyMiddleware(lambda request: HttpResponse(b"%PDF", content_type="application/pdf"))
        self.assertNotIn("Content-Security-Policy", mw(None))


class BenutzerAdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username="admin", password="secret")
        self.mannschaft = get_user_model().objects.create_user(username="mannschaft", password="secret")
        self.client.force_login(self.admin)

    def _aktion(self, action, *users):
        return self.client.post(reverse("admin:auth_user_changelist"), {
            "action": action, "_selected_action": [u.pk for u in users],
        })

    def test_benutzer_deaktivieren_und_aktivieren(self):
        self._aktion("benutzer_deaktivieren", self.mannschaft)
        self.mannschaft.refresh_from_db()
        self.assertFalse(self.mannschaft.is_active)
        self.assertFalse(self.client.login(username="mannschaft", password="secret"))

        self.client.force_login(self.admin)
        self._aktion("benutzer_aktivieren", self.mannschaft)
        self.mannschaft.refresh_from_db()
        self.assertTrue(self.mannschaft.is_active)

    def test_eigenes_konto_bleibt_aktiv(self):
        self._aktion("benutzer_deaktivieren", self.admin, self.mannschaft)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_deaktivierter_benutzer_verliert_bestehende_sitzung(self):
        self.client.force_login(self.mannschaft)
        self.assertEqual(self.client.get(reverse("index")).status_code, 200)
        get_user_model().objects.filter(pk=self.mannschaft.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("index")).status_code, 302)


class JahresstatistikTests(TestCase):
    def setUp(self):
        from datetime import UTC, datetime

        from core.models import Einsatzstichwort
        from core.services.nummern import stornieren
        from dienst.models import Dienst, DienstTeilnahme
        from einsatz.models import Einsatz, EinsatzTeilnahme

        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        brand = Einsatzstichwort.objects.create(bezeichnung="B2", kategorie=Einsatzstichwort.KAT_BRAND)
        thl = Einsatzstichwort.objects.create(bezeichnung="THL 1", kategorie=Einsatzstichwort.KAT_THL)
        a = Mitglied.objects.create(name="A", vorname="A")
        b = Mitglied.objects.create(name="B", vorname="B")

        def einsatz(nr, sw, stunden, personen, storno=False):
            e = Einsatz.objects.create(
                year=2026, seq=nr, kennung=f"E-2026-{nr:04d}", stichwort=sw,
                start_dt=datetime(2026, 5, nr, 10, 0, tzinfo=UTC),
                ende_dt=datetime(2026, 5, nr, 10 + stunden, 0, tzinfo=UTC),
            )
            for m in personen:
                EinsatzTeilnahme.objects.create(einsatz=e, mitglied=m)
            if storno:
                stornieren(e)
            return e

        einsatz(1, brand, 2, [a, b])      # 4 h
        einsatz(2, thl, 1, [a])           # 1 h
        einsatz(3, thl, 3, [a])           # 3 h
        einsatz(4, brand, 5, [a, b], storno=True)  # zählt nicht

        def dienst(nr, stunden, personen, jugend=False):
            d = Dienst.objects.create(
                year=2026, seq=nr, kennung=f"D-2026-{nr:04d}", titel=f"Dienst {nr}", jugenddienst=jugend,
                start_dt=datetime(2026, 6, nr, 18, 0, tzinfo=UTC),
                ende_dt=datetime(2026, 6, nr, 18 + stunden, 0, tzinfo=UTC),
            )
            for m in personen:
                DienstTeilnahme.objects.create(dienst=d, mitglied=m)

        dienst(1, 2, [a, b])               # 4 h
        dienst(2, 1, [a, b], jugend=True)  # 2 h

    def test_kategorien_und_helferstunden(self):
        from core.services.statistik import jahresstatistik

        s = jahresstatistik(2026)
        kat = {k["schluessel"]: k for k in s["kategorien"]}
        self.assertEqual(kat["brand"]["anzahl"], 1)
        self.assertEqual(kat["thl"]["anzahl"], 2)
        self.assertEqual(kat["thl"]["prozent"], 67)
        self.assertEqual(kat["abc"]["anzahl"], 0)
        self.assertEqual(kat["abc"]["pfad"], "")
        self.assertTrue(kat["brand"]["pfad"].startswith("M "))
        self.assertEqual(s["helferstunden_einsaetze"], 8.0)
        self.assertEqual(s["helferstunden_dienste"], 6.0)
        self.assertEqual(s["helferstunden_jugend"], 2.0)
        self.assertEqual(s["jugenddienst_count"], 1)

    def test_leeres_jahr(self):
        from core.services.statistik import jahresstatistik

        s = jahresstatistik(2030)
        self.assertEqual(sum(k["anzahl"] for k in s["kategorien"]), 0)
        self.assertEqual(s["helferstunden_einsaetze"], 0)

    def test_vollkreis_bei_einer_kategorie(self):
        from core.services.statistik import _segment_pfad
        import math

        pfad = _segment_pfad(0, 2 * math.pi)
        self.assertEqual(pfad.count("A "), 4)

    def test_startseite_zeigt_diagramm_und_stunden(self):
        r = self.client.get(reverse("index"), {"e_year": "2026"})
        self.assertContains(r, "Einsätze nach Kategorie")
        self.assertContains(r, "Technische Hilfeleistung: 2 (67 %)")
        self.assertContains(r, "Helferstunden Einsätze")
        self.assertContains(r, "davon 1 Jugenddienst")
        self.assertContains(r, "davon 2 h Jugenddienst")

from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Mitglied

from .models import Dienst, DienstTeilnahme
from .views import DienstForm


class DienstDisplayTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        self.dienst = Dienst.objects.create(
            year=2026,
            seq=1,
            kennung="D-2026-0001",
            titel="Maschinistenuebung",
            start_dt=datetime(2026, 5, 22, 18, 0, tzinfo=UTC),
            ende_dt=datetime(2026, 5, 22, 20, 0, tzinfo=UTC),
            beschreibung="Pumpenbetrieb am Bach",
        )
        mitglied = Mitglied.objects.create(name="Muster", vorname="Max", agt=True)
        DienstTeilnahme.objects.create(
            dienst=self.dienst,
            mitglied=mitglied,
            fahrzeug_funktion="Fahrzeugführer",
            agt_minuten=10,
        )

    def test_detail_shows_full_information(self):
        response = self.client.get(reverse("dienst_detail", args=[self.dienst.pk]))

        self.assertContains(response, "Pumpenbetrieb am Bach")
        self.assertContains(response, "Fahrzeugführer")
        self.assertContains(response, "Fahrzeugstunden")
        self.assertContains(response, "Zurück zur Startseite")
        self.assertContains(response, "PDF speichern")
        self.assertNotContains(response, "Im Admin öffnen")
        self.assertNotContains(response, "Erforderlich")

    def test_start_page_shows_compact_information_for_recent_service(self):
        response = self.client.get(reverse("index"))

        self.assertContains(response, "Maschinistenuebung")
        self.assertNotContains(response, "Pumpenbetrieb am Bach")
        self.assertNotContains(response, "Fahrzeugführer")
        self.assertNotContains(response, "Teilnehmende")

    def test_new_form_contains_disabled_submit_loading_state(self):
        response = self.client.get(reverse("dienst_neu"))

        self.assertContains(response, "data-disable-on-submit")
        self.assertContains(response, "data-saving-button")
        self.assertContains(response, "Wird gespeichert ...")
        self.assertContains(response, 'type="time"')
        self.assertNotContains(response, "data-datetime-date")

    def test_added_resource_rows_mark_exclusive_selects(self):
        endpoints = {
            "dienst_htmx_add_fahrzeug": "fahrzeug",
            "dienst_htmx_add_anhaenger": "anhaenger",
            "dienst_htmx_add_abroll": "abrollbehaelter",
        }

        for url_name, group in endpoints.items():
            with self.subTest(group=group):
                response = self.client.get(reverse(url_name))
                self.assertContains(response, f'data-exclusive-select="{group}"')

    def test_form_combines_separate_date_and_time_inputs(self):
        form = DienstForm(data={
            "titel": "Probe",
            "start_dt_0": "2026-05-22",
            "start_dt_1": "18:15",
            "ende_dt_0": "2026-05-22",
            "ende_dt_1": "20:30",
            "beschreibung": "",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["start_dt"].hour, 18)
        self.assertEqual(form.cleaned_data["start_dt"].minute, 15)

    def test_form_still_accepts_previous_datetime_local_post_format(self):
        form = DienstForm(data={
            "titel": "Probe",
            "start_dt": "2026-05-22T18:15",
            "ende_dt": "2026-05-22T20:30",
            "beschreibung": "",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ende_dt"].hour, 20)
        self.assertEqual(form.cleaned_data["ende_dt"].minute, 30)

    def test_pdf_can_be_rendered_with_report_design(self):
        response = self.client.get(reverse("dienst_pdf", args=[self.dienst.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")


from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Permission
from django.core import mail
from django.core.exceptions import ValidationError

from core.models import MailEmpfaenger
from core.services.nummern import stornieren, stornierung_aufheben

from .services import assign_running_number

BERLIN = ZoneInfo("Europe/Berlin")


def neuer_dienst(start, **kwargs):
    d = Dienst(titel=kwargs.pop("titel", "Übung"), start_dt=start, ende_dt=start + (datetime(2000, 1, 1, 2) - datetime(2000, 1, 1)), **kwargs)
    assign_running_number(d)
    d.save()
    return d


class NummernvergabeTests(TestCase):
    def test_laufnummer_und_kennung(self):
        a = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        b = neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN))
        c = neuer_dienst(datetime(2027, 1, 5, 18, 0, tzinfo=BERLIN))
        self.assertEqual((a.nummer_formatiert, a.kennung), ("001/2026", "D-2026-0001"))
        self.assertEqual((b.nummer_formatiert, b.kennung), ("002/2026", "D-2026-0002"))
        self.assertEqual((c.nummer_formatiert, c.kennung), ("001/2027", "D-2027-0001"))

    def test_jahr_aus_lokaler_zeit(self):
        # 00:30 Uhr am Neujahrstag in Berlin ist in UTC noch der 31.12.
        d = neuer_dienst(datetime(2027, 1, 1, 0, 30, tzinfo=BERLIN))
        self.assertEqual(d.year, 2027)

    def test_storno_des_neuesten_gibt_nummer_frei_kennung_bleibt_eindeutig(self):
        neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        b = neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN))
        stornieren(b)
        c = neuer_dienst(datetime(2026, 3, 15, 18, 0, tzinfo=BERLIN))
        self.assertEqual(c.nummer_formatiert, "002/2026")
        self.assertEqual(c.kennung, "D-2026-0003")

    def test_storno_eines_aelteren_laesst_luecke(self):
        a = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN))
        stornieren(a)
        c = neuer_dienst(datetime(2026, 3, 15, 18, 0, tzinfo=BERLIN))
        self.assertEqual(c.nummer_formatiert, "003/2026")

    def test_loeschen_gibt_nummer_frei_aber_nicht_die_kennung(self):
        neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        b = neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN))
        b.delete()
        c = neuer_dienst(datetime(2026, 3, 15, 18, 0, tzinfo=BERLIN))
        self.assertEqual((c.nummer_formatiert, c.kennung), ("002/2026", "D-2026-0003"))

    def test_stornierung_aufheben_nur_wenn_nummer_frei(self):
        a = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        stornieren(a)
        stornierung_aufheben(a)
        self.assertFalse(Dienst.objects.get(pk=a.pk).storniert)

        stornieren(a)
        neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN))  # bekommt 001/2026
        with self.assertRaises(ValidationError):
            stornierung_aufheben(a)
        self.assertTrue(Dienst.objects.get(pk=a.pk).storniert)

    def test_datum_nur_innerhalb_des_jahres_aenderbar(self):
        d = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        d.start_dt = datetime(2026, 12, 30, 18, 0, tzinfo=BERLIN)
        d.ende_dt = datetime(2026, 12, 30, 20, 0, tzinfo=BERLIN)
        d.full_clean()  # gleiches Jahr: erlaubt

        d.start_dt = datetime(2027, 1, 2, 18, 0, tzinfo=BERLIN)
        d.ende_dt = datetime(2027, 1, 2, 20, 0, tzinfo=BERLIN)
        with self.assertRaises(ValidationError) as ctx:
            d.full_clean()
        self.assertIn("start_dt", ctx.exception.message_dict)


class StornierteBerichteTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        self.aktiv = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN), titel="Aktiver Dienst")
        self.storno = neuer_dienst(datetime(2026, 3, 8, 18, 0, tzinfo=BERLIN), titel="Stornierter Dienst")
        stornieren(self.storno)

    def test_liste_und_startseite_ohne_stornierte(self):
        for url in (reverse("dienst_liste"), reverse("index") + "?d_year=2026"):
            response = self.client.get(url)
            self.assertContains(response, "Aktiver Dienst")
            self.assertContains(response, self.aktiv.kennung)
            self.assertNotContains(response, "Stornierter Dienst")
        self.assertEqual(self.client.get(reverse("index") + "?d_year=2026").context["dienst_count"], 1)

    def test_detail_und_pdf_stornierter_berichte_nicht_erreichbar(self):
        self.assertEqual(self.client.get(reverse("dienst_detail", args=[self.storno.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("dienst_pdf", args=[self.storno.pk])).status_code, 404)


class DienstAdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username="admin", password="secret")
        self.client.force_login(self.admin)

    def _inline_management(self):
        data = {}
        for prefix in ("dienstfahrzeug_set", "dienstabrollbehaelter_set", "dienstanhaenger_set", "dienstteilnahme_set"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        return data

    def test_hinzufuegen_seite_im_admin_oeffnet(self):
        self.assertEqual(self.client.get(reverse("admin:dienst_dienst_add")).status_code, 200)

    def test_neuanlage_im_admin_vergibt_nummer(self):
        data = {
            "titel": "Admin-Dienst",
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
            "beschreibung": "",
            **self._inline_management(),
        }
        response = self.client.post(reverse("admin:dienst_dienst_add"), data)
        self.assertEqual(response.status_code, 302)
        d = Dienst.objects.get(titel="Admin-Dienst")
        self.assertEqual((d.nummer_formatiert, d.kennung), ("001/2026", "D-2026-0001"))

    def test_jahreswechsel_im_admin_wird_abgelehnt(self):
        d = neuer_dienst(datetime(2026, 4, 1, 18, 0, tzinfo=BERLIN))
        data = {
            "titel": d.titel,
            "start_dt_0": "2027-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2027-04-01", "ende_dt_1": "20:00",
            "beschreibung": "",
            **self._inline_management(),
        }
        response = self.client.post(reverse("admin:dienst_dienst_change", args=[d.pk]), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Der Beginn muss im Jahr 2026 liegen")
        d.refresh_from_db()
        self.assertEqual(d.start_dt.year, 2026)

    def test_stornieren_per_admin_aktion(self):
        d = neuer_dienst(datetime(2026, 4, 1, 18, 0, tzinfo=BERLIN))
        self.client.post(reverse("admin:dienst_dienst_changelist"), {
            "action": "action_stornieren", "_selected_action": [d.pk],
        })
        d.refresh_from_db()
        self.assertTrue(d.storniert)
        self.assertIsNotNone(d.storniert_am)

    def test_loeschen_nur_fuer_superuser(self):
        staff = get_user_model().objects.create_user(username="staff", password="secret", is_staff=True)
        staff.user_permissions.add(*Permission.objects.filter(codename__in=["view_dienst", "change_dienst", "delete_dienst"]))
        d = neuer_dienst(datetime(2026, 4, 1, 18, 0, tzinfo=BERLIN))
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("admin:dienst_dienst_delete", args=[d.pk])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("admin:dienst_dienst_delete", args=[d.pk])).status_code, 200)


class DienstNeuPdfFehlerTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        MailEmpfaenger.objects.create(email="wehr@example.org")

    def _post(self):
        data = {
            "titel": "PDF-Test",
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
            "beschreibung": "",
        }
        for prefix in ("fv", "ab", "an", "tn"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        return self.client.post(reverse("dienst_neu"), data, follow=True)

    def test_pdf_fehler_fuehrt_zu_warnung_statt_serverfehler(self):
        with mock.patch("dienst.views.render_html_to_pdf_bytes", side_effect=RuntimeError("kaputt")):
            with self.assertLogs("dienst.views", level="ERROR"):
                response = self._post()
        self.assertEqual(response.status_code, 200)
        d = Dienst.objects.get(titel="PDF-Test")
        self.assertRedirects(response, reverse("dienst_detail", args=[d.pk]))
        self.assertContains(response, "das PDF konnte nicht erzeugt werden")
        self.assertEqual(len(mail.outbox), 0)

    def test_erfolgreiches_speichern_versendet_mail(self):
        with mock.patch("dienst.views.render_html_to_pdf_bytes", return_value=b"%PDF-test"):
            response = self._post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)


class JugenddienstTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        self.aktiv = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN), titel="Atemschutzübung")
        self.jugend = neuer_dienst(datetime(2026, 3, 2, 18, 0, tzinfo=BERLIN), titel="Knotenkunde", jugenddienst=True)

    def test_liste_filtert_nach_art(self):
        url = reverse("dienst_liste")
        r = self.client.get(url, {"art": "jugend"})
        self.assertContains(r, "Knotenkunde")
        self.assertNotContains(r, "Atemschutzübung")
        r = self.client.get(url, {"art": "aktive"})
        self.assertContains(r, "Atemschutzübung")
        self.assertNotContains(r, "Knotenkunde")
        r = self.client.get(url, {"art": "unsinn"})
        self.assertContains(r, "Atemschutzübung")
        self.assertContains(r, "Knotenkunde")

    def test_detail_zeigt_jugenddienst(self):
        r = self.client.get(reverse("dienst_detail", args=[self.jugend.pk]))
        self.assertContains(r, "Jugenddienst")

    def test_formular_speichert_jugenddienst(self):
        data = {
            "titel": "Jugend-Übung", "jugenddienst": "on",
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
            "beschreibung": "",
        }
        for prefix in ("fv", "ab", "an", "tn"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        with mock.patch("dienst.views.render_html_to_pdf_bytes", return_value=b"%PDF-test"):
            self.client.post(reverse("dienst_neu"), data)
        self.assertTrue(Dienst.objects.get(titel="Jugend-Übung").jugenddienst)

    def test_formular_zeigt_teilnehmerzaehler(self):
        r = self.client.get(reverse("dienst_neu"))
        self.assertContains(r, "data-teilnehmer-zaehler")
        self.assertContains(r, 'name="jugenddienst"')


class MitgliedAktivTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user", password="secret")
        self.client.force_login(self.user)
        self.aktiv = Mitglied.objects.create(name="Aktiv", vorname="Anna")
        self.ehemalig = Mitglied.objects.create(name="Ehemalig", vorname="Emil", aktiv=False)

    def test_neues_formular_zeigt_nur_aktive_mitglieder(self):
        for name in ("dienst_neu", "einsatz_neu"):
            r = self.client.get(reverse(name))
            self.assertContains(r, "Aktiv, Anna")
            self.assertNotContains(r, "Ehemalig, Emil")

    def test_bestehende_liste_behaelt_ausgeschiedene(self):
        d = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN), titel="Alter Dienst")
        DienstTeilnahme.objects.create(dienst=d, mitglied=self.ehemalig)
        r = self.client.get(reverse("dienst_detail", args=[d.pk]))
        self.assertContains(r, "Ehemalig")
        self.assertEqual(d.teilnehmer_anzahl, 1)

    def test_fehleranzeige_ordnet_zeilen_nach_mitglied_id_zu(self):
        # Formular wurde geoeffnet, als Anna und Bernd aktiv waren; Bernd wird danach deaktiviert
        bernd = Mitglied.objects.create(name="Bernd", vorname="Bert")
        bernd.aktiv = False
        bernd.save()
        data = {
            "titel": "",  # Pflichtfeld fehlt -> Formular wird erneut angezeigt
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
            "tn-TOTAL_FORMS": "2", "tn-INITIAL_FORMS": "0",
            "tn-0-mitglied_id": str(self.aktiv.pk),
            "tn-1-mitglied_id": str(bernd.pk), "tn-1-selected": "on", "tn-1-maschinist": "on",
        }
        for prefix in ("fv", "ab", "an"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        r = self.client.post(reverse("dienst_neu"), data)
        self.assertEqual(r.status_code, 400)
        zeilen = {row["m"].pk: row["form"] for row in r.context["tn_rows_active"]}
        self.assertEqual(set(zeilen), {self.aktiv.pk, bernd.pk})
        self.assertTrue(zeilen[bernd.pk]["maschinist"].value())
        self.assertFalse(zeilen[self.aktiv.pk]["selected"].value())

    def test_admin_aktion_deaktiviert(self):
        admin = get_user_model().objects.create_superuser(username="chef", password="x", email="chef@example.org")
        self.client.force_login(admin)
        r = self.client.post(reverse("admin:core_mitglied_changelist"), {
            "action": "mitglieder_deaktivieren", "_selected_action": [self.aktiv.pk],
        }, follow=True)
        self.assertEqual(r.status_code, 200)
        self.aktiv.refresh_from_db()
        self.assertFalse(self.aktiv.aktiv)


class TeilnahmeStatusTests(TestCase):
    """Bestehende Berichte behalten den Mitgliederstatus zum Zeitpunkt der Teilnahme."""

    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(username="admin", password="secret")
        self.client.force_login(self.admin)
        self.dienst = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))

    def test_wechsel_von_jugend_zu_aktiven_aendert_alte_liste_nicht(self):
        m = Mitglied.objects.create(name="Jung", vorname="Jana", jugendfeuerwehr=True)
        DienstTeilnahme.objects.create(dienst=self.dienst, mitglied=m)
        m.jugendfeuerwehr = False
        m.hauptamtlich = True
        m.save()

        self.assertContains(self.client.get(reverse("dienst_detail", args=[self.dienst.pk])), "<td>Jugendfeuerwehr</td>")
        self.assertEqual(self.dienst.teilnehmer_hauptamtlich, 0)
        neu = neuer_dienst(datetime(2026, 4, 1, 18, 0, tzinfo=BERLIN))
        DienstTeilnahme.objects.create(dienst=neu, mitglied=m)
        self.assertContains(self.client.get(reverse("dienst_detail", args=[neu.pk])), "<td>Aktive</td>")
        self.assertEqual(neu.teilnehmer_hauptamtlich, 1)

    def test_bericht_mit_agt_minuten_bleibt_nach_statusverlust_speicherbar(self):
        m = Mitglied.objects.create(name="Alt", vorname="Alois", agt=True)
        t = DienstTeilnahme.objects.create(dienst=self.dienst, mitglied=m, agt_minuten=20)
        m.agt = False
        m.save()
        data = {
            "titel": "Korrigiert",
            "start_dt_0": "2026-03-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-03-01", "ende_dt_1": "20:00",
            "beschreibung": "",
            "dienstteilnahme_set-TOTAL_FORMS": "1", "dienstteilnahme_set-INITIAL_FORMS": "1",
            "dienstteilnahme_set-0-id": t.pk, "dienstteilnahme_set-0-dienst": self.dienst.pk,
            "dienstteilnahme_set-0-mitglied": m.pk, "dienstteilnahme_set-0-agt_minuten": "25",
        }
        for prefix in ("dienstfahrzeug_set", "dienstabrollbehaelter_set", "dienstanhaenger_set"):
            data[f"{prefix}-TOTAL_FORMS"] = data[f"{prefix}-INITIAL_FORMS"] = "0"
        r = self.client.post(reverse("admin:dienst_dienst_change", args=[self.dienst.pk]), data)
        self.assertEqual(r.status_code, 302)
        t.refresh_from_db()
        self.assertEqual((t.agt_minuten, t.agt), (25, True))

    def test_anderes_mitglied_uebernimmt_dessen_status(self):
        agt = Mitglied.objects.create(name="A", vorname="A", agt=True)
        ohne = Mitglied.objects.create(name="B", vorname="B")
        t = DienstTeilnahme.objects.create(dienst=self.dienst, mitglied=agt, agt_minuten=10)
        t.mitglied = ohne
        with self.assertRaises(ValidationError):
            t.full_clean()
        t.agt_minuten = None
        t.full_clean()
        t.save()
        t.refresh_from_db()
        self.assertFalse(t.agt)


class DienstFormularHinweiseTests(TestCase):
    def setUp(self):
        from core.models import Fahrzeug

        self.client.force_login(get_user_model().objects.create_user(username="user", password="secret"))
        self.fahrzeug = Fahrzeug.objects.create(typ="LF", funkrufname="40/1")

    def _post(self, **extra):
        data = {
            "titel": "Übung",
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
        }
        for prefix in ("fv", "ab", "an", "tn"):
            data[f"{prefix}-TOTAL_FORMS"] = data[f"{prefix}-INITIAL_FORMS"] = "0"
        data.update(extra)
        with mock.patch("dienst.views.render_html_to_pdf_bytes", return_value=b"%PDF-test"):
            return self.client.post(reverse("dienst_neu"), data, follow=True)

    def test_kilometer_ohne_fahrzeug_wird_erklaert(self):
        r = self._post(**{"fv-TOTAL_FORMS": "1", "fv-0-kilometer": "5"})
        self.assertContains(r, "Fahrzeuge, Zeile 1 – Fahrzeug: Dieses Feld ist zwingend erforderlich.", status_code=400)

    def test_doppeltes_fahrzeug_wird_erklaert(self):
        r = self._post(**{"fv-TOTAL_FORMS": "2", "fv-0-fahrzeug": self.fahrzeug.pk, "fv-1-fahrzeug": self.fahrzeug.pk})
        self.assertContains(r, "Fahrzeuge: Bitte die doppelten Daten", status_code=400)

    def test_geloeschte_zeile_bleibt_nach_formularfehler_geloescht(self):
        zeilen = {
            "fv-TOTAL_FORMS": "3",
            "fv-0-fahrzeug": self.fahrzeug.pk, "fv-0-DELETE": "on",
            "fv-1-kilometer": "5",
        }
        r = self._post(**zeilen)
        self.assertContains(r, '<tr class="border-b" style="display:none">', count=1, status_code=400)
        self.assertContains(r, '<input type="hidden" name="fv-0-DELETE" value="on">', count=1, status_code=400)
        # Nur sichtbare Zeilen zaehlen
        self.assertContains(r, "Fahrzeuge, Zeile 1 – Fahrzeug", status_code=400)

        zeilen["fv-1-kilometer"] = ""
        self.assertEqual(self._post(**zeilen).status_code, 200)
        self.assertEqual(Dienst.objects.get().dienstfahrzeug_set.count(), 0)

    def test_hinweis_ohne_mail_empfaenger(self):
        self.assertContains(self._post(), "keine aktiven Mail-Empfänger")
        MailEmpfaenger.objects.create(email="wehr@example.org")
        self.assertNotContains(self._post(), "keine aktiven Mail-Empfänger")

    def test_ungueltige_jahresangabe_fuehrt_nicht_zum_serverfehler(self):
        for name, feld in (("index", "e_year"), ("index", "d_year"), ("dienst_liste", "year"), ("einsatz_liste", "year")):
            self.assertEqual(self.client.get(reverse(name), {feld: "²"}).status_code, 200)


class AdminPdfRechteTests(TestCase):
    def setUp(self):
        self.dienst = neuer_dienst(datetime(2026, 4, 1, 18, 0, tzinfo=BERLIN))
        self.staff = get_user_model().objects.create_user(username="staff", password="secret", is_staff=True)
        MailEmpfaenger.objects.create(email="wehr@example.org")
        self.pdf = reverse("admin:dienst_dienst_pdf", args=[self.dienst.pk])
        self.resend = reverse("admin:dienst_dienst_resend", args=[self.dienst.pk])

    def test_ohne_rechte_weder_pdf_noch_mail(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.pdf).status_code, 403)
        self.assertEqual(self.client.get(self.resend).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_stornierte_pdfs_nur_fuer_superuser(self):
        self.staff.user_permissions.add(*Permission.objects.filter(codename__in=["view_dienst", "change_dienst"]))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.pdf)["Content-Type"], "application/pdf")
        stornieren(self.dienst)
        r = self.client.get(self.pdf, follow=True)
        self.assertContains(r, "Das PDF können nur Administratoren öffnen")
        self.client.get(self.resend)
        self.assertEqual(len(mail.outbox), 0)

        self.client.force_login(get_user_model().objects.create_superuser(username="admin", password="secret"))
        self.assertEqual(self.client.get(self.pdf)["Content-Type"], "application/pdf")


class EinteilungTests(TestCase):
    """Fahrzeug/Gerätehaus, Gruppenführer und Maschinist in der Teilnehmerliste."""

    def setUp(self):
        from core.models import Fahrzeug

        self.client.force_login(get_user_model().objects.create_user(username="user", password="secret"))
        self.mlf = Fahrzeug.objects.create(typ="MLF", funkrufname="FL Pürten 47/1")
        self.mzf = Fahrzeug.objects.create(typ="MZF", funkrufname="FL Pürten 11/1")
        self.anna = Mitglied.objects.create(name="A", vorname="Anna")
        self.bernd = Mitglied.objects.create(name="B", vorname="Bernd")

    def _post(self, zeilen, **extra):
        data = {
            "titel": "Übung",
            "start_dt_0": "2026-04-01", "start_dt_1": "18:00",
            "ende_dt_0": "2026-04-01", "ende_dt_1": "20:00",
            "fv-TOTAL_FORMS": "1", "fv-0-fahrzeug": self.mlf.pk,
            "tn-TOTAL_FORMS": str(len(zeilen)), "tn-INITIAL_FORMS": "0",
        }
        for prefix in ("ab", "an"):
            data[f"{prefix}-TOTAL_FORMS"] = "0"
        for prefix in ("fv", "ab", "an"):
            data[f"{prefix}-INITIAL_FORMS"] = "0"
        for i, (mitglied, felder) in enumerate(zeilen):
            data[f"tn-{i}-mitglied_id"] = mitglied.pk
            data.update({f"tn-{i}-{k}": v for k, v in felder.items()})
        data.update(extra)
        with mock.patch("dienst.views.render_html_to_pdf_bytes", return_value=b"%PDF-test") as pdf:
            response = self.client.post(reverse("dienst_neu"), data)
        self.pdf_html = pdf.call_args.args[0] if pdf.called else ""
        return response

    def test_kombination_im_pdf_und_auf_der_detailseite(self):
        r = self._post([
            (self.anna, {"selected": "on", "fahrzeug": self.mlf.pk, "gruppenfuehrer": "on"}),
            (self.bernd, {"selected": "on", "fahrzeug": "geraetehaus"}),
        ])
        self.assertEqual(r.status_code, 302)
        self.assertIn("<td>47/1 G</td>", self.pdf_html)
        self.assertIn("<td>Gerätehaus</td>", self.pdf_html)
        self.assertContains(self.client.get(r["Location"]), "<td>47/1 G</td>")

    def test_nicht_teilnehmende_werden_nicht_gespeichert(self):
        self._post([(self.anna, {"fahrzeug": self.mlf.pk, "maschinist": "on"})])
        self.assertEqual(DienstTeilnahme.objects.count(), 0)

    def test_nur_oben_gewaehlte_fahrzeuge_erlaubt(self):
        zeile = [(self.anna, {"selected": "on", "fahrzeug": self.mzf.pk})]
        self.assertContains(self._post(zeile), "Fahrzeuge“ nicht ausgewählt", status_code=400)
        # Oben wieder gelöschte Fahrzeuge zählen nicht
        zeile = [(self.anna, {"selected": "on", "fahrzeug": self.mlf.pk})]
        self.assertEqual(self._post(zeile, **{"fv-0-DELETE": "on"}).status_code, 400)
        self.assertEqual(Dienst.objects.count(), 0)

    def test_auswahl_bleibt_nach_formularfehler_erhalten(self):
        r = self._post([(self.anna, {"selected": "on", "fahrzeug": self.mlf.pk})], titel="")
        self.assertContains(r, f'<option value="{self.mlf.pk}" selected>FL Pürten 47/1</option>', html=True, status_code=400)

    def test_funktion_ohne_fahrzeug_erlaubt(self):
        r = self._post([(self.anna, {"selected": "on", "fahrzeug": "", "gruppenfuehrer": "on"})])
        self.assertEqual(r.status_code, 302)
        self.assertIn("<td>G</td>", self.pdf_html)

    def test_fehler_in_teilnehmerliste_nennt_namen(self):
        r = self._post([(self.anna, {"selected": "on", "agt_minuten": "-1"})])
        self.assertContains(r, "<li>A, Anna: ", status_code=400)

    def test_badges_der_qualifikationen(self):
        self.assertNotContains(self.client.get(reverse("dienst_neu")), "badge-")
        Mitglied.objects.filter(pk=self.anna.pk).update(agt=True, gruppenfuehrer=True, maschinist=True)
        for name in ("dienst_neu", "einsatz_neu"):
            r = self.client.get(reverse(name))
            for art, text in (("agt", "AGT"), ("gf", "GF"), ("ma", "MA")):
                self.assertContains(r, f'badge-{art}"', count=1)
                self.assertContains(r, f">{text}</span>", count=1)

    def test_skripte_haben_versionierte_adresse(self):
        html = self.client.get(reverse("dienst_neu")).content.decode()
        for datei in ("js/app.js", "js/teilnahme.js", "css/app.css"):
            self.assertRegex(html, rf"/static/{datei}\?v=\d+")

    def test_darstellung(self):
        d = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        for felder, text in (
            ({"fahrzeug": self.mzf, "maschinist": True}, "11/1 M"),
            ({"fahrzeug": self.mzf, "gruppenfuehrer": True, "maschinist": True}, "11/1 G/M"),
            ({"fahrzeug": self.mzf}, "11/1"),
            ({"gruppenfuehrer": True}, "G"),
            ({}, ""),
            ({"fahrzeug_funktion": "47/1 A 20min"}, "47/1 A 20min"),  # Bericht vor v1.5
        ):
            with self.subTest(text=text):
                self.assertEqual(DienstTeilnahme(dienst=d, mitglied=self.anna, **felder).einteilung, text)
        self.mzf.funkrufname = "Mehrzweckboot"
        self.assertEqual(self.mzf.kurzname, "Mehrzweckboot")

    def test_fahrzeug_und_geraetehaus_schliessen_sich_aus(self):
        d = neuer_dienst(datetime(2026, 3, 1, 18, 0, tzinfo=BERLIN))
        with self.assertRaises(ValidationError):
            DienstTeilnahme(dienst=d, mitglied=self.anna, fahrzeug=self.mlf, geraetehaus=True).full_clean()

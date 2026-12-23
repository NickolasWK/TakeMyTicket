from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from django.contrib.auth.hashers import make_password
from django.test import Client, SimpleTestCase, override_settings

from core.store import InMemoryStore, get_store


@override_settings(APP_STORAGE_BACKEND="memory", PUBLIC_STATIC_URL="/static/")
class TakeMyTicketCrudAndFlowTests(SimpleTestCase):
    def setUp(self) -> None:
        store = get_store()
        assert isinstance(store, InMemoryStore)
        store.clear()
        self.store = store
        self.org = self.store.upsert_organizer(
            email="org@example.com",
            password_hash=make_password("StrongPass123!"),
            display_name="Org Team",
        )
        self.client = Client()

    def _login_organizer(self) -> None:
        resp = self.client.post(
            "/organizer/login/",
            {"email": "org@example.com", "password": "StrongPass123!"},
        )
        self.assertEqual(resp.status_code, 302)

    def test_health_endpoints(self) -> None:
        r1 = self.client.get("/health")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json(), {"status": "ok"})

        r2 = self.client.get("/health/ready")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json(), {"status": "ok", "database": "ok"})

    def test_event_crud_lifecycle(self) -> None:
        self._login_organizer()

        # CREATE
        create_resp = self.client.post(
            "/organizer/events/new/",
            {
                "title": "Cloud Architecture Day",
                "slug": "cloud-arch-day",
                "category": "meetup",
                "venue": "Room 404",
                "starts_at": "2027-03-10T18:30",
                "capacity": "20",
                "status": "PUBLISHED",
                "description": "Deep dive into VPC and Serverless YDB.",
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        ev = self.store.get_event_by_slug("cloud-arch-day")
        self.assertIsNotNone(ev)
        assert ev is not None

        # READ (public list and detail)
        list_resp = self.client.get("/")
        self.assertContains(list_resp, "Cloud Architecture Day")
        detail_resp = self.client.get("/events/cloud-arch-day/")
        self.assertContains(detail_resp, "Room 404")

        # UPDATE
        edit_resp = self.client.post(
            f"/organizer/events/{ev.id}/edit/",
            {
                "title": "Cloud Architecture Day v2",
                "slug": "cloud-arch-day",
                "category": "lecture",
                "venue": "Main Hall",
                "starts_at": "2027-03-10T19:00",
                "capacity": "35",
                "status": "PUBLISHED",
                "description": "Updated description.",
            },
            follow=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        ev_updated = self.store.get_event_by_id(ev.id)
        assert ev_updated is not None
        self.assertEqual(ev_updated.title, "Cloud Architecture Day v2")
        self.assertEqual(ev_updated.capacity, 35)

        # DELETE
        del_resp = self.client.post(f"/organizer/events/{ev.id}/delete/", follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertIsNone(self.store.get_event_by_id(ev.id))
        list_after = self.client.get("/")
        self.assertNotContains(list_after, "Cloud Architecture Day v2")
        self.assertContains(list_after, "Подходящих мероприятий пока нет")

    def test_registration_overbooking_duplicate_update_cancel_and_checkin(self) -> None:
        ev = self.store.create_event(
            organizer_id=self.org.id,
            event_id=str(uuid.uuid4()),
            slug="mini-workshop",
            title="Mini Workshop",
            description="Hands-on lab",
            category="workshop",
            venue="Lab 1",
            starts_at=datetime.now(timezone.utc) + timedelta(days=5),
            capacity=1,
            status="PUBLISHED",
        )

        # 1. Register first participant -> 1/1 capacity filled
        r1 = self.client.post(
            f"/events/{ev.slug}/register/",
            {"full_name": "Alice Smith", "email": "alice@example.org", "comment": "Student"},
        )
        self.assertEqual(r1.status_code, 302)
        ticket_url = r1["Location"]
        token = ticket_url.strip("/").split("/")[-1]

        ticket_page = self.client.get(ticket_url)
        self.assertEqual(ticket_page.status_code, 200)
        self.assertContains(ticket_page, "Alice Smith")
        self.assertContains(ticket_page, "data:image/png;base64,")

        # 2. Overbooking rejected
        r2 = self.client.post(
            f"/events/{ev.slug}/register/",
            {"full_name": "Bob Jones", "email": "bob@example.org", "comment": ""},
        )
        self.assertEqual(r2.status_code, 302)
        self.assertEqual(self.store.get_event_by_id(ev.id).registered_count, 1)

        # 3. Update participant info
        upd = self.client.post(
            f"/tickets/{token}/edit/",
            {"full_name": "Alice S.", "comment": "UrFU"},
        )
        self.assertEqual(upd.status_code, 302)
        reg, _ = self.store.get_registration_by_token(token)
        self.assertEqual(reg.full_name, "Alice S.")

        # 4. Cancel frees capacity -> Bob can register
        cancel = self.client.post(f"/tickets/{token}/cancel/")
        self.assertEqual(cancel.status_code, 302)
        self.assertEqual(self.store.get_event_by_id(ev.id).registered_count, 0)

        r3 = self.client.post(
            f"/events/{ev.slug}/register/",
            {"full_name": "Bob Jones", "email": "bob@example.org", "comment": ""},
        )
        self.assertEqual(r3.status_code, 302)
        bob_token = r3["Location"].strip("/").split("/")[-1]
        bob_reg, _ = self.store.get_registration_by_token(bob_token)

        # 5. Duplicate email rejected
        ev_expand = self.store.update_event(
            event_id=ev.id,
            organizer_id=self.org.id,
            slug=ev.slug,
            title=ev.title,
            description=ev.description,
            category=ev.category,
            venue=ev.venue,
            starts_at=ev.starts_at,
            capacity=5,
            status="PUBLISHED",
            cover_object_key="",
            cover_url="",
        )
        self.assertEqual(ev_expand.capacity, 5)
        r_dup = self.client.post(
            f"/events/{ev.slug}/register/",
            {"full_name": "Bob Clone", "email": "BOB@example.org", "comment": ""},
        )
        self.assertEqual(r_dup.status_code, 302)
        self.assertEqual(self.store.get_event_by_id(ev.id).registered_count, 1)

        # 6. Check-in flow (first OK, second ALREADY_USED)
        self._login_organizer()
        c1 = self.client.post("/organizer/checkin/", {"ticket_code": bob_reg.ticket_code})
        self.assertContains(c1, "Вход разрешён!")
        c2 = self.client.post("/organizer/checkin/", {"ticket_code": bob_reg.ticket_code})
        self.assertContains(c2, "Повторный проход запрещён!")

        # 7. CSV export
        csv_resp = self.client.get(f"/organizer/events/{ev.id}/export.csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        self.assertIn(bob_reg.ticket_code, csv_resp.content.decode("utf-8"))

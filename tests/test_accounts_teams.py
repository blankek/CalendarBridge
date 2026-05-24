import tempfile
import unittest
from pathlib import Path

from calendar_sync.storage import TokenStore
from calendar_sync.app import CalendarSyncApp
from calendar_sync.config import get_settings
from calendar_sync.models import Event


class AccountsTeamsTests(unittest.TestCase):
    def make_app(self, tmp):
        settings = get_settings()
        object.__setattr__(settings, "token_db_path", Path(tmp) / "tokens.sqlite3")
        return CalendarSyncApp(settings)

    def test_accounts_and_team_membership(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            alice_id = store.create_profile("Alice", "alice@example.com")
            bob_id = store.create_profile("Bob", "bob@yandex.ru")
            store.create_account("Alice Google", "google", "alice@example.com", "Alice", "alice@example.com", profile_id=alice_id)
            store.create_account("Bob Yandex", "yandex", "/calendars/bob/events/", "Bob", "bob@yandex.ru", profile_id=bob_id)
            team_id = store.create_team("Product")

            store.add_team_profile(team_id, alice_id)
            store.add_team_profile(team_id, bob_id)
            teams = store.list_teams()

            self.assertEqual(teams[0]["name"], "Product")
            self.assertEqual({member["id"] for member in teams[0]["members"]}, {alice_id, bob_id})

            store.remove_team_profile(team_id, bob_id)
            self.assertEqual(len(store.list_teams()[0]["members"]), 1)

    def test_profile_lists_attached_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            profile_id = store.create_profile("Alice", "alice@example.com", "PM")
            store.create_account("Alice Google", "google", "alice@example.com", "Primary", profile_id=profile_id)

            profiles = store.list_profiles()
            self.assertEqual(profiles[0]["display_name"], "Alice")
            self.assertEqual(profiles[0]["accounts"][0]["provider"], "google")

    def test_upsert_account_keeps_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            first_id = store.upsert_account("Main", "google", "primary", "Main")
            second_id = store.upsert_account("Updated", "google", "primary", "Updated")

            accounts = store.list_accounts()
            self.assertEqual(first_id, second_id)
            self.assertEqual(len(accounts), 1)
            self.assertEqual(accounts[0]["display_name"], "Updated")

    def test_import_does_not_move_calendar_between_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            first_profile = store.create_profile("First")
            second_profile = store.create_profile("Second")
            store.upsert_account("Main", "google", "primary", "Main", profile_id=first_profile)
            store.upsert_account("Main again", "google", "primary", "Main", profile_id=second_profile)

            accounts = store.list_accounts()
            self.assertEqual(len(accounts), 2)
            self.assertEqual({account["profile_id"] for account in accounts}, {first_profile, second_profile})

    def test_orphan_provider_accounts_attach_to_single_connected_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            profile_id = app.create_profile({"display_name": "Google user"})
            app.store.upsert_account("Main", "google", "primary", "Main")
            app.store.save_token("google", {"access_token": "token"}, profile_id)

            accounts = app.accounts(profile_id)

            self.assertEqual(len(accounts), 1)
            self.assertEqual(accounts[0]["calendar_id"], "primary")
            self.assertTrue(app.account_provider_connected(accounts[0]))

    def test_profile_tokens_are_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            first_profile = store.create_profile("First")
            second_profile = store.create_profile("Second")
            store.save_token("google", {"access_token": "first"}, first_profile)
            store.save_token("google", {"access_token": "second"}, second_profile)

            self.assertEqual(store.get_token("google", first_profile)["access_token"], "first")
            self.assertEqual(store.get_token("google", second_profile)["access_token"], "second")

    def test_disconnected_profile_account_does_not_load_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            profile_id = app.create_profile({"display_name": "Boss"})
            app.create_account(
                {
                    "profile_id": profile_id,
                    "display_name": "Boss Google",
                    "provider": "google",
                    "calendar_id": "boss@example.com",
                    "calendar_name": "Boss Google",
                }
            )

            events, errors = app.events()
            account = app.accounts(profile_id)[0]

            self.assertEqual(events, [])
            self.assertEqual(errors, [])
            self.assertFalse(app.account_provider_connected(account))

            app.store.save_token("google", {"access_token": "token"}, profile_id)
            self.assertTrue(app.account_provider_connected(account))

    def test_accounts_for_team_uses_only_connected_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            leader_id = app.create_profile({"display_name": "Lead"})
            developer_id = app.create_profile({"display_name": "Developer"})
            app.create_account(
                {
                    "profile_id": developer_id,
                    "display_name": "Developer Outlook",
                    "provider": "microsoft",
                    "calendar_id": "calendar",
                    "calendar_name": "Calendar",
                }
            )
            team_id = app.create_team({"name": "Team", "actor_profile_id": leader_id})
            app.store.add_team_profile(team_id, developer_id)
            team = app.teams()[0]

            self.assertEqual(app.accounts_for_team(team), [])

            app.store.save_token("microsoft", {"access_token": "token"}, developer_id)
            connected_accounts = app.accounts_for_team(app.teams()[0])
            self.assertEqual(len(connected_accounts), 1)
            self.assertEqual(connected_accounts[0]["display_name"], "Developer Outlook")

    def test_read_only_calendars_are_not_sync_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)

            self.assertFalse(
                app.account_can_write(
                    {
                        "provider": "google",
                        "calendar_id": "ru.russian#holiday@group.v.calendar.google.com",
                        "calendar_name": "Праздники России",
                        "writable": 1,
                    }
                )
            )
            self.assertFalse(
                app.account_can_write(
                    {
                        "provider": "microsoft",
                        "calendar_id": "birthdays",
                        "calendar_name": "Дни рождения",
                        "writable": 1,
                    }
                )
            )
            self.assertTrue(
                app.account_can_write(
                    {
                        "provider": "google",
                        "calendar_id": "user@example.com",
                        "calendar_name": "Основной",
                        "writable": 1,
                    }
                )
            )

    def test_events_require_selected_visible_team(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            leader_id = app.create_profile({"display_name": "Lead"})
            developer_id = app.create_profile({"display_name": "Developer"})
            outsider_id = app.create_profile({"display_name": "Outsider"})
            app.create_account(
                {
                    "profile_id": developer_id,
                    "display_name": "Developer Google",
                    "provider": "google",
                    "calendar_id": "developer@example.com",
                    "calendar_name": "Developer",
                }
            )
            app.store.save_token("google", {"access_token": "token"}, developer_id)
            team_id = app.create_team({"name": "Visible team", "actor_profile_id": leader_id})
            app.store.add_team_profile(team_id, developer_id)
            other_team_id = app.create_team({"name": "Hidden team", "actor_profile_id": leader_id})
            app.store.add_team_profile(other_team_id, outsider_id)

            def fake_events_for_account(account, start, end):
                return [
                    Event(
                        provider=account["provider"],
                        calendar_id=account["calendar_id"],
                        calendar_name=account["calendar_name"],
                        id="event-1",
                        title="Team event",
                        start="2026-05-21T10:00:00Z",
                        end="2026-05-21T11:00:00Z",
                    )
                ]

            app.events_for_account = fake_events_for_account

            self.assertEqual(app.events(viewer_profile_id=developer_id)[0], [])
            self.assertEqual(len(app.events(team_id=team_id, viewer_profile_id=developer_id)[0]), 1)
            self.assertEqual(app.events(team_id=other_team_id, viewer_profile_id=developer_id)[0], [])
            self.assertEqual(len(app.events(team_id=team_id, viewer_profile_id=leader_id)[0]), 1)

    def test_teams_for_profile_limits_developer_to_own_teams(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            leader_id = app.create_profile({"display_name": "Lead"})
            developer_id = app.create_profile({"display_name": "Developer"})
            outsider_id = app.create_profile({"display_name": "Outsider"})
            first_team_id = app.create_team({"name": "Developer team", "actor_profile_id": leader_id})
            second_team_id = app.create_team({"name": "Other team", "actor_profile_id": leader_id})
            app.store.add_team_profile(first_team_id, developer_id)
            app.store.add_team_profile(second_team_id, outsider_id)

            developer_teams = app.teams_for_profile(developer_id)
            leader_teams = app.teams_for_profile(leader_id)

            self.assertEqual([team["id"] for team in developer_teams], [first_team_id])
            self.assertEqual({team["id"] for team in leader_teams}, {first_team_id, second_team_id})

    def test_yandex_credentials_are_profile_specific(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            first_profile = app.create_profile({"display_name": "First"})
            second_profile = app.create_profile({"display_name": "Second"})
            app.create_account(
                {
                    "profile_id": first_profile,
                    "display_name": "First Yandex",
                    "provider": "yandex",
                    "calendar_id": "/calendars/first/events/",
                    "calendar_name": "First",
                }
            )
            app.create_account(
                {
                    "profile_id": second_profile,
                    "display_name": "Second Yandex",
                    "provider": "yandex",
                    "calendar_id": "/calendars/second/events/",
                    "calendar_name": "Second",
                }
            )

            first_account = app.accounts(first_profile)[0]
            second_account = app.accounts(second_profile)[0]
            self.assertFalse(app.account_provider_connected(first_account))
            self.assertFalse(app.account_provider_connected(second_account))

            app.save_yandex_credentials(
                {
                    "profile_id": first_profile,
                    "username": "first@yandex.ru",
                    "app_password": "password",
                    "base_url": "https://caldav.yandex.ru",
                }
            )

            self.assertTrue(app.status(first_profile)["yandex"]["connected"])
            self.assertFalse(app.status(second_profile)["yandex"]["connected"])
            self.assertTrue(app.account_provider_connected(first_account))
            self.assertFalse(app.account_provider_connected(second_account))

            app.delete_yandex_credentials(first_profile)
            self.assertFalse(app.account_provider_connected(first_account))

    def test_sync_mirror_upsert(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TokenStore(Path(tmp) / "tokens.sqlite3")
            store.save_sync_mirror(
                team_id=1,
                source_account_id=10,
                target_account_id=20,
                source_provider="google",
                source_calendar_id="source",
                source_event_id="event-1",
                target_provider="microsoft",
                target_calendar_id="target",
                target_event_id="target-1",
                content_hash="hash-a",
            )
            store.save_sync_mirror(
                team_id=1,
                source_account_id=10,
                target_account_id=20,
                source_provider="google",
                source_calendar_id="source",
                source_event_id="event-1",
                target_provider="microsoft",
                target_calendar_id="target",
                target_event_id="target-1",
                content_hash="hash-b",
            )

            mirror = store.get_sync_mirror(1, 10, 20, "event-1")
            self.assertEqual(mirror["target_event_id"], "target-1")
            self.assertEqual(mirror["content_hash"], "hash-b")

    def test_first_profile_is_leader_and_self_signup_is_developer(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            leader_id = app.create_profile({"display_name": "Lead", "role": "developer"})
            user_id = app.create_profile({"display_name": "User", "role": "manager"})
            profiles = {profile["id"]: profile for profile in app.profiles()}

            self.assertEqual(profiles[leader_id]["role"], "leader")
            self.assertEqual(profiles[user_id]["role"], "developer")

    def test_only_leader_can_assign_roles_and_last_leader_is_protected(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            leader_id = app.create_profile({"display_name": "Lead"})
            user_id = app.create_profile({"display_name": "User"})

            app.update_profile_role(user_id, {"role": "manager", "actor_profile_id": leader_id})
            self.assertEqual(app.profile_by_id(user_id)["role"], "manager")

            with self.assertRaises(PermissionError):
                app.update_profile_role(leader_id, {"role": "developer", "actor_profile_id": leader_id})

    def test_registration_creates_private_profile_and_defaults_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)

            first = app.register_user({"login": "Boss", "password": "secret"})
            second = app.register_user({"login": "Dev", "password": "secret"})

            self.assertEqual(first["user"]["profile"]["role"], "leader")
            self.assertEqual(second["user"]["profile"]["role"], "developer")
            self.assertEqual(first["user"]["login"], "boss")
            self.assertNotEqual(first["user"]["profile_id"], second["user"]["profile_id"])

    def test_login_and_session_current_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            registered = app.register_user({"login": "alice", "password": "secret"})

            logged_in = app.login_user({"login": "alice", "password": "secret"})
            current = app.current_user(logged_in["session_token"])

            self.assertEqual(current["login"], "alice")
            self.assertEqual(current["profile_id"], registered["user"]["profile_id"])

            app.logout_user(logged_in["session_token"])
            self.assertIsNone(app.current_user(logged_in["session_token"]))

    def test_login_rejects_wrong_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            app.register_user({"login": "alice", "password": "secret"})

            with self.assertRaises(PermissionError):
                app.login_user({"login": "alice", "password": "bad"})


if __name__ == "__main__":
    unittest.main()

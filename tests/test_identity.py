import asyncio
import json
from types import SimpleNamespace

import pytest

from modules.identity import IdentityCog
from modules.identity.resolver import (
    LinkSourceError, build_directory, resolve_audience, scan_twofactor, seerr_discord_ids,
)
from modules.identity.service import IdentityService, MuteStore

PROVIDER = "connect-with-discord"
BOB, DAVE = "222222222222222222", "555555555555555555"


def write_user(folder, name, user_id, links):
    (folder / f"{name}.json").write_text(json.dumps({"UserId": user_id, "SsoLinks": links}), encoding="utf-8")


def test_scan_twofactor_keeps_only_the_discord_provider(tmp_path):
    write_user(tmp_path, "a", "AAAA-1111", [{"ProviderId": PROVIDER, "Subject": "uid-a"},
                                            {"ProviderId": "other", "Subject": "uid-x"}])
    write_user(tmp_path, "b", "bbbb2222", [])
    assert scan_twofactor(tmp_path, PROVIDER) == {"uid-a": "aaaa1111"}


def test_scan_twofactor_refuses_an_empty_or_missing_folder(tmp_path):
    with pytest.raises(LinkSourceError):
        scan_twofactor(tmp_path, PROVIDER)
    with pytest.raises(LinkSourceError):
        scan_twofactor(tmp_path / "nope", PROVIDER)


SEERR_USERS = [
    {"id": 1, "name": "Alice", "jellyfin_user_id": "aaaa1111", "discord_ids": []},
    {"id": 2, "name": "Bob", "jellyfin_user_id": "bbbb2222", "discord_ids": [BOB]},
    {"id": 3, "name": "Mallory", "jellyfin_user_id": None, "discord_ids": ["111"]},  # claims Alice's Discord
    {"id": 4, "name": "Carol", "jellyfin_user_id": "cccc3333", "discord_ids": ["999"]},
]


def directory():
    return build_directory(
        subject_to_jellyfin={"uid-a": "aaaa1111", "uid-c": "cccc3333"},
        discord_to_subject={"111": "uid-a", "333": "uid-c", "444": "uid-unknown"},
        seerr_users=SEERR_USERS,
    )


def test_directory_merges_every_link_source():
    d = directory()
    alice = d.find(jellyfin_user_id="AAAA-1111")
    assert (alice.discord_id, alice.verified, alice.seerr_user_id, alice.name) == ("111", True, 1, "Alice")
    bob = d.find(seerr_user_id=2)
    assert (bob.discord_id, bob.verified) == (BOB, False)  # Seerr only: a hint for /lier, nothing else
    carol = d.find(jellyfin_user_id="cccc3333")
    assert (carol.discord_id, carol.verified, carol.seerr_discord_ids) == ("333", True, ["999"])  # verified wins
    mallory = d.find(seerr_user_id=3)
    assert mallory.discord_id is None  # can't hijack a verified Discord account
    assert d.for_discord("111") is alice
    assert d.for_discord("444") is None  # Authentik user with no Jellyfin link


def test_resolve_audience_dedupes_mutes_and_counts_unlinked():
    audience = [
        {"jellyfin_user_id": "aaaa1111", "seerr_user_id": 1, "reasons": ["requested"]},
        {"jellyfin_user_id": "aaaa1111", "seerr_user_id": None, "reasons": ["watching"]},
        {"jellyfin_user_id": None, "seerr_user_id": 2, "reasons": ["watchlist"]},
        {"jellyfin_user_id": "cccc3333", "seerr_user_id": 4, "reasons": ["favorite"]},
        {"jellyfin_user_id": "dddd4444", "seerr_user_id": None, "reasons": ["watching"]},
    ]
    mentions, unlinked = resolve_audience(directory(), audience, muted={"333"})
    assert mentions == [("111", ["requested", "watching"])]
    assert unlinked == 2  # nobody known, and Bob: his Discord ID is only typed in Seerr


def test_mute_store(tmp_path):
    store = MuteStore(tmp_path / "identity.db")
    store.set_muted("1", True)
    store.set_muted("2", True)
    store.set_muted("2", False)
    assert store.muted() == {"1"}
    store.close()


def config(tmp_path, **overrides):
    values = dict(
        authentik_url="https://auth.test", authentik_token="t", authentik_source="discord",
        twofactor_dir=tmp_path, oidc_provider_id=PROVIDER, seerr_url="https://seerr.test",
        seerr_api_key="k", sync_seerr=True, verified_enabled=True, seerr_enabled=True,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def fake_service(tmp_path, seerr_settings, posted, authentik_down=False):
    """Like the real API, the fake Seerr only stores the fields it already knows."""
    service = IdentityService(session=None, config=config(tmp_path))

    async def authentik(path, params=None):
        if authentik_down:
            raise asyncio.TimeoutError()
        if path.startswith("/api/v3/sources/user_connections/oauth/"):
            return {"results": [{"identifier": "111", "user": 7, "source_obj": {"slug": "discord"}}],
                    "pagination": {"next": 0}}
        if path == "/api/v3/core/users/7/":
            return {"uid": "uid-a", "is_active": True}
        raise AssertionError(path)

    async def seerr(method, path, **kwargs):
        if method == "GET" and path == "user":
            return {"results": [{"id": 1, "displayName": "Alice", "jellyfinUserId": "aaaa-1111"}]}
        if path == "user/1/settings/notifications":
            if method == "POST":
                posted.append(kwargs["json"])
                seerr_settings.update({k: v for k, v in kwargs["json"].items() if k in seerr_settings})
            return dict(seerr_settings)
        raise AssertionError(path)

    service._authentik_get = authentik
    service._seerr = seerr
    return service


def test_seerr_discord_ids_reads_both_api_versions():
    assert seerr_discord_ids({"discordIds": ["1", " 2 ", ""]}) == ["1", "2"]
    assert seerr_discord_ids({"discordIds": []}) == []
    assert seerr_discord_ids({"discordIds": None}) == []
    assert seerr_discord_ids({"discordId": "1"}) == ["1"]
    assert seerr_discord_ids({"discordId": None}) == []
    assert seerr_discord_ids({}) == []


def test_unverified_person_gets_the_first_seerr_id_nobody_verified():
    d = build_directory({"uid-a": "aaaa1111"}, {"111": "uid-a"}, [
        {"id": 5, "name": "Dave", "jellyfin_user_id": "dddd4444", "discord_ids": ["111", "<@&42>", DAVE, "666"]}])
    dave = d.find(seerr_user_id=5)
    assert (dave.discord_id, dave.verified) == (DAVE, False)


@pytest.mark.parametrize("before, after", [
    ({"discordIds": []}, {"discordIds": ["111"]}),                # Seerr 3.3+
    ({"discordIds": ["999"]}, {"discordIds": ["999", "111"]}),    # keeps the person's other account
    ({"discordId": ""}, {"discordId": "111"}),                    # older Seerr / Jellyseerr
])
def test_refresh_pushes_verified_discord_id_into_seerr_once(tmp_path, before, after):
    write_user(tmp_path, "a", "aaaa1111", [{"ProviderId": PROVIDER, "Subject": "uid-a"}])
    posted = []
    service = fake_service(tmp_path, {**before, "discordEnabled": True, "emailEnabled": False}, posted)
    asyncio.run(service.refresh())
    assert posted == [{**after, "discordEnabled": True, "emailEnabled": False}]
    assert service.directory.for_discord("111").verified
    asyncio.run(service.refresh())
    assert len(posted) == 1  # already in sync


def test_refresh_warns_when_seerr_does_not_keep_the_id(tmp_path, caplog):
    write_user(tmp_path, "a", "aaaa1111", [{"ProviderId": PROVIDER, "Subject": "uid-a"}])
    service = fake_service(tmp_path, {"emailEnabled": False}, [])  # field renamed again
    with caplog.at_level("INFO", logger="raidtech.identity"):
        asyncio.run(service.refresh())
    assert "n'a pas enregistré le Discord ID de Alice" in caplog.text
    assert "synchronisé dans Seerr" not in caplog.text


def test_authentik_outage_keeps_previous_links(tmp_path):
    write_user(tmp_path, "a", "aaaa1111", [{"ProviderId": PROVIDER, "Subject": "uid-a"}])
    posted = []
    service = fake_service(tmp_path, {"discordId": "111"}, posted)
    asyncio.run(service.refresh())
    service._authentik_get = fake_service(tmp_path, {}, [], authentik_down=True)._authentik_get
    asyncio.run(service.refresh())
    assert service.directory.for_discord("111").verified  # nobody is unlinked by an outage


def test_dm_target_needs_a_verified_link_and_respects_notifs_off(tmp_path):
    cog = IdentityCog(SimpleNamespace(settings=SimpleNamespace(identity=None)))
    cog.service = SimpleNamespace(ready=True, directory=directory())
    cog.mutes = MuteStore(tmp_path / "identity.db")
    assert cog.dm_target("aaaa1111", 1) == "111"
    assert cog.dm_target("bbbb2222", 2) is None  # Discord ID only typed in Seerr
    assert cog.dm_target(None, 3) is None
    cog.mutes.set_muted("111", True)
    assert cog.dm_target("aaaa1111", 1) is None
    cog.mutes.close()


@pytest.mark.parametrize("typed", [
    "123", "abc", "1> @everyone <@1", "&222222222222222222", "2222222222222222222222", "٢٢٢٢٢٢٢٢٢٢٢٢٢٢٢٢٢٢"])
def test_free_text_typed_as_discord_id_in_seerr_is_ignored(typed):
    d = build_directory({}, {}, [{"id": 5, "name": "Dave", "jellyfin_user_id": None, "discord_ids": [typed]}])
    assert d.find(seerr_user_id=5).discord_id is None
    assert resolve_audience(d, [{"seerr_user_id": 5, "reasons": ["requested"]}], set()) == ([], 1)


def test_lier_tells_a_seerr_only_member_that_nothing_is_active(tmp_path):
    cog = IdentityCog(SimpleNamespace(settings=SimpleNamespace(identity=SimpleNamespace(link_url=None))))
    cog.service = SimpleNamespace(ready=True, directory=directory())
    cog.mutes = MuteStore(tmp_path / "identity.db")
    sent = []

    async def send_message(**kwargs):
        sent.append(kwargs["embed"].description)

    def lier(user_id):
        interaction = SimpleNamespace(user=SimpleNamespace(id=int(user_id)),
                                      response=SimpleNamespace(send_message=send_message))
        asyncio.run(IdentityCog.lier.callback(cog, interaction))
        return sent[-1]

    assert "tu ne reçois ni mention ni MP" in lier(BOB)
    assert "✅ Lié au compte Jellyfin **Alice**" in lier("111")
    cog.mutes.close()

from quotatray.config.secrets import SERVICE_NAME, SecretStore
from quotatray.config.settings import Settings


class FakeKeyring:
    def __init__(self):
        self.store = {}

    def get_password(self, service, username):
        assert service == SERVICE_NAME
        return self.store.get(username)

    def set_password(self, service, username, password):
        self.store[username] = password

    def delete_password(self, service, username):
        if username not in self.store:
            raise KeyError(username)
        del self.store[username]


class BrokenKeyring(FakeKeyring):
    def get_password(self, *a):
        raise RuntimeError("vault locked")

    def set_password(self, *a):
        raise RuntimeError("vault locked")


def test_roundtrip_via_keyring(tmp_path):
    settings = Settings(path=tmp_path / "c.json")
    kr = FakeKeyring()
    store = SecretStore(settings, keyring_module=kr)

    store.set("site1", "  secret  ")
    assert kr.store["site1"] == "secret"
    assert store.get("site1") == "secret"
    assert store.has_key("site1")
    assert settings.fallback_keys == {}  # never written to disk

    store.delete("site1")
    assert store.get("site1") is None
    store.delete("site1")  # idempotent


def test_empty_key_deletes(tmp_path):
    settings = Settings(path=tmp_path / "c.json")
    kr = FakeKeyring()
    store = SecretStore(settings, keyring_module=kr)
    store.set("s", "v")
    store.set("s", "   ")
    assert store.get("s") is None


def test_falls_back_to_settings_when_keyring_breaks(tmp_path):
    settings = Settings(path=tmp_path / "c.json")
    store = SecretStore(settings, keyring_module=BrokenKeyring())

    store.set("site1", "secret")
    assert settings.fallback_keys["site1"] == "secret"
    assert (tmp_path / "c.json").exists()  # persisted
    assert store.get("site1") == "secret"

    store.delete("site1")
    assert "site1" not in settings.fallback_keys

import os

import pytest

pyrage = pytest.importorskip("pyrage")

from git_remote_s3 import crypto  # noqa: E402


@pytest.fixture
def keys(tmp_path, monkeypatch):
    ident = pyrage.x25519.Identity.generate()
    id_file = tmp_path / "id.txt"
    id_file.write_text(f"# test\n{ident}\n")
    monkeypatch.setenv(crypto.RECIPIENTS_ENV, str(ident.to_public()))
    monkeypatch.setenv(crypto.IDENTITY_ENV, str(id_file))
    return ident


def test_roundtrip(tmp_path, keys):
    src = tmp_path / "a.bundle"
    src.write_bytes(b"# v2 git bundle\n" + os.urandom(4096))
    enc, dec = tmp_path / "a.age", tmp_path / "a.dec"
    crypto.encrypt_file(str(src), str(enc))
    assert crypto.is_age_encrypted(str(enc))
    assert not crypto.is_age_encrypted(str(src))
    assert src.read_bytes()[:32] not in enc.read_bytes()
    crypto.decrypt_file(str(enc), str(dec))
    assert dec.read_bytes() == src.read_bytes()


def test_disabled_without_recipients(monkeypatch):
    monkeypatch.delenv(crypto.RECIPIENTS_ENV, raising=False)
    assert not crypto.encryption_enabled()


def test_decrypt_requires_identity(tmp_path, keys, monkeypatch):
    src = tmp_path / "a"
    src.write_bytes(b"x")
    crypto.encrypt_file(str(src), str(tmp_path / "a.age"))
    monkeypatch.delenv(crypto.IDENTITY_ENV)
    with pytest.raises(crypto.EncryptionError):
        crypto.decrypt_file(str(tmp_path / "a.age"), str(tmp_path / "out"))


def test_wrong_identity_fails(tmp_path, keys, monkeypatch):
    src = tmp_path / "a"
    src.write_bytes(b"x")
    crypto.encrypt_file(str(src), str(tmp_path / "a.age"))
    other = tmp_path / "other.txt"
    other.write_text(str(pyrage.x25519.Identity.generate()))
    monkeypatch.setenv(crypto.IDENTITY_ENV, str(other))
    with pytest.raises(crypto.EncryptionError):
        crypto.decrypt_file(str(tmp_path / "a.age"), str(tmp_path / "out"))


def test_recipients_list_and_comments(tmp_path, monkeypatch):
    a, b = pyrage.x25519.Identity.generate(), pyrage.x25519.Identity.generate()
    f = tmp_path / "rcpt"
    f.write_text(f"# team\n{a.to_public()}\n\n{b.to_public()}\n")
    assert len(crypto._parse_recipients(str(f))) == 2
    assert len(crypto._parse_recipients(f"{a.to_public()},{b.to_public()}")) == 2
    with pytest.raises(crypto.EncryptionError):
        crypto._parse_recipients("not-a-key")

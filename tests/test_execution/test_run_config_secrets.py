"""Secrets in the recorded run config: allowlisted env, one redaction pass, hash after it."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from testerkit.execution.redaction import REDACTED, redact, redact_value
from testerkit.execution.run_config import (
    ENV_ALLOWLIST,
    content_hash,
    launch_env,
    section_text,
    store_section,
)
from testerkit.models.run_config import LaunchValue, RunConfigManifest


class Free(BaseModel):
    params: dict
    connections: dict | None = None


class TestKeyNames:
    @pytest.mark.parametrize(
        "key",
        ["password", "passwd", "token", "secret", "api_key", "apikey", "apiKey", "private_key",
         "credential", "credentials", "auth", "db_password", "TESTERKIT_TOKEN", "auth-token"],
    )  # fmt: skip
    def test_secret_keys_lose_their_value(self, key: str) -> None:
        assert redact({key: "hunter2"}) == {key: REDACTED}

    @pytest.mark.parametrize(
        "key", ["keyword", "_TESTERKIT_SESSION_ID", "author", "monkey", "tokenizer", "key"]
    )
    def test_look_alikes_are_kept(self, key: str) -> None:
        assert redact({key: "hunter2"}) == {key: "hunter2"}

    def test_a_secret_key_hides_a_whole_nested_value(self) -> None:
        assert redact({"auth": {"user": "a", "pw": "b"}}) == {"auth": REDACTED}

    def test_recursion_through_lists_and_dicts(self) -> None:
        out = redact({"a": [{"password": "x", "ok": 1}], "b": ({"token": "y"},)})
        assert out == {"a": [{"password": REDACTED, "ok": 1}], "b": [{"token": REDACTED}]}

    def test_none_is_not_a_secret(self) -> None:
        assert redact({"token": None}) == {"token": None}


class TestValueShapes:
    @pytest.mark.parametrize(
        "value",
        [
            "Bearer abc.def-123",
            "ghp_" + "a" * 36,
            "gho_" + "b" * 36,
            "github_pat_" + "c" * 40,
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJl",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----",
            "-----BEGIN OPENSSH PRIVATE KEY-----\nb3Bl\n-----END OPENSSH PRIVATE KEY-----",
            "ssh-rsa AAAAB3NzaC1yc2E",
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5",
            "ecdsa-sha2-nistp256 AAAAE2VjZHNh",
        ],
    )
    def test_secret_shaped_values_are_redacted_under_any_key(self, value: str) -> None:
        assert redact({"note": value}) == {"note": REDACTED}

    @pytest.mark.parametrize("value", ["1.2.3", "a.b.c", "bearer-of-news", "ghost", "dmm-1"])
    def test_ordinary_values_are_kept(self, value: str) -> None:
        assert redact({"note": value}) == {"note": value}

    def test_url_userinfo(self) -> None:
        assert (
            redact({"url": "https://bob:pw@host:8000/x?a=1"})
            == {"url": "https://REDACTED:REDACTED@host:8000/x?a=1"}
        )  # fmt: skip

    def test_url_without_userinfo_is_kept(self) -> None:
        assert redact({"url": "https://host/x@y"}) == {"url": "https://host/x@y"}

    def test_instrument_resource_name_with_credentials(self) -> None:
        r = "tcp://admin:pw@10.0.0.5:5025"
        assert redact({"resource_name": r}) == {
            "resource_name": "tcp://REDACTED:REDACTED@10.0.0.5:5025"
        }


class TestHashAfterRedaction:
    def test_a_different_secret_gives_the_same_hash(self) -> None:
        one = Free(params={"api_key": "AAA", "n": 1}, connections={"d": "tcp://u:p1@h"})
        two = Free(params={"api_key": "BBB", "n": 1}, connections={"d": "tcp://u:p2@h"})
        assert content_hash(one) == content_hash(two)
        assert "AAA" not in section_text(one) and "p1" not in section_text(one)

    def test_a_different_non_secret_changes_the_hash(self) -> None:
        assert content_hash(Free(params={"n": 1})) != content_hash(Free(params={"n": 2}))

    def test_the_store_holds_the_redacted_text(self, tmp_path: Path) -> None:
        digest = store_section(Free(params={"password": "hunter2"}), tmp_path)
        text = (tmp_path / "files" / "_sections" / digest[:2] / f"{digest}.json").read_text()
        assert "hunter2" not in text and REDACTED in text

    def test_the_manifest_hash_ignores_a_secret_in_env_launch(self) -> None:
        def manifest(v: str) -> RunConfigManifest:
            return RunConfigManifest(env_launch=[redact_value("TESTERKIT_TEST_PROFILE", v)])

        assert manifest("Bearer aaa").config_hash() == manifest("Bearer bbb").config_hash()


class TestEnvAllowlist:
    def test_never_a_credential_or_internal_name(self) -> None:
        assert "TESTERKIT_TOKEN" not in ENV_ALLOWLIST
        assert not any(n.startswith("_") for n in ENV_ALLOWLIST)
        assert all(n.startswith("TESTERKIT_") for n in ENV_ALLOWLIST)

    def test_only_allowlisted_names_are_recorded(self) -> None:
        env = {
            "TESTERKIT_TEST_PROFILE": "bench",
            "TESTERKIT_MOCK_INSTRUMENTS": "1",
            "TESTERKIT_TOKEN": "tok",
            "_TESTERKIT_SESSION_ID": "x",
            "AWS_SECRET_ACCESS_KEY": "y",
            "HOME": "/home/u",
        }
        assert launch_env(env) == [
            LaunchValue(name="TESTERKIT_MOCK_INSTRUMENTS", value="1"),
            LaunchValue(name="TESTERKIT_TEST_PROFILE", value="bench"),
        ]

    def test_an_allowlisted_value_is_redacted(self) -> None:
        env = {"TESTERKIT_TEST_PHASE": "https://u:p@h/"}
        assert launch_env(env) == [
            LaunchValue(name="TESTERKIT_TEST_PHASE", value="https://REDACTED:REDACTED@h/")
        ]

    def test_empty_when_none_set(self) -> None:
        assert launch_env({"PATH": "/bin"}) == []

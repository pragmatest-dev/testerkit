"""Secrets in the recorded run config: allowlisted env, one redaction pass, hash after it."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from testerkit.execution.redaction import REDACTED, redact, redact_section, redact_value
from testerkit.execution.run_config import (
    ENV_ALLOWLIST,
    content_hash,
    inline_section,
    launch_env,
    section_text,
)
from testerkit.models.run_config import LaunchValue, RunConfigManifest


class Free(BaseModel):
    params: dict
    connections: dict | None = None
    steps: dict | None = None
    resource_name: str | None = None


class TestKeyNames:
    @pytest.mark.parametrize(
        "key",
        ["password", "passwd", "token", "secret", "api_key", "apikey", "apiKey", "private_key",
         "credential", "credentials", "auth", "pwd", "passphrase", "access_key", "accessKey",
         "db_password", "TESTERKIT_TOKEN", "auth-token"],
    )  # fmt: skip
    def test_secret_keys_lose_their_value(self, key: str) -> None:
        assert redact({key: "hunter2"}) == {key: REDACTED}

    @pytest.mark.parametrize(
        "key", ["keyword", "_TESTERKIT_SESSION_ID", "author", "monkey", "tokenizer", "key"]
    )
    def test_look_alikes_are_kept(self, key: str) -> None:
        assert redact({key: "hunter2"}) == {key: "hunter2"}

    def test_a_secret_key_hides_a_whole_nested_value_in_free_form_values(self) -> None:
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
            "bearer abc",
            "Authorization: Bearer abc",
            "Authorization: Basic dXNlcjpwdw==",
            "curl -H 'x' ghp_" + "a" * 36,
            "see eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJl here",
            "ghp_" + "a" * 36,
            "gho_" + "b" * 36,
            "github_pat_" + "c" * 40,
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJl",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----",
            "-----BEGIN OPENSSH PRIVATE KEY-----\nb3Bl\n-----END OPENSSH PRIVATE KEY-----",
            "-----BEGIN PRIVATE KEY-----\nMIIB\n-----END PRIVATE KEY-----",
        ],
    )
    def test_secret_shaped_values_are_redacted_under_any_key(self, value: str) -> None:
        assert redact({"note": value}) == {"note": REDACTED}

    @pytest.mark.parametrize(
        "value",
        [
            "1.2.3", "a.b.c", "bearer-of-news", "ghost", "dmm-1",
            "ssh-rsa AAAAB3NzaC1yc2E", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5",
            "-----BEGIN PUBLIC KEY-----\nMIIB\n-----END PUBLIC KEY-----",
        ],
    )  # fmt: skip
    def test_ordinary_values_are_kept(self, value: str) -> None:
        assert redact({"note": value}) == {"note": value}

    def test_url_userinfo(self) -> None:
        assert (
            redact({"url": "https://bob:pw@host:8000/x?a=1"})
            == {"url": "https://REDACTED:REDACTED@host:8000/x?a=1"}
        )  # fmt: skip

    @pytest.mark.parametrize(
        "url",
        ["postgres://u:p/ss@h/db", "http://u:p@ss@h", "https://u:p@s/x@y:8000/z"],
    )
    def test_url_password_with_at_or_slash(self, url: str) -> None:
        out = redact({"url": url})["url"]
        assert out.startswith(url.split("://")[0] + "://REDACTED:REDACTED@")
        assert "ss" not in out.split("@", 1)[0] and "p/" not in out

    def test_url_with_port_and_at_in_path_is_kept(self) -> None:
        assert redact({"url": "https://host:8000/x@y"}) == {"url": "https://host:8000/x@y"}

    def test_url_without_userinfo_is_kept(self) -> None:
        assert redact({"url": "https://host/x@y"}) == {"url": "https://host/x@y"}

    def test_instrument_resource_name_with_credentials(self) -> None:
        r = "tcp://admin:pw@10.0.0.5:5025"
        assert redact({"resource_name": r}) == {
            "resource_name": "tcp://REDACTED:REDACTED@10.0.0.5:5025"
        }


class TestOnlyWhereTheRulingSays:
    """Names the author chose are never redacted; only free-form values and URL userinfo."""

    def test_author_chosen_names_are_kept(self) -> None:
        content = {
            "steps": {"test_auth": {"limits": {"token_voltage": {"high": 5}}}},
            "tests": ["tests/auth/test_x.py::test_v"],
            "auth_supply": {"name": "psu"},
        }
        assert redact_section(content) == content

    def test_free_form_values_get_the_full_pass(self) -> None:
        out = redact_section(
            {"steps": {"test_auth": {"params": {"api_key": "k", "n": 1}, "note": "x"}}}
        )
        assert out == {
            "steps": {"test_auth": {"params": {"api_key": REDACTED, "n": 1}, "note": "x"}}
        }

    def test_url_userinfo_is_masked_outside_free_form_values(self) -> None:
        out = redact_section({"resource_name": "tcp://a:b@h:1", "server": {"url": "http://u:p@h"}})
        assert out == {
            "resource_name": "tcp://REDACTED:REDACTED@h:1",
            "server": {"url": "http://REDACTED:REDACTED@h"},
        }

    def test_a_secret_shaped_string_outside_free_form_is_kept(self) -> None:
        assert redact_section({"name": "Bearer abc"}) == {"name": "Bearer abc"}

    def test_configs_differing_only_in_a_step_called_test_auth_hash_differently(self) -> None:
        def cfg(high: int) -> Free:
            return Free(params={}, steps={"test_auth": {"limits": {"v": {"high": high}}}})

        assert content_hash(cfg(5)) != content_hash(cfg(500))

    def test_configs_differing_only_in_a_test_under_tests_auth_hash_differently(self) -> None:
        def cfg(node: str) -> Free:
            return Free(params={}, steps={"tests/auth/test_x.py::test_v": {"node": node}})

        assert content_hash(cfg("a")) != content_hash(cfg("b"))

    def test_a_secret_in_params_never_changes_the_hash(self) -> None:
        one = Free(
            params={"password": "a", "t": "Authorization: Bearer x"}, resource_name="tcp://u:a@h"
        )
        two = Free(
            params={"password": "b", "t": "Authorization: Bearer y"}, resource_name="tcp://u:b@h"
        )
        assert content_hash(one) == content_hash(two)


class TestHashAfterRedaction:
    def test_a_different_secret_gives_the_same_hash(self) -> None:
        one = Free(params={"api_key": "AAA", "n": 1}, connections={"d": "tcp://u:p1@h"})
        two = Free(params={"api_key": "BBB", "n": 1}, connections={"d": "tcp://u:p2@h"})
        assert content_hash(one) == content_hash(two)
        assert "AAA" not in section_text(one) and "p1" not in section_text(one)

    def test_a_different_non_secret_changes_the_hash(self) -> None:
        assert content_hash(Free(params={"n": 1})) != content_hash(Free(params={"n": 2}))

    def test_the_manifest_holds_the_redacted_text(self) -> None:
        content = Free(params={"password": "hunter2"})
        section = inline_section("station", "s", content)
        assert section.content is not None
        assert "hunter2" not in section.content and REDACTED in section.content
        assert section.content_hash == content_hash(content)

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

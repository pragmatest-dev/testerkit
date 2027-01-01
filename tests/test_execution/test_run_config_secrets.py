"""Secrets in configuration: hidden where settings are shown, saved as written."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.execution.redaction import REDACTED, redact, redact_section
from testerkit.execution.run_config import config_files
from testerkit.store import dump_file_map, parse_file_map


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


def test_the_saved_file_keeps_what_was_written(tmp_path: Path) -> None:
    station = tmp_path / "stations" / "s.yaml"
    station.parent.mkdir()
    text = "# was here\r\nresource_name: tcp://admin:pw@host\r\nparams: {password: hunter2}\r\n"
    station.write_bytes(text.encode())
    saved = dump_file_map(config_files([station], tmp_path))
    assert parse_file_map(saved) == {"stations/s.yaml": text}


@pytest.mark.parametrize(
    "text",
    ["", "a", "a\n", "a\n\n", "  a\nb\n", "a \nb\n", "\ta\n",
     "a\x85b\n", "a\u2028b\n", "\ufeffa\n"],
)  # fmt: skip
def test_a_file_reads_back_exactly(text: str) -> None:
    assert parse_file_map(dump_file_map({"testerkit.yaml": text})) == {"testerkit.yaml": text}


@pytest.mark.parametrize("text", ["- a\n", "a: 1\n", "a: [\n"])
def test_what_is_not_a_file_map_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        parse_file_map(text)

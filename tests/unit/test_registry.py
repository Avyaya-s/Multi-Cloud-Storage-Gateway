from pathlib import Path

import pytest

from gateway.providers.registry import ProviderRegistry, load_configs
from gateway.providers.s3_compat import S3CompatProvider

REPO = Path(__file__).resolve().parents[2]


def test_shipped_config_has_three_local_providers_and_r2_off() -> None:
    configs = load_configs(REPO / "gateway/config/providers.yaml")
    enabled = [c for c in configs if c.enabled]
    assert [c.name for c in enabled] == ["minio-in-1", "minio-in-2", "minio-abroad"]
    assert [c.jurisdiction for c in enabled] == ["IN", "IN", "NON_IN"]
    r2 = next(c for c in configs if c.name == "r2")
    assert not r2.enabled and not r2.create_bucket and r2.endpoint.startswith("https://")


def test_disabled_provider_needs_no_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIO_ROOT_USER", "u")
    monkeypatch.setenv("MINIO_ROOT_PASSWORD", "p-value")
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    assert "r2" not in ProviderRegistry.from_yaml(REPO / "gateway/config/providers.yaml")


def test_build_reads_credentials_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIO_ROOT_USER", "u")
    monkeypatch.setenv("MINIO_ROOT_PASSWORD", "s3cr3t-value")
    reg = ProviderRegistry.from_yaml(REPO / "gateway/config/providers.yaml")
    assert list(reg) == ["minio-in-1", "minio-in-2", "minio-abroad"]
    assert all(isinstance(p, S3CompatProvider) for p in reg.values())
    assert "s3cr3t-value" not in repr(reg["minio-in-1"])


def test_missing_credentials_env_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOPE", raising=False)
    cfg = tmp_path / "p.yaml"
    cfg.write_text(
        "providers:\n  - {name: a, type: s3, endpoint: 'http://x', bucket: b, jurisdiction: IN,"
        " access_key_env: NOPE, secret_key_env: NOPE}\n"
    )
    with pytest.raises(ValueError, match="NOPE"):
        ProviderRegistry.from_yaml(cfg)


@pytest.mark.parametrize(
    "body",
    [
        "providers:\n  - {name: a, type: s3, endpoint: x, bucket: b, jurisdiction: EU}\n",
        "providers:\n  - {name: a, type: s3, endpoint: x, bucket: b, jurisdiction: IN}\n"
        "  - {name: a, type: s3, endpoint: y, bucket: b, jurisdiction: IN}\n",
    ],
)
def test_invalid_configs_rejected(tmp_path: Path, body: str) -> None:
    cfg = tmp_path / "p.yaml"
    cfg.write_text(body)
    with pytest.raises(ValueError):
        load_configs(cfg)

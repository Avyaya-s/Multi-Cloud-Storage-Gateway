from pathlib import Path

import pytest

from gateway.providers.registry import ProviderRegistry, load_configs
from gateway.providers.s3_compat import S3CompatProvider

REPO = Path(__file__).resolve().parents[2]


def test_shipped_config_is_local_plus_two_real_clouds() -> None:
    configs = load_configs(REPO / "gateway/config/providers.yaml")
    enabled = [c for c in configs if c.enabled]
    assert [(c.name, c.type, c.jurisdiction) for c in enabled] == [
        ("minio-in-1", "s3", "IN"), ("azure-india", "azure", "IN"), ("r2", "s3", "NON_IN"),
    ]
    assert all(c.endpoint.startswith("https://") and not c.create_bucket for c in enabled[1:])


def test_disabled_provider_needs_no_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AWS_S3_ACCESS_KEY_ID", raising=False)
    configs = [c for c in load_configs(REPO / "gateway/config/providers.yaml") if c.name == "aws-mumbai"]
    assert not configs[0].enabled
    assert "aws-mumbai" not in ProviderRegistry.from_configs([c for c in configs if c.enabled])


def test_build_reads_credentials_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("MINIO_ROOT_USER", "AZURE_STORAGE_ACCOUNT", "R2_ACCESS_KEY_ID"):
        monkeypatch.setenv(var, "u")
    for var in ("MINIO_ROOT_PASSWORD", "AZURE_STORAGE_KEY", "R2_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(var, "s3cr3t-value")
    reg = ProviderRegistry.from_yaml(REPO / "gateway/config/providers.yaml")
    assert list(reg) == ["minio-in-1", "azure-india", "r2"]
    assert isinstance(reg["minio-in-1"], S3CompatProvider) and isinstance(reg["r2"], S3CompatProvider)
    assert all("s3cr3t-value" not in repr(p) for p in reg.values())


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

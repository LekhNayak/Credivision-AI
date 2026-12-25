"""SEC-07: the committed example lists names only."""

from tests.conftest import ROOT


def test_SEC_07_env_example_has_no_values():
    lines = (ROOT / ".env.example").read_text("utf-8").splitlines()
    names = [line for line in lines if "=" in line and not line.startswith("#")]
    assert names
    assert [line.split("=")[0] for line in names if line.split("=", 1)[1].strip()] == []

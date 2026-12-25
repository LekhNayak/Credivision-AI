import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_section_16_1_the_types_match_the_contract(tmp_path):
    """agent/contract.py is generated. Run `uv run datamodel-codegen` after a contract change."""
    fresh = tmp_path / "contract.py"
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "datamodel_code_generator", "--output", str(fresh)],
        cwd=ROOT,
        check=True,
    )
    assert fresh.read_text("utf-8") == (ROOT / "agent" / "contract.py").read_text("utf-8")

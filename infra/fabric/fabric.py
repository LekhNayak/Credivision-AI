"""Local two-organisation Fabric network (SDD 12.7): python fabric.py up | deploy | down

Org1 stands for LenderOrg and Org2 for AuditorOrg. Development only. It wraps the official
test-network scripts at a pinned commit and needs Docker, git and Go. Windows also needs Git Bash.
"""

import ctypes
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

FABRIC, FABRIC_CA, JQ = "2.5.17", "1.5.24", "1.8.2"
SAMPLES_COMMIT = "5789681b4f4d24e58fa40f19a69f5496892374b6"
CHANNEL, CHAINCODE = "credichannel", "credivision-anchor"
POLICY = "AND('Org1MSP.peer','Org2MSP.peer')"  # LED-02

# Every container, volume and network of this project carries this name, so `down` can find them.
PROJECT = "credivision-fabric"
CONTAINERS = 6  # one orderer, two peers, three certificate authorities

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "chaincode" / CHAINCODE
SAMPLES = HERE / "fabric-samples"
NETWORK = SAMPLES / "test-network"
CHANNEL_READY = NETWORK / "channel-artifacts" / ".ready"

GITHUB = "https://github.com"
FABRIC_URL = f"{GITHUB}/hyperledger/fabric/releases/download/v{FABRIC}/hyperledger-fabric"
CA_URL = f"{GITHUB}/hyperledger/fabric-ca/releases/download/v{FABRIC_CA}/hyperledger-fabric-ca"
JQ_URL = f"{GITHUB}/jqlang/jq/releases/download/jq-{JQ}/jq"
# From the "digest" field of each GitHub release file.
DOWNLOADS = {
    "windows-amd64": {
        f"{FABRIC_URL}-windows-amd64-{FABRIC}.tar.gz": "671261be7dd59f4ebe60b82bc94529a9ecbd5bba3d618a20a3092566532b8698",
        f"{CA_URL}-windows-amd64-{FABRIC_CA}.tar.gz": "a8bb41e42c27bb5441086d46d95ac619f64474456aef69f758d60e6f7a35f93f",
        f"{JQ_URL}-windows-amd64.exe": "a6fc67fedaf9128a3309a1e2ebb8b986aeccf70122ee46d2cb4849e423f0c627",
    },
    "linux-amd64": {
        f"{FABRIC_URL}-linux-amd64-{FABRIC}.tar.gz": "a02488a6c08992f841f0b100c3654fb71f234a9daff67a3bb476fa3b6d59221c",
        f"{CA_URL}-linux-amd64-{FABRIC_CA}.tar.gz": "bba5ccef9bbae6895496636688903d0e8f8965f1ef9c337f64e6014bf255f426",
        f"{JQ_URL}-linux-amd64": "b1c22172dd303f3be49e935aa56aa48a8b7a46e0bc838b4997d3bb451495870f",
    },
}
IMAGES = {
    "peer": FABRIC,
    "orderer": FABRIC,
    "ccenv": FABRIC,  # builds the chaincode
    "baseos": FABRIC,  # runs the chaincode
    "ca": FABRIC_CA,
}
PATCHED = (
    "network.sh",
    "compose/compose-test-net.yaml",
    "compose/compose-ca.yaml",
    "compose/docker/docker-compose-test-net.yaml",
    "compose/docker/peercfg/core.yaml",
)


def run(*command: str, **options) -> str:
    """Run a command and return its output. Stop on failure."""
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True, encoding="utf-8", **options)
    if result.returncode:
        sys.exit(f"Failed: {' '.join(command)[:200]}")
    return result.stdout.strip()


# --- Setup -----------------------------------------------------------------------------------


def prepare() -> None:
    """Fetch the pinned scripts, tools and images. Later runs reuse them."""
    machine = {"x86_64": "amd64", "amd64": "amd64"}.get(platform.machine().lower(), "other")
    target = f"{platform.system().lower()}-{machine}"
    if target not in DOWNLOADS:
        sys.exit(f"{target} is not set up. Add its release files to DOWNLOADS in fabric.py.")
    version = f"{SAMPLES_COMMIT} {FABRIC} {FABRIC_CA} {JQ}"
    ready = SAMPLES / ".version"
    if not ready.exists() or ready.read_text() != version:
        git = ("git", "-C", str(SAMPLES))
        run("git", "init", "--quiet", str(SAMPLES))
        run(*git, "config", "core.autocrlf", "false")  # the scripts must keep LF line endings
        run(*git, "sparse-checkout", "set", "test-network")
        run(
            *git,
            "fetch",
            "--quiet",
            "--depth=1",
            "--filter=blob:none",
            f"{GITHUB}/hyperledger/fabric-samples",
            SAMPLES_COMMIT,
        )
        run(*git, "checkout", "--quiet", "--force", "FETCH_HEAD")
        for url, digest in DOWNLOADS[target].items():
            download(url, digest)
        patch()
        ready.write_text(version)
    for name, tag in IMAGES.items():
        image = f"hyperledger/fabric-{name}:{tag}"
        if not run("docker", "images", "--quiet", image):
            print(f"Pulling {image}", flush=True)
            run("docker", "pull", "--quiet", image)


def download(url: str, digest: str) -> None:
    print(f"Downloading {url.rsplit('/', 1)[1]}", flush=True)
    file = SAMPLES / "download.part"
    with urllib.request.urlopen(url, timeout=60) as response, file.open("wb") as out:
        shutil.copyfileobj(response, out)
    with file.open("rb") as stored:
        if hashlib.file_digest(stored, "sha256").hexdigest() != digest:
            sys.exit(f"Wrong checksum for {url}")
    if url.endswith(".tar.gz"):
        with tarfile.open(file) as archive:
            archive.extractall(SAMPLES, filter="data")
        file.unlink()
    else:
        tool = SAMPLES / "bin" / ("jq.exe" if url.endswith(".exe") else "jq")
        file.replace(tool)
        tool.chmod(0o755)


def patch() -> None:
    """Use the pinned images instead of `latest`, and keep every port on this machine."""
    for name in PATCHED:
        file = NETWORK / name
        text = file.read_text("utf-8")
        for image, tag in IMAGES.items():
            text = text.replace(f"fabric-{image}:latest", f"fabric-{image}:{tag}")
        text = text.replace("$(TWO_DIGIT_VERSION)", FABRIC)
        text = re.sub(r'- "?(\d+:\d+)"?$', r'- "127.0.0.1:\1"', text, flags=re.MULTILINE)
        file.write_text(text, "utf-8", newline="\n")


# --- Network ---------------------------------------------------------------------------------


def plain_path(path: Path) -> str:
    """The Fabric scripts break on spaces, so Windows gets the short 8.3 form of the path."""
    text = str(path)
    if os.name == "nt":
        buffer = ctypes.create_unicode_buffer(1024)
        ctypes.windll.kernel32.GetShortPathNameW(text, buffer, 1024)
        text = buffer.value
    if " " in text:
        sys.exit(f"The Fabric scripts can't run from a path with spaces: {text}")
    return text


def network(arguments: str) -> None:
    bash = "bash"
    if os.name == "nt":  # plain `bash` may be WSL
        bash = str(Path(run("git", "--exec-path")).parents[2] / "bin" / "bash.exe")
    environment = {
        **os.environ,
        "COMPOSE_PROJECT_NAME": PROJECT,
        "POLICY": POLICY,
        "MSYS2_ENV_CONV_EXCL": "DOCKER_SOCK",  # a path inside Docker, not a Windows one
    }
    command = [bash, "-c", f"./network.sh {arguments}"]
    if subprocess.run(command, cwd=plain_path(NETWORK), env=environment).returncode:
        sys.exit(f"Failed: network.sh {arguments}")


def ids(listing: str, *filters: str) -> list[str]:
    options = [part for one in filters for part in ("--filter", one)]
    return run(*listing.split(), "--quiet", *options).split()


def mine(kind: str) -> list[str]:
    everything = " --all" if kind == "container" else ""
    return ids(f"docker {kind} ls{everything}", f"label=com.docker.compose.project={PROJECT}")


def up() -> None:
    prepare()
    containers = mine("container")
    if set(ids("docker ps --all", "label=service=hyperledger-fabric")) - set(containers):
        sys.exit("Another Fabric test network exists on this machine. Remove it first.")
    if CHANNEL_READY.exists() and len(containers) == CONTAINERS:
        run("docker", "start", *containers)
        print("The network already exists. Its containers are running.")
        return
    down()
    # Two steps, because `up createChannel` can call the unscoped `network.sh down`.
    network("up -ca")
    network(f"createChannel -c {CHANNEL}")
    CHANNEL_READY.touch()


def deploy() -> None:
    if not CHANNEL_READY.exists():
        sys.exit('No channel yet. Run "make fabric-up" first.')
    # Fabric adds a vendor folder, so give it a copy.
    copy = SAMPLES / CHAINCODE
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(SOURCE, copy, ignore=shutil.ignore_patterns("*_test.go", "vendor"))
    before = build_leftovers()
    try:
        network(
            f'deployCC -c {CHANNEL} -ccn {CHAINCODE} -ccp ../{CHAINCODE} -ccl go -ccep "$POLICY"'
        )
    finally:
        if new := build_leftovers() - before:
            run("docker", "rm", *new)


def build_leftovers() -> set[str]:
    """Each peer's chaincode build leaves containers that never ran. They carry no project name."""
    label = "label=org.hyperledger.fabric.chaincode.type"
    return set(ids("docker ps --all", "status=created", label))


def down() -> None:
    """Remove only what this project created. `network.sh down` would match any Fabric container."""
    started = rf"name=^dev-peer0\.org[12]\.example\.com-{CHAINCODE}_"
    chaincode = ids("docker ps --all", started)
    if containers := [*chaincode, *mine("container")]:
        run("docker", "rm", "--force", "--volumes", *containers)
    for kind in ("volume", "network"):
        if names := mine(kind):
            run("docker", kind, "rm", *names)
    built = f"reference=dev-peer0.org*.example.com-{CHAINCODE}_*"
    if images := set(ids("docker images", built)):
        run("docker", "rmi", "--force", *images)
    if NETWORK.exists() and ids("docker images", f"reference=hyperledger/fabric-ca:{FABRIC_CA}"):
        # In a container, because on Linux the certificate authorities write files as root.
        clean = (
            "rm -rf organizations/peerOrganizations organizations/ordererOrganizations"
            " channel-artifacts log.txt *.tar.gz &&"
            " find organizations/fabric-ca -mindepth 2 ! -name fabric-ca-server-config.yaml -delete"
        )
        run(
            "docker",
            "run",
            "--rm",
            "--volume",
            f"{plain_path(NETWORK)}:/net",
            "--workdir",
            "/net",
            f"hyperledger/fabric-ca:{FABRIC_CA}",
            "sh",
            "-c",
            clean,
        )


if __name__ == "__main__":
    actions = {"up": up, "deploy": deploy, "down": down}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        sys.exit("Usage: python fabric.py up | deploy | down")
    actions[sys.argv[1]]()

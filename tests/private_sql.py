"""Refuse ambient database configuration in standalone synthetic tests."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile


def socket_flags():
    socket = Path(os.environ["MASIHA_TEST_SOCKET"]).resolve(strict=True)
    root = Path(tempfile.gettempdir()).resolve(strict=True)
    if not socket.is_relative_to(root) or not stat.S_ISSOCK(socket.stat().st_mode):
        raise SystemExit("Synthetic SQL socket must be inside the test scratch directory")
    flags = ["--no-defaults", "--protocol=SOCKET", f"--socket={socket}", "-uroot"]
    result = subprocess.check_output(["mariadb", *flags, "-NB", "-e",
                                      "SELECT @@skip_networking,@@datadir"], text=True).strip()
    network, datadir = result.split("\t")
    if network != "1" or not Path(datadir).resolve(strict=True).is_relative_to(root):
        raise SystemExit("Synthetic SQL must use a private datadir and skip networking")
    return flags

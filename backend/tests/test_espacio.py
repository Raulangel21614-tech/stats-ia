"""El guardián de espacio solo borra copias viejas de la base, y solo cerca del límite."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "espacio.sh"
FAKE = '''#!/usr/bin/env bash
case "$*" in
  *DELETE*) echo "${@: -1}" >> "$BIN/deleted";;
  *cache/usage*) echo "$USED";;
  *caches?per_page*) for i in $(seq 10 34); do echo "2026-12-${i}T00:00:00Z $i"; done;;
  *) echo "$SIZE";;
esac'''


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="usa bash de Linux, como GitHub Actions")
@pytest.mark.parametrize("used,size,gone,warned", [(988, 153600, 0, False), (5200, 153600, 5, False), (100, 900000, 0, True)])
def test_borra_solo_lo_viejo(tmp_path, used, size, gone, warned):
    for name, body in (("gh", FAKE), ("curl", '#!/usr/bin/env bash\ntouch "$BIN/warned"'), ("date", "#!/usr/bin/env bash\necho 3")):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    subprocess.run(["bash", str(SCRIPT)], check=True, env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "BIN": str(tmp_path),
                   "USED": str(used), "SIZE": str(size), "GITHUB_REPOSITORY": "a/b", "NTFY_PREFIX": "x"})
    log = tmp_path / "deleted"
    ids = sorted(int(x.rsplit("/", 1)[1]) for x in log.read_text().split()) if log.exists() else []
    assert ids == list(range(10, 10 + gone))  # las 20 más nuevas se quedan
    assert (tmp_path / "warned").exists() == warned

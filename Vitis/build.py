"""Recreate the Vitis 2025.2 standalone platform and application in a new workspace."""
from pathlib import Path
import argparse
import shutil

import vitis

source = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("workspace", nargs="?", type=Path, default=source / "workspace")
workspace = parser.parse_args().workspace.resolve()
domain = "standalone_ps7_cortexa9_0"
if workspace.exists() and any(workspace.iterdir()):
    raise SystemExit("Open the existing workspace in Vitis to rebuild it, or choose a fresh workspace path.")

client = vitis.create_client()
try:
    client.set_workspace(path=str(workspace))
    platform = client.create_platform_component(
        name="musicbox_platform",
        hw_design=(source / "hw" / "musicbox_rhythm_v13.xsa").as_posix(),
        os="standalone", cpu="ps7_cortexa9_0", domain_name=domain, compiler="gcc",
    )
    platform.build()
    xpfm = workspace / "musicbox_platform/export/musicbox_platform/musicbox_platform.xpfm"
    if not xpfm.is_file():
        raise RuntimeError("Platform build did not produce the XPFM.")
    app = client.create_app_component(name="musicbox_app", platform=xpfm.as_posix(), domain=domain)
    dst = workspace / "musicbox_app/src"
    for filename in (source / "musicbox_app/src").iterdir():
        if filename.is_file():
            shutil.copyfile(filename, dst / filename.name)
    app.build()
    elf = workspace / "musicbox_app/build/musicbox_app.elf"
    if not elf.is_file():
        raise RuntimeError("Application build did not produce musicbox_app.elf.")
    print(f"Built {elf}")
finally:
    vitis.dispose()

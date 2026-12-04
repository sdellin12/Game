"""Build a self-contained Windows folder without bundling reference corpora."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def build_pyinstaller_args(root: Path) -> list[str]:
    """Return the PyInstaller command for the portable Combat Lab bundle."""
    root = Path(root)
    return [
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onedir',
        '--windowed', '--name', 'CrucibleLab', '--paths', str(root / 'src'),
        '--add-data', f"{root / 'src' / 'crucible_content' / 'profiles.json'}{os.pathsep}crucible_content",
        '--add-data', f"{root / 'design' / 'packages' / 'discard_draw.json'}{os.pathsep}design/packages",
        '--collect-submodules', 'crucible_core',
        '--collect-submodules', 'crucible_content',
        '--collect-submodules', 'crucible_play',
        '--collect-submodules', 'crucible_sim',
        '--collect-submodules', 'crucible_lab',
        '--specpath', str(root / 'build'),
        '--distpath', str(root / 'dist'),
        '--workpath', str(root / 'build' / 'pyinstaller'),
        str(root / 'run_desktop.py'),
    ]


def main():
    root = Path(__file__).resolve().parents[1]
    subprocess.run(build_pyinstaller_args(root), cwd=root, check=True)

    bundle = root / 'dist' / 'CrucibleLab'
    (bundle / 'START-HERE.txt').write_text(
        'The Crucible Combat Lab\n\n'
        'Double-click CrucibleLab.exe. Keep the _internal folder beside it.\n'
        'The Lab includes Combat batch and Full-match batch tabs.\n'
        'Choose a new checkpoint, select an experiment, and click Run / Resume.\n'
        'Use Verify exported report... to replay-verify combat or full-match reports.\n'
        'Checkpoints and reports are separate from family game saves; keep them outside this app folder.\n'
        'Inspect exported replays opens verified public snapshots.\n'
        'Use a new checkpoint for this build; source/build hashes may differ.\n', encoding='utf-8')
    shutil.make_archive(str(root / 'dist' / 'CrucibleLab-Windows'), 'zip', root / 'dist', 'CrucibleLab')
    print('Portable ZIP:', root / 'dist' / 'CrucibleLab-Windows.zip')


if __name__ == '__main__':
    main()

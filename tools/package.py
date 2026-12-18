"""Build the release zips for Travelers of Morrowind.

Usage: python tools/package.py [main] [patch]     (both without arguments)
Writes, with the mod files at each zip's root (so Mod Organizer 2 installs them without asking):
    release/Travelers of Morrowind <version>.zip
    release/Travelers of Morrowind - Living Morrowind Patch <patch version>.zip
The main version is read from global.lua, the patch's own from build_lm_patch.py, so one can be
released without the other. The patch is rebuilt from Living Morrowind's scripts
first (tools/lmpatch/build_lm_patch.py), so it always matches the installed Living Morrowind.
"""
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOD = ROOT / 'mod'
PATCH = ROOT / 'lm-patch' / 'mod'


def version():
    src = (MOD / 'scripts' / 'travelers' / 'global.lua').read_text(encoding='utf-8')
    return re.search(r"local VERSION = '([^']+)'", src).group(1)


def patch_version():
    src = (ROOT / 'tools' / 'lmpatch' / 'build_lm_patch.py').read_text(encoding='utf-8')
    return re.search(r'PATCH_VERSION = "([^"]+)"', src).group(1)


def tree(base: Path, sub: str):
    for p in sorted((base / sub).rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts:
            yield p, p.relative_to(base).as_posix()


def write(out: Path, files):
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for src, arc in files:
            z.write(src, arc)
    print(out)
    for _, arc in files:
        print('  ' + arc)


def package_main():
    v = version()
    docs = [(ROOT / n, n) for n in ('README.md', 'LICENSE', 'CREDITS.md')]

    main_files = [(MOD / 'TravelersOfMorrowind.omwscripts', 'TravelersOfMorrowind.omwscripts')]
    main_files += list(tree(MOD, 'scripts')) + list(tree(MOD, 'l10n')) + docs
    write(ROOT / 'release' / f'Travelers of Morrowind {v}.zip', main_files)


def package_patch():
    v = patch_version()
    subprocess.run([sys.executable, str(ROOT / 'tools' / 'lmpatch' / 'build_lm_patch.py')], check=True)
    patch_files = list(tree(PATCH, 'scripts')) + list(tree(PATCH, 'addons'))
    patch_files.append((ROOT / 'lm-patch' / 'README.md', 'README - Living Morrowind Patch.md'))
    patch_files += [(ROOT / n, n) for n in ('LICENSE', 'CREDITS.md')]
    write(ROOT / 'release' / f'Travelers of Morrowind - Living Morrowind Patch {v}.zip', patch_files)


def main():
    want = sys.argv[1:] or ['main', 'patch']
    if set(want) - {'main', 'patch'}:
        raise SystemExit(__doc__)
    if 'main' in want:
        package_main()
    if 'patch' in want:
        package_patch()


if __name__ == '__main__':
    main()

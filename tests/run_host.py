"""Run existing C/Python regressions without a board or vendor BSP."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys

from generate_fixtures import generate

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'Vitis/musicbox_app/src'
BUILD = ROOT / 'build/test_results'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default=os.environ.get('CC', 'gcc'), help='GCC executable')
    args = parser.parse_args()
    compiler = shutil.which(args.cc)
    if not compiler:
        parser.error('GCC was not found; pass --cc with its path.')
    env = dict(os.environ)
    env['PATH'] = str(Path(compiler).parent) + os.pathsep + env.get('PATH', '')
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    BUILD.mkdir(parents=True, exist_ok=True)
    generate(ROOT / 'build/fixtures')

    def run(arguments, cwd=ROOT):
        subprocess.run([str(a) for a in arguments], cwd=cwd, env=env, check=True)

    flags = [compiler, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror']
    extension = '.dll' if sys.platform == 'win32' else '.so'
    shared = ['-shared'] + ([] if sys.platform == 'win32' else ['-fPIC'])
    for name, sources in {'rhythm': ['rhythm', 'midi_reader'],
                          'midi_reader': ['midi_reader'], 'score_player': ['score_player']}.items():
        run(flags + shared + [SOURCE / (s + '.c') for s in sources] + ['-o', BUILD / (name + extension), '-lm'])
    run([sys.executable, ROOT / 'tests/check_chart.py'])
    for pattern in ('test_scheduler.py', 'test_midi_reader.py'):
        run([sys.executable, '-m', 'unittest', 'discover', '-s', ROOT / 'tests', '-p', pattern, '-v'])

    stage = BUILD / 'board'
    stage.mkdir(exist_ok=True)
    run([sys.executable, ROOT / 'tests/host_shims.py', stage])
    run([sys.executable, ROOT / 'tests/make_fat_fixture.py', stage / 'fat16.img'])
    board_sources = [ROOT / 'tests/test_board_host.c'] + [SOURCE / (name + '.c') for name in (
        'sd_player', 'score_player', 'midi_reader', 'rhythm', 'high_scores', 'v11_ff')]
    executable = stage / ('board.exe' if sys.platform == 'win32' else 'board')
    run(flags + ['-Wno-unused-variable', '-Wno-misleading-indentation', '-DSDT', '-I', stage, '-I', SOURCE]
        + board_sources + ['-o', executable, '-lm'])
    run([executable], cwd=stage)

    preview = BUILD / ('preview.exe' if sys.platform == 'win32' else 'preview')
    run(flags + ['-Wno-misleading-indentation', '-I', stage, '-I', SOURCE, ROOT / 'tests/preview_game.c']
        + [SOURCE / (name + '.c') for name in ('hdmi_scene', 'hdmi_game_scene', 'rhythm')]
        + ['-o', preview, '-lm'])
    run([preview], cwd=BUILD)
    print('HOST REGRESSIONS PASS', flush=True)


if __name__ == '__main__':
    main()

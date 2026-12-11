#!/usr/bin/env python3
"""Install/control the current user's dedicated iPad Pilot LaunchAgent."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

LABEL = 'com.theodorepasquier.ipad-pilot.service'
HOME = Path.home()
STATE = HOME / 'Applications/KagamiBridge/workspace/services/ipad-pilot'
DATA = HOME / 'Library/Application Support/iPad Pilot'
PLIST = HOME / 'Library/LaunchAgents' / (LABEL + '.plist')
DOMAIN = 'gui/' + str(os.getuid())


def launch(*args, check=True):
    return subprocess.run(['/bin/launchctl', *args], check=check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'start', 'stop', 'restart', 'status', 'remove'])
    parser.add_argument('--app', type=Path, default=HOME / 'Applications/iPad Pilot.app')
    parser.add_argument('--python', type=Path, default=Path(sys.executable))
    parser.add_argument('--developer-dir', default='/Applications/Xcode-27.1.0-Beta.app/Contents/Developer')
    args = parser.parse_args()
    os.umask(0o077)
    target = DOMAIN + '/' + LABEL
    if args.action == 'install':
        source = args.app / 'Contents/Resources'
        if not (source / 'backend.py').is_file():
            parser.error('App Resources/backend.py is missing.')
        launch('bootout', target, check=False)
        STATE.mkdir(parents=True, exist_ok=True)
        DATA.mkdir(parents=True, exist_ok=True)
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        runtime = STATE / 'runtime'
        if runtime.exists():
            shutil.rmtree(runtime)
        shutil.copytree(source, runtime, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        if Path(__file__).resolve() != (STATE / 'service.py').resolve():
            shutil.copy2(Path(__file__), STATE / 'service.py')
        config = {'Label': LABEL, 'ProgramArguments': [str(args.python.resolve()), str(runtime / 'backend.py'),
                  '--data-dir', str(DATA), '--admin-token-file', str(DATA / 'admin.token'), '--managed-service'],
                  'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 30,
                  'WorkingDirectory': str(STATE), 'ProcessType': 'Background',
                  'EnvironmentVariables': {'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
                                           'PYTHONDONTWRITEBYTECODE': '1', 'DEVELOPER_DIR': args.developer_dir},
                  'StandardOutPath': '/dev/null', 'StandardErrorPath': '/dev/null'}
        PLIST.write_bytes(plistlib.dumps(config))
        PLIST.chmod(0o600)
        (DATA / 'service.json').write_text(json.dumps({'label': LABEL, 'state_dir': str(STATE)}))
        launch('bootstrap', DOMAIN, str(PLIST))
        print('Background service installed. Status window is optional.')
    elif args.action == 'start':
        launch('bootstrap', DOMAIN, str(PLIST), check=False)
        launch('kickstart', target)
    elif args.action == 'restart':
        # SIGTERM allows child cleanup before launchd starts the next instance.
        launch('kill', 'SIGTERM', target)
    elif args.action == 'status':
        launch('print', target, check=False)
        status = STATE / 'status.json'
        if status.exists():
            print(status.read_text())
    elif args.action in ('stop', 'remove'):
        launch('bootout', target, check=False)
        if args.action == 'remove':
            PLIST.unlink(missing_ok=True)
            (DATA / 'service.json').unlink(missing_ok=True)
            shutil.rmtree(STATE, ignore_errors=True)
            print('Background service removed; private profiles and configuration retained.')


if __name__ == '__main__':
    main()

"""One-time administrator migration. Never prints credential values."""
import argparse
import os
from pathlib import Path
import tempfile


def install(source, destination):
    source, destination = Path(source).resolve(), Path(destination)
    if source == destination.resolve():
        raise ValueError('Source and destination must differ')
    files = sorted(source.glob('*.env'))
    if not files:
        raise ValueError('No .env credential files found')
    # Validate all conflicts before changing any source file.
    for path in files:
        target = destination / path.name
        if target.is_symlink():
            raise ValueError('Destination must not contain symlinks: ' + path.name)
        if target.exists() and target.read_bytes() != path.read_bytes():
            raise ValueError('Different destination already exists: ' + path.name)
    destination.mkdir(parents=True, exist_ok=True, mode=0o755)
    destination.chmod(0o755)
    for path in files:
        target = destination / path.name
        data = path.read_bytes()
        if not target.exists():
            fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=str(destination))
            try:
                with os.fdopen(fd, 'wb') as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                os.chmod(temporary, 0o644)
                os.replace(temporary, str(target))
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        target.chmod(0o644)
        if target.read_bytes() != data:
            raise RuntimeError('Credential verification failed: ' + path.name)
    (destination / 'README.md').write_text(
        '# GuideBot host-wide API credentials\n\n'
        'All local users may read these credentials by operator request.\n'
        'conversation.env: StepFun, Doubao, search and gesture planner credentials.\n'
        'qwen.env: Qwen credentials and region/workspace.\n'
        'Environment variables and explicit config-file overrides take priority.\n'
        'Keep this directory outside Git; do not copy values into reports.\n', encoding='utf-8')
    (destination / 'README.md').chmod(0o644)
    # Keep original paths working without leaving duplicate credential files.
    for path in files:
        target = destination / path.name
        if not path.is_symlink():
            link = path.with_name('.' + path.name + '.shared-link')
            if link.exists() or link.is_symlink():
                raise ValueError('Temporary migration link already exists')
            link.symlink_to(target)
            os.replace(str(link), str(path))
    print('Migrated {} credential files to {}; values not displayed.'.format(len(files), destination))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, default=Path('/opt/api_keys'))
    args = parser.parse_args()
    install(args.source, args.destination)

"""Resolve the checked-in release for this repository. Never receive key material."""
from configparser import ConfigParser
import os
from pathlib import Path

PROFILE = Path(__file__).parent / '.github/recovery-release.ini'


def resolve(env, path=PROFILE):
    config = ConfigParser(interpolation=None)
    config.read(path)
    release = config['production'] if 'production' in config else {}
    eligible = (env.get('GITHUB_ACTIONS') == 'true' and all(
        release.get(k) and release[k] == env.get('GITHUB_'+k.upper())
        for k in ('repository','repository_id','ref')))

    def enabled(name):
        override = env.get('GUANSHI_'+name.upper(), '')
        return bool(eligible and (override or release.get(name)) == 'true')

    key = env.get('KEY_PRESENT') == 'true'
    recovery = enabled('synced_recovery')
    snapshots = key and enabled('issuer_snapshots')
    return dict(RECOVERY_ENABLED=recovery, GUANSHI_RESEARCH_QUEUE=enabled('research_queue'),
                ISSUER_SNAPSHOTS=snapshots,
                ISSUER_PUBLICATION=recovery and snapshots and enabled('issuer_publication'))


def main():
    settings = resolve(os.environ)
    with open(os.environ['GITHUB_OUTPUT'],'a') as output:
        for name, active in settings.items():
            print(name+'='+str(active).lower(),file=output)
    if os.getenv('EXPORT_RECOVERY') == 'true':
        with open(os.environ['GITHUB_ENV'],'a') as target:
            for name in ('RECOVERY_ENABLED','ISSUER_SNAPSHOTS','ISSUER_PUBLICATION'):
                print(name+'='+str(settings[name]).lower(),file=target)
    print('Effective recovery configuration',settings)


if __name__ == '__main__':
    main()

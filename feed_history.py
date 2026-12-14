"""Read only named artifacts from recent successful main runs of the public collector."""
import io,json,os,subprocess,zipfile
from datetime import datetime,timezone,timedelta
from pathlib import Path

def api(path):
    return subprocess.check_output(['gh','api','repos/'+os.environ['GITHUB_REPOSITORY']+'/actions/'+path],timeout=15)

if __name__=='__main__':
    cutoff=(datetime.now(timezone.utc)-timedelta(hours=48)).isoformat()
    runs=json.loads(api('workflows/disclosure-feeds.yml/runs?branch=main&status=success&per_page=14'))
    for run in runs['workflow_runs']:
        if run['created_at']<cutoff or run['event'] not in ('schedule','workflow_dispatch'):continue
        try:
            artifacts=json.loads(api('runs/%d/artifacts'%run['id']))['artifacts']
            for a in artifacts:
                if a['name']!='public-feeds' or a['expired'] or a['size_in_bytes']>500000:continue
                with zipfile.ZipFile(io.BytesIO(api('artifacts/%d/zip'%a['id']))) as z:
                    if z.getinfo('feed.json').file_size>1000000:continue
                    path=Path(os.environ['RUNNER_TEMP'])/('feed-%d.json'%run['id'])
                    path.write_bytes(z.read('feed.json'))
                    print('Restored',run['id'])
        except Exception as error:
            print('::warning::Feed restore skipped',run['id'],type(error).__name__)

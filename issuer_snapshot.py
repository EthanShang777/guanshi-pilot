"""Authenticated GitHub artifact transport for the issuer-only recovery branch."""
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile

import history_queue as queue
from issuer_quarantine import digest
from ledger_resume import require
import publication_guard as guard
import safe_batch

LIMIT = 6 * 1024**3
CHUNK = 1024**2
FILE = 'snapshot.bin'
KEY = 'ISSUER_SNAPSHOT_KEY'


def context(run, report, kind, owner):
    return dict(version=1, kind=kind, source=str(run['id']), attempt=run['run_attempt'],
                head=run['head_sha'], report=digest(report), owner=str(owner))


def encrypt(root, path, key, binding):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    require(re.fullmatch('[a-fA-F0-9]{64}',key), 'Invalid snapshot key')
    nonce = os.urandom(12)
    cipher = Cipher(algorithms.AES(bytes.fromhex(key)),modes.GCM(nonce)).encryptor()
    cipher.authenticate_additional_data(queue.canonical(binding))
    files=safe_batch.inventory(root)
    require(len(files)<=250000 and sum((root/name).stat().st_size for name in files)<=LIMIT,'Oversized snapshot')
    with TemporaryFile(dir=path.parent) as plain:
        with tarfile.open(fileobj=plain,mode='w:gz',compresslevel=3) as archive:
            for name in files:
                archive.add(root/name,arcname=name,recursive=False)
        require(plain.tell()+28<=LIMIT,'Oversized snapshot')
        plain.seek(0)
        with path.open('xb') as out:
            out.write(nonce)
            while block:=plain.read(CHUNK):
                out.write(cipher.update(block))
            out.write(cipher.finalize())
            out.write(cipher.tag)


def unpack(stream, root):
    """Accept regular files and directories only, in a new private tree."""
    root.mkdir()
    total = 0
    seen = set()
    with tarfile.open(fileobj=stream,mode='r|*') as archive:
        for entry in archive:
            name = PurePosixPath(entry.name)
            require(not name.is_absolute() and '..' not in name.parts and '\\' not in entry.name
                    and (entry.isdir() or entry.isfile()) and not entry.issparse()
                    and name not in seen and len(seen)<250000, 'Invalid archive entry')
            seen.add(name)
            total += entry.size
            require(0<=entry.size and total<=LIMIT, 'Oversized archive')
            target=root/name
            if entry.isdir():
                target.mkdir(parents=True,exist_ok=True)
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                with archive.extractfile(entry) as src, target.open('xb') as dst:
                    shutil.copyfileobj(src,dst,CHUNK)


def decrypt(path, root, key, binding):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    require(re.fullmatch('[a-fA-F0-9]{64}',key) and not path.is_symlink()
            and path.is_file() and 28<path.stat().st_size<=LIMIT,'Invalid sealed snapshot')
    with path.open('rb') as src, TemporaryFile(dir=root.parent) as plain:
        nonce=src.read(12)
        remaining=src.seek(-16,2)-12
        tag=src.read(16)
        src.seek(12)
        cipher=Cipher(algorithms.AES(bytes.fromhex(key)),modes.GCM(nonce,tag)).decryptor()
        cipher.authenticate_additional_data(queue.canonical(binding))
        while remaining:
            block=src.read(min(CHUNK,remaining))
            require(block,'Truncated snapshot')
            remaining-=len(block)
            plain.write(cipher.update(block))
        try:
            plain.write(cipher.finalize())
        except InvalidTag:
            raise ValueError('Snapshot authentication failed') from None
        plain.seek(0)
        unpack(plain,root)


def marker(report, live):
    value=live('company-coverage.json',report['run']+'-snapshot')
    require(value['run']==report['baseline'] and value.get('publicationGuard')==1
            and digest(value)==report['batchInputs']['marker'],'Live baseline changed')
    return value


def capture(env, site, report, download, live):
    """Run only after a failed automatic coverage gate. No deployable output."""
    source=env['GITHUB_RUN_ID']
    temp=Path(env['RUNNER_TEMP'])
    if not report.get('batchInputs') or not report['financing']['issuerAudit']['quarantine']:
        return
    require(source==report['run'] and env['GITHUB_RUN_ATTEMPT']=='1'
            and re.fullmatch('[1-9][0-9]*',report['baseline']), 'Invalid daily receipt')
    run=dict(id=source,run_attempt=1,head_sha=env['GITHUB_SHA'])
    expected=marker(report,live)
    with TemporaryDirectory(dir=temp) as tmp:
        folder=Path(tmp)
        archive=download(int(report['baseline']),'github-pages','artifact.tar',folder)
        root=folder/'inputs'
        root.mkdir()
        with archive.open('rb') as stream:
            unpack(stream,root/'published')
        require(safe_batch.load(root/'published'/'records','company-coverage')==expected,
                'Published artifact mismatch')
        shutil.copytree(site,root/'candidate',symlinks=True)
        shutil.copyfile(temp/'company-input.json',root/'company-input.json')
        pins=report['batchInputs']
        require(safe_batch.fingerprint(root/'candidate')==pins['candidate']
                and digest(queue.load(root/'company-input.json'))==pins['evidence'],
                'Daily inputs changed')
        queue.save(root/'baseline.json',dict(pin=safe_batch.fingerprint(root/'published')))
        encrypt(root,folder/FILE,env[KEY],context(run,report,'inputs',source))
        marker(report,live)
        (folder/FILE).rename(temp/FILE)
    with Path(env['GITHUB_OUTPUT']).open('a') as out:
        print('sealed=true',file=out)


def previous(source, api, workflow, repo):
    name='issuer-batch-'+str(source)
    data=api('actions/artifacts?name='+name)
    if data['total_count']==0 and not data['artifacts']:
        return None
    require(data['total_count']==len(data['artifacts'])==1,'Ambiguous saved batch')
    item,=data['artifacts']
    require(item['name']==name and not item['expired'],'Expired saved batch')
    owner=item['workflow_run']['id']
    job=api(f'actions/runs/{int(owner)}')
    require(job['id']==owner and job['path']==workflow and job['head_branch']=='main'
            and job['head_repository']['full_name']==repo and job['event']=='schedule'
            and job['run_attempt']==1 and job['status']=='completed'
            and job['conclusion']=='success','Untrusted batch owner')
    return owner


def restore_inputs(env,run,report,folder,api,download,live):
    """Return the authenticated baseline pin, or a bounded waiting state."""
    source=run['id']
    key=env[KEY]
    data=api(f'actions/runs/{source}/artifacts?name=issuer-inputs-1')
    if data['total_count']==0 and not data['artifacts']:
        return 'batch_waiting_inputs'
    require(data['total_count']==len(data['artifacts'])==1,'Ambiguous snapshot')
    artifact,=data['artifacts']
    require(artifact['name']=='issuer-inputs-1' and artifact['workflow_run']['id']==source
            and artifact['workflow_run']['head_sha']==run['head_sha'],'Wrong snapshot source')
    if artifact['expired']:
        return 'batch_expired'
    marker(report,live)
    path=download(source,'issuer-inputs-1',FILE,folder)
    inputs=folder/'restored'
    decrypt(path,inputs,key,context(run,report,'inputs',source))
    pin=queue.load(inputs/'baseline.json')['pin']
    require(queue.valid_hash(pin) and safe_batch.fingerprint(inputs/'published')==pin,
            'Published snapshot changed')
    return pin


def restore_batch(env,run,report,folder,owner,download):
    path=download(owner,'issuer-batch-'+str(run['id']),FILE,folder)
    restored=folder/'previous'
    decrypt(path,restored,env[KEY],context(run,report,'batch',owner))
    require(queue.load(restored/'receipt.json')['run']==str(owner),'Wrong batch owner')
    return restored


def resume(env,run,report,folder,api,download,live,workflow,repo,prepare):
    """Authenticate both handoffs before passing fresh runner paths to P1.7."""
    source=run['id']
    key=env[KEY]
    pin=restore_inputs(env,run,report,folder,api,download,live)
    if not queue.valid_hash(pin):
        return pin
    inputs=folder/'restored'
    store=folder/'checked'
    bundle=store/'batches'/str(source)
    owner=previous(source,api,workflow,repo)
    if owner:
        restored=restore_batch(env,run,report,folder,owner,download)
        # Keep unverified prior output private until the coordinator checks it.
        bundle.parent.mkdir(parents=True)
        restored.rename(bundle)
    local=dict(env,ISSUER_BATCH_INPUTS=str(inputs),ISSUER_BASELINE_PIN=pin,
               ISSUER_RECOVERY_DIR=str(store))
    status=prepare(local)
    if status not in ('batch_staged','batch_already_staged'):
        return status
    marker(report,live)
    output=Path(env['RUNNER_TEMP'])/'issuer-recovery'/'batches'/str(source)
    output.parent.mkdir(parents=True,exist_ok=True)
    require(not output.exists(),'Existing batch destination')
    if owner:
        require(status=='batch_already_staged','Unexpected replacement')
    else:
        require(status=='batch_staged','Unexpected local batch')
        encrypt(bundle,folder/FILE,key,context(run,report,'batch',env['GITHUB_RUN_ID']))
        (folder/FILE).rename(Path(env['RUNNER_TEMP'])/FILE)
    bundle.rename(output)
    if not owner:
        with Path(env['GITHUB_OUTPUT']).open('a') as out:
            print('batch='+str(source),file=out)
    return status


if __name__=='__main__':
    from synced_recovery import check_artifact
    env=dict(os.environ)
    os.environ.pop(KEY,None)
    capture(env,Path('public'),queue.load(Path(env['RUNNER_TEMP'])/'coverage-preflight.json'),
            check_artifact,guard.live)

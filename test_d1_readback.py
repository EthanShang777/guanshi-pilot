import copy,hashlib,importlib.util,json,sqlite3,unittest
import contextlib
import io
import os
import ssl
import tempfile
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError, URLError
from unittest.mock import patch
P=Path(__file__).parent
import textwrap,types
if (P/'readback.py').exists():
 source=(P/'readback.py').read_text()
else:
 workflow=((P.parent if P.name=='tests' else P)/'.github/workflows/d1-check.yml').read_text()
 source=textwrap.dedent(workflow.split("          python3 - <<'PY'\n",1)[1].rsplit('          PY\n',1)[0])
m=types.ModuleType('readback');exec(compile(source,'readback','exec'),m.__dict__)
BASE='4a57b59e527b4a14eb2b939ad38161a36506616e';HEAD='1'*40
FUND='6cd5acf687ea471c9d6da2a4'

def request(**changes):
 d=dict(version=1,batch=231,base_main_sha=BASE,candidate_sha256='9c1473910388371d3576d91c9aacd4b9905a0e2173fee04f53d77e7069e6c5f6',batch_digests=[],fund_ids=[FUND],event_ids=[],company_windows=[])
 d.update(changes);d['scope_sha256']=hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest();return json.dumps(d)

class ReadbackTests(unittest.TestCase):
 # Catches skipping strict input validation before network access.
 def test_231_fixed_fund_query(self):
  s=m.parse_request(request(),BASE);qs=m.queries(s)
  self.assertEqual(len(qs),1);self.assertEqual(qs[0]['params'],[FUND]);self.assertIn('WHERE fund_id=?',qs[0]['sql'])
 def test_rejects_unknown_sql_and_injection(self):
  for raw in [request(sql='DELETE FROM fund_master_facts'),request(fund_ids=[FUND+"' OR 1=1 --"]),request(event_ids=['cv:flash:1;DELETE']),request(version=True),request(batch=0),request(fund_ids='abc'),request(company_windows=[{'company_id':'x','day':'2025-02-30'}])]:
   with self.subTest(raw=raw),self.assertRaises(ValueError):m.parse_request(raw,BASE)
 def test_rejects_duplicate_keys_hash_drift_and_size(self):
  for raw in [request().replace('"version": 1','"version": 1, "version": 1'),request().replace(FUND,'0'*24),' '*8193,request(fund_ids=['%024x'%i for i in range(5)]),request(fund_ids=[]),request(fund_ids=[FUND,FUND])]:
   with self.subTest(raw=raw),self.assertRaises(ValueError):m.parse_request(raw,BASE)
 def test_base_drift_rejected(self):
  with self.assertRaises(ValueError):m.parse_request(request(),'2'*40)
 # Uses actual SQLite with query_only, catching accidental mutation and wrong predicates.
 def test_exact_keys_windows_and_no_mutation(self):
  db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
  db.executescript('CREATE TABLE fund_master_facts(record_id,kind,fund_id,subject_id,as_of,source,payload);CREATE TABLE historical_financing_batches(digest,filename,rows_added,sources_linked,rows_held,processed_at);CREATE TABLE financing_events(event_id,company_id,company_name,date,date_key,round,amount,valuation,investors_json,sources_json);')
  co='co:full_legal_name:'+'a'*32;eid='public:historical-disclosure:'+'b'*22
  db.executemany('INSERT INTO financing_events VALUES (?,?,?,?,?,?,?,?,?,?)',[(eid,co,'private','2025-01-15','2025-01-15','A','100','','[]','[]'),('other',co,'private','2025-02-15','2025-02-15','B','200','','[]','[]')]);db.commit();before=db.total_changes;db.execute('PRAGMA query_only=ON')
  s=m.parse_request(request(batch_digests=['c'*64],event_ids=[eid],company_windows=[{'company_id':co,'day':'2025-01-15'}]),BASE)
  counts=[]
  for q in m.queries(s):
   rows=[dict(r) for r in db.execute(q['sql'],q['params'])];counts.append(len(rows));self.assertTrue(q['sql'].lstrip().startswith('SELECT'));self.assertNotIn(';',q['sql'])
  self.assertEqual(counts,[0,0,1,1]);self.assertEqual(db.total_changes,before)
 def test_historical_key_and_registered_company_are_verified(self):
  event_id='public:historical-disclosure:'+'b'*23
  company_id='co:cn_uscc:'+'a'*32
  window={'company_id':company_id,'day':'2026-01-09'}
  scope=m.parse_request(request(fund_ids=[],event_ids=[event_id],company_windows=[window]),BASE)
  event_query,company_query=m.queries(scope)
  self.assertEqual(event_query['params'],[event_id])
  self.assertEqual(company_query['params'][0],company_id)
  for candidate in (event_id+'b',event_id[:-2],event_id[:-1]+'g'):
   with self.subTest(candidate=candidate),self.assertRaises(ValueError):
    m.parse_request(request(fund_ids=[],event_ids=[candidate]),BASE)
 def test_current_chinaventure_flash_id_is_an_exact_read_only_key(self):
  event_id = 'cv:flash:90291'
  scope = m.parse_request(request(fund_ids=[], event_ids=[event_id]), BASE)
  query, = m.queries(scope)
  self.assertEqual(query['params'], [event_id])
  self.assertIn('WHERE event_id=?', query['sql'])
  self.assertTrue(query['sql'].startswith('SELECT '))
  for invalid in ('cv:flash:0', 'cv:flash:090291', 'cv:flash:'+('9'*25), event_id+'; DELETE'):
   with self.subTest(invalid=invalid), self.assertRaises(ValueError):
    m.parse_request(request(fund_ids=[], event_ids=[invalid]), BASE)
 def test_current_raw_legal_keys_are_bound_as_values(self):
  ids=['co:cn_uscc:91350100MA2Y5QJP50','co:historical-disclosure:'+'b'*24]
  windows=[{'company_id':key,'day':'2025-03-12'} for key in ids]
  scope=m.parse_request(request(fund_ids=[],company_windows=windows),BASE)
  self.assertEqual([q['params'][0] for q in m.queries(scope)],ids)
  for key in (ids[0]+'A',ids[0][:-1]+'I',ids[1][:-1],ids[1]+'a'):
   with self.subTest(key=key),self.assertRaises(ValueError):
    m.parse_request(request(fund_ids=[],company_windows=[{'company_id':key,'day':'2025-03-12'}]),BASE)
 def test_partial_date_in_window_is_not_missed(self):
  db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
  db.execute('CREATE TABLE financing_events(event_id,company_id,company_name,date,date_key,round,amount,valuation,investors_json,sources_json)')
  co='co:full_legal_name:'+'a'*32
  db.executemany('INSERT INTO financing_events VALUES (?,?,?,?,?,?,?,?,?,?)',[(str(i),co,'x',day,day,'A','100','','[]','[]') for i,day in enumerate(['2024','2024-12','2025','2025-01','2025-02'])])
  scope=m.parse_request(request(fund_ids=[],company_windows=[{'company_id':co,'day':'2025-01-03'}]),BASE)
  q=m.queries(scope)[0];rows=list(db.execute(q['sql'],q['params']))
  self.assertEqual(len(rows),4)
 def test_normalized_partial_date_preserves_window_candidates(self):
  db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
  db.execute('CREATE TABLE financing_events(event_id,company_id,company_name,date,date_key,round,amount,valuation,investors_json,sources_json)')
  co='co:full_legal_name:'+'a'*32
  db.execute('INSERT INTO financing_events VALUES (?,?,?,?,?,?,?,?,?,?)',('month',co,'x','2025-01','2025-01-01','A','100','','[]','[]'))
  scope=m.parse_request(request(fund_ids=[],company_windows=[{'company_id':co,'day':'2025-01-23'}]),BASE)
  q=m.queries(scope)[0];self.assertEqual(len(list(db.execute(q['sql'],q['params']))),1)
 def test_reads_exact_institution_facts_before_and_after_first_import(self):
  from contextlib import closing
  institution_id = 'a'*24
  scope = m.parse_request(request(fund_ids=[], institution_ids=[institution_id]), BASE)
  with closing(sqlite3.connect(':memory:')) as db:
   db.row_factory = sqlite3.Row
   def select(query):
    self.assertTrue(query['sql'].startswith('SELECT '))
    rows = [dict(row) for row in db.execute(query['sql'], query['params'])]
    return {'success': True, 'results': rows, 'meta': {'rows_read': len(rows), 'rows_written': 0, 'changed_db': False}}
   db.execute('PRAGMA query_only=ON')
   before = m.verify(scope, HEAD, lambda: HEAD, select)
   self.assertEqual([(c['template'],c['count']) for c in before['checks']], [('institution_schema',0),('institution_facts',0)])
   self.assertFalse(db.total_changes)
   db.execute('PRAGMA query_only=OFF')
   db.execute('CREATE TABLE institution_evidence_facts(record_id, kind, institution_id, company_id, as_of, source, payload)')
   db.executemany('INSERT INTO institution_evidence_facts VALUES (?,?,?,?,?,?,?)', [
    ('1','registration',institution_id,'','2021-11-25','https://example.com/r.pdf','{}'),
    ('2','holding','b'*24,'c'*24,'','https://example.com/h.pdf','{}')])
   total = db.total_changes
   db.execute('PRAGMA query_only=ON')
   after = m.verify(scope, HEAD, lambda: HEAD, select)
   self.assertEqual([(c['template'],c['count']) for c in after['checks']], [('institution_schema',1),('institution_facts',1)])
   self.assertEqual(after['checks'][1]['kinds'], {'registration':1})
   self.assertEqual(total, db.total_changes)
  for invalid in ([institution_id+"'"], [institution_id]*2, [('%024x' % i) for i in range(9)]):
   with self.subTest(invalid=invalid), self.assertRaises(ValueError):
    m.parse_request(request(fund_ids=[], institution_ids=invalid), BASE)
 def test_minimal_receipt_and_no_private_payload(self):
  s=m.parse_request(request(),BASE)
  def select(q):return {'success':True,'results':[{'kind':'fund','payload':'DO_NOT_PRINT_PRIVATE'}],'meta':{'rows_read':1,'rows_written':0,'changed_db':False}}
  r=m.verify(s,HEAD,lambda:HEAD,select)
  self.assertEqual(r['checks'][0]['count'],1);self.assertEqual(r['checks'][0]['kinds'],{'fund':1});self.assertNotIn('DO_NOT_PRINT',json.dumps(r));self.assertEqual(r['checks'][0]['rows_written'],0)
 def test_metrics_fail_closed(self):
  s=m.parse_request(request(),BASE)
  for meta in [{},{'rows_read':0},{'rows_read':0,'rows_written':1},{'rows_read':0,'rows_written':False},{'rows_read':0,'rows_written':0,'changed_db':True},{'rows_read':0,'rows_written':0},{'rows_read':0,'rows_written':0,'changed_db':1}]:
   with self.subTest(meta=meta),self.assertRaises(ValueError):m.verify(s,HEAD,lambda:HEAD,lambda q:{'success':True,'results':[],'meta':meta})
 def test_manual_dispatch_reads_event_not_step_env(self):
  import contextlib,io,os,tempfile
  from unittest.mock import patch
  env={'GITHUB_REPOSITORY':'EthanShang777/guanshi-pilot','GITHUB_REF':'refs/heads/main','GITHUB_ACTOR_ID':'110958536','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_SHA':BASE,'GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1','ACCOUNT':'a'*32,'CF_TOKEN':'NEVER_LOG_THIS_TOKEN','GITHUB_TOKEN':'NEVER_LOG_GITHUB_TOKEN'}
  def urlopen(req,timeout):
   url=req.full_url
   if url.endswith('/git/ref/heads/main'):obj={'object':{'sha':BASE}}
   elif url.endswith('/user/tokens/verify'):obj={'success':True,'result':{'status':'active'}}
   elif '?name=guanshi-financing' in url:obj={'success':True,'result':[{'name':'guanshi-financing','uuid':'12345678-1234-1234-1234-123456789012'}]}
   elif url.endswith('/query'):
    body=json.loads(req.data);self.assertEqual(body['params'],[FUND]);self.assertIn('WHERE fund_id=?',body['sql'])
    obj={'success':True,'result':[{'success':True,'results':[],'meta':{'rows_read':0,'rows_written':0,'changed_db':False}}]}
   else:self.fail('Unexpected endpoint')
   return io.BytesIO(json.dumps(obj).encode())
  with tempfile.TemporaryDirectory() as t:
   path=Path(t)/'event.json';path.write_text(json.dumps({'inputs':{'request':request()}}));env['GITHUB_EVENT_PATH']=str(path)
   out=io.StringIO()
   with patch.dict(os.environ,env,clear=True),patch.object(m.urllib.request,'urlopen',side_effect=urlopen),contextlib.redirect_stdout(out):m.main()
   self.assertIn('verified_read_only',out.getvalue());self.assertNotIn('NEVER_LOG',out.getvalue());self.assertNotIn(FUND,out.getvalue())
 def test_query_failure_and_overflow_rejected(self):
  s=m.parse_request(request(),BASE)
  for obj in [{'success':False,'results':[],'meta':{'rows_read':0,'rows_written':0,'changed_db':False}},{'success':True,'results':[{}]*201,'meta':{'rows_read':201,'rows_written':0}}]:
   with self.subTest(),self.assertRaises(ValueError):m.verify(s,HEAD,lambda:HEAD,lambda q:obj)
 def test_cloudflare_quota_takes_precedence_over_retryable_http_status(self):
  failure = m.response_failure('company_date_window', 429, {'errors':[{'code':7500,'message':'PRIVATE'}]})
  self.assertEqual(str(failure), 'stage=company_date_window reason=daily_row_read_limit http=429')
  self.assertFalse(failure.retryable)
 def test_main_drift_before_and_after_rejected(self):
  s=m.parse_request(request(),BASE)
  for seq in [['2'*40], [HEAD,'2'*40]]:
   it=iter(seq)
   with self.subTest(seq=seq),self.assertRaises(ValueError):m.verify(s,HEAD,lambda:next(it),lambda q:{'success':True,'results':[],'meta':{'rows_read':0,'rows_written':0,'changed_db':False}})

class ReadbackWorkflowTests(unittest.TestCase):
    def run_workflow(self, *, failures=None, raw=None, event_name='workflow_dispatch',
                     github_token='PRIVATE_GITHUB_TOKEN'):
        head = HEAD if event_name == 'push' else BASE
        raw = request() if raw is None else raw
        replies = {
            'main_head': {'object': {'sha': head}},
            'request_manifest': raw.encode(),
            'token_check': {'success': True, 'result': {'status': 'active'}},
            'database_lookup': {'success': True, 'result': [{
                'name': 'guanshi-financing', 'uuid': '12345678-1234-1234-1234-123456789012'
            }]},
            'fund_facts': {'success': True, 'result': [{
                'success': True, 'results': [],
                'meta': {'rows_read': 0, 'rows_written': 0, 'changed_db': False}
            }]},
        }
        failures = {stage: iter(items) for stage, items in (failures or {}).items()}
        calls = Counter()
        statements = []

        def urlopen(req, timeout):
            if req.full_url.endswith('/git/ref/heads/main'):
                stage = 'main_head'
                self.assertEqual(req.full_url,
                                 'https://api.github.com/repos/EthanShang777/guanshi-pilot/git/ref/heads/main')
                self.assertEqual(req.get_header('Authorization'), f'Bearer {github_token}')
                self.assertNotIn('Authorization', req.headers)
            elif req.full_url.endswith(f'/{head}/d1-readback-request.json'):
                stage = 'request_manifest'
            elif req.full_url.endswith('/user/tokens/verify'):
                stage = 'token_check'
            elif req.full_url.endswith('/query'):
                stage = 'fund_facts'
                statements.append(json.loads(req.data))
            else:
                self.assertTrue(req.full_url.endswith('?name=guanshi-financing'))
                stage = 'database_lookup'
            if stage == 'request_manifest':
                self.assertIsNone(req.get_header('Authorization'))
            elif stage != 'main_head':
                self.assertEqual(req.get_header('Authorization'), 'Bearer PRIVATE_TOKEN')
            calls[stage] += 1
            item = next(failures.get(stage, iter(())), replies[stage])
            if isinstance(item, Exception):
                raise item
            return io.BytesIO(item if isinstance(item, bytes) else json.dumps(item).encode())

        env = {'GITHUB_REPOSITORY': 'EthanShang777/guanshi-pilot',
               'GITHUB_REF': 'refs/heads/main', 'GITHUB_ACTOR_ID': '110958536',
               'GITHUB_EVENT_NAME': event_name, 'GITHUB_SHA': head, 'GITHUB_RUN_ID': '123',
               'GITHUB_RUN_ATTEMPT': '1', 'ACCOUNT': 'a'*32, 'CF_TOKEN': 'PRIVATE_TOKEN'}
        if github_token is not None:
            env['GITHUB_TOKEN'] = github_token
        output = io.StringIO()
        exit_code = 0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'event.json'
            event = {'before': BASE} if event_name == 'push' else {'inputs': {'request': raw}}
            path.write_text(json.dumps(event))
            env['GITHUB_EVENT_PATH'] = str(path)
            with (patch.dict(os.environ, env, clear=True), patch.object(m.urllib.request, 'urlopen', urlopen),
                  patch.object(m.time, 'sleep') as sleep, contextlib.redirect_stdout(output)):
                try:
                    exec(compile(source, 'readback', 'exec'), {'__name__': '__main__'})
                except SystemExit as error:
                    exit_code = error.code
        waits = [call.args[0] for call in sleep.call_args_list if call.args[0] != 0.32]
        self.assertNotIn('PRIVATE', output.getvalue())
        self.assertNotIn('https://', output.getvalue())
        self.assertNotIn(FUND, output.getvalue())
        return exit_code, output.getvalue(), calls, waits, statements

    def http_failure(self, status, *, error_code=None, headers=None):
        body = {'success': False, 'errors': [{'code': error_code, 'message': 'PRIVATE_RESPONSE'}]}
        return HTTPError('https://example.com/PRIVATE_URL', status, 'PRIVATE_DETAIL',
                         headers or {}, io.BytesIO(json.dumps(body).encode()))

    def test_recovered_transport_and_http_finish_once_with_unchanged_receipt(self):
        result = self.run_workflow(failures={
            'main_head': [URLError(TimeoutError('PRIVATE_TIMEOUT'))],
            'fund_facts': [self.http_failure(503)],
        })
        code, log, calls, waits, statements = result
        self.assertEqual(code, 0)
        self.assertEqual(waits, [1, 2])
        self.assertEqual(calls, {'main_head': 4, 'token_check': 1, 'database_lookup': 1, 'fund_facts': 2})
        self.assertEqual(len(statements), 2)
        self.assertEqual(statements[0], statements[1])
        self.assertTrue(statements[0]['sql'].startswith('SELECT '))
        self.assertEqual(log.count('D1 readback receipt '), 1)
        self.assertNotIn('::error', log)
        receipt = json.loads(log.split('D1 readback receipt ', 1)[1])
        self.assertEqual((receipt['status'], receipt['attempt'], receipt['checks'][0]['rows_written']),
                         ('verified_read_only', '1', 0))

    def test_transient_failures_exhaust_one_run_wide_budget_and_alert(self):
        code, log, calls, waits, _ = self.run_workflow(failures={
            'main_head': [self.http_failure(502)],
            'fund_facts': [self.http_failure(503), self.http_failure(503)],
        })
        self.assertEqual(code, 1)
        self.assertEqual(waits, [1, 2])
        self.assertEqual(calls['fund_facts'], 2)
        self.assertEqual(log.count('::error'), 1)
        self.assertIn('stage=fund_facts reason=upstream_unavailable http=503', log)
        self.assertIn('retry_budget_exhausted', log)
        self.assertNotIn('D1 readback receipt ', log)

    def test_short_retry_after_can_recover_and_long_retry_after_fails_promptly(self):
        for seconds, status, waits in [('3', 0, [3]), ('120', 1, [])]:
            with self.subTest(seconds=seconds):
                code, log, _, actual_waits, _ = self.run_workflow(failures={
                    'token_check': [self.http_failure(429, headers={'Retry-After': seconds})],
                })
                self.assertEqual((code, actual_waits), (status, waits))
                self.assertEqual('::error' in log, status == 1)
                if status:
                    self.assertIn('retry_wait_exceeds_limit', log)

    def test_push_manifest_recovers_with_the_queued_commit_and_expected_base(self):
        code, log, calls, waits, _ = self.run_workflow(event_name='push', failures={
            'request_manifest': [self.http_failure(502)],
        })
        self.assertEqual((code, calls['request_manifest'], waits), (0, 2, [1]))
        self.assertNotIn('::error', log)
        receipt = json.loads(log.split('D1 readback receipt ', 1)[1])
        self.assertEqual((receipt['base_main_sha'], receipt['main_sha']), (BASE, HEAD))

    def test_missing_github_token_stops_before_main_and_d1(self):
        for event_name in ('workflow_dispatch', 'push'):
            with self.subTest(event_name=event_name):
                code, log, calls, waits, _ = self.run_workflow(event_name=event_name, github_token=None)
                self.assertEqual((code, calls, waits), (1, {}, []))
                self.assertIn('stage=configuration reason=missing_github_token', log)
                self.assertNotIn('D1 readback receipt ', log)

    def test_report_github_rate_limit_without_repeated_requests_before_reset(self):
        failure = self.http_failure(403, headers={'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': '460'})
        with patch.object(m.time, 'time', return_value=400):
            code, log, calls, waits, _ = self.run_workflow(failures={'main_head': [failure]})
        self.assertEqual((code, calls['main_head'], waits), (1, 1, []))
        self.assertIn('stage=main_head reason=rate_limited http=403 retry=retry_wait_exceeds_limit', log)

    def test_access_quota_and_response_errors_alert_without_retry(self):
        for stage, reply, reason in [
            ('main_head', self.http_failure(401), 'access_denied'),
            ('token_check', self.http_failure(403), 'access_denied'),
            ('fund_facts', self.http_failure(400, error_code=7500), 'daily_row_read_limit'),
            ('fund_facts', {'success': False, 'errors': [{'code': 7500}]}, 'daily_row_read_limit'),
            ('fund_facts', b'{PRIVATE_INVALID_JSON', 'invalid_json_response'),
            ('token_check', {'success': True, 'result': {'status': 'disabled'}}, 'inactive_token'),
            ('main_head', URLError(ssl.SSLCertVerificationError('PRIVATE_CERT')), 'tls_certificate_invalid'),
        ]:
            with self.subTest(stage=stage, reason=reason):
                code, log, calls, waits, _ = self.run_workflow(failures={stage: [reply]})
                self.assertEqual((code, calls[stage], waits), (1, 1, []))
                self.assertIn(f'::error title=D1 readback failed::stage={stage} reason={reason}', log)
                self.assertNotIn('D1 readback receipt ', log)

    def test_invalid_request_and_main_drift_fail_before_d1(self):
        unknown_sha = '9' * 40
        for kwargs, reason in [
            ({'raw': '{PRIVATE_INVALID_REQUEST'}, 'invalid_request_json'),
            ({'raw': request(fund_ids=['PRIVATE_INVALID_KEY'])}, 'invalid_request_scope'),
            ({'failures': {'main_head': [{'object': {'sha': unknown_sha}}]}}, 'main_changed_before_read'),
        ]:
            with self.subTest(reason=reason):
                code, log, calls, waits, _ = self.run_workflow(**kwargs)
                self.assertEqual((code, calls['token_check'], waits), (1, 0, []))
                self.assertIn(f'reason={reason}', log)

    def test_read_metrics_or_main_drift_after_queries_stop_without_receipt(self):
        main_reply = {'object': {'sha': BASE}}
        for stage, replies, reason in [
            ('fund_facts', [{'success': True, 'result': [{
                'success': True, 'results': [], 'meta': {'rows_read': 0, 'rows_written': 1, 'changed_db': True}
            }]}], 'unsafe_read_metrics'),
            ('main_head', [main_reply, main_reply, {'object': {'sha': '9' * 40}}],
             'main_changed_after_read'),
        ]:
            with self.subTest(reason=reason):
                code, log, _, waits, _ = self.run_workflow(failures={stage: replies})
                self.assertEqual((code, waits), (1, []))
                self.assertIn(f'reason={reason}', log)
                self.assertNotIn('D1 readback receipt ', log)


class GroupedReadbackTests(unittest.TestCase):
    @staticmethod
    def payload():
        packets = [
            json.loads(request(fund_ids=[FUND])),
            json.loads(request(fund_ids=[],event_ids=['cv:flash:90291'])),
        ]
        return dict(version=2,phase='pre',base_main_sha=BASE,candidate_sha256=packets[0]['candidate_sha256'],
                    batch=231,packets=packets)

    @staticmethod
    def wire(group):
        import base64
        import gzip
        data=group|dict(scope_sha256=m.digest(group))
        return 'v2:'+base64.b64encode(gzip.compress(json.dumps(data).encode(),mtime=0)).decode('ascii')

    def test_group_runs_the_same_ordered_scopes_on_a_read_only_database(self):
        group=m.parse_group(self.wire(self.payload()))
        with contextlib.closing(sqlite3.connect(':memory:')) as db:
            db.row_factory=sqlite3.Row
            db.executescript("""
                CREATE TABLE fund_master_facts(record_id,kind,fund_id,subject_id,as_of,source,payload);
                CREATE TABLE financing_events(event_id,company_id,company_name,date,date_key,round,amount,valuation,investors_json,sources_json);
            """)
            db.execute('INSERT INTO fund_master_facts VALUES (?,?,?,?,?,?,?)',
                       ('one','fund',FUND,'subject','2025-01-01','https://example.com/source','{}'))
            db.execute('PRAGMA query_only=ON')
            before=db.total_changes
            def select(query):
                rows=[dict(row) for row in db.execute(query['sql'],query['params'])]
                return dict(success=True,results=rows,meta=dict(rows_read=len(rows),rows_written=0,changed_db=False))
            legacy=[m.verify(scope,BASE,lambda:BASE,select)['checks'] for scope in group['packets']]
            emitted=[]
            receipt=m.verify_group(group,HEAD,lambda:BASE,select,'1','1',lambda prefix,row:emitted.append(row))
            self.assertEqual([part['checks'] for part in emitted],legacy)
            self.assertEqual(receipt['receipts_sha256'],m.digest(emitted))
            self.assertEqual(receipt['checks'],2)
            self.assertEqual(receipt['rows_written'],0)
            self.assertEqual(db.total_changes,before)

    def test_group_rejects_empty_duplicate_or_cross_commit_packets(self):
        group=self.payload()
        wrong_head_group=group|dict(packets=[group['packets'][0],json.loads(request(base_main_sha=HEAD))])
        for invalid in (group|{'packets':[]},group|{'packets':[group['packets'][0]]*2},
                        wrong_head_group,group|{'phase':'other'},group|{'sql':'SELECT anything'}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                m.parse_group(self.wire(invalid))
        with self.assertRaises(ValueError):
            m.parse_group('v2:??')

    def test_group_does_not_finish_after_unsafe_d1_metrics_or_main_drift(self):
        group=m.parse_group(self.wire(self.payload()))
        def unsafe(_):
            return dict(success=True,results=[],meta=dict(rows_read=0,rows_written=1,changed_db=True))
        with self.assertRaisesRegex(m.ReadbackFailure,'unsafe_read_metrics'):
            m.verify_group(group,HEAD,lambda:BASE,unsafe,'1','1',lambda prefix,row:None)
        def safe(_):
            return dict(success=True,results=[],meta=dict(rows_read=0,rows_written=0,changed_db=False))
        main_refs=iter([BASE,HEAD])
        with self.assertRaisesRegex(m.ReadbackFailure,'main_changed_after_read'):
            m.verify_group(group,HEAD,lambda:next(main_refs),safe,'1','1',lambda prefix,row:None)


if __name__=='__main__':unittest.main()

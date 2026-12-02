#!/usr/bin/env python3
"""Build-independent, isolated Docker test. Never connects to the development DB."""
import concurrent.futures
import datetime
import json
from pathlib import Path
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
import os

ROOT = Path(__file__).resolve().parent.parent

def main():
    os.umask(0o077)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
    project = 'paymentlab-smoke-' + stamp
    directory = ROOT / '.tools' / project
    directory.mkdir(parents=True, exist_ok=False)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    credentials = {name: secrets.token_hex(24) for name in
                   ['POSTGRES_PASSWORD', 'APP_DB_PASSWORD', 'MIGRATOR_DB_PASSWORD', 'LAB_ADMIN_TOKEN']}
    credentials['LAB_WEB_PORT'] = str(port)
    env_file = directory / 'local.env'
    env_file.write_text(''.join(key + '=' + value + '\n' for key, value in credentials.items()))
    compose = ['docker', 'compose', '--env-file', str(env_file), '-p', project, '-f', str(ROOT / 'config/compose.local.yml')]
    report = {'project': project, 'platform': 'linux/amd64', 'cloud_or_vm_test': False}

    def command(*args):
        result = subprocess.run([*compose, *args], capture_output=True, text=True)
        if result.returncode:
            text = result.stderr[-1500:]
            for value in credentials.values():
                text = text.replace(value, '[REDACTED]')
            raise RuntimeError(text)
        return result.stdout

    def http(path, body=None, key=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Idempotency-Key'] = key
        req = urllib.request.Request('http://127.0.0.1:' + str(port) + '/api' + path, data=data, headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, dict(response.headers), json.load(response)

    def header(headers, name):
        return next((value for key, value in headers.items() if key.lower() == name.lower()), None)

    try:
        command('up', '-d', '--no-build')
        image_ids = command('images', '-q', 'app-01', 'app-02').split()
        assert image_ids and len(set(image_ids)) == 1, 'Both apps must use the same image'
        report['same_app_image'] = True
        for _ in range(60):
            try:
                if http('/health/ready')[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(1)
        else:
            raise RuntimeError('Isolated stack did not become ready within 60 seconds')
        initial = http('/dashboard')[2]
        assert initial['wallets'] == [], 'Refuse to reset a nonempty dataset'
        assert http('/test-data/reset', {'confirm': 'RESET_TEST_DATA'})[0] == 200
        data = http('/dashboard')[2]
        wallets = {item['role']: item['id'] for item in data['wallets']}
        body = dict(buyerWalletId=wallets['BUYER'], merchantWalletId=wallets['MERCHANT'], amount=100, faultMode='NONE')

        def pay(key, payload=body):
            status, headers, response = http('/payments', payload, key)
            assert status in {200, 201, 202, 409}, 'Unexpected payment response'
            return header(headers, 'X-App-Instance'), response

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            normal = list(pool.map(pay, [str(uuid.uuid4()) for _ in range(20)]))
        assert all(result['payment']['status'] == 'SUCCEEDED' for _, result in normal)
        report['normal_20_server_distribution'] = {server: sum(s == server for s, _ in normal) for server in {'app-01', 'app-02'}}
        assert all(report['normal_20_server_distribution'].values()), 'Both apps must serve actual requests'

        shared_key = str(uuid.uuid4())
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            duplicates = list(pool.map(pay, [shared_key] * 20))
        ids = {result['payment']['id'] for _, result in duplicates}
        assert len(ids) == 1
        assert http('/dashboard')[2]['paymentCounts']['SUCCEEDED'] == 21
        report['duplicate_20_unique_payments'] = len(ids)

        failed = dict(body, faultMode='AFTER_BUYER_DEBIT')
        rollback = pay(str(uuid.uuid4()), failed)[1]
        assert rollback['payment']['status'] == 'ROLLED_BACK'
        report['rollback'] = 'confirmed'

        # Find a payment actually executed on app-01, then re-query/replay via the surviving app.
        origin_key = None
        for _ in range(10):
            key = str(uuid.uuid4())
            server, response = pay(key)
            if server == 'app-01':
                origin_key, origin_id = key, response['payment']['id']
                break
        assert origin_key
        before = http('/dashboard')[2]
        command('stop', '-t', '5', 'app-01')
        for _ in range(5):
            try:
                if http('/health/ready')[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(1)
        server, replay = pay(origin_key)
        assert server == 'app-02' and replay['replayed'] is True
        assert replay['payment']['id'] == origin_id
        after = http('/dashboard')[2]
        assert before['wallets'] == after['wallets']
        assert before['paymentCounts'] == after['paymentCounts']
        assert after['validation']['valid'] is True and after['validation']['currentTotal'] == 100000
        sql = "SELECT (SELECT count(*) FROM transfers)=(SELECT count(*) FROM payments WHERE status='SUCCEEDED'), has_table_privilege('payment_lab_app','flyway_schema_history','UPDATE'), has_schema_privilege('payment_lab_app','public','CREATE')"
        database_check = command('exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'payment_lab_test', '-At', '-c', sql).strip()
        assert database_check == 't|f|f', 'Ledger counts and runtime permissions must match'
        report['direct_sql_ledger_and_privileges'] = database_check
        report['app_container_stop_replay'] = 'app-01 execution replayed on app-02 without extra debit'
        report['database_validation'] = 'passed'
        report['status'] = 'passed'
    except Exception as error:
        report['status'] = 'failed'
        report['error'] = str(error)
        logs = subprocess.run([*compose, 'logs', '--no-color', '--tail', '60'], capture_output=True, text=True).stdout
        for value in credentials.values():
            logs = logs.replace(value, '[REDACTED]')
        (directory / 'failure.log').write_text(logs)
        print(logs[-5000:])
        raise
    finally:
        (directory / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        # Only this new test project's containers/network are removed. DB volume is preserved.
        subprocess.run([*compose, 'down', '--timeout', '5'], capture_output=True, text=True)
        print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()

"""Run from the repository root with a local test cluster, after dotnet build api."""
import os, time, secrets, subprocess, uuid, concurrent.futures, socket
from pathlib import Path
import psycopg2, requests, bcrypt
import sys, csv
sys.path.insert(0,str(Path("agent").resolve()))
from drivolution_workstation_agent import event as device_event
metrics=[]

schema = 'wip_' + uuid.uuid4().hex
db = psycopg2.connect(os.environ['WIP_TEST_DSN'])
db.autocommit = True
cur = db.cursor()
params = db.get_dsn_parameters()
assert params['host'] in ('127.0.0.1', 'localhost')
password = secrets.token_hex(16)
mode = os.environ.get('WIP_MODE','RFID_START_END')
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0))
    url = 'http://127.0.0.1:'+str(sock.getsockname()[1])
api = url+'/api/'
headers = {}

def post(path, body, expected=None):
    before=time.perf_counter()
    r = requests.post(api+path,json=body,headers=headers,timeout=15)
    if path=="FiwareNotification":
        record=body['data'][0]
        metrics.append((mode,record.get('eventType',{}).get('value','Arrival'),r.status_code,(time.perf_counter()-before)*1000))
    assert r.status_code in (expected or [200,201]), (r.status_code,r.text[:300],body)
    return r.json() if r.text else None

def notify(e,code=200):
    post('FiwareNotification',dict(data=[e]),[code])

def arrive(i,w,code=200):
    notify(dict(type='Skid',supportId={'value':i},currentWorkstation={'value':w}),code)

def check(i,w,severity='none'):
    return post('QualityCheck',dict(productId=i,manufacturingPhaseId=w,severity=severity))

def event(i,w,kind,op=None):
    payload=device_event(w,i,op or f'{i}-{w}','Processing'+kind)
    return dict(type='Workstation',**{k:{'type':'Property','value':v} for k,v in payload.items()})

def scalar(sql):
    cur.execute(sql)
    return cur.fetchone()[0]

def parallel(fn, ids):
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        list(pool.map(fn,ids))

def run():
    for _ in range(100):
        try:
            requests.get(url,timeout=1)
            break
        except requests.ConnectionError:
            time.sleep(.1)
    token=post('Auth/login',dict(email='test@example.org',password=password))['token']
    headers['Authorization']='Bearer '+token
    duplicate = requests.post(api+'Product',headers=headers,json=dict(manufacturingOrderId=1,modelId=1,serialNumber='extra'),timeout=10)
    assert duplicate.status_code == 409, duplicate.text
    ids=range(1,7)
    def station(i,k):
        return ([1,2,3] if i%2 else [1,3,2])[k]
    for k in range(3):
        def step(i):
            w=station(i,k)
            arrive(i,w)
            if mode != 'RFID_ONLY':
                arrive(i,w)
                start=event(i,w,'Started')
                notify(start)
                notify(start)
            if mode=='RFID_START_END':
                if i%2: check(i,w)
                end=event(i,w,'Completed')
                notify(end)
                notify(end)
                if not i%2: check(i,w)
            else:
                check(i,w)
        if k==2 and mode=='RFID_START_END':
            parallel(step,[1,3,5])
            assert scalar("select count(*) from manufacturing_order where status='completed'")==3
            arrive(1,3)
            summary=requests.get(api+"production-lines/wip",headers=headers,timeout=10).json()
            assert summary["completed"]==3 and summary["inProgress"]==3,summary
            parallel(step,[2,4,6])
        else:
            parallel(step,ids)
        assert scalar('select count(*) from product_phase')==6*(k+1)
        if k<2:
            assert scalar("select count(*) from manufacturing_order where status='completed'")==0
            for path in ['production-lines/status','production-lines/wip','products/1/timeline']:
                r=requests.get(api+path,headers=headers,timeout=20)
                assert r.ok,(path,r.status_code,r.text[:200])
                if mode!='RFID_ONLY': assert 'executionStatus' in r.text,(path,r.text[:160])
    assert scalar("select count(*) from alert where type='wrong_sequence'")==0
    if mode != 'RFID_START_END':
        for i in ids:
            row=requests.get(api+f'ProductPhase/product/{i}/current',headers=headers,timeout=10).json()
            qc=scalar(f"select max(id) from quality_check where product_id={i}")
            r=requests.put(api+f"ProductPhase/{row['id']}/close",headers=headers,
                           json=dict(qualityId=qc,result='passed'),timeout=10)
            assert r.status_code==204,r.text
        assert scalar("select count(*) from manufacturing_order where status='completed'")==6
    if mode=='RFID_START_END':
        assert scalar("select count(*) from manufacturing_order where status='completed'")==6
        assert scalar("select count(*) from product_phase where processing_start_time>=arrival_time and processing_end_time>=processing_start_time and quality_id is not null")==18
        notify(event(7,1,'Started'),409)
        arrive(7,1)
        notify(event(7,1,'Completed'),409)
        notify(event(7,2,'Started'),409)
        start=event(7,1,'Started')
        notify(start)
        notify(dict(start,operationId='changed'),409)
        early=event(7,1,'Completed')
        early['eventTimestamp']='2000-01-01T00:00:00Z'
        notify(early,409)
        arrive(7,2,409)
        notify(event(7,1,'Completed','wrong'),409)
        notify(event(7,1,'Completed'))
        check(7,1,'major')
        arrive(7,2,409)
        check(7,1)
        arrive(7,3)
        assert scalar("select count(*) from alert where type='execution_conflict' and product_id=7")==1
        assert scalar("select count(*) from alert where type='wrong_sequence' and product_id=7")==1
        assert scalar("select count(*) from product_phase where product_id=8")==0
        assert scalar("select status from manufacturing_order where id=7")!='completed'
        # Fill the skipped phase. Order 8 has never started.
        for w in [3,2]:
            if w==2: arrive(7,w)
            notify(event(7,w,'Started'))
            check(7,w)
            notify(event(7,w,'Completed'))
        assert scalar("select count(*) from alert where type='wrong_sequence' and product_id=7 and status='resolved'")==1
        assert scalar("select status from manufacturing_order where id=7")=='completed'
        assert scalar("select status from manufacturing_order where id=8")=='pending'
        # Invalid first event must not discard the next entry in an Orion batch.
        post('FiwareNotification',dict(data=[event(8,1,'Started'),
            dict(type='Skid',supportId=8,currentWorkstation=1)]),[409])
        for w,op in [(1,'a'),(3,'b'),(1,'repeat')]:
            arrive(8,w)
            notify(event(8,w,'Started',op))
            notify(event(8,w,'Completed',op))
            if op=='repeat':
                arrive(8,2,409)  # previous pass for station 1 must not carry over
            check(8,w)
        arrive(8,4)
        assert scalar("select count(*) from alert where type='wrong_sequence' and product_id=8")==1
        assert scalar("select count(*) from product_phase where product_id=8 and workstation_id=1")==2
    if os.getenv("WIP_METRICS"):
        with open(Path(os.environ["WIP_METRICS"])/(mode+".csv"),"w",newline="") as out:
            writer=csv.writer(out)
            writer.writerow(["mode","event","http_status","response_ms"])
            writer.writerows(metrics)
    print('PASS',mode,'6 concurrent single-product orders, 2 models, 18 visits')

proc=None
try:
    cur.execute('CREATE SCHEMA '+schema+'; SET search_path TO '+schema)
    cur.execute(Path('init-drivolution-schema.sql').read_text().split('\n',1)[1])
    cur.execute(Path('scripts/execution.sql').read_text())
    cur.execute("INSERT INTO app_user(name,email,password_hash,role,must_change_password) VALUES ('Test','test@example.org',%s,'admin',false)",(bcrypt.hashpw(password.encode(),bcrypt.gensalt(4)).decode(),))
    cur.execute("""
    INSERT INTO production_line(name,status) VALUES ('L','active');
    INSERT INTO model(name) VALUES ('A'),('B');
    INSERT INTO manufacturing_phase(name,estimated_duration,max_acceptable_severity,rework_severity)
        SELECT 'P'||i,120,'none','minor' FROM generate_series(1,4)i;
    INSERT INTO workstation(production_line_id,type,kind,manufacturing_phase_id)
        SELECT 1,'W'||i,'machine',i FROM generate_series(1,4)i;
    INSERT INTO phase_sequence("order",manufacturing_phase_id,model_id)
        VALUES (1,1,1),(2,2,1),(3,3,1),(1,1,2),(2,3,2),(3,2,2);
    INSERT INTO client_order(order_number,order_date,quantity,app_user_id) VALUES('CO',now(),8,1);
    INSERT INTO manufacturing_order(client_order_id,manufacturing_order_number,start_date,status)
        SELECT 1,'MO'||i,now(),'pending' FROM generate_series(1,8)i;
    INSERT INTO product(manufacturing_order_id,model_id,serial_number)
        SELECT i,2-i%2,'VIN'||i FROM generate_series(1,8)i;
    INSERT INTO support(production_line_id,rfid_tag,type) SELECT 1,'T'||i,'skid' FROM generate_series(1,8)i;
    INSERT INTO supported_product(support_id,product_id,datetime_ini) SELECT i,i,now() FROM generate_series(1,8)i;
    """)
    assert scalar("select count(distinct manufacturing_order_id) from product")==8
    try:
        cur.execute("INSERT INTO product(manufacturing_order_id,model_id,serial_number) VALUES(1,1,'extra')")
    except psycopg2.errors.UniqueViolation as exc:
        assert exc.diag.constraint_name == 'ux_product_manufacturing_order'
    else:
        raise AssertionError('Second product accepted for the same order')
    conn=';'.join([f'{k}={params[v]}' for k,v in [('Host','host'),('Port','port'),('Database','dbname'),('Username','user')]])
    conn+=';Search Path='+schema+';Password='+db.info.password
    env=dict(os.environ,ASPNETCORE_ENVIRONMENT='IntegrationTest',ML_SERVICE_URL='http://127.0.0.1:1',ASPNETCORE_URLS=url,ConnectionStrings__DefaultConnection=conn,
             JWT_ISSUER='local',JWT_AUDIENCE='local',JWT_SECRET=secrets.token_hex(32),WIP_MODE=mode)
    proc=subprocess.Popen(['dotnet','api/bin/Debug/net8.0/Drivolution.dll'],env=env)
    run()
finally:
    if proc:
        proc.terminate()
        proc.wait(timeout=10)
    cur.execute('DROP SCHEMA '+schema+' CASCADE')
    db.close()

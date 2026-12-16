"""Run from the repository root with a local test cluster, after dotnet build api."""
import os, time, secrets, subprocess, uuid, concurrent.futures, socket
from pathlib import Path
import psycopg2, requests, bcrypt
import sys, csv,psutil,random,threading,statistics
out=Path(os.environ["OUTPUT"]); study=sys.argv[1]; label={"RFID_ONLY":"R","RFID_START":"S","RFID_START_END":"F"}[os.environ["WIP_MODE"]]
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

    globals()[study]()
def actual():
    routes=[[1,2,3,4,5],[1,3,2,4,5],[1,4,2,3,5]]
    def route(i):return routes[(i-1)%3]
    def normal(i):
        for w in route(i):
            arrive(i,w)
            if label!='R':notify(event(i,w,'Started'))
            if label=='F':notify(event(i,w,'Completed'))
            qc=check(i,w)
        if label!='F':
            r=requests.get(api+f'ProductPhase/product/{i}/current',headers=headers,timeout=10)
            r.raise_for_status()
            r=requests.put(api+f"ProductPhase/{r.json()['id']}/close",headers=headers,json=dict(qualityId=qc['id'],result='passed'),timeout=10)
            r.raise_for_status()
    # Independent single-product orders
    parallel(normal,range(1,101))
    cur.execute("select product_id,workstation_id,processing_start_time is not null,processing_end_time is not null,datetime_end is not null from product_phase order by product_id,id")
    visits=cur.fetchall()
    assert [r[:2] for r in visits]==[(i,w) for i in range(1,101) for w in route(i)]
    assert scalar("select count(*) from manufacturing_order where status='completed'")==100
    assert scalar("select count(*) from alert where type='wrong_sequence'")==0
    with open(out/f'visits-{label}.csv','w') as stream:
        writer=csv.writer(stream)
        writer.writerow(['product','station','has_start','has_end','closed'])
        writer.writerows(visits)
    print('normal PASS',label,flush=True)
    if label!='F':return
    faults=['control','dupA','lossA','lossS','lossC','lateA','swapSC']
    def probe(i):
        fault=faults[(i-101)//20]
        if fault=='lateA':s=event(i,1,'Started');time.sleep(.1)
        if fault!='lossA':arrive(i,1)
        if fault=='dupA':arrive(i,1)
        if fault=='swapSC':notify(event(i,1,'Completed'),409)
        if fault!='lossS':
            notify(s if fault=='lateA' else event(i,1,'Started'),409 if fault in ('lateA','lossA') else 200)
        if fault not in ('swapSC','lossC'):
            notify(event(i,1,'Completed'),409 if fault in ('lossS','lossA','lateA') else 200)
        if fault!='lossA':check(i,1)
        arrive(i,route(i)[1],200 if fault in ('control','dupA','lossA') else 409)
    parallel(probe,range(101,241))
    with open(out/'challenge.csv','w') as stream:
        writer=csv.writer(stream)
        writer.writerow(['product','fault','visits','completed_first','alerts','reached_second'])
        for i in range(101,241):
            cur.execute("select count(*),count(processing_end_time), (select count(*) from alert where product_id=%s),bool_or(workstation_id<>1) from product_phase where product_id=%s",(i,i))
            writer.writerow([i,faults[(i-101)//20],*cur.fetchone()])
    print('challenge PASS',flush=True)
def load():
    clock=time.perf_counter
    process=psutil.Process(proc.pid)
    def cpu():
        t=process.cpu_times()
        return t.user+t.system
    def task(i,due):
        sent=clock()
        try:
            status=requests.post(api+'FiwareNotification',json={'data':[dict(type='Skid',supportId=i,currentWorkstation=1)]},timeout=60).status_code
        except requests.RequestException:
            status=0
        end=clock()
        return i,status,1000*(sent-due),1000*(end-sent),1000*(end-due)
    for i in range(1,21): arrive(i,1)
    first=21
    with open(out/f'load-{label}.csv','w') as stream,open(out/f'requests-{label}.csv','w') as raw:
        w=csv.writer(stream);v=csv.writer(raw)
        w.writerow('mode trial products rate seconds persisted http200 cpu_pct rss_peak_mb p50_ms p95_ms p99_ms scheduled_p95_ms effective_per_s pending'.split())
        v.writerow('mode trial rate id status dispatch_lag_ms response_ms scheduled_ms'.split())
        for trial in range(1,4):
            profiles=list(zip([10,50,100,250,500,1000],[1,10,25,50,100,250]))
            random.Random(trial).shuffle(profiles)
            for n,rate in profiles:
                with concurrent.futures.ThreadPoolExecutor(48) as pool:
                    jobs=[]; rss=[]; c=cpu(); start=clock()
                    for j in range(n):
                        due=start+j/rate
                        time.sleep(max(0,due-clock()))
                        jobs.append(pool.submit(task,first+j,due))
                        rss.append(process.memory_info().rss)
                    time.sleep(max(0,start+n/rate-clock()))
                    pending=sum(not f.done() for f in jobs)
                    rows=[f.result() for f in jobs]
                    seconds=clock()-start
                    util=(cpu()-c)/seconds*100
                count=scalar(f'select count(distinct product_id) from product_phase where product_id between {first} and {first+n-1}')
                first+=n
                def pct(k,p):return statistics.quantiles([r[k] for r in rows],n=100,method='inclusive')[p-1]
                for r in rows:v.writerow([label,trial,rate,*r])
                w.writerow([label,trial,n,rate,seconds,count,sum(r[1]==200 for r in rows),util,max(rss)/1e6,pct(3,50),pct(3,95),pct(3,99),pct(4,95),count/seconds,pending])
                stream.flush();raw.flush()
                print(label,trial,n,count,round(seconds,2),flush=True)
def sustain():
    clock=time.perf_counter
    process=psutil.Process(proc.pid)
    def cpu():
        t=process.cpu_times()
        return t.user+t.system
    def task(i,due):
        sent=clock()
        try:
            status=requests.post(api+'FiwareNotification',json={'data':[dict(type='Skid',supportId=i,currentWorkstation=1)]},timeout=60).status_code
        except requests.RequestException:
            status=0
        end=clock()
        return i,status,1000*(sent-due),1000*(end-sent),1000*(end-due)
    for i in range(1,21): arrive(i,1)
    first=21
    with open(out/f'sustained-{label}.csv','w') as stream,open(out/f'sustained-requests-{label}.csv','w') as raw:
        w=csv.writer(stream);v=csv.writer(raw)
        w.writerow('mode trial products rate seconds persisted http200 cpu_pct rss_peak_mb p50_ms p95_ms p99_ms scheduled_p95_ms effective_per_s pending'.split())
        v.writerow('mode trial rate id status dispatch_lag_ms response_ms scheduled_ms'.split())
        for trial in range(2):
            profiles=[(600 if trial==0 else 3000,10)]
            random.Random(trial).shuffle(profiles)
            for n,rate in profiles:
                with concurrent.futures.ThreadPoolExecutor(48) as pool:
                    jobs=[]; rss=[]; c=cpu(); start=clock()
                    for j in range(n):
                        due=start+j/rate
                        time.sleep(max(0,due-clock()))
                        jobs.append(pool.submit(task,first+j,due))
                        rss.append(process.memory_info().rss)
                    time.sleep(max(0,start+n/rate-clock()))
                    pending=sum(not f.done() for f in jobs)
                    rows=[f.result() for f in jobs]
                    seconds=clock()-start
                    util=(cpu()-c)/seconds*100
                count=scalar(f'select count(distinct product_id) from product_phase where product_id between {first} and {first+n-1}')
                first+=n
                def pct(k,p):return statistics.quantiles([r[k] for r in rows],n=100,method='inclusive')[p-1]
                for r in rows:v.writerow([label,trial,rate,*r])
                w.writerow([label,trial,n,rate,seconds,count,sum(r[1]==200 for r in rows),util,max(rss)/1e6,pct(3,50),pct(3,95),pct(3,99),pct(4,95),count/seconds,pending])
                stream.flush();raw.flush()
                print(label,trial,n,count,round(seconds,2),flush=True)
proc=None
try:
    cur.execute('CREATE SCHEMA '+schema+'; SET search_path TO '+schema)
    cur.execute(Path('init-drivolution-schema.sql').read_text().split('\n',1)[1])
    cur.execute(Path('scripts/execution.sql').read_text())
    cur.execute("INSERT INTO app_user(name,email,password_hash,role,must_change_password) VALUES ('Test','test@example.org',%s,'admin',false)",(bcrypt.hashpw(password.encode(),bcrypt.gensalt(4)).decode(),))
    n=6000 if study in ('load','sustain') else (240 if study=='actual' else 100)
    cur.execute(f"""
    INSERT INTO production_line(name,status) VALUES ('L','active');
    INSERT INTO model(name) VALUES ('A'),('B'),('C');
    INSERT INTO manufacturing_phase(name,estimated_duration,max_acceptable_severity,rework_severity)
        SELECT 'P'||i,120,'none','minor' FROM generate_series(1,5)i;
    INSERT INTO workstation(production_line_id,type,kind,manufacturing_phase_id)
        SELECT 1,'W'||i,'machine',i FROM generate_series(1,5)i;
    INSERT INTO phase_sequence("order",manufacturing_phase_id,model_id)
        VALUES (1,1,1),(2,2,1),(3,3,1),(1,1,2),(2,3,2),(3,2,2),(4,4,1),(5,5,1),(4,4,2),(5,5,2),(1,1,3),(2,4,3),(3,2,3),(4,3,3),(5,5,3);
    INSERT INTO client_order(order_number,order_date,quantity,app_user_id) VALUES('CO',now(),{n},1);
    INSERT INTO manufacturing_order(client_order_id,manufacturing_order_number,start_date,status)
        SELECT 1,'MO'||i,now(),'pending' FROM generate_series(1,{n})i;
    INSERT INTO product(manufacturing_order_id,model_id,serial_number)
        SELECT i,1+(i-1)%3,'VIN'||i FROM generate_series(1,{n})i;
    INSERT INTO support(production_line_id,rfid_tag,type) SELECT 1,'T'||i,'skid' FROM generate_series(1,{n})i;
    INSERT INTO supported_product(support_id,product_id,datetime_ini) SELECT i,i,now() FROM generate_series(1,{n})i;
    """)
    conn=';'.join([f'{k}={params[v]}' for k,v in [('Host','host'),('Port','port'),('Database','dbname'),('Username','user')]])
    conn+=';Search Path='+schema+';Password='+db.info.password
    env=dict(os.environ,ASPNETCORE_ENVIRONMENT='IntegrationTest',ML_SERVICE_URL='http://127.0.0.1:1',ASPNETCORE_URLS=url,ConnectionStrings__DefaultConnection=conn,
             JWT_ISSUER='local',JWT_AUDIENCE='local',JWT_SECRET=secrets.token_hex(32),WIP_MODE=mode)
    proc=subprocess.Popen(['dotnet','api/bin/Debug/net8.0/Drivolution.dll'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
    run()
finally:
    if proc:
        proc.terminate()
        proc.wait(timeout=10)
    cur.execute('DROP SCHEMA '+schema+' CASCADE')
    db.close()

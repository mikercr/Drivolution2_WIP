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
def fiware():
    import http.server,queue,json
    clock=time.perf_counter
    events=queue.Queue()
    ingress=queue.Queue()
    class Ingress(http.server.BaseHTTPRequestHandler):
        def forward(self):
            data=self.rfile.read(int(self.headers.get('content-length',0)))
            if 'upsert' in self.path or '/attrs' in self.path or '/entities' in self.path and self.command in ['PATCH','POST']:
                ingress.put(clock())
            headers={k:v for k,v in self.headers.items() if k.lower() not in ('content-length','host','connection','accept-encoding')}
            result=requests.request(self.command,'http://127.0.0.1:1026'+self.path,data=data,headers=headers,timeout=10)
            self.send_response(result.status_code)
            self.send_header('Content-Length',str(len(result.content)))
            self.send_header('Content-Type',result.headers.get('Content-Type','application/json'))
            self.end_headers()
            self.wfile.write(result.content)
        do_GET=do_POST=do_PATCH=do_PUT=do_DELETE=forward
    tap=http.server.ThreadingHTTPServer(('127.0.0.1',1027),Ingress)
    threading.Thread(target=tap.serve_forever,daemon=True).start()
    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            begin=clock()
            data=self.rfile.read(int(self.headers['content-length']))
            print('notify',data[:700],flush=True)
            result=requests.post(api+'FiwareNotification',json=json.loads(data),timeout=15)
            events.put((begin,clock(),result.status_code,result.text))
            self.send_response(result.status_code)
            self.send_header("Content-Length","0")
            self.end_headers()
    proxy=http.server.ThreadingHTTPServer(('127.0.0.1',0),Proxy)
    threading.Thread(target=proxy.serve_forever,daemon=True).start()
    urlcb='http://127.0.0.1:'+str(proxy.server_port)+'/notify'
    import drivolution_workstation_agent as dev
    def send(url,json,headers=dev.HEADERS,params=None):
        r=requests.post(url,json=json,headers=headers,params=params,timeout=12)
        print(url,r.status_code,r.text[:350],flush=True)
        r.raise_for_status()
    for typ,fields,key in [('Skid',['supportId','currentWorkstation'],'drivolution-key'),('Workstation',dev.FIELDS,dev.KEY)]:
        send('http://127.0.0.1:4041/iot/services',dict(services=[dict(apikey=key,cbroker="http://127.0.0.1:1027",entity_type=typ,resource='/iot/json')]))
        device_list=[]
        for i in range(1,7):
            name=('skid-' if typ=='Skid' else 'ws-')+str(i)
            attrs=[dict(object_id=f,name=f,type='Integer' if f in ['currentWorkstation','supportId','skidId','workstationId'] else 'Text') for f in fields]
            device_list.append(dict(device_id=name,entity_name=f'urn:ngsi-ld:{typ}:{name}',entity_type=typ,protocol='PDI-IoTA-JSON',transport='HTTP',attributes=attrs))
        send('http://127.0.0.1:4041/iot/devices',dict(devices=device_list))
        sub={'@context':'https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld','type':'Subscription','entities':[{'type':typ}],'watchedAttributes':[fields[-1] if typ=='Skid' else 'eventId'],'notification':{'attributes':fields,'endpoint':{'uri':urlcb,'accept':'application/json'}}}
        send('http://127.0.0.1:1026/ngsi-ld/v1/subscriptions',sub,{**dev.HEADERS,'Content-Type':'application/ld+json'})
    time.sleep(.5)
    while not events.empty():events.get()
    while not ingress.empty():ingress.get()
    from playwright.sync_api import sync_playwright
    web=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5173'],cwd='dashboard',env=dict(os.environ,VITE_API_URL=api),stdout=subprocess.DEVNULL)
    try:
        with sync_playwright() as pw,open(out/('e4-'+os.environ['TRIAL']+'.csv'),'w') as stream:
            browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),headless=True,args=["--disable-crash-reporter","--disable-software-rasterizer",'--disable-dev-shm-usage','--disable-gpu'])
            page=browser.new_page()
            page.on('response', lambda r:print('bad response',r.status,r.url[:110]) if r.status>=400 else None)
            page.on('pageerror',lambda e:print('browser',e))
            page.on('console',lambda msg:print('console',msg.text[:150]) if msg.type=='error' else None)
            page.add_init_script("localStorage.setItem('drivolution_token',"+json.dumps(headers['Authorization'][7:])+");localStorage.setItem('drivolution_user',JSON.stringify({name:'Test',id:1,role:'admin',status:'active'}))")
            page.goto('http://localhost:5173/dashboard/wip-dashboard')
            page.wait_for_timeout(2000)
            print(page.locator('body').inner_text()[:250])
            writer=csv.writer(stream)
            writer.writerow('product station kind upstream_ms broker_ms callback_ms application_ms confirmed_ms visible_ms'.split())
            for i in range(1,7):
                for station in ([1,2,3,4,5],[1,3,2,4,5],[1,4,2,3,5])[(i-1)%3]:
                    for kind,status in [('Arrival','Waiting for start'),('Started','Processing'),('Completed','Processing complete')]:
                        time.sleep(.15)
                        before=clock()
                        if kind=='Arrival':
                            send('http://127.0.0.1:7896/iot/json',dict(supportId=i,currentWorkstation=station),params=dict(i=f'skid-{i}',k='drivolution-key'))
                        else:dev.send(dev.event(station,i,f'op{i}-{station}','Processing'+kind))
                        enter,exit,code,info=events.get(timeout=5)
                        assert code==200,info
                        page.reload(wait_until='domcontentloaded')
                        page.wait_for_function("""([vin,expected])=>Array.from(document.querySelectorAll('small')).some(el=>el.offsetWidth && el.innerText.split('\\n')[0].trim()===expected && el.closest('tr,div.grid')?.innerText.includes(vin))""",arg=[f'VIN{i}',status],timeout=6000)
                        arrived=ingress.get(timeout=1)
                        assert before < arrived < enter
                        writer.writerow([i,station,kind,(arrived-before)*1000,(enter-arrived)*1000,(enter-before)*1000,(exit-enter)*1000,(exit-before)*1000,(clock()-before)*1000])
                        stream.flush()
                    check(i,station)
            assert scalar("select count(*) from manufacturing_order where status='completed'")==6
            browser.close()
            print('PASS FIWARE')
    except Exception:
        print('FIWARE run failed',flush=True)
        raise
    finally:
        web.terminate()
        web.wait()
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

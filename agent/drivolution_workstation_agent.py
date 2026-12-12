"""Provision JSON devices and emit workstation events using FIWARE."""
import argparse
import datetime
import os
import uuid
import requests

FIELDS = ('workstationId', 'skidId', 'operationId', 'eventId', 'eventTimestamp', 'eventType')
KEY = os.getenv('WORKSTATION_KEY', 'drivolution-workstation')
HEADERS = {'FIWARE-Service':'drivolution','FIWARE-ServicePath':'/'}


def event(station, skid, op, kind):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z')
    return dict(workstationId=station, skidId=skid, operationId=op, eventType=kind,
                eventId=uuid.uuid4().hex, eventTimestamp=stamp)


def provision(stations):
    from fiware_setup import IOT_AGENT_URL, API_NOTIFY_URL, ORION_URL, CONTEXT_URL, HEADERS_LD
    def create(path, body):
        response = requests.post(IOT_AGENT_URL+path, headers=HEADERS, json=body, timeout=10)
        if response.status_code != 409:
            response.raise_for_status()
    create('/iot/services', {'services':[dict(apikey=KEY, cbroker='http://orion:1026',
                                             entity_type='Workstation',resource='/iot/json')]})
    for station in stations:
        device = dict(device_id=f'ws-{station}',entity_name=f'urn:ngsi-ld:Workstation:{station}',
                      entity_type='Workstation',protocol='PDI-IoTA-JSON',transport='HTTP',
                      attributes=[dict(object_id=f,name=f,type='Integer' if f in FIELDS[:2] else 'Text')
                                  for f in FIELDS])
        create('/iot/devices', {'devices':[device]})
    subscription = {'@context':CONTEXT_URL,'type':'Subscription',
                    'id':'urn:ngsi-ld:Subscription:drivolution-execution',
                    'entities':[{'type':'Workstation'}],'watchedAttributes':['eventId'],
                    'notification':{'attributes':list(FIELDS),
                                    'endpoint':{'uri':API_NOTIFY_URL,'accept':'application/json'}}}
    r = requests.post(ORION_URL+'/ngsi-ld/v1/subscriptions',headers=HEADERS_LD,
                      json=subscription,timeout=10)
    if r.status_code != 409:
        r.raise_for_status()


def send(payload):
    r = requests.post(os.getenv('IOT_JSON_URL','http://localhost:7896/iot/json'),
                      params={'i':'ws-'+str(payload['workstationId']),'k':KEY},
                      headers=HEADERS,json=payload,timeout=10)
    r.raise_for_status()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['setup','start','end'])
    parser.add_argument('stations',type=int,nargs='+')
    parser.add_argument('--skid',type=int)
    parser.add_argument('--operation')
    args = parser.parse_args()
    if args.action == 'setup':
        provision(args.stations)
    else:
        if len(args.stations)!=1 or not args.skid or not args.operation:
            parser.error('Use one station, --skid and --operation')
        payload = event(args.stations[0],args.skid,args.operation,
                        'ProcessingStarted' if args.action=='start' else 'ProcessingCompleted')
        send(payload)
        print(payload)

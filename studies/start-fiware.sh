#!/usr/bin/env bash
set -eu
: "${IOT_DIR:?}" "${CONTEXT_DIR:?}" "${CHROMIUM:?}" "${TRIAL:?}" "${OUTPUT:?}" "${WIP_TEST_DSN:?}"
m=$(mktemp -d)
echo "Temporary test database and logs in $m"
mongod --nounixsocket --dbpath "$m" --bind_ip 127.0.0.1 --wiredTigerCacheSizeGB 0.3 >"$m/mongo.log" 2>&1 &
mg=$!
trap 'kill ${ag:-} ${og:-} "$mg" 2>/dev/null || true; wait || true' EXIT
sleep 2
export no_proxy=localhost,127.0.0.1 NO_PROXY=localhost,127.0.0.1
orionld -fg -multiservice -mongocOnly -disableFileLog -dbhost 127.0.0.1 -localIp 127.0.0.1 -coreContextDir "$CONTEXT_DIR" -logDir "$m" >"$m/orion.log" 2>&1 &
og=$!
export IOTA_JSON_LD_CONTEXT=https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld IOTA_MONGO_URI=mongodb://127.0.0.1:27017/iotagentjson IOTA_CB_HOST=127.0.0.1 IOTA_CB_PORT=1027 IOTA_MQTT_DISABLED=true IOTA_AMQP_DISABLED=true IOTA_JSON_MQTT_DISABLED=true IOTA_JSON_AMQP_DISABLED=true IOTA_NORTH_PORT=4041 IOTA_REGISTRY_TYPE=mongodb IOTA_LOG_LEVEL=INFO IOTA_TIMESTAMP=true IOTA_CB_NGSI_VERSION=ld IOTA_AUTOCAST=true IOTA_MONGO_HOST=127.0.0.1 IOTA_MONGO_PORT=27017 IOTA_MONGO_DB=iotagentjson IOTA_HTTP_PORT=7896 IOTA_PROVIDER_URL=http://127.0.0.1:4041 IOTA_DEFAULT_RESOURCE=/iot/json IOTA_DEFAULT_TRANSPORT=HTTP
(cd "$IOT_DIR"; exec node bin/iotagent-json) >"$m/agent.log" 2>&1 &
ag=$!
sleep 4
kill -0 "$mg" "$og" "$ag"
curl -fsS http://127.0.0.1:1026/version
curl -fsS http://127.0.0.1:4041/iot/about
WIP_MODE=RFID_START_END python studies/fiware.py fiware

"""Home Assistant discovery and MQTT transport for the einky display."""
import json
import logging
import os
import threading

ROOT = 'hokkusai/display/'
DEVICE = {'identifiers': ['hokkusai_einky'], 'name': 'Hokusai Display'}
ACTIONS = ('mode/set', 'interval/set', 'next', 'refresh')


def discovery():
    entities = [
        ('switch', 'slideshow', 'Slideshow', {
            'command_topic': ROOT + 'mode/set', 'state_topic': ROOT + 'mode/state',
            'payload_on': 'slideshow', 'payload_off': 'weather',
            'value_template': "{{ 'slideshow' if value == 'sleep' else value }}"}),
        ('button', 'sleep', 'Sleep (1 hour)', {
            'command_topic': ROOT + 'mode/set', 'payload_press': 'sleep'}),
        ('button', 'next', 'Next picture', {'command_topic': ROOT + 'next'}),
        ('button', 'refresh', 'Refresh', {'command_topic': ROOT + 'refresh'}),
        ('number', 'interval', 'Slide interval', {
            'command_topic': ROOT + 'interval/set', 'state_topic': ROOT + 'interval/state',
            'min': 30, 'max': 3600, 'step': 1, 'mode': 'box', 'unit_of_measurement': 's'}),
        ('sensor', 'mode', 'Mode', {'state_topic': ROOT + 'mode/state'}),
        ('sensor', 'artwork', 'Artwork', {'state_topic': ROOT + 'artwork'}),
        ('sensor', 'remaining', 'Sleep remaining', {
            'state_topic': ROOT + 'remaining', 'device_class': 'duration', 'unit_of_measurement': 's'}),
        ('sensor', 'status', 'Display status', {'state_topic': ROOT + 'status'}),
    ]
    for kind, key, name, fields in entities:
        uid = 'hokkusai_einky_' + key
        yield f'homeassistant/{kind}/{uid}/config', json.dumps({
            'unique_id': uid, 'name': name, 'device': DEVICE,
            'availability_topic': ROOT + 'availability', **fields})


def connect(commands):
    import paho.mqtt.client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='hokkusai-einky')
    if os.getenv('MQTT_USERNAME'):
        client.username_pw_set(os.environ['MQTT_USERNAME'], os.getenv('MQTT_PASSWORD'))
    client.will_set(ROOT + 'availability', 'offline', qos=1, retain=True)
    announce = threading.Event()
    sent = {}

    def connected(client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.warning('MQTT connection rejected: %s', reason)
            return
        logging.info('MQTT connected')
        client.subscribe([(ROOT + key, 1) for key in ACTIONS] + [('homeassistant/status', 1)])
        announce.set()

    def received(client, userdata, message):
        if message.topic == 'homeassistant/status':
            if message.payload == b'online':
                announce.set()
            return
        if not message.retain and len(message.payload) <= 32:
            commands.put((message.topic.removeprefix(ROOT), message.payload.decode(errors='replace')))

    def subscribed(client, userdata, mid, reasons, properties):
        if len(reasons) != len(ACTIONS) + 1 or any(result.is_failure for result in reasons):
            logging.warning('MQTT subscription rejected')
        else:
            logging.info('MQTT command subscriptions accepted')

    client.on_subscribe = subscribed
    client.on_connect = connected
    client.on_message = received
    client.reconnect_delay_set(min_delay=2, max_delay=120)
    client.connect_async(os.getenv('MQTT_HOST', '192.168.50.153'),
                         int(os.getenv('MQTT_PORT', '1883')), keepalive=60)
    client.loop_start()

    def publish(values):
        if not client.is_connected():
            return
        if announce.is_set():
            announce.clear()
            sent.clear()
            for topic, payload in discovery():
                client.publish(topic, payload, qos=1, retain=True)
        for key, value in {**values, 'availability': 'online'}.items():
            if sent.get(key) == value:
                continue
            if key == 'remaining' and value and 0 < sent.get(key, 0) - value < 15:
                continue
            result = client.publish(ROOT + key, value, qos=1, retain=True)
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                sent[key] = value
    return publish

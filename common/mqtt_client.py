"""Client MQTT partagé : JSON, reconnexion automatique, routage par topic."""
import json
import logging
import os
import threading
import time

import paho.mqtt.client as mqtt

log = logging.getLogger("bus")


class Bus:
    def __init__(self, client_id, host=None, port=None):
        self.host = host or os.getenv("MQTT_HOST", "localhost")
        self.port = int(port or os.getenv("MQTT_PORT", 1883))
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 10)
        self._routes = []  # (filtre, handler, threaded)

    def on(self, topic_filter, handler, threaded=False):
        """handler(topic, payload_dict). threaded=True si le handler attend d'autres messages
        (sinon il bloquerait la boucle réseau et ne recevrait jamais les réponses)."""
        self._routes.append((topic_filter, handler, threaded))

    def publish(self, topic, payload, retain=False):
        self.client.publish(topic, json.dumps(payload), qos=1, retain=retain)

    def start(self):
        while True:
            try:
                self.client.connect(self.host, self.port, 30)
                break
            except OSError:
                log.warning("broker %s:%s injoignable, nouvel essai dans 2 s", self.host, self.port)
                time.sleep(2)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        log.info("connecté au broker (%s)", reason_code)
        for filtre, _, _ in self._routes:
            client.subscribe(filtre, qos=1)

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload)
        except ValueError:
            return
        for filtre, handler, threaded in self._routes:
            if mqtt.topic_matches_sub(filtre, msg.topic):
                if threaded:
                    threading.Thread(target=self._appeler, args=(handler, msg.topic, payload),
                                     daemon=True).start()
                else:
                    self._appeler(handler, msg.topic, payload)

    @staticmethod
    def _appeler(handler, topic, payload):
        try:
            handler(topic, payload)
        except Exception:
            log.exception("erreur dans le handler de %s", topic)

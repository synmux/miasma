# Prompt scratchpad

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is a scratchpad for humans only. Ignore this file.

## WiFi, HTTP, and MQTT

let's have a bit of code infrastructure for wifi comms, periodic http fetches of a config file, and mqtt support to write sensor values.

`secrets.py` is configured for a wifi network here and is on the Presto (I've deployed, so we're running the latest code) so you can use `ezwifi`.

### Periodic HTTP Fetch

you don't need to make anything configurable yet, just set it up to connect to wifi and periodically fetch <https://syn.horse/miasma/config.yaml> and parse it.

the file exists, and contains mqtt information for now - you can fetch it to have a look. STOP and push back if yaml is a particularly bad idea. I'm happy to put the config file in whichever format is most efficient.

Send a `HEAD` to check for updates every 10 minutes. Cloudflare returns an `etag` hash which can be used to watch for updates. If there is an update, `GET` the config file (ensure no caching) and apply the config, restarting if necessary. Make sure to use HTTPS.

Build this FIRST.

### MQTT

The MQTT server details are in the config file, with ports for plaintext and TLS, and websocket plaintext and websocket TLS.

There is also a URL for the CA which signs the TLS certificates. You can fetch and use it to verify the connection.

No authentication is necessary.

The top level topic, as you'll see, is `syn.horse/miasma` and there are three subtopics split between outbound and inbound.

You can connect over any of the protocols, though what I'd prefer is to attempt a TLS connection, and if that fails, fall back to plaintext. The data isn't sensitive. Let me know if your chosen library prefers the websocket connection or the direct TCP connection, and I'll remove the stanza you don't use.

#### Outbound MQTT

Outbound has telemetry which is set to `telemetry` thus the full topic is `syn.horse/miasma/out/telemetry`. This is for sensor data.

There's also a logs key with value `logs` which will resolve to `syn.horse/miasma/out/logs` and should have the logs otherwise streamed to serial/disk (and they should continue to be, MQTT is just a bonus).

Build this SECOND.

#### Inbound

There's also an inbound channel called commands with value `commands` resolving to `syn.horse/miasma/in/commands` which I'd like the Presto to be able to subscribe to, and when commands are sent down this channel, act on them.

If that's possible, a first command should be `restart`, with JSON payload `{ "action": "restart" }`, which should restart the Presto.

Future commands will have other `action` names possibly with additional data in the JSON. Use a library to parse it (NOT `orjson`, it has a vulnerability) and ensure that the JSON can be prettified or minified and still work. Again, if JSON is a particularly bad idea, STOP and push back - though it's traditional to encode MQTT messages in JSON.

Build this THIRD.

## UX design

Build an actual pretty UX using the design system in `frontend/`. Access the Presto at will, it's dedicated to you for the duration of this task.

Add a feature whereby three quick taps anywhere on the screen passes the user into an engineering screen otherwise unreachable from the main UX, which is essentially the screen we have now. Raw data from the sensors. When we implement wi-fi and network connectivity it will also have data from that, but that's down the road. Return to the main UX on the next tap. Do not time out of the engineering screen.

The design system should have all you need to know about how it wants things to look. Feel free to ask questions, but do so _early_ so that you can basically be left alone to get on with it.

Questions you previously asked when I tried running this in a cloud session before realising that was a bad idea:

> Where do the three taps go? On Home, every tap already does something. A tap on the left or right third changes page, the verdict card opens Verdicts, and the tiles open History or Light. Five taps would trigger those first. I'd put the gesture on the header strip, the top 60 px with the time and date, which has no action.

The header strip is perfect. Do that. I'm aware we have a half-second touch filter, so the tap pattern will be one tap every half second.

> Four pages instead of five? The design makes the readout page 5 of 5. As a hidden engineering screen it drops out, leaving Home, Verdicts, History and Light, with four dots.

Four. The engineering screen should be reachable through the tap sequence only.

> Verdict thresholds are still open in frontend/README.md. Without them the verdict card says Waiting forever. Will you pick the numbers, or should the session propose placeholders, such as CO2 bands at 800, 1000, 1400 and 2000 ppm?

You can make decisions. Ground it in opinions from meaningful sources on the Web, either using Exa or your own search tools.

> The AS7343-to-XYZ matrix is also open, so the Light tile can't show a colour temperature yet. Is -- acceptable for now? The blue-light verdict needs no matrix and can work today.

Yeah, just display `--`.

> Scope: History needs the Presto to store an hour and a day of readings, and the pressure trend needs three hours of them. Do you want all four pages at once, or Home and the engineering screen first?

I want you to design the whole thing, and that's why you're operating in goal mode - I'm aware this is a large-scope task. I'm sure we'll have to refine it, but let's at least have something to get started with.

Finally, and **IMPORTANT**: if you are unsure about anything or need to make sure that a decision is solid, _use the reasoning tools_. They're best invoked in a Fable subagent so that the most capable model interacts with them and returns the result.

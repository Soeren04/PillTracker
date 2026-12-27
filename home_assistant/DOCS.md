# PillTracker for Home Assistant

The app judges one image of your medicine cabinet at a time: which compartment of the weekly organizer is empty, which container is missing? The network runs on your Home Assistant machine and needs no internet once the app is installed.

> Trained and tested on rendered images of one kind of cabinet only. It has not been tested on real photos and is not a medical device. Never let a medication decision depend on it.

**What has been tested:** the app in its container on aarch64 and amd64 with the Mosquitto broker, the demo cabinet, and fetching images from a simulated camera address. **What has not been tested:** a real camera in Home Assistant and a real cabinet.

## You need

- Home Assistant OS or another installation with the App Store (formerly add-on store), on aarch64 or amd64
- an MQTT broker, for example the app “Mosquitto broker”, and the MQTT integration
- internet access while installing, because your machine builds the app itself

## Install

1. Open **Settings > Apps > App Store**, then the menu at the top right and **Repositories**.
2. Add `https://github.com/Soeren04/PillTracker`.
3. Open **PillTracker** in the store and select **Install**. Building takes a few minutes.
4. Select **Start**. The device **PillTracker** appears under **Settings > Devices & services > MQTT**.

There is nothing to configure for the broker. The app gets its login from the Supervisor and does not store it. It opens no port and has no access to your folders.

## Try the network in 3D

Select **Open web UI** on the page of the app. Click a container or a compartment in the 3D cabinet to take it out or put it back. The page takes a picture from the place of the camera, the app judges it, and next to it you see what the network recognises. The dots show real values of 15 selected channels, the network itself is much larger. A box shows the number of parameters and of layers with weights, and the file size. Below you can start the benchmark. This changes no sensor and triggers no automation.

To show the page in a dashboard, add a **Webpage** card with the address `/app/9e7973ef_pilltracker`, best in a view of the type **Panel**. The number belongs to the address of this repository and is the same for everyone who adds it as written above. The page takes over the colours of your theme and speaks English and German. If you do not stay logged in to Home Assistant, the card may ask you to log in again.

## Try it with MQTT

Under **Developer tools > Actions** call `mqtt.publish`:

```yaml
action: mqtt.publish
data:
  topic: pilltracker/check
  payload: "state=empty;day=wed"
```

The app then judges a rendered image of the demo cabinet, and `sensor.pilltracker_today` shows what the network recognised. `state` can be `full`, `empty`, `wrong_day` or `unclear`. The network only gets the image, never this word.

## Use your own camera

1. Fix the camera, the containers and the organizer in place.
2. Measure the regions once, as described under [Set it up for your cabinet](https://github.com/Soeren04/PillTracker#set-it-up-for-your-cabinet).
3. Paste the content of your `regions.json` into the setting **Regions** and restart the app.
4. Send the picture address of your camera with every request, as in the automation below.

The app has no access to Home Assistant. It can only fetch the one picture whose address you send. The address contains a token that Home Assistant replaces every few minutes.

| Setting | Meaning |
|---|---|
| `regions` | Content of your `regions.json`. Empty: only the demo cabinet works |
| `home_assistant_url` | Where the app fetches the picture. Default `http://homeassistant:8123`. With HTTPS the certificate has to match the name in the address |

## Automation

A closed cabinet is dark. So take one image when the door opens and further ones while it stays open. The last one before the door closes counts.

```yaml
automation:
  - alias: Look into the medicine cabinet
    triggers:
      - trigger: state
        entity_id: binary_sensor.cabinet_door
        from: "off"
        to: "on"
    actions:
      - variables:
          opening: "{{ trigger.to_state.last_changed.timestamp() | int }}"
      - action: mqtt.publish
        data:
          topic: pilltracker/check
          payload: "phase=before;opening={{ opening }};image={{ state_attr('camera.cabinet', 'entity_picture') }}"
      - repeat:
          while:
            - condition: state
              entity_id: binary_sensor.cabinet_door
              state: "on"
          sequence:
            - delay: 2
            - condition: state
              entity_id: binary_sensor.cabinet_door
              state: "on"
            - action: mqtt.publish
              data:
                topic: pilltracker/check
                payload: "phase=after;opening={{ opening }};image={{ state_attr('camera.cabinet', 'entity_picture') }}"

  - alias: Remind about the tablets
    triggers:
      - trigger: time
        at: "10:00:00"
    variables:
      seen_today: "{{ states.sensor.pilltracker_today.last_updated | as_local > today_at() }}"
      status: "{{ states('sensor.pilltracker_today') if seen_today else 'not opened' }}"
    conditions:
      - condition: template
        value_template: "{{ status != 'empty' }}"
    actions:
      - action: notify.send_message
        target:
          entity_id: notify.my_phone
        data:
          message: >-
            {{ {'unclear': 'I could not see whether the tablets are still there. Please have a look.',
                'wrong_day': 'A compartment of another day is empty. Please have a look.'}.get(status, 'The tablets for today are still there.') }}
```

Replace `binary_sensor.cabinet_door`, `camera.cabinet` and `notify.my_phone` with your own entities.

### The request

Send `key=value` pairs, separated by semicolons, to `pilltracker/check`. JSON works too, but templates in Home Assistant turn text that looks like JSON into an object, which `mqtt.publish` does not accept.

| Key | Meaning |
|---|---|
| `image` | attribute `entity_picture` of a camera or image entity |
| `state`, `shot` | instead of `image`: demo cabinet, `shot` is 1, 2 or 3 |
| `day` | `mon` to `sun` or `1` to `7`. Default: today |
| `phase` | `after` (default) changes the sensors, `before` only `sensor.pilltracker_before` |
| `opening` | any text. If `before` and `after` have the same one, the attribute `taken_out` lists the difference |
| `job` | any text, comes back as an attribute, so you can match answers to requests |

### The answer

| Entity | Content |
|---|---|
| `sensor.pilltracker_today` | `full`, `empty`, `wrong_day` or `unclear`. Attributes: `day`, `confidence` in percent, `taken_out`, `job`, `ms`, and `error` if there was no usable image |
| `sensor.pilltracker_before` | the same for the image taken when the door opened |
| `sensor.pilltracker_mon` to `_sun` | `full`, `empty`, `unclear` |
| `sensor.pilltracker_container_a`, `_b`, `_d` | `present`, `missing`, `unclear` |
| `sensor.pilltracker_image_deleted`, `_images_stored` | when the last image was deleted and how many are left |
| `button.pilltracker_benchmark_start`, `sensor.pilltracker_benchmark` | see below |

`wrong_day` means that a later day is already empty. It assumes that the organizer is filled from Monday to Sunday.

### What to do with “unclear”

`unclear` is an answer of its own. It never means “taken” and never means “forgotten”. It also comes when the camera is offline, the token has expired or the image is broken. Let a person look, as in the example. If the app does not run, the sensors are `unavailable`; treat that the same way.

## What happens to the images

- The app takes an image only when a request arrives, and keeps it in memory only.
- It deletes the image as soon as the network has answered, also after an error. Then it counts the images it still holds and reports the number. It never writes an image to a file, and it never searches or deletes files.
- No image goes to MQTT, into the log, into a backup or to the internet. ONNX Runtime would send usage data to Microsoft by default, this is switched off.
- The page only sends pictures of the 3D cabinet to the app.
- The images of the demo cabinet and the benchmark belong to the program. They are not camera images and stay.

Your camera itself, and Home Assistant, may store pictures on their own. The app has no influence on that.

## Benchmark

The button **Start benchmark**, or **Start** on the page of the app, runs the network over 120 rendered images with known answers and reports correct, unclear and wrong answers and the time per image. Every image has ten places, three for containers and seven compartments, so there are 1,200 answers. None of these images was used for training. They come from the same 3D cabinet as the demo and say nothing about your own cabinet. The benchmark uses at most about half of one core and pauses whenever a request comes in.

Meanwhile the page shows ten of the images with what the network recognised, and the 3D cabinet takes on the same state. These ten were picked for normal light, so the view does not flash. All 120 count, dark ones included. The time per image covers only the judging, not the showing. If your system asks for reduced motion, you see only the bar and the result.

## Problems

- **All entities are unavailable:** the app is not running.
- **No device under MQTT:** look at the log of the app. It says whether it reaches the broker.
- **Always unclear:** the attribute `error` or the log names the reason. `HTTP 403` or `HTTP 401` means that the token in the picture address has expired. Without an error, check your regions with `--overlay` as described in the README.

## Remove

Uninstall the app, delete the repository in the App Store and delete the device **PillTracker** under MQTT. The app leaves nothing behind at the broker.

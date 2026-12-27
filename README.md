<p align="center"><img src="docs/images/banner.png" alt="PillTracker: rendered medicine cabinet with recognised containers and compartments" width="100%"></p>

# PillTracker

[![Tests](https://github.com/Soeren04/PillTracker/actions/workflows/tests.yml/badge.svg)](https://github.com/Soeren04/PillTracker/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

PillTracker looks at a camera image of a medicine cabinet and tells which of three containers is missing and which compartments of a weekly pill organizer are empty. It is a small neural network that runs offline in Python, in the browser or as an app in Home Assistant, and when it is not sure, it says “unclear”.

It detects whether tablets were **taken out**. It is not an app for logging your medication, and it cannot see whether somebody swallowed a tablet.

> [!IMPORTANT]
> Trained and tested on rendered images of one kind of cabinet only. It has not been tested on real photos and is not a medical device. Never let a medication decision depend on it.

![Six test images with the output of the network](docs/images/examples.jpg)

These are real outputs on test images. Green means present or full, orange means missing or empty, gray means unclear. The text at the lower right sums up the image for the day in question. The lids carry German day names, from MO for Monday to SO for Sunday.

## Try it

You need Python 3.10 or newer.

```bash
git clone https://github.com/Soeren04/PillTracker.git
cd PillTracker
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python pilltracker.py examples/cabinet/low_light.jpg examples/cabinet/regions.json --day thu --overlay overlay.png
```

The command prints the result as JSON and saves the image with all frames as `overlay.png`. The folder [examples/cabinet](examples/cabinet) holds six images with their correct answers in `labels.csv`:

<!-- auto:examples -->

| Image | Day | True status | Network says | Regions unclear | Regions wrong |
|---|---:|---:|---:|---:|---:|
| [Wednesday, tablets still there](examples/cabinet/wednesday_not_taken.jpg) | wed | full | full | 1 | 0 |
| [Wednesday taken, clear lid closed](examples/cabinet/wednesday_taken.jpg) | wed | empty | unclear | 3 | 0 |
| [Wednesday, but Thursday was emptied](examples/cabinet/wrong_day_taken.jpg) | wed | wrong day | wrong day | 0 | 0 |
| [Container B is missing](examples/cabinet/container_b_missing.jpg) | sat | full | full | 2 | 0 |
| [Low light, Thursday taken](examples/cabinet/low_light.jpg) | thu | empty | empty | 2 | 0 |
| [Thursday taken, frosted lid closed](examples/cabinet/frosted_lid.jpg) | thu | empty | unclear | 7 | 0 |

<!-- /auto -->

## Use it in your own project

### Python

Copy `pilltracker.py` and the folder `model` into your project, then:

```python
from pilltracker import PillTracker, day_status

result = PillTracker().detect("photo.jpg", "regions.json")
print(result["containers"], day_status(result, "wed"))
```

`detect` accepts a path or a Pillow image. Create `PillTracker()` once and reuse it for every image. ONNX Runtime sends usage data to Microsoft by default. `pilltracker.py` switches this off, unless you set `ORT_DISABLE_TELEMETRY` yourself.

```json
{
  "containers": {"A": "present", "B": "missing", "D": "present"},
  "compartments": {"mon": "empty", "tue": "empty", "wed": "full", "thu": "full", "fri": "unclear", "sat": "full", "sun": "full"},
  "regions": {"spot1": {"label": "container_a", "confidence": 0.9998}}
}
```

The values above show the format. `regions` contains all ten regions.

| Field | Values |
|---|---|
| `containers` | `present`, `missing`, `unclear` |
| `compartments` | `full`, `empty`, `unclear`. One or two tablets left still count as `full` |
| `day_status` | `full`, `empty`, `unclear`, `wrong_day`. The last one means that a later day is already empty |

### Browser

[examples/web](examples/web) does the same with ONNX Runtime Web. The image stays on the device, only the runtime is loaded from a CDN.

```bash
python -m http.server 8000 --protocol HTTP/1.1     # Python 3.10: leave out --protocol
```

Then open <http://localhost:8000/examples/web/>. A larger example is the medicine cabinet in this [3D apartment](https://github.com/Soeren04/AALVisualization), where the same network judges the picture of a virtual camera. In your own page:

```js
import { PillTracker } from './pilltracker.js';
const tracker = await PillTracker.load('/model/');
const result = await tracker.detect(imageElement, regions);
```

### Any other language

`model/model.onnx` runs wherever ONNX Runtime runs.

| | Name | Shape | Content |
|---|---|---|---|
| Input | `crops` | n × 64 × 64 × 3 | float32, RGB, 0 to 255, no normalization |
| Output | `probabilities` | n × 7 | one probability per class, in the order of `classes` in [model.json](model/model.json) |

The network judges single crops, not whole images. Cutting them out, comparing only the classes that are allowed at a position and applying the threshold is your part. `pilltracker.py` shows all of it in about 100 lines. Official builds of ONNX Runtime for Linux, macOS and Windows send usage data to Microsoft unless you set the environment variable `ORT_DISABLE_TELEMETRY=1`.

### Home Assistant

The folder [home_assistant](home_assistant) is an app (formerly add-on) for Home Assistant. It waits for a request over MQTT, fetches one picture from your camera, judges it on your own machine, deletes it and reports the result as sensors.

![Page of the app: 3D cabinet with an empty compartment, the camera image and the network](docs/images/home-assistant.png)

You need Home Assistant OS on aarch64 or amd64 and an MQTT broker such as the app “Mosquitto broker”.

1. Open **Settings > Apps > App Store**, then the menu at the top right and **Repositories**. Add `https://github.com/Soeren04/PillTracker`.
2. Install and start **PillTracker**. The device appears under MQTT, the broker needs no setup.
3. Select **Open web UI**, take something out of the 3D cabinet and watch what the network recognises. Or let the app judge a rendered image, without a camera:

   ```yaml
   action: mqtt.publish
   data:
     topic: pilltracker/check
     payload: "state=empty;day=wed"
   ```

4. For your own cabinet, paste your `regions.json` into the setting **Regions** and send the picture of your camera instead:

   ```yaml
   action: mqtt.publish
   data:
     topic: pilltracker/check
     payload: "image={{ state_attr('camera.cabinet', 'entity_picture') }}"
   ```

`sensor.pilltracker_today` then shows `full`, `empty`, `wrong_day` or `unclear`. Treat `unclear` as its own case and never as “taken”. It also comes when the camera is offline.

The [documentation](home_assistant/DOCS.md) has a complete automation with a door sensor and a reminder, all settings, what happens to the images, and how to remove the app. The app was tested in its container with a Mosquitto broker and a simulated camera address, not with a real camera.

## Set it up for your cabinet

1. **Fix the camera.** Camera, containers and organizer have to stay in place.
2. **Measure the regions once.** Copy [regions.json](examples/cabinet/regions.json) and enter four corners per region: top left, bottom left, bottom right, top right, as fractions of the image width and height. `spot1` to `spot3` are the places for the containers, `compartment1` to `compartment7` are Monday to Sunday. Instead of the seven compartments you can give the corners of the whole row as `"organizer"`.
3. **Check the frames.** Run the command from above with `--overlay` and look at the result.
4. **Test before you trust it.** The model knows a blue container with an A, a red one with a B, a yellow one with a D and a seven-day organizer with one lid per day. If yours looks different, fine-tune it.

## Fine-tune it on your own images

You need photos and a table. The script starts from the published weights, runs on a normal CPU and writes a new `model.onnx`.

```bash
pip install -r requirements-finetune.txt
python finetune.py my_photos --out my_model
python pilltracker.py photo.jpg my_photos/regions.json --model my_model
```

The folder `my_photos` looks exactly like [examples/cabinet](examples/cabinet):

```text
my_photos/
  regions.json
  labels.csv
  monday_morning.jpg
  ...
```

`labels.csv` has one row per image:

| Column | Allowed values |
|---|---|
| `file` | name of the image |
| `spot1` to `spot3` | `A`, `B`, `D`, `empty`, `unusable` |
| `compartment1` to `compartment7` | `full`, `empty`, `unusable` |
| `group` (optional) | any name. Give images taken shortly after each other the same one |

Leave a cell empty if you are not sure, it is then skipped. Use `unusable` when a hand covers the place. A compartment with one tablet left is `full`.

**Which images?** Vary what varies at home: daylight and lamp, lids open and closed, one tablet left, a hand in the way. Every class should appear often. Keep some images that you never use for training and test on those at the end.

**Which threshold?** The script sets a quarter of your images aside and picks the lowest threshold at which at most 1% of the given answers are wrong. `--max-error` changes that. A higher threshold gives fewer wrong answers and more “unclear”. With only a handful of images the choice means little and the threshold can drop far too low. Near-identical images make it look better than it is, which is what the column `group` prevents.

`python finetune.py --help` lists all options.

## How it works

![From the camera image to the result](docs/images/pipeline.png)

Ten fixed regions are cut out and straightened. The network assigns each crop to one of seven classes. Two rules turn that into the result: an answer below the threshold becomes “unclear”, and a container only counts as missing when all three spots were judged clearly.

![Layers of the network](docs/images/architecture.svg)

<!-- auto:layers -->

| Layer | Output | Weights |
|---|---:|---:|
| Input | 64 × 64 × 3 |  |
| Brightness balance | 64 × 64 × 3 |  |
| Convolution 3 × 3, ReLU | 64 × 64 × 16 | 448 |
| Max pooling 2 × 2 | 32 × 32 × 16 |  |
| Convolution 3 × 3, ReLU | 32 × 32 × 32 | 4,640 |
| Convolution 3 × 3, ReLU | 32 × 32 × 32 | 9,248 |
| Max pooling 2 × 2 | 16 × 16 × 32 |  |
| Convolution 3 × 3, ReLU | 16 × 16 × 64 | 18,496 |
| Convolution 3 × 3, ReLU | 16 × 16 × 64 | 36,928 |
| Max pooling 2 × 2 | 8 × 8 × 64 |  |
| Convolution 3 × 3, ReLU | 8 × 8 × 96 | 55,392 |
| Convolution 3 × 3, ReLU | 8 × 8 × 96 | 83,040 |
| Mean and maximum over the area | 192 |  |
| Fully connected, softmax | 7 | 1,351 |

<!-- /auto -->

<!-- auto:sum -->The file holds 209,543 weights. During training there were 209,943 parameters, because batch normalisation had its own. It is merged into the convolutions in the ONNX file.<!-- /auto -->

<!-- auto:facts -->

|  | Value |
|---|---:|
| Input | ten crops, 64 × 64 pixels, RGB |
| Parameters | 209,943 |
| File size | 842 KB |
| Format | ONNX, opset 20 |
| Time per image | 19 ms median, one core of an Intel Core i5-9400F, other programs running |
| License | MIT |

<!-- /auto -->

## Training

<!-- auto:training -->The network started from random weights and learned for 60 epochs on a graphics card with AdamW (learning rate 0.002 with cosine decay, weight decay 0.001, batches of 64, dropout 0.3, class-weighted cross entropy, seed 1).<!-- /auto --> No pretrained weights and no third-party images were used. Shifted and resized frames, mirrored compartments, changed brightness, contrast and color, soft shadow gradients, darkness, blur, grayscale and noise were added at random.

<!-- auto:data -->

| Set | Images | Purpose |
|---|---:|---:|
| Training | 1,100 | learning, every image shows a different scene |
| Training, organizer only | 3,600 | learning, small images of the organizer alone, six fillings and lid positions per scene |
| Tuning | 150 | choosing network and thresholds |
| Test 1 | 120 | same kind of renderings, new scenes, also swapped and foreign containers |
| Test 2 | 360 | a different, more detailed 3D cabinet, 60 door openings, never seen in training |

<!-- /auto -->

No image appears twice. Network and thresholds were chosen on the tuning set only. An earlier version had failed on closed clear lids, so the training images were extended with clear and reflecting lids. The soft shadows were added after the network had been unsure about a browser rendering of the cabinet from test 2. The test images were rendered anew for this version and used once, after network and thresholds were fixed.

## Results

All numbers come from rendered images. They say nothing about real photos.

Test 2 uses a cabinet that was not part of the training:

<!-- auto:results -->

|  | Cases | Correct | Unclear | Falsely taken | Missed |
|---|---:|---:|---:|---:|---:|
| Containers | 1,079 | 99.4% | 0.6% | 0 of 1,039 | 0 of 40 |
| Compartments, all | 2,476 | 71.7% | 28.2% | 0 of 1,205 | 1 of 1,271 |
| Compartments, lid open | 580 | 96.0% | 4.0% | 0 of 259 | 0 of 321 |
| Compartments, clear lid not open | 1,422 | 85.7% | 14.2% | 0 of 743 | 1 of 679 |
| Empty compartments, clear lid not open | 679 | 73.8% | 26.1% | 0 of 0 | 1 of 679 |
| Compartments, frosted lid not open | 474 | 0.0% | 100.0% | 0 of 203 | 0 of 271 |

<!-- /auto -->

“Falsely taken” means the model says empty or missing although everything is there. A reminder would then stay silent, so this is the worse mistake. “Missed” is the opposite. “Not open” covers closed and partly opened lids.

<!-- auto:day -->For the day status, the last image of each door opening counts. It was correct in 42 of 60 openings, unclear in 17 and wrong in 1.<!-- /auto -->

![Confusion matrix](docs/images/confusion.svg)

<!-- auto:classes -->

| True class | Regions | Recognised | Unclear | Precision |
|---|---:|---:|---:|---:|
| `container_a` | 337 | 99.7% | 0.3% | 100.0% |
| `container_b` | 352 | 100.0% | 0.0% | 100.0% |
| `container_d` | 350 | 100.0% | 0.0% | 100.0% |
| `spot_empty` | 40 | 87.5% | 12.5% | 100.0% |
| `compartment_full` | 1,205 | 80.5% | 19.5% | 99.9% |
| `compartment_empty` | 1,271 | 63.4% | 36.5% | 100.0% |

<!-- /auto -->

Containers and compartments have separate thresholds: <!-- auto:thresholds -->`0.5` for containers and `0.935` for compartments<!-- /auto -->.

![Effect of the threshold](docs/images/threshold.svg)

<details>
<summary>Worse images, test 1 and comparison without a network</summary>

Test 2 with artificially degraded images:

<!-- auto:conditions -->

|  | Cases | Correct | Unclear | Falsely taken | Missed |
|---|---:|---:|---:|---:|---:|
| Clean, containers | 1,079 | 99.4% | 0.6% | 0 of 1,039 | 0 of 40 |
| Dark, containers | 1,079 | 98.1% | 1.9% | 0 of 1,039 | 0 of 40 |
| Blurred, containers | 1,079 | 98.8% | 1.2% | 0 of 1,039 | 0 of 40 |
| Grayscale, containers | 1,079 | 99.4% | 0.6% | 0 of 1,039 | 0 of 40 |
| Noisy, containers | 1,079 | 99.6% | 0.4% | 0 of 1,039 | 0 of 40 |
| Clean, compartments | 2,476 | 71.7% | 28.2% | 0 of 1,205 | 1 of 1,271 |
| Dark, compartments | 2,476 | 58.6% | 41.3% | 0 of 1,205 | 1 of 1,271 |
| Blurred, compartments | 2,476 | 70.4% | 29.6% | 2 of 1,205 | 0 of 1,271 |
| Grayscale, compartments | 2,476 | 61.4% | 38.6% | 0 of 1,205 | 0 of 1,271 |
| Noisy, compartments | 2,476 | 62.1% | 37.8% | 0 of 1,205 | 1 of 1,271 |

<!-- /auto -->

Test 1, renderings like those in training, with swapped and foreign containers:

<!-- auto:test1 -->

|  | Cases | Correct | Unclear | Falsely taken | Missed |
|---|---:|---:|---:|---:|---:|
| Containers | 330 | 85.5% | 14.5% | 0 of 216 | 0 of 114 |
| Compartments | 802 | 66.5% | 33.2% | 3 of 400 | 0 of 402 |

<!-- /auto -->

<!-- auto:baseline -->A plain image comparison without a network got 693 compartments wrong where the network got 1 wrong. For containers in good light the comparison made 1 mistake and the network 0, on grayscale images the comparison made 210 mistakes and the network 0.<!-- /auto -->

</details>

Everything is also available as data: [metrics.json](results/metrics.json), [evaluation.json](results/evaluation.json).

## Limits

- <!-- auto:leer_klar -->Under a clear lid that was not open, 73.8% of the empty compartments were recognised, 26.1% came back as “unclear”. Wrongly called full: 1 of 679.<!-- /auto -->
- <!-- auto:frosted -->Frosted lids hide the content. The network has learned to say “unclear” there and did so for 100.0% of the compartments, 0 of 474 were called wrongly.<!-- /auto -->
- Real photos, other cabinets, other containers and other organizers are untested.
- It sees that a compartment is empty. It does not see who emptied it or whether the tablets were swallowed.
- It does not identify tablets and does not notice a wrong one.
- If the camera or the organizer moves, the regions have to be measured again.

More about intended use and risks is in the [model card](MODEL_CARD.md).

## License and citation

[MIT](LICENSE). You may use, change and sell it as long as the license text stays with it. Model, code and images are covered. The images contain CC0 textures from Poly Haven. The browser example loads ONNX Runtime Web (MIT) from a CDN. The Home Assistant app contains [three.js](home_assistant/web/three/LICENSE) (MIT).

```bibtex
@software{pilltracker,
  author  = {Soeren04},
  title   = {PillTracker: detecting taken medication in a cabinet from a camera image},
  year    = {2026},
  url     = {https://github.com/Soeren04/PillTracker},
  license = {MIT}
}
```

Changes are listed in the [changelog](CHANGELOG.md). How to contribute is described in [CONTRIBUTING.md](CONTRIBUTING.md).

# Model card: PillTracker

## Model details

- **Version:** <!-- auto:version -->1.0.0<!-- /auto -->
- **Developer:** [Soeren04](https://github.com/Soeren04)
- **Type:** image classifier for single crops, seven convolutions, trained from random weights
- **Files:** `model/model.onnx`, `model/model.json`
- **SHA-256:** <!-- auto:sha -->`31eb16cf9a15bd407cf0cd6b07e5008b7ace40d9ac806a8d59f12f2fc4cc3203`<!-- /auto -->
- **License:** MIT

## Intended use

Showing and trying out how a camera can notice that medication was taken out of a cabinet: demos, teaching, research, hobby projects, a starting point for fine-tuning.

**Not intended for:** medical decisions, dosing, proof that medication was taken, monitoring people without their consent, or any setup in which a wrong answer can harm someone. PillTracker is not a medical device.

## Classes

<!-- auto:crops -->

| Class | Training crops |
|---|---:|
| `container_a` | 627 |
| `container_b` | 600 |
| `container_d` | 628 |
| `spot_empty` | 897 |
| `compartment_full` | 13,388 |
| `compartment_empty` | 13,481 |
| `unusable` | 5,994 |

<!-- /auto -->

`unusable` covers hidden places, foreign containers and open containers. The model never reports this class, it becomes “unclear”.

## Data

Rendered images only. No photos, no people, no patient data.

<!-- auto:data -->

| Set | Images | Purpose |
|---|---:|---:|
| Training | 1,100 | learning, every image shows a different scene |
| Training, organizer only | 3,600 | learning, small images of the organizer alone, six fillings and lid positions per scene |
| Tuning | 150 | choosing network and thresholds |
| Test 1 | 120 | same kind of renderings, new scenes, also swapped and foreign containers |
| Test 2 | 360 | a different, more detailed 3D cabinet, 60 door openings, never seen in training |

<!-- /auto -->

The training images show simple renderings with varying light, position, lids (clear, reflecting and frosted) and content. Test 2 shows a different, more detailed cabinet with a blue organizer and mostly clear lids. Some of its surfaces use CC0 textures from [Poly Haven](https://polyhaven.com/license).

## Metrics

An answer counts as wrong only if the model commits to it. “Unclear” is counted separately, because the two have different consequences.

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

Thresholds: <!-- auto:thresholds -->`0.5` for containers and `0.935` for compartments<!-- /auto -->. They are the smallest values at which at most 0.5% of the answers on the tuning images were wrong.

## Limitations and risks

- **Rendered is not real.** Real cameras, dust and worn labels are missing from the data, and reflections are only simulated. Expect worse results until you have tested with your own images.
- <!-- auto:leer_klar -->Under a clear lid that was not open, 73.8% of the empty compartments were recognised, 26.1% came back as “unclear”. Wrongly called full: 1 of 679.<!-- /auto -->
- <!-- auto:frosted -->Frosted lids hide the content. The network has learned to say “unclear” there and did so for 100.0% of the compartments, 0 of 474 were called wrongly.<!-- /auto -->
- **One cabinet.** All images of test 2 show the same cabinet and the same three containers. Few errors there do not mean few errors elsewhere.
- **Small numbers.** <!-- auto:day -->For the day status, the last image of each door opening counts. It was correct in 42 of 60 openings, unclear in 17 and wrong in 1.<!-- /auto --> That is too few to promise a low error rate.
- **Taken out is not swallowed.** A silent reminder after a false “empty” can mean a missed dose. Always keep a second way to check.
- **Privacy.** A camera in a home sees more than tablets. Process images on the device and do not keep them longer than needed.

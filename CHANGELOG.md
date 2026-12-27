# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- App for Home Assistant: judges the picture of a camera on request over MQTT, reports sensors, deletes every image after use, with a 3D cabinet to try the network, demo images and benchmark
- Tests for the example images and the rules, run on Linux and Windows

### Changed

- New function `check_regions` checks regions from outside without opening a file. Corners must be numbers between -10 and 10
- `pilltracker.py` switches off the usage data that ONNX Runtime sends to Microsoft by default

### Fixed

- `finetune.py` no longer stops on Windows when its output is redirected to a file

## [1.0.0] - 2026-12-26

### Added

- Trained model in ONNX format with class names and thresholds
- Python module and command line tool
- Browser example with ONNX Runtime Web
- Six labelled example images
- Fine-tuning script for your own images
- Evaluation results, README and model card

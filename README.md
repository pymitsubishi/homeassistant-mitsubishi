# Home Assistant Mitsubishi Air Conditioner Integration

[![CI](https://github.com/pymitsubishi/homeassistant-mitsubishi/workflows/CI/badge.svg?branch=main)](https://github.com/pymitsubishi/homeassistant-mitsubishi/actions)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/pymitsubishi/homeassistant-mitsubishi.svg)](https://github.com/pymitsubishi/homeassistant-mitsubishi/releases)
[![Test Coverage](https://img.shields.io/badge/coverage-100%25-brightgreen)](https://github.com/pymitsubishi/homeassistant-mitsubishi)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Control and monitor Mitsubishi Electric air conditioners (air-to-air heat pumps) directly over your local network.
The integration talks to the unit's Wi-Fi adapter on your LAN, so there is no MELCloud account, no cloud round trip
and no API rate limit involved.

- **Local and fast**: commands go straight to the adapter, and keep working when your internet connection is down.
- **Cloud optional**: a switch lets you disconnect the adapter from MELCloud entirely, or keep both running side by side.
- **Energy dashboard ready**: power and energy sensors plug straight into the Home Assistant energy dashboard.
- **Uses the adapter you already have**: works with several MELCloud Wi-Fi adapters, see [Compatibility](#compatibility).

## CI/CD

This repository uses GitHub Actions for continuous integration:

- **Python Versions**: 3.12, 3.13
- **Tests**: Runs pytest with coverage and enforces a 100% code coverage threshold.
- **Lint and Format**: Uses ruff for linting and formatting.
- **Type Checking**: Uses mypy for static type checking.
- **Pre-commit Hooks**: Runs a series of code quality checks on each commit.
- **Manifest Validation**: Checks Home Assistant manifest for required fields.

Check the .github/workflows/ci.yml file for more details.

To run tests locally:

```bash
git clone https://github.com/pymitsubishi/homeassistant-mitsubishi
cd homeassistant-mitsubishi
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pytest tests --cov=custom_components/mitsubishi --cov-report=term-missing -v
```

## Features

- **Setup through the UI**: add a unit by entering its IP address in Home Assistant
- **Climate control**: power, target temperature, mode, fan speed, and vertical and horizontal vanes
- **Sensors**: room and outdoor temperature, runtime, error status
- **Energy monitoring**: live power draw (W) and accumulated energy (kWh), see [Energy monitoring](#energy-monitoring)
- **MELCloud connection switch**: turn the adapter's cloud connection off for a fully local setup
- **Remote temperature** (experimental): use another Home Assistant temperature sensor as the unit's room temperature
- **Capability detection**: detects device capabilities using ProfileCode analysis
- **Polling**: 30-second update interval by default, adjustable in the options

## How it compares

| | This integration | MELCloud (built into Home Assistant) | ESPHome on the CN105 port |
|---|---|---|---|
| Connection | Local, to the existing Wi-Fi adapter | Cloud, through Mitsubishi's servers | Local, through an ESP32 that replaces the adapter |
| Account needed | No | MELCloud account | No |
| Works without internet | Yes | No | Yes |
| Hardware changes | None | None | Open the indoor unit and fit an ESP32 |
| Rate limits, outages | None | Subject to MELCloud | None |
| MELCloud app | Keeps working, or switch it off | Required | No longer works |

If you already have a MELCloud Wi-Fi adapter, this integration gives you local control without touching the
hardware. ESPHome is the alternative when there is no supported adapter, or you want to replace it.

## Compatibility

The integration works with Mitsubishi Electric units fitted with one of the MELCloud Wi-Fi adapters below. The
adapter model is printed on its label (MAC-xxxIF-E).

| Wi-Fi adapter | Status | Reported with |
|---|---|---|
| MAC-577IF-2E | Working (reference device) | MSZ-AY series ([#32](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/32)) |
| MAC-567IF-E | Working | MSZ-FH ([#52](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/52)) |
| MAC-587IF-E | Working | MFZ-KT35VG ([#43](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/43)), MSZ-EF, MFZ-KA ([#49](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/49)) |
| MAC-588IF-E | Working | PEAD-M125JAAD ducted ([#54](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/54)) |
| MAC-568IF-E, MAC-578IF-E | Working; a duplicate device entry is fixed on `main` ([#73](https://github.com/pymitsubishi/homeassistant-mitsubishi/pull/73)) | AP25VG, AP42VG, PEAD-M71JAA ([#40](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/40)) |
| MAC-597IF-E | Not working | MSZ-AY20VGKP2 ([#43](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/43)) |

Some indoor units do not report every sensor: floor units such as the MFZ-KA report room temperature in whole
degrees only, and units without an outdoor sensor report no outdoor temperature.

Mitsubishi Ecodan air-to-water heat pumps use the same adapter protocol. The underlying
[pymitsubishi](https://github.com/pymitsubishi/pymitsubishi) library supports them; this integration does not expose
them yet.

Your unit is not listed? Please open an issue with the indoor unit, outdoor unit and adapter model, whether it works,
and the integration version.

## Energy monitoring

Each unit provides two sensors that the [energy dashboard](https://www.home-assistant.io/docs/energy/) accepts as
they are:

- **Power** (W): current power draw
- **Energy** (kWh): the unit's own cumulative energy counter, in 0.1 kWh steps

To track a unit, go to **Settings → Dashboards → Energy → Individual devices** and add its Energy sensor.

The values come from the unit itself, so they depend on how the unit measures them:

- **Multi-split systems**: the outdoor unit's consumption is reported by the first indoor unit on each outdoor unit.
  The other indoor units only report their own, mostly fan, consumption
  ([#15](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/15)). Add up all indoor units of a system
  to get its total.
- **Some ducted units** report 0 W at all times
  ([#54](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues/54)). Use an external energy meter for these.

## Installation

### Install using HACS (recommended)
If you do not have HACS installed yet visit https://hacs.xyz for installation instructions.

To add this repository to HACS in your Home Assistant instance, use this My button:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?repository=homeassistant-mitsubishi&owner=pymitsubishi&category=Integration)

After installation, please restart Home Assistant. To add Mitsubishi Air Conditioner to your Home Assistant instance, use this My button:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=mitsubishi)

<details>
<summary><b> Manual configuration steps</b></summary>

### Semi-Manual Installation with HACS

1. In Home Assistant, open HACS.
2. Click the three dots in the top right corner and select **Custom repositories**.
3. Enter `https://github.com/pymitsubishi/homeassistant-mitsubishi` as the repository and select **Integration** as the type.
4. Click **Add** and close the dialog.
5. Search HACS for **Mitsubishi Air Conditioner**, open it and click **Download**.
6. Restart Home Assistant.

### Manual Installation

1. On the [latest release](https://github.com/pymitsubishi/homeassistant-mitsubishi/releases/latest), download **Source code (zip)** and extract it.
2. Copy the folder `custom_components/mitsubishi` from the extracted archive into the `custom_components` directory of your
   Home Assistant configuration, so that you end up with `/config/custom_components/mitsubishi/manifest.json`.
   Create the `custom_components` directory if it does not exist.
3. Restart Home Assistant to recognize the newly added custom component.  
  <a href="https://my.home-assistant.io/redirect/developer_call_service/?service=homeassistant%2Erestart" target="_blank" rel="noreferrer noopener"><img src="https://my.home-assistant.io/badges/developer_call_service.svg" alt="Open your Home Assistant instance and show your service developer tools with a specific action selected." /></a>

</details>

## Configuration

1. Go to Configuration → Integrations
2. Click "Add Integration"
3. Search for "Mitsubishi Air Conditioner"
4. Enter your air conditioner's IP address
5. Optionally enable capability detection (recommended)
6. Click "Submit"

The integration will automatically discover your device and create the appropriate entities.

## Supported Entities

### Climate
- **Power**: Turn the air conditioner on/off
- **Temperature**: Set target temperature (16-32°C)
- **Mode**: Heat, Cool, Auto, Dry, Fan
- **Fan Speed**: Auto, 1-3, Full
- **Vane Direction**: Vertical and horizontal vane control

### Sensors
- **Room Temperature**: Current room temperature
- **Outdoor Temperature**: Outside temperature (if available)
- **Error Status**: Device error codes and abnormal states
- **Dehumidifier Level**: Current dehumidifier setting percentage

### Diagnostic Sensors
- **Unit Information**: Complete device model and configuration details
- **Firmware Version**: WiFi adapter firmware and version information
- **Unit Type**: Air conditioner type and manufacturing details
- **WiFi Information**: Signal strength and communication status

## Requirements

- Home Assistant 2025.1 or later (requires Python 3.12+)
- [pymitsubishi](https://pypi.org/project/pymitsubishi/) library (automatically installed)
- Mitsubishi Electric unit with a supported Wi-Fi adapter, see [Compatibility](#compatibility)

## Troubleshooting

### Connection Issues
- Ensure your air conditioner is connected to your WiFi network
- Verify the IP address is correct and accessible from Home Assistant
- Check firewall settings if connection fails

### Missing Features
- Some features may not be available depending on your specific model
- Enable capability detection to automatically discover supported features

## Development

This integration uses the [pymitsubishi](https://github.com/pymitsubishi/pymitsubishi) library for device communication.

### Local Development Setup

1. Clone this repository
2. Create a symbolic link in your Home Assistant `custom_components` directory
3. Restart Home Assistant
4. Enable logging for debugging:

```yaml
logger:
  default: info
  logs:
    custom_components.mitsubishi: debug
    pymitsubishi: debug
```

## Contributing

Contributions are welcome! Please see our [Contributing Guidelines](CONTRIBUTING.md) for detailed information on:

- Development setup
- Code quality standards
- Testing requirements
- Commit message conventions
- Pull request process

Quick start:
1. Fork the repository
2. Create a feature branch (`git checkout -b feat/amazing-feature`)
3. Make your changes following our guidelines
4. Run tests (`pytest tests/`)
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Support

- **Issues**: [GitHub Issues](https://github.com/pymitsubishi/homeassistant-mitsubishi/issues)
- **Discussions**: [GitHub Discussions](https://github.com/pymitsubishi/homeassistant-mitsubishi/discussions)
- **Home Assistant Community**: [Community Forum](https://community.home-assistant.io/)

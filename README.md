# MahaVidyut for Home Assistant

[![Tests](https://github.com/AryanKedare/HA-MahaVidyut/actions/workflows/tests.yml/badge.svg)](https://github.com/AryanKedare/HA-MahaVidyut/actions/workflows/tests.yml)
[![Primary server reachability from India](https://github.com/AryanKedare/HA-MahaVidyut/actions/workflows/server-status.yml/badge.svg?branch=main&v=india-probes)](https://github.com/AryanKedare/HA-MahaVidyut/actions/workflows/server-status.yml)
[![GitHub issues](https://img.shields.io/github/issues/AryanKedare/HA-MahaVidyut.svg)](https://github.com/AryanKedare/HA-MahaVidyut/issues)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

<p align="center">
  <img src="custom_components/aesl_smart_meter/brand/icon.png" width="280" alt="Mahavitaran / MSEDCL logo">
</p>

**by MSEDCL Unofficial Cloud Integration**

An unofficial Home Assistant integration for MahaVidyut smart meters. View electricity readings, consumption, account balance and recent billing from your MSEDCL account.

> This community project is not affiliated with or endorsed by MSEDCL / Mahavitaran or the MahaVidyut service.

## Supported sensors

| Readings | Sensors |
| --- | --- |
| Energy | Imported and exported energy |
| Power | Active power |
| Voltage | Voltage and R/Y/B phase voltages |
| Current | Current and R/Y/B phase currents |
| Frequency and power factor | Frequency and power factor |
| Consumption | Energy consumed today and current month forecast |
| Account | Current balance and connection status |
| Demand | Assigned maximum demand |
| Billing | Recent bill amount and billed consumption |

Sensor availability depends on your meter and account.

## Installation

### Installer

Run in a terminal with access to your Home Assistant configuration directory:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/AryanKedare/HA-MahaVidyut/main/install.sh)
```

The default configuration directory is `/config`. For a different location:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/AryanKedare/HA-MahaVidyut/main/install.sh) /path/to/homeassistant/config
```

For a downloaded installation bundle or source checkout, run `bash install.sh /config` from its directory.

### Manual installation

Copy `custom_components/aesl_smart_meter` from this repository into:

```text
<home-assistant-config>/custom_components/aesl_smart_meter/
```

Restart Home Assistant after installing or updating. When upgrading, keep your existing integration entry.

## Configuration

1. Open **Settings → Devices & services → Add integration**.
2. Search for **MahaVidyut**.
3. Enter your MahaVidyut consumer/CA number and app password.
4. Leave **Use SMS verification** off for normal password sign-in and complete setup.

MahaVidyut sessions expire about once a day. Keep **Save password for automatic sign-in** selected so the integration signs in again by itself. If you set up the integration before version 0.2.4, this may be off: open the entry's menu, select **Reconfigure**, enter your password and turn it on.

## Cloud access and privacy

Home Assistant needs internet access to the MahaVidyut service. Access tokens are stored locally. Your password is saved only when automatic sign-in is selected, which is the default; it is stored without separate encryption in the local configuration and may be included in backups. Clear the option during setup or through **Reconfigure** to avoid saving it.

The server badge shows the latest reachability check for [cportal.esami-mhcca.com](https://cportal.esami-mhcca.com/) **from India**, where the service is accessible. GitHub-hosted runners outside India can time out even while the server is working. Every 30 minutes, the workflow requests up to three India-based [Globalping](https://globalping.io/) probes without account credentials. Click the badge for probe locations, the measurement link and check time.

A verified HTTPS response from at least one India probe must reach the dashboard API route and return its expected `405 Method Not Allowed` with `Allow: POST`. This checks API route reachability; encrypted POST responses, account sign-in and live-meter readings have separate availability. If Globalping is unavailable or no India probe can confirm reachability, the check fails with the reason in its report. To run this check manually, use `python -m tools.check_server_status --from-india` from a checkout with the standalone dependencies installed. Omitting `--from-india` retains the direct encrypted API probe for use on an India connection.

## Troubleshooting

Check that the MahaVidyut app works for the same account, then restart Home Assistant and sign in again if prompted. If sign-in is requested about once a day, turn on **Save password for automatic sign-in** as described under [Configuration](#configuration).

[Report an issue](https://github.com/AryanKedare/HA-MahaVidyut/issues) with your Home Assistant version, integration version and relevant logs with personal information removed.

## Documentation

- [Standalone tester](docs/standalone-testing.md)
- [Session recovery](docs/session-recovery.md)
- [Development and release guide](docs/releasing.md)
- [Changelog](CHANGELOG.md)

## License

[MIT](LICENSE) — Copyright 2026 Aryan Kedare. Mahavitaran / MSEDCL logo and trademark rights remain with their respective owners.

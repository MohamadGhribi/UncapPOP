![UncapPOP! — CPU limit checks for Pop!_OS](assets/banner.svg)

# UncapPOP!

**Check whether a switch from Battery to Performance left your Intel CPU limited to its base frequency.** UncapPOP! reads the Linux CPU frequency policies, shows what each one allows, and offers a one-time profile refresh only when the readings match that particular problem.

On the original laptop, a Core i7-1065G7 has a 1.30 GHz base clock and a 3.90 GHz maximum. Seeing 1.30 GHz in the processor name or observing a low clock at idle is normal. The useful question is whether the **configured ceiling** still reads 1.30 GHz when Performance mode should allow more.

<p align="center"><img src="assets/desktop.png" alt="Healthy check showing a 3.90 GHz policy ceiling, a 1.30 GHz base clock and a disabled repair button" width="610"></p>

## Run it

Extract the archive, open a terminal in the project folder and run these commands as your regular user. The first line restores executable permissions if a ZIP extractor dropped them.

```sh
chmod +x uncappop
./uncappop
```

For the desktop app, use `./uncappop gui`. Opening the window and pressing **Refresh** are both read-only. The app does not install a daemon, start at login or send telemetry.

The command line needs Python 3.10 or newer and the systemd utility `busctl`. The optional window also needs GTK 3 and PyGObject. If they are missing, install `python3-gi` and `gir1.2-gtk-3.0` from the Pop!_OS repositories.

### Optional desktop installation

```sh
/usr/bin/python3 install.py
```

Open **UncapPOP!** in Applications or run `~/.local/bin/uncappop`. The installer copies the program and icon into `~/.local/share/uncappop`, creates a command link in `~/.local/bin`, and adds a desktop entry under `~/.local/share/applications`. Keep the extracted folder for removal. To uninstall, run the following from the same version of the project.

```sh
/usr/bin/python3 install.py --uninstall
```

The installer refuses to replace unrelated files. Uninstall the previous version before installing a newer one. Removing the app leaves your selected system power profile alone.

## Interpret a check

The **Current limit** turns green when it matches **CPU maximum** and yellow when the values differ. A green ✓ after the boost message confirms that the check passed. The comparison uses the exact frequencies. Hover over a yellow value to see them in kHz. If a reading is missing or varies by CPU policy, the value stays neutral. Yellow alone does not enable a repair.

| Result | Meaning | Next step |
| --- | --- | --- |
| `ok` | All detected policy ceilings match their reported maxima. | No profile refresh needed. |
| `candidate` | The base-frequency limit is present under Performance on AC. | Confirm you did not set this limit intentionally. |
| `blocked` | The system or its current settings do not qualify. | Read the reason. Preserve intentional limits. |
| `unknown` | Required measurements or profile information are unavailable. | Check your hardware support or power service. |

A healthy ceiling does not rule out temperature limits, power limits or a slow application. The processor chooses its actual frequency as conditions change. This utility cannot make an already healthy CPU faster.

## Review and repair

If you have just changed profiles, wait a moment and check again. If the cap persists, **save your work and stay connected to AC**. Review the proposed change first.

```sh
./uncappop repair --dry-run
./uncappop repair
```

The second command asks you to type `REPAIR`. In the window, use **Uncap Full Power** and confirm once. If you meant to set the limit, cancel.

1. The tool rechecks the profile, hardware, ceiling, AC power and temperature after a pause.
2. It asks System76 Power to select Balanced. It rechecks the system before requesting Performance again.
3. It reads back the profile and every policy ceiling. Success requires Performance and a verified full ceiling.

The refresh uses the operating system's power profiles. It can affect the entire laptop, including display or keyboard brightness, fan activity and power use. If power disconnects, a sensor fails, or a transition is interrupted, the laptop may remain in Balanced. Check the system power menu and adjust brightness there if needed. The tool does not retry automatically. It never writes frequency, voltage, fan or thermal settings directly.

## Compatibility and limits

- **Validated on hardware** — read-only checks on Pop!_OS 26.04 LTS with a Lenovo IdeaPad Flex 5 and Intel Core i7-1065G7. The new repair command was tested against simulated transitions. Other Pop!_OS releases and laptop models are unverified.
- **Required for repair** — Pop!_OS, the System76 Power D-Bus service, active `intel_pstate`, turbo enabled, `max_perf_pct` at 100, and the Performance profile already selected. The tool never opts a Balanced or Battery user into Performance.
- **Narrow detection** — every online CPU must be covered. All policies must have a common base frequency below a common hardware maximum, with every ceiling at that base. A reported lower firmware limit blocks repair. A deliberate cap at the same frequency can look identical.
- **Power and temperature** — a Linux `Mains` supply must report online and no battery may report discharging. A machine exposing only USB power may be ineligible. All CPU packages need readable Intel `coretemp` sensors. The preflight cutoff is 80 °C or 10 °C below the lowest reported package high or critical threshold, whichever is lower. This is a conservative check before a switch, not continuous temperature monitoring.
- **Outside scope** — Windows, AMD repair, mixed frequency policies, arbitrary underclocks, overclocking and changes to firmware or thermal protection.

## Terminal reference

| Command | Effect |
| --- | --- |
| `./uncappop check` | Read the current state. This is the default. |
| `./uncappop check --json` | Include per-policy measurements in kHz. |
| `./uncappop repair --dry-run` | Preview eligibility without changing the profile. |
| `./uncappop repair` | Require interactive confirmation for an eligible refresh. |
| `./uncappop gui` | Launch the GTK desktop interface. |

For controlled automation, `repair --yes --json` explicitly authorizes one eligible refresh without a prompt. It still enforces the checks. JSON mode alone never authorizes a repair. Exit codes are 0 for a healthy or restored ceiling, 1 for a candidate, 2 for blocked, unknown, refused or invalid input, and 3 for an unverified transition.

## Development

Run the offline tests from the repository root. They use temporary hardware fixtures, simulated profile transitions and a temporary installation directory.

```sh
/usr/bin/python3 -I -B -m unittest discover -s tests -v
```

When reporting a problem, include the CPU model, Pop!_OS version, active power profile and relevant check output. Review any diagnostic information before sharing it publicly. No personal identifiers, serial numbers or account details are needed.

## Technical references

The [Linux CPUFreq documentation](https://docs.kernel.org/admin-guide/pm/cpufreq.html) explains how policy limits differ from current clock readings. The [Intel P-state documentation](https://docs.kernel.org/admin-guide/pm/intel_pstate.html) describes turbo behavior. See the [System76 profile implementation](https://github.com/pop-os/system76-power/blob/03dd74e/src/daemon/profiles.rs) and [CPU frequency code](https://github.com/pop-os/system76-power/blob/03dd74e/src/cpufreq.rs) for the version that informed this tool.

UncapPOP! is an independent community project. Released under the [MIT License](LICENSE).

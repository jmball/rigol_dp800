# Repository guidance

## Project and layout

This is `rigol_dp800`, a Python library for controlling Rigol DP800 series power
supplies through PyVISA. The project uses a `src/` layout and setuptools.

- `src/dp800/dp800.py`: hardware driver, with methods grouped by SCPI command
  family. Connected commands go through the driver's `_write()` and `_query()`
  wrappers, which check connection state and delegate to PyVISA. Initialization
  and resource closing use the local resource directly.
- `src/virtual_dp800/virtual_dp800.py`: hardware-free counterpart. It inherits the hardware API and uses a deterministic in-memory transport.
  Measurements support an optional resistive load; no background timing or
  external I/O is simulated.
- `src/dp800/channel.py`: DP800Channel views shared by both drivers. Channel
  objects delegate setpoint/output commands and measurements with an explicit
  channel number. They share the parent connection and expose no lifecycle API.
- InstrumentError and error-queue handling live in the hardware driver module.
  get_errors() is the public consuming queue-read operation; there is no separate
  error helper module or manual diagnostic timeout/delay policy.
  It takes no resource argument and uses _query(check_errors=False).
- Both packages export a `DP800` class through their `__init__.py` and
  obtain `__version__` through `importlib.metadata` for the `rigol_dp800`
  distribution, with a `0.0.0` fallback.
- `pyproject.toml`: project metadata, Python support, dependencies (`pyvisa` and
  `pyvisa-py`), package discovery, and the PEP 517 setuptools build backend.
  There is no `setup.py` or `setup.cfg`.
- `uv.lock`: tracked uv lockfile for the development environment. Update it with
  `uv lock` whenever dependencies in `pyproject.toml` change.
- `README.md`: installation and build instructions. The project is
  licensed under `GPL-3.0-or-later`; `LICENSE` contains the full GPLv3 text.
  Keep metadata and source SPDX identifiers consistent. Leave license details and
  Python compatibility requirements out of the README.

`tests/unit/` contains pytest regressions for driver behavior, channel views,
error-queue diagnostics, virtual state transitions, and the hardware test harness.
`tests/fakes.py` provides shared VISA doubles. Keep protocol examples beside their
unit tests, and test the virtual driver through stateful behavior. Hardware cases
have their own applicability rules and do not reuse unit-test command tables.
`tests/hardware/` contains opt-in real instrument tests, configured
through pytest CLI options in `tests/conftest.py`. Ruff provides linting and
formatting, and ty provides type checking; their configuration lives in
`pyproject.toml`. There is no CI configuration.

## Making changes

- Preserve Python 3.10 compatibility declared in `pyproject.toml` unless the task
  explicitly changes supported versions. Do not introduce newer syntax or APIs
  without updating the compatibility contract.
- Follow the existing four-space indentation, snake_case methods, SCPI family
  grouping, and NumPy-style docstrings with parameters and return values. Put descriptive
  context at the top of docstrings; avoid a Notes heading. Group dunder methods
  at the top of each class, followed by connection lifecycle, channel discovery,
  and SCPI command families.
- Keep public method names, signatures, optional-channel behavior, and response
  types compatible unless the requested change requires otherwise. Check actual
  implementations as well as docstrings: some disagree, such as `measure()`
  returning strings in the hardware driver.
- When changing a public API, inspect the corresponding virtual method and update
  its behavior where appropriate. The virtual driver inherits the hardware API;
  preserve matching signatures and response types.
- All documented command families have implementations. Do not add warning-only
  stubs or duplicate equivalent SCPI commands. See `docs/driver-interface.md`
  for command consolidation and the current public interface.
- For SCPI changes, verify command spelling, separators, query suffixes, response
  parsing, and model restrictions against the Rigol programming guide. The driver
  module docstring links to the instrument documentation.
- Preserve the module logger and warning conventions. Avoid adding dependencies
  or replacing the packaging approach for unrelated changes.
- Leave global logging configuration and warning capture to the application.
  Modules use named loggers with NullHandler; do not call captureWarnings().

## Setup and validation

Use uv for development commands. `uv run --extra dev` creates or syncs the
project environment from `pyproject.toml` and `uv.lock`; do not invoke
`.venv/bin/...` tools directly.

For a syntax check that does not import the driver or connect to hardware:

```sh
python3 -m compileall -q src
```

Run `git diff --check` for whitespace errors. For documentation-only changes,
review the text and diff and run Ruff's format check on Python examples in
Markdown. Hardware checks are not needed. Keep environments, bytecode, build
outputs, and egg metadata untracked.

Always use ty for type checking and Ruff for linting and formatting. For Python
changes, format the checkout and run all three checks before completing work:

```sh
uv run --extra dev ruff format .
uv run --extra dev ruff check .
uv run --extra dev ruff format --check .
uv run --extra dev ty check
```

Check source, tests, and examples. Fix diagnostics rather than disabling checks
globally; document any narrow suppression needed for deliberate invalid-input
tests or third-party typing limitations.

Run regression tests with `uv run --extra test pytest`. For driver behavior changes, use focused tests
with a fake VISA resource that records writes and supplies query responses.
Importing the hardware package does not create a resource manager. Inject a fake
manager into connect() or patch `pyvisa.ResourceManager` before connecting.
The virtual package alone cannot validate SCPI commands or response parsing.
Report which checks ran and any hardware behavior that remains unverified.
Hardware tests skip by default; see README for the required --visa-resource and
--hardware-model arguments and additional operation flags. Never assume a bench
is available or enable outputs without the explicit hardware CLI option. Tests
must run serially against each instrument. The fixture shuts down physical
channels even when only a subset is selected; persistent changes require flags.
New guide-family hardware cases require --hardware-guide; persistent file and
preset changes require the additional scratch slot/directory/preset arguments.
Mark model/channel-restricted cases with @pytest.mark.supported_on(feature),
using the guide-derived MODEL_SUPPORT table in tests/hardware/support.py, and
option-dependent cases with @pytest.mark.requires_option(name). Hardware tests
use public driver APIs, not raw SCPI. Option-dependent cases skip when *OPT? lacks the option; cases that can turn an
output on also require --hardware-allow-output. tests/unit/test_parity.py
compares the virtual and hardware public interfaces; keep it free of per-member
expectations.
Add focused command/response cases or behavior tests when extending the driver;
avoid separate API-name inventories and per-member repetitions of wrapper tests.

The IEEE488.2 identity, options, enable registers, status byte, and power-on
clear setting are properties. Hardware property access performs fresh VISA I/O.
The event-register read and OPC synchronization remain explicit methods. The
virtual driver shares the hardware API and response types.
Delay end state and group count, trigger coupling, selected channel, and front
panel keylock are also read/write properties. Self-test results and temperature
test results are read-only properties. Assigning selected_channel changes the
channel used by subsequent commands that omit a channel argument. Delay cycles and
channel-specific settings remain methods when arguments are required.
The read-only channels mapping contains read/write DP800Channel views for numbers
1 - 3. Constructor checks only integer type and these bounds; there is no model
discovery when creating views or cached channel_count. Explicit channel operations
validate types and bounds locally, then check fresh model discovery before sending
channel commands. Omitted optional channels use the instrument's selected channel.
Views survive reconnects and use the
parent's current connection. Accessing channels or channel performs no I/O.
Channel measured_* properties return floats; measure() preserves parent response
types, including ALL response strings in both drivers.
`available_channels` performs fresh identity discovery and returns physical
channel numbers as a tuple for supported DP811/813/821/822/831/832 models and
their A variants. Malformed identity and unsupported models raise ValueError.
Channel `voltage_limits` and `current_limits` check this availability and query
explicit source MIN/MAX bounds, returning numerical (minimum, maximum) tuples
in volts/amperes. These properties require connection, are uncached, and follow
the selected output range on single-channel models. They do not change channel
selection and share validation with the other explicitly addressed channel APIs.
Channel views also delegate output mode, remote sensing, OCP/OVP enable states,
thresholds, alarms, and alarm-label clearing. Preserve model/channel restrictions
documented by the parent driver, while leaving enforcement to the instrument.
Numeric source, APPLy, triggered, OVP/OCP, preset and display-level values, and
voltage/current UP/DOWN steps, are checked by _check_in_range against fresh
instrument MIN/MAX bound queries before writing, because the DP832 accepts
out-of-range values silently. Do not replace this with cached or tabulated
limits; MIN, MAX and DEF are left to the instrument.

## Hardware behavior

`connect()` opens a message-based VISA resource, configures ASCII framing
(CRLF for ASRL serial names, LF otherwise), sets self._instr, and clears stale error entries. Initialization failures clear
the attribute and close the resource. Remote mode is
an explicit caller operation through set_remote(). Identity validation
and connection logging are caller responsibilities; connect does not query
identity. Shutdown reads identity only to select physical output numbers.
Framing values are module-level constants shared with the virtual driver, and
conflicting caller settings warn and are ignored in favor of those constants.
Reset is an explicit caller operation.
Each successful write and query response is followed by direct error-queue
reading through get_errors(). Nonzero codes raise InstrumentError containing
only the raw instrument error responses joined with newlines. A query VISA
timeout or VI_ERROR_IO triggers best-effort diagnostics using unchanged resource
timeout/delay settings.
Instrument errors are chained from the original VISA error; empty, malformed, or
failed diagnostics preserve it. Unresolved transport failures close the resource
and clear _instr; subsequent commands fail locally until explicit reconnection.
Write transport failures also invalidate the connection. Reported InstrumentError
queue entries do not themselves close a working session. No automatic retry,
reset, buffer clearing, or stream recovery occurs. Cleanup sends no more commands
once a connection has been invalidated, and closes a resource only once.
get_errors() uses _query(check_errors=False) to disable both automatic checks
and failure diagnostics, and reads until the zero-code response. It returns raw
nonzero responses whole, including any batched messages; the virtual equivalent
consumes its own in-memory error queue. Successful normal queries still monitor the queue, since
a valid reply does not guarantee no pending device errors. Mock both normal and
error-query responses, including timeout and I/O-error recursion prevention.
Connecting twice raises until disconnect. The read-only `connected` property
reports whether `_instr` holds a session, performs no I/O and is inherited by
the virtual driver; tests check connection state through it, not `_instr`.
Opening options and resource attributes are passed directly to PyVISA for
validation and configuration. PyVISA handles cleanup when open_resource()
raises; failures after it returns close the resource explicitly.
PyVISA resources retain their
managers for the connection's lifetime; the driver keeps no separate manager
attribute and never explicitly closes managers. Injected managers stay
caller-owned, and default managers are obtained lazily from PyVISA.
`disconnect()` reads identity at shutdown and disables physical channels for
known models. It falls back to all three for malformed identity or unknown models;
transport failures instead close and invalidate the connection. No count is cached.
When communication remains usable, it returns to local mode, closes the resource
and clears `self._instr` even on failure.
Repeated disconnect calls are harmless. When used as a context manager,
__enter__ returns the instance
without connecting, and __exit__ calls disconnect without suppressing block
exceptions. The virtual driver provides the same context manager API. Account
for disconnect side effects when designing tests. Use mocks for routine
validation; exercise real hardware
only within the user's authorized task and device configuration.
Do not send invalid-channel queries in routine hardware tests. Test local public
API rejection on hardware and use fakes for raw query/diagnostic transport faults.

## Development VM environment

This guest is provisioned by the `dev-vm` repository and uses a host-managed
network sandbox. Private and local IPv4 destinations are blocked by default.
Do not conclude that hardware is down until this policy has been considered.
If access is needed, ask the user to run this on the host from `dev-vm`:

```sh
./manage-network-access.sh add <IPv4-address>
```

For a persistent exception, the user can add the exact address to
`SANDBOX_ALLOWED_IPV4_DESTINATIONS` in `dev-vm`'s `vm-config.sh`. The guest cannot
change the host policy and must not attempt to bypass it.

Repositories beneath `/workspaces/projects` are private guest clones, not mounted
host working trees. The host cannot see uncommitted guest files, and the guest
does not have the host's upstream Git credentials. When returning work to the
host, commit the intended changes and ensure the relevant repositories are clean.
If submodules are involved, commit the deepest changed submodule first, then
commit updated gitlinks outward through the parents. Tell the user to run this
from the host's `dev-vm` repository, using their actual host project path:

```sh
./pull-project-changes.sh <host-project-path>
```

If the user says host changes were pushed into the VM or asks to integrate
`host/*` references, invoke `$integrate-host-changes`. Do not guess pending refs
or discard guest work. Project lifecycle scripts are host-side controls; do not
run them inside the guest or bypass the private-clone boundary.

Agents run as the unprivileged `agent` account, with project access, USB device
access through `dialout`, and their own rootless Docker daemon. There is no sudo
or rootful Docker socket access. Do not switch to the administrative `dev`
account or bypass this boundary. If administration is required, explain the
command and ask the user to perform it through the host-managed update workflow
or an administrative SSH session.
